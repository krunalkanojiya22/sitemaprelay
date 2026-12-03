"""Run and report installation checks for a site."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import identity, install, schemas
from app.config import Settings
from app.crawl.fetch import Fetcher
from app.errors import ApiError
from app.models import Page, Site, SiteHost

PROBE_FALLBACK = "about"


def status_of(site: Site) -> str:
    """not_checked, passed or failed, from the stored report."""
    if not site.install_checked_at:
        return "not_checked"
    findings = site.install_report or []
    return "passed" if findings and all(f["passed"] for f in findings) else "failed"


def view(settings: Settings, site: Site) -> schemas.Installation:
    findings = [schemas.InstallationFinding(**f) for f in site.install_report or []]
    status = status_of(site)
    return schemas.Installation(
        endpoint_template=install.endpoint_template(site.origin),
        documentation_url=install.documentation_url(settings),
        snippets=install.snippets(settings, site.origin, site.site_key),
        status=status,
        checked_at=site.install_checked_at,
        findings=findings,
    )


def run(db: Session, settings: Settings, fetcher: Fetcher, site_id: uuid.UUID) -> Site:
    """Check the live website, holding no transaction while waiting on it."""
    site = db.get_one(Site, site_id)
    origin, generation = site.origin, site.generation
    hosts = set(
        db.scalars(
            select(SiteHost.host).where(
                SiteHost.site_id == site_id, SiteHost.verified_at.is_not(None)
            )
        )
    )
    pages = set(db.scalars(select(Page.url).where(Page.site_id == site_id)))
    # A title that is certainly indexed makes a query that should return something.
    title = db.scalar(
        select(Page.title)
        .where(Page.site_id == site_id)
        .order_by(func.length(Page.url), Page.url)
        .limit(1)
    )
    db.rollback()
    findings = install.check(
        fetcher, settings, origin, hosts, pages, (title or PROBE_FALLBACK)[:200]
    )
    site = db.scalar(select(Site).where(Site.id == site_id).with_for_update())
    if site is None or site.generation != generation:
        raise identity.not_found() if site is None else _changed()
    site.install_checked_at = identity.now()
    site.install_report = [f.model_dump() for f in findings]
    return site


def _changed() -> ApiError:
    return ApiError(409, "invalid_state", "The website changed during the check. Run it again.")
