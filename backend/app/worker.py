import logging
import signal
import threading
from pathlib import Path

from sqlalchemy import Engine

from app import syncs
from app.config import Settings, get_settings
from app.crawl.fetch import Fetcher
from app.db import get_engine
from app.ingest import SyncJob, delete_retired_sites
from app.schema_state import check_readiness

log = logging.getLogger("sitemaprelay.worker")
HEARTBEAT = Path("/tmp/worker-heartbeat")
IDLE_SECONDS = 2


def run_once(engine: Engine, settings: Settings, fetcher: Fetcher, stop: threading.Event) -> bool:
    """One pass of the loop. Returns True if a sync was executed."""
    delete_retired_sites(engine)
    if not settings.crawl_enabled:
        return False
    if settings.scheduling_enabled:
        syncs.schedule_due(engine, settings)
    claimed = syncs.claim(engine, settings)
    if claimed is None:
        return False
    log.info("run %s started", claimed[0])
    SyncJob(
        engine,
        settings,
        fetcher,
        *claimed,
        sleep=stop.wait,
        stopping=stop.is_set,
        heartbeat=HEARTBEAT.touch,
    ).execute()
    log.info("run %s left the worker", claimed[0])
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    settings = get_settings()
    fetcher = Fetcher(
        timeout=settings.crawl_timeout_seconds, max_redirects=settings.crawl_max_redirects
    )
    log.info(
        "worker started; crawling=%s scheduling=%s",
        settings.crawl_enabled,
        settings.scheduling_enabled,
    )
    while not stop.is_set():
        busy = False
        try:
            database, schema = check_readiness(get_engine())
            if database and schema:
                HEARTBEAT.touch()
                busy = run_once(get_engine(), settings, fetcher, stop)
            else:
                log.warning("not ready: database=%s schema=%s", database, schema)
        except Exception:
            log.exception("worker pass failed")
        if not busy:
            stop.wait(IDLE_SECONDS)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
