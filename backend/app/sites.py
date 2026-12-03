"""Website registration, ownership proof and lifecycle. Callers own the transaction.

Locks are always taken in the order workspace, site, sync run.
"""

import secrets
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import identity, publishing, syncs
from app.config import Settings
from app.crawl.policy import PolicyError, host_of, normalize_host, normalize_url, parse_origin
from app.errors import ApiError
from app.models import Page, Site, SiteHost, Source, User

RECORD_PREFIX = "_sitemaprelay."
VALUE_PREFIX = "sitemaprelay-verification="


def record_name(host: str) -> str:
    return RECORD_PREFIX + host


def record_value(token: str) -> str:
    return VALUE_PREFIX + token


def _origin(value: str) -> tuple[str, str]:
    try:
        return parse_origin(value)
    except PolicyError as exc:
        raise ApiError(422, "invalid_origin", f"Enter a public https origin: {exc}.") from None


def _sitemap(value: str | None, hosts: set[str]) -> str | None:
    if value is None:
        return None
    try:
        url = normalize_url(value)
    except PolicyError as exc:
        raise ApiError(422, "invalid_sitemap_url", f"Sitemap URL: {exc}.") from None
    if host_of(url) not in hosts:
        raise ApiError(
            422, "invalid_sitemap_url", "The sitemap must be on one of this site's hostnames."
        )
    return url


def _new_host(settings: Settings, site_id, host: str, primary: bool) -> SiteHost:
    return SiteHost(
        site_id=site_id,
        host=host,
        is_primary=primary,
        token=secrets.token_urlsafe(24),
        expires_at=identity.now() + timedelta(hours=settings.challenge_ttl_hours),
    )


def hosts_of(db: Session, site_id: uuid.UUID) -> list[SiteHost]:
    return list(
        db.scalars(
            select(SiteHost)
            .where(SiteHost.site_id == site_id)
            .order_by(SiteHost.is_primary.desc(), SiteHost.host)
        )
    )


def get(db: Session, workspace_id: uuid.UUID, site_id: uuid.UUID) -> Site:
    """A site is only ever looked up inside its workspace."""
    site = db.scalar(select(Site).where(Site.id == site_id, Site.workspace_id == workspace_id))
    if site is None:
        raise identity.not_found()
    return site


def lock(db: Session, actor: User, workspace_id: uuid.UUID, site_id: uuid.UUID) -> Site:
    """Lock the site for a change after rechecking the actor's membership."""
    identity.lock_workspace(db, workspace_id)
    if identity.membership(db, workspace_id, actor.id) is None:
        raise identity.not_found()
    site = db.scalar(
        select(Site)
        .where(Site.id == site_id, Site.workspace_id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if site is None:
        raise identity.not_found()
    return site


def _require_not_deleting(site: Site) -> None:
    if site.status == "deleting":
        raise ApiError(409, "invalid_state", "This site is being deleted.")


def _exists() -> ApiError:
    return ApiError(409, "site_exists", "This workspace already has that site.")


def create(
    db: Session,
    settings: Settings,
    actor: User,
    workspace_id: uuid.UUID,
    origin: str,
    sitemap_url: str | None,
) -> Site:
    identity.lock_workspace(db, workspace_id)
    if identity.membership(db, workspace_id, actor.id) is None:
        raise identity.not_found()
    origin, host = _origin(origin)
    count = db.scalar(
        select(func.count()).select_from(Site).where(Site.workspace_id == workspace_id)
    )
    if count >= settings.max_sites_per_workspace:
        raise ApiError(409, "invalid_state", "This workspace has reached its site limit.")
    site = Site(
        workspace_id=workspace_id,
        site_key="sk_" + secrets.token_urlsafe(18),
        origin=origin,
        sitemap_url=_sitemap(sitemap_url, {host}),
        status="pending_verification",
        generation=1,
        created_at=identity.now(),
    )
    db.add(site)
    try:
        db.flush()
    except IntegrityError as exc:
        raise _exists() from exc
    db.add(_new_host(settings, site.id, host, True))
    identity.audit(db, actor, "site.created", workspace_id, site_id=str(site.id), origin=origin)
    return site


def _supersede(db: Session, site: Site, message: str) -> None:
    """Stop every job started before now from publishing."""
    site.generation += 1
    syncs.cancel_active(db, site.id, "superseded", message)


def update(db: Session, settings: Settings, actor: User, site: Site, changes: dict) -> None:
    _require_not_deleting(site)
    origin = changes.get("origin")
    if origin is not None:
        origin, host = _origin(origin)
    if origin is not None and origin != site.origin:
        sitemap = _sitemap(changes.get("sitemap_url"), {host})
        _supersede(db, site, "The site origin changed.")
        previous = site.origin
        # A new origin is a new claim: drop its content and require proof again.
        db.execute(delete(Source).where(Source.site_id == site.id))
        db.execute(delete(Page).where(Page.site_id == site.id))
        db.execute(delete(SiteHost).where(SiteHost.site_id == site.id))
        site.origin = origin
        site.sitemap_url = sitemap
        site.status = "pending_verification"
        site.verified_at = site.next_sync_at = site.last_successful_sync_at = None
        site.install_checked_at = site.install_report = None
        try:
            db.flush()
        except IntegrityError as exc:
            raise _exists() from exc
        db.add(_new_host(settings, site.id, host, True))
        identity.audit(
            db,
            actor,
            "site.origin_changed",
            site.workspace_id,
            site_id=str(site.id),
            previous=previous,
            origin=origin,
        )
        return
    if "sitemap_url" in changes:
        sitemap = _sitemap(changes["sitemap_url"], {h.host for h in hosts_of(db, site.id)})
        if sitemap == site.sitemap_url:
            return
        _supersede(db, site, "The sitemap URL changed.")
        site.sitemap_url = sitemap
        db.flush()
        if site.status == "active":
            syncs.enqueue(db, site, "manual")
        identity.audit(db, actor, "site.sitemap_changed", site.workspace_id, site_id=str(site.id))


def disable(db: Session, actor: User, site: Site) -> None:
    if site.status != "active":
        raise ApiError(409, "invalid_state", "Only an active site can be disabled.")
    _supersede(db, site, "The site was disabled.")
    site.status = "disabled"
    site.next_sync_at = None
    identity.audit(db, actor, "site.disabled", site.workspace_id, site_id=str(site.id))


def require_activation_enabled(settings: Settings) -> None:
    if not settings.activation_enabled:
        raise ApiError(503, "activation_disabled", "Site activation is temporarily disabled.")


def _activate(db: Session, settings: Settings, site: Site, trigger: str) -> None:
    site.status = "active"
    site.next_sync_at = identity.now() + timedelta(hours=settings.sync_interval_hours)
    try:
        db.flush()
    except IntegrityError as exc:
        raise ApiError(
            409,
            "origin_taken",
            "This origin is active in another site. Ask the platform operator for help.",
        ) from exc
    syncs.enqueue(db, site, trigger)


def enable(db: Session, settings: Settings, actor: User, site: Site) -> None:
    if site.status != "disabled" or site.verified_at is None:
        raise ApiError(409, "invalid_state", "Only a disabled, verified site can be enabled.")
    require_activation_enabled(settings)
    _activate(db, settings, site, "enabled")
    identity.audit(db, actor, "site.enabled", site.workspace_id, site_id=str(site.id))


def retire(db: Session, actor: User, site: Site) -> None:
    _require_not_deleting(site)
    _supersede(db, site, "The site was deleted.")
    site.status = "deleting"
    site.next_sync_at = None
    identity.audit(db, actor, "site.deleted", site.workspace_id, site_id=str(site.id))


def host_row(db: Session, site: Site, host_id: uuid.UUID) -> SiteHost:
    row = db.scalar(
        select(SiteHost)
        .where(SiteHost.id == host_id, SiteHost.site_id == site.id)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise identity.not_found()
    return row


def add_host(db: Session, settings: Settings, actor: User, site: Site, host: str) -> None:
    _require_not_deleting(site)
    try:
        host = normalize_host(host)
    except PolicyError as exc:
        raise ApiError(422, "invalid_host", f"Enter a public hostname: {exc}.") from None
    existing = hosts_of(db, site.id)
    if host in {h.host for h in existing}:
        raise ApiError(409, "host_exists", "That hostname is already listed.")
    if len(existing) >= settings.max_hosts_per_site:
        raise ApiError(409, "host_limit", "This site has reached its hostname limit.")
    db.add(_new_host(settings, site.id, host, False))
    identity.audit(db, actor, "site.host_added", site.workspace_id, site_id=str(site.id), host=host)


def remove_host(db: Session, actor: User, site: Site, host_id: uuid.UUID) -> None:
    _require_not_deleting(site)
    row = host_row(db, site, host_id)
    if row.is_primary:
        raise ApiError(409, "invalid_state", "The primary hostname cannot be removed.")
    if row.verified_at:
        _supersede(db, site, "A hostname was removed.")
        publishing.remove_host(db, site.id, row.host)
        if site.sitemap_url and host_of(site.sitemap_url) == row.host:
            site.sitemap_url = None
    db.delete(row)
    identity.audit(
        db, actor, "site.host_removed", site.workspace_id, site_id=str(site.id), host=row.host
    )


def renew_challenge(db: Session, settings: Settings, site: Site, host_id: uuid.UUID) -> None:
    _require_not_deleting(site)
    row = host_row(db, site, host_id)
    if row.verified_at:
        raise ApiError(409, "invalid_state", "That hostname is already verified.")
    row.token = secrets.token_urlsafe(24)
    row.expires_at = identity.now() + timedelta(hours=settings.challenge_ttl_hours)


def require_open_challenge(site: Site, row: SiteHost) -> None:
    _require_not_deleting(site)
    if not row.is_primary and site.verified_at is None:
        raise ApiError(409, "invalid_state", "Verify the primary hostname first.")
    if row.expires_at <= identity.now():
        raise ApiError(410, "challenge_expired", "The DNS challenge expired. Issue a new one.")


def confirm_host(db: Session, settings: Settings, actor: User, site: Site, row: SiteHost) -> None:
    """The caller has just seen the matching TXT record and holds the site lock."""
    row.verified_at = identity.now()
    identity.audit(
        db, actor, "site.host_verified", site.workspace_id, site_id=str(site.id), host=row.host
    )
    if row.is_primary:
        site.verified_at = row.verified_at
        _activate(db, settings, site, "initial")
        identity.audit(db, actor, "site.activated", site.workspace_id, site_id=str(site.id))
    elif site.status == "active":
        _supersede(db, site, "A hostname was verified.")
        db.flush()
        syncs.enqueue(db, site, "manual")
