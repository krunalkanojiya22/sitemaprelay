import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app import identity
from app.config import Settings
from app.db import get_db
from app.errors import ApiError
from app.models import Membership, User, UserSession
from app.security import csrf_matches, hash_token

Db = Annotated[Session, Depends(get_db)]


def app_settings(request: Request) -> Settings:
    return request.app.state.settings


Config = Annotated[Settings, Depends(app_settings)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


ClientIp = Annotated[str, Depends(client_ip)]


@dataclass
class Auth:
    user: User
    session: UserSession
    token: str


def optional_auth(request: Request, db: Db, settings: Config) -> Auth | None:
    token = request.cookies.get(settings.session_cookie)
    if not token:
        return None
    row = db.query(UserSession).filter_by(token_hash=hash_token(token)).one_or_none()
    current = identity.now()
    idle = timedelta(hours=settings.session_idle_hours)
    if row is None or row.expires_at <= current or row.last_seen_at <= current - idle:
        return None
    if row.last_seen_at <= current - timedelta(minutes=1):
        row.last_seen_at = current
        db.commit()
    return Auth(db.get_one(User, row.user_id), row, token)


MaybeAuth = Annotated[Auth | None, Depends(optional_auth)]


def require_csrf(request: Request, auth: Auth) -> None:
    if not csrf_matches(auth.token, request.headers.get("x-csrf-token")):
        raise ApiError(403, "csrf_failed", "Reload the page and try again.")


def signed_in(request: Request, auth: MaybeAuth) -> Auth:
    if auth is None:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        require_csrf(request, auth)
    return auth


SignedIn = Annotated[Auth, Depends(signed_in)]


def operator(auth: SignedIn) -> Auth:
    if not auth.user.is_operator:
        raise identity.forbidden()
    return auth


Operator = Annotated[Auth, Depends(operator)]


def member(workspace_id: uuid.UUID, auth: SignedIn, db: Db) -> tuple[Auth, Membership]:
    own = identity.membership(db, workspace_id, auth.user.id)
    if own is None:
        raise identity.not_found()
    return auth, own


MemberAccess = Annotated[tuple[Auth, Membership], Depends(member)]


def owner(access: MemberAccess) -> Auth:
    auth, own = access
    if own.role != "owner":
        raise identity.forbidden()
    return auth


Owner = Annotated[Auth, Depends(owner)]


@dataclass
class Paging:
    limit: int
    offset: int


def paging(
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Paging:
    return Paging(limit, offset)


Pagination = Annotated[Paging, Depends(paging)]


def set_session_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        settings.session_cookie,
        token,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )
