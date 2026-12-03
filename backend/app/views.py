from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import identity, installation, models, schemas, sites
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


RATE_WINDOW_SECONDS = 90
MIN_RATE_SAMPLES = 3


def embedding_rate(db: Session) -> float | None:
    """Vectors per second made by the embedder (all sites) over the last minute and a half."""
    vector = models.PassageEmbedding
    count, first = db.execute(
        select(func.count(), func.min(vector.created_at)).where(
            vector.created_at
            > func.now() - func.make_interval(0, 0, 0, 0, 0, 0, RATE_WINDOW_SECONDS)
        )
    ).one()
    if count < MIN_RATE_SAMPLES or first is None:
        return None
    elapsed = (identity.now() - first).total_seconds()
    return round(count / max(5.0, min(float(RATE_WINDOW_SECONDS), elapsed)), 2)


def progress(
    db: Session,
    row: models.Site,
    latest: models.SyncRun | None,
    info: schemas.SearchInfo,
    rate: float | None,
) -> schemas.Progress:
    crawl = schemas.CrawlProgress(done=0, total=0)
    if latest is not None:
        total = latest.discovered
        done = (
            total
            if latest.status in ("succeeded", "partial")
            else min(total, latest.indexed + latest.skipped + latest.failed)
        )
        crawl = schemas.CrawlProgress(done=done, total=total)
    behind = max(0, info.passages - info.embedded_passages)
    eta = None
    if behind and rate:
        task = models.EmbeddingTask
        oldest = db.scalar(select(func.min(task.created_at)).where(task.site_id == row.id))
        ahead = 0
        if oldest is not None:
            ahead = db.scalar(
                select(func.count())
                .select_from(task)
                .where(task.site_id != row.id, task.created_at < oldest)
            )
        eta = round((behind + ahead) / rate)
    if row.status == "disabled":
        stage = "disabled"
    elif row.status != "active" or latest is None:
        stage = "not_started"
    elif latest.status == "queued":
        stage = "queued"
    elif latest.status == "running":
        stage = "crawling"
    elif behind:
        stage = "embedding"
    else:
        stage = "ready"
    embedding = schemas.EmbeddingProgress(
        done=info.embedded_passages, total=info.passages, per_second=rate, eta_seconds=eta
    )
    return schemas.Progress(stage=stage, crawl=crawl, embedding=embedding)


def health(row: models.Site, latest: models.SyncRun | None, prog: schemas.Progress) -> str:
    if row.status != "active":
        return "inactive"
    if prog.stage in ("queued", "crawling", "embedding"):
        return "working"
    failed = latest is not None and latest.status in ("failed", "partial")
    if failed or installation.status_of(row) == "failed":
        return "attention"
    return "ok"


def latest_sync_of(db: Session, site_id) -> models.SyncRun | None:
    return db.scalar(
        select(models.SyncRun)
        .where(models.SyncRun.site_id == site_id)
        .order_by(models.SyncRun.created_at.desc(), models.SyncRun.id)
        .limit(1)
    )


def overview(db: Session, settings: Settings, workspace_id) -> schemas.WorkspaceOverview:
    rows = db.scalars(
        select(models.Site)
        .where(models.Site.workspace_id == workspace_id, models.Site.status != "deleting")
        .order_by(models.Site.created_at, models.Site.id)
    ).all()
    rate = embedding_rate(db)
    summaries, pages, passages, embedded, searches, fallbacks = [], 0, 0, 0, 0, 0
    for row in rows:
        info = search_info(db, settings, row.id)
        latest = latest_sync_of(db, row.id)
        count = db.scalar(
            select(func.count()).select_from(models.Page).where(models.Page.site_id == row.id)
        )
        prog = progress(db, row, latest, info, rate)
        summaries.append(
            schemas.SiteSummary(
                site=site(row),
                page_count=count,
                health=health(row, latest, prog),
                progress=prog,
                latest_sync=sync_run(latest) if latest else None,
                installation=installation.status_of(row),
            )
        )
        pages += count
        passages += info.passages
        embedded += info.embedded_passages
        searches += info.hybrid_searches + info.keyword_searches
        fallbacks += info.fallbacks
    totals = schemas.OverviewTotals(
        sites=len(rows),
        active_sites=sum(1 for r in rows if r.status == "active"),
        pages=pages,
        passages=passages,
        embedded_passages=embedded,
        searches=searches,
        fallbacks=fallbacks,
    )
    return schemas.WorkspaceOverview(totals=totals, sites=summaries)


def site_detail(db: Session, settings: Settings, row: models.Site) -> schemas.SiteDetail:
    pages = db.scalar(
        select(func.count()).select_from(models.Page).where(models.Page.site_id == row.id)
    )
    latest = latest_sync_of(db, row.id)
    info = search_info(db, settings, row.id)
    return schemas.SiteDetail(
        search=info,
        progress=progress(db, row, latest, info, embedding_rate(db)),
        installation=installation.status_of(row),
        site=site(row),
        hosts=[host(h) for h in sites.hosts_of(db, row.id)],
        page_count=pages,
        latest_sync=sync_run(latest) if latest else None,
        next_sync_at=row.next_sync_at,
    )
