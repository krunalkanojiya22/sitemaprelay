from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text

BACKEND_DIR = Path(__file__).resolve().parent.parent


@lru_cache
def expected_revision() -> str:
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    head = ScriptDirectory.from_config(config).get_current_head()
    if head is None:
        raise RuntimeError("no migrations found")
    return head


def check_readiness(engine: Engine) -> tuple[bool, bool]:
    """Return (database reachable, schema at the expected revision)."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            try:
                query = text("SELECT version_num FROM alembic_version")
                found = conn.execute(query).scalars().all()
            except Exception:
                return True, False
    except Exception:
        return False, False
    return True, found == [expected_revision()]
