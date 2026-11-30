"""The Postgres job queue: one queued or running sync per site, protected by leases."""

import secrets
import uuid
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import Engine, and_, or_, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.identity import now
from app.models import Site, SyncRun

ACTIVE = ("queued", "running")


class Superseded(Exception):
    """This worker no longer holds the right to publish for the run."""


def active_run(db: Session, site_id: uuid.UUID) -> SyncRun | None:
    return db.scalar(
        select(SyncRun)
        .where(SyncRun.site_id == site_id, SyncRun.status.in_(ACTIVE))
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def enqueue(db: Session, site: Site, trigger: str) -> tuple[SyncRun, bool]:
    """The caller holds the site lock. Returns (run, created)."""
    existing = active_run(db, site.id)
    if existing:
        return existing, False
    moment = now()
    run = SyncRun(
        site_id=site.id,
        generation=site.generation,
        trigger=trigger,
        status="queued",
        run_after=moment,
        created_at=moment,
    )
    db.add(run)
    db.flush()
    return run, True


def finish(run: SyncRun, status: str, code: str | None = None, message: str | None = None):
    run.status = status
    run.failure_code = code
    run.failure_message = message[:500] if message else None
    run.finished_at = now()
    run.lease_token = run.lease_expires_at = None


def cancel_active(db: Session, site_id: uuid.UUID, code: str, message: str) -> None:
    run = active_run(db, site_id)
    if run:
        finish(run, "cancelled", code, message)
        db.flush()


def claim(engine: Engine, settings: Settings) -> tuple[uuid.UUID, str] | None:
    """Take the oldest due run, including one whose worker stopped renewing its lease."""
    with Session(engine) as db, db.begin():
        while True:
            moment = now()
            run = db.scalar(
                select(SyncRun)
                .where(
                    or_(
                        and_(SyncRun.status == "queued", SyncRun.run_after <= moment),
                        and_(SyncRun.status == "running", SyncRun.lease_expires_at <= moment),
                    )
                )
                .order_by(SyncRun.run_after, SyncRun.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if run is None:
                return None
            if run.attempts >= settings.sync_max_attempts:
                finish(
                    run,
                    "failed",
                    "worker_lost",
                    "The sync stopped unexpectedly too many times.",
                )
                db.flush()
                continue
            run.status = "running"
            run.attempts += 1
            run.started_at = run.started_at or moment
            run.lease_token = secrets.token_urlsafe(24)
            run.lease_expires_at = moment + timedelta(seconds=settings.sync_lease_seconds)
            return run.id, run.lease_token


@contextmanager
def held(
    engine: Engine, settings: Settings, run_id: uuid.UUID, token: str, exclusive: bool = False
):
    """A transaction in which this worker may write. Renews the lease.

    Locks the site (shared unless the site row will change) and then the run, so a
    disable, delete or newer claim either
    waits for this write to commit or makes it raise Superseded.
    """
    with Session(engine, expire_on_commit=False) as db, db.begin():
        site_id = db.scalar(select(SyncRun.site_id).where(SyncRun.id == run_id))
        site = db.scalar(select(Site).where(Site.id == site_id).with_for_update(read=not exclusive))
        run = db.scalar(select(SyncRun).where(SyncRun.id == run_id).with_for_update())
        if (
            site is None
            or run is None
            or run.status != "running"
            or run.lease_token != token
            or site.status != "active"
            or site.generation != run.generation
        ):
            raise Superseded()
        run.lease_expires_at = now() + timedelta(seconds=settings.sync_lease_seconds)
        yield db, site, run


def schedule_due(engine: Engine, settings: Settings) -> int:
    with Session(engine) as db, db.begin():
        sites = db.scalars(
            select(Site)
            .where(Site.status == "active", Site.next_sync_at <= now())
            .order_by(Site.next_sync_at)
            .limit(50)
            .with_for_update(skip_locked=True)
        ).all()
        queued = 0
        for site in sites:
            queued += enqueue(db, site, "scheduled")[1]
            site.next_sync_at = now() + timedelta(hours=settings.sync_interval_hours)
        return queued
