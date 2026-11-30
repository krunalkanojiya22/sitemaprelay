import logging
import signal
import threading
from pathlib import Path

from app.config import get_settings
from app.db import get_engine
from app.schema_state import check_readiness

log = logging.getLogger("sitemaprelay.worker")
HEARTBEAT = Path("/tmp/worker-heartbeat")
INTERVAL_SECONDS = 10


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    if get_settings().crawl_enabled:
        raise SystemExit("CRAWL_ENABLED must stay false until Phase 2")
    log.info("worker started; crawl processing is disabled")
    while not stop.is_set():
        database, schema = check_readiness(get_engine())
        if database and schema:
            HEARTBEAT.touch()
        else:
            log.warning("not ready: database=%s schema=%s", database, schema)
        stop.wait(INTERVAL_SECONDS)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
