import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select

from app import identity, installation, ratelimit, reasons, schemas, sites, syncs, views
from app.crawl.fetch import Fetcher
from app.deps import Config, Db, MemberAccess, Pagination
from app.dns import DnsUnavailable, TxtLookup
from app.errors import ApiError
from app.models import Page, Site, Source, SyncRun

router = APIRouter(prefix="/api/workspaces/{workspace_id}/sites")


def dns_lookup(request: Request) -> TxtLookup:
    return request.app.state.txt_lookup


Lookup = Annotated[TxtLookup, Depends(dns_lookup)]


def _page(db, model, conditions, order, page, view):
    total = db.scalar(select(func.count()).select_from(model).where(*conditions))
    rows = db.scalars(
        select(model).where(*conditions).order_by(*order).limit(page.limit).offset(page.offset)
    ).all()
    return schemas.Page(items=view(rows), total=total, limit=page.limit, offset=page.offset)


@router.get("")
def list_sites(
    workspace_id: uuid.UUID, access: MemberAccess, db: Db, page: Pagination
) -> schemas.Page[schemas.Site]:
    return _page(
        db,
        Site,
        [Site.workspace_id == workspace_id],
        (Site.created_at, Site.id),
        page,
        lambda rows: [views.site(r) for r in rows],
    )


@router.post("", status_code=201)
def create_site(
    workspace_id: uuid.UUID,
    body: schemas.SiteCreateRequest,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SiteDetail:
    site = sites.create(db, settings, access[0].user, workspace_id, body.origin, body.sitemap_url)
    db.commit()
    return views.site_detail(db, settings, site)


@router.get("/{site_id}")
def get_site(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SiteDetail:
    return views.site_detail(db, settings, sites.get(db, workspace_id, site_id))


def _change(db, settings, access, workspace_id, site_id, action) -> schemas.SiteDetail:
    site = sites.lock(db, access[0].user, workspace_id, site_id)
    action(site)
    db.commit()
    return views.site_detail(db, settings, site)


@router.patch("/{site_id}")
def update_site(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    body: schemas.SiteUpdateRequest,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SiteDetail:
    changes = body.model_dump(exclude_unset=True)
    return _change(
        db,
        settings,
        access,
        workspace_id,
        site_id,
        lambda s: sites.update(db, settings, access[0].user, s, changes),
    )


@router.delete("/{site_id}", status_code=202)
def delete_site(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SiteDetail:
    return _change(
        db, settings, access, workspace_id, site_id, lambda s: sites.retire(db, access[0].user, s)
    )


@router.post("/{site_id}/disable")
def disable_site(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SiteDetail:
    return _change(
        db, settings, access, workspace_id, site_id, lambda s: sites.disable(db, access[0].user, s)
    )


@router.post("/{site_id}/enable")
def enable_site(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SiteDetail:
    return _change(
        db,
        settings,
        access,
        workspace_id,
        site_id,
        lambda s: sites.enable(db, settings, access[0].user, s),
    )


@router.post("/{site_id}/hosts", status_code=201)
def add_host(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    body: schemas.HostRequest,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SiteDetail:
    return _change(
        db,
        settings,
        access,
        workspace_id,
        site_id,
        lambda s: sites.add_host(db, settings, access[0].user, s, body.host),
    )


@router.delete("/{site_id}/hosts/{host_id}")
def remove_host(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    host_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SiteDetail:
    return _change(
        db,
        settings,
        access,
        workspace_id,
        site_id,
        lambda s: sites.remove_host(db, access[0].user, s, host_id),
    )


@router.post("/{site_id}/hosts/{host_id}/challenge")
def renew_challenge(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    host_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SiteDetail:
    return _change(
        db,
        settings,
        access,
        workspace_id,
        site_id,
        lambda s: sites.renew_challenge(db, settings, s, host_id),
    )


@router.post("/{site_id}/hosts/{host_id}/verify")
def verify_host(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    host_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    settings: Config,
    lookup: Lookup,
) -> schemas.SiteDetail:
    site = sites.get(db, workspace_id, site_id)
    row = sites.host_row(db, site, host_id)
    if row.verified_at:
        return views.site_detail(db, settings, site)
    sites.require_activation_enabled(settings)
    sites.require_open_challenge(site, row)
    ratelimit.hit(settings, f"verify:{host_id}", 20)
    name, expected = sites.record_name(row.host), sites.record_value(row.token)
    db.rollback()  # hold no transaction open while waiting on DNS
    try:
        records = lookup(name)
    except DnsUnavailable:
        raise ApiError(
            503, "dns_unavailable", "DNS could not be checked. Try again shortly."
        ) from None
    if expected not in [r.strip() for r in records]:
        found = "No TXT record was found" if not records else "The TXT record does not match"
        raise ApiError(
            422,
            "verification_failed",
            f"{found} at {name}. DNS changes can take a few minutes.",
        )

    def confirm(site):
        current = sites.host_row(db, site, host_id)
        if current.verified_at:
            return
        sites.require_open_challenge(site, current)
        if sites.record_value(current.token) != expected:
            raise ApiError(422, "verification_failed", "The challenge changed. Use the new record.")
        sites.confirm_host(db, settings, access[0].user, site, current)

    return _change(db, settings, access, workspace_id, site_id, confirm)


@router.get("/{site_id}/syncs")
def list_syncs(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    page: Pagination,
) -> schemas.Page[schemas.SyncRun]:
    sites.get(db, workspace_id, site_id)
    return _page(
        db,
        SyncRun,
        [SyncRun.site_id == site_id],
        (SyncRun.created_at.desc(), SyncRun.id),
        page,
        lambda rows: [views.sync_run(r) for r in rows],
    )


@router.post("/{site_id}/syncs", status_code=202)
def request_sync(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    response: Response,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.SyncRun:
    sites.get(db, workspace_id, site_id)
    ratelimit.hit(settings, f"sync:{site_id}", 20)
    site = sites.lock(db, access[0].user, workspace_id, site_id)
    if site.status != "active":
        raise ApiError(409, "invalid_state", "Only an active site can be synced.")
    run, created = syncs.enqueue(db, site, "manual")
    if not created:
        response.status_code = 200
        # Asking again skips the wait before an automatic retry.
        if run.status == "queued":
            run.run_after = min(run.run_after, identity.now())
    db.commit()
    return views.sync_run(run)


@router.post("/{site_id}/syncs/{run_id}/cancel")
def cancel_sync(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    run_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
) -> schemas.SyncRun:
    site = sites.lock(db, access[0].user, workspace_id, site_id)
    run = db.scalar(
        select(SyncRun).where(SyncRun.id == run_id, SyncRun.site_id == site.id).with_for_update()
    )
    if run is None:
        raise identity.not_found()
    if run.status not in syncs.ACTIVE:
        raise ApiError(409, "invalid_state", "Only a queued or running sync can be cancelled.")
    syncs.finish(run, "cancelled", "cancelled", "Cancelled by a workspace member.")
    identity.audit(
        db,
        access[0].user,
        "sync.cancelled",
        workspace_id,
        site_id=str(site.id),
        run_id=str(run.id),
    )
    db.commit()
    return views.sync_run(run)


def site_fetcher(request: Request) -> Fetcher:
    return request.app.state.fetcher


Web = Annotated[Fetcher, Depends(site_fetcher)]


@router.get("/{site_id}/installation")
def get_installation(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    settings: Config,
) -> schemas.Installation:
    return installation.view(settings, sites.get(db, workspace_id, site_id))


@router.post("/{site_id}/installation/check")
def check_installation(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    settings: Config,
    web: Web,
) -> schemas.Installation:
    if sites.get(db, workspace_id, site_id).status != "active":
        raise ApiError(409, "invalid_state", "Only an active site can be checked.")
    ratelimit.hit(settings, f"install:{site_id}", 10)
    site = installation.run(db, settings, web, site_id)
    db.commit()
    return installation.view(settings, site)


@router.get("/{site_id}/sources")
def list_sources(
    workspace_id: uuid.UUID,
    site_id: uuid.UUID,
    access: MemberAccess,
    db: Db,
    page: Pagination,
    state: schemas.SourceState | None = None,
) -> schemas.Page[schemas.Source]:
    sites.get(db, workspace_id, site_id)
    conditions = [Source.site_id == site_id]
    if state:
        conditions.append(Source.state == state)

    def view(rows):
        ids = [r.page_id for r in rows if r.page_id]
        urls = dict(db.execute(select(Page.id, Page.url).where(Page.id.in_(ids))).all())
        return [
            schemas.Source(
                id=r.id,
                url=r.url,
                state=r.state,
                reason_code=r.reason_code,
                reason=reasons.describe(r.reason_code),
                page_url=urls.get(r.page_id),
                fetched_at=r.fetched_at,
            )
            for r in rows
        ]

    return _page(db, Source, conditions, (Source.url,), page, view)
