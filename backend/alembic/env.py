import logging

from alembic import context
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.db import Base
from app.models import User  # noqa: F401  (registers the tables)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
engine = create_engine(get_settings().database_url)
with engine.connect() as connection:
    # Serialize concurrent migration runs; released when the connection closes.
    connection.execute(text("SELECT pg_advisory_lock(727274001)"))
    connection.commit()
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
