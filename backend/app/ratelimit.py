from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from app.config import Settings
from app.db import get_engine
from app.errors import ApiError
from app.models import AuthAttempt
from app.security import hash_token


def _window(size: int, now: datetime) -> datetime:
    return datetime.fromtimestamp(int(now.timestamp()) // size * size, UTC)


def hit(settings: Settings, key: str, limit: int, window: int | None = None) -> None:
    """Count one attempt in its own transaction, so failed requests still count."""
    now = datetime.now(UTC)
    size = window or settings.auth_window_seconds
    start = _window(size, now)
    statement = (
        insert(AuthAttempt)
        .values(key=hash_token(key), window_start=start, count=1)
        .on_conflict_do_update(
            index_elements=["key", "window_start"], set_={"count": AuthAttempt.count + 1}
        )
        .returning(AuthAttempt.count)
    )
    with get_engine().begin() as conn:
        count = conn.execute(statement).scalar_one()
        if count == 1:
            # Keep long enough for the longest window sharing this table.
            stale = now - timedelta(seconds=max(size, settings.auth_window_seconds) * 4)
            conn.execute(delete(AuthAttempt).where(AuthAttempt.window_start < stale))
    if count > limit:
        retry = int(start.timestamp() + size - now.timestamp()) + 1
        raise ApiError(
            429,
            "rate_limited",
            "Too many requests. Try again later.",
            {"Retry-After": str(retry)},
        )


def clear(key: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(delete(AuthAttempt).where(AuthAttempt.key == hash_token(key)))
