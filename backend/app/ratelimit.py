from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from app.config import Settings
from app.db import get_engine
from app.errors import ApiError
from app.models import AuthAttempt
from app.security import hash_token


def _window(settings: Settings, now: datetime) -> datetime:
    size = settings.auth_window_seconds
    return datetime.fromtimestamp(int(now.timestamp()) // size * size, UTC)


def hit(settings: Settings, key: str, limit: int) -> None:
    """Count one attempt in its own transaction, so failed requests still count."""
    now = datetime.now(UTC)
    start = _window(settings, now)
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
            stale = now - timedelta(seconds=settings.auth_window_seconds * 4)
            conn.execute(delete(AuthAttempt).where(AuthAttempt.window_start < stale))
    if count > limit:
        retry = int(start.timestamp() + settings.auth_window_seconds - now.timestamp()) + 1
        raise ApiError(
            429,
            "rate_limited",
            "Too many attempts. Try again later.",
            {"Retry-After": str(retry)},
        )


def clear(key: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(delete(AuthAttempt).where(AuthAttempt.key == hash_token(key)))
