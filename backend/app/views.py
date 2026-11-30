from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import identity, models, schemas, sites
from app.config import Settings
from app.security import csrf_token


def user(row: models.User) -> schemas.User:
    return schemas.User.model_validate(row, from_attributes=True)


def workspace(row: models.Workspace) -> schemas.Workspace:
    return schemas.Workspace.model_validate(row, from_attributes=True)


def invitation(row: models.Invitation) -> schemas.Invitation:
    return schemas.Invitation(
        id=row.id,
        email=row.email,
        role=row.role,
        status=identity.invitation_status(row),
        created_at=row.created_at,
        expires_at=row.expires_at,
    )


def session(db: Session, account: models.User, row: models.UserSession, token: str):
    memberships = db.execute(
        select(models.Workspace, models.Membership.role)
        .join(models.Membership, models.Membership.workspace_id == models.Workspace.id)
        .where(models.Membership.user_id == account.id)
        .order_by(func.lower(models.Workspace.name), models.Workspace.id)
    ).all()
    return schemas.Session(
        user=user(account),
        memberships=[schemas.Membership(workspace=workspace(w), role=r) for w, r in memberships],
        csrf_token=csrf_token(token),
        expires_at=row.expires_at,
    )


def site(row: models.Site) -> schemas.Site:
    return schemas.Site.model_validate(row, from_attributes=True)


def host(row: models.SiteHost) -> schemas.Host:
    challenge = None
    if row.verified_at is None:
        challenge = schemas.DnsChallenge(
            record_name=sites.record_name(row.host),
            record_value=sites.record_value(row.token),
            expires_at=row.expires_at,
            expired=row.expires_at <= identity.now(),
        )
    return schemas.Host(
        id=row.id,
        host=row.host,
        is_primary=row.is_primary,
        verified_at=row.verified_at,
        challenge=challenge,
    )


def sync_run(row: models.SyncRun) -> schemas.SyncRun:
    done = row.indexed + row.skipped + row.failed
    counts = schemas.SyncCounts(
        discovered=row.discovered,
        pending=max(0, row.discovered - done),
        indexed=row.indexed,
        unchanged=row.unchanged,
        skipped=row.skipped,
        failed=row.failed,
        removed=row.removed,
    )
    return schemas.SyncRun(
        id=row.id,
        trigger=row.trigger,
        status=row.status,
        attempts=row.attempts,
        discovery_complete=row.discovery_complete,
        counts=counts,
        failure_code=row.failure_code,
        failure_message=row.failure_message,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        retry_at=row.run_after if row.status == "queued" and row.attempts else None,
    )


def search_info(db: Session, settings: Settings, site_id) -> schemas.SearchInfo:
    passage, vector = models.Passage, models.PassageEmbedding
    passages = db.scalar(
        select(func.count()).select_from(passage).where(passage.site_id == site_id)
    )
    embedded = db.scalar(
        select(func.count())
        .select_from(passage)
        .join(vector, (vector.site_id == passage.site_id) & (vector.passage_id == passage.id))
        .where(
            passage.site_id == site_id,
            vector.input_hash == passage.embed_hash,
            vector.model == settings.embedding_model,
            vector.revision == settings.embedding_revision,
        )
    )
    stat = models.SearchStat
    rows = db.execute(
        select(stat.mode, stat.fallback, func.sum(stat.count))
        .where(stat.site_id == site_id, stat.day > func.current_date() - 7)
        .group_by(stat.mode, stat.fallback)
    ).all()
    return schemas.SearchInfo(
        passages=passages,
        embedded_passages=embedded,
        hybrid_searches=sum(n for mode, _, n in rows if mode == "hybrid"),
        keyword_searches=sum(n for mode, _, n in rows if mode == "keyword"),
        # Semantic retrieval was wanted but could not be used.
        fallbacks=sum(n for _, why, n in rows if why not in ("none", "disabled")),
    )


def site_detail(db: Session, settings: Settings, row: models.Site) -> schemas.SiteDetail:
    pages = db.scalar(
        select(func.count()).select_from(models.Page).where(models.Page.site_id == row.id)
    )
    latest = db.scalar(
        select(models.SyncRun)
        .where(models.SyncRun.site_id == row.id)
        .order_by(models.SyncRun.created_at.desc(), models.SyncRun.id)
        .limit(1)
    )
    return schemas.SiteDetail(
        search=search_info(db, settings, row.id),
        site=site(row),
        hosts=[host(h) for h in sites.hosts_of(db, row.id)],
        page_count=pages,
        latest_sync=sync_run(latest) if latest else None,
        next_sync_at=row.next_sync_at,
    )
