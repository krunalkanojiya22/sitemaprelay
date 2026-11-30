import os

os.environ.setdefault(
    "DATABASE_URL",
    os.environ.get(
        "TEST_DATABASE_URL", "postgresql+psycopg://test:test@127.0.0.1:55432/sitemaprelay_test"
    ),
)
os.environ["APP_ENV"] = "test"
os.environ["PUBLIC_ORIGIN"] = "http://testserver"


import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.config import Settings, get_settings
from app.db import get_engine
from app.schema_state import BACKEND_DIR


@pytest.fixture(scope="session")
def migrated():
    engine = get_engine()
    if not engine.url.database.endswith("_test"):
        raise RuntimeError("tests wipe the database; its name must end in _test")
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    yield engine


@pytest.fixture
def settings() -> Settings:
    return get_settings()
