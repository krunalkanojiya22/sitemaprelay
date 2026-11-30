"""Identity rules shared by the API and the operator CLI. Callers own the transaction.

Locking: every change to a workspace's memberships or invitations first locks the
workspace row, so last-owner checks and one-time redemption cannot race or deadlock.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import ApiError
from app.models import (
    AuditEvent,
    Invitation,
    Membership,
    PasswordReset,
    User,
    UserSession,
    Workspace,
)
from app.security import hash_password, hash_token, new_token, normalize_email


def now() -> datetime:
    return datetime.now(UTC)


def not_found() -> ApiError:
    return ApiError(404, "not_found", "Not found.")


def forbidden() -> ApiError:
    return ApiError(403, "forbidden", "Your role does not allow this.")


def audit(db: Session, actor: User | None, action: str, workspace_id=None, **details) -> None:
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_user_id=actor.id if actor else None,
            actor=actor.email if actor else "cli",
            action=action,
            details=details,
        )
    )


def find_user(db: Session, email: str, *, lock: bool = False) -> User | None:
    query = select(User).where(User.email == normalize_email(email))
    if lock:
        query = query.with_for_update()
    return db.scalar(query)


# --- sessions ---------------------------------------------------------------


def start_session(
    db: Session, settings: Settings, user: User, replaces: str | None = None
) -> tuple[str, UserSession]:
    """Create a session, revoking the one the browser presented."""
    if replaces:
        end_session(db, replaces)
    db.execute(delete(UserSession).where(UserSession.expires_at <= now()))
    token = new_token()
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        expires_at=now() + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    return token, session


def end_session(db: Session, token: str) -> None:
    db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))


# --- workspaces and memberships ---------------------------------------------


def lock_workspace(db: Session, workspace_id: uuid.UUID) -> Workspace:
    workspace = db.scalar(select(Workspace).where(Workspace.id == workspace_id).with_for_update())
    if workspace is None:
        raise not_found()
    return workspace


def membership(db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> Membership | None:
    return db.get(Membership, (workspace_id, user_id), populate_existing=True)


def lock_as_owner(db: Session, workspace_id: uuid.UUID, actor: User) -> Workspace:
    """Lock the workspace, then check the actor still owns it."""
    workspace = lock_workspace(db, workspace_id)
    own = membership(db, workspace_id, actor.id)
    if own is None:
        raise not_found()
    if own.role != "owner":
        raise forbidden()
    return workspace


def _require_another_owner(db: Session, workspace_id: uuid.UUID) -> None:
    owners = db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.workspace_id == workspace_id, Membership.role == "owner")
    )
    if owners <= 1:
        raise ApiError(409, "last_owner", "A workspace must keep at least one owner.")


def _revoke_open_invitations(db: Session, workspace_id: uuid.UUID, *conditions) -> int:
    result = db.execute(
        update(Invitation)
        .where(
            Invitation.workspace_id == workspace_id,
            Invitation.redeemed_at.is_(None),
            Invitation.revoked_at.is_(None),
            *conditions,
        )
        .values(revoked_at=now())
    )
    return result.rowcount


def change_role(
    db: Session, actor: User, workspace_id: uuid.UUID, user_id: uuid.UUID, role: str
) -> Membership:
    lock_as_owner(db, workspace_id, actor)
    target = membership(db, workspace_id, user_id)
    if target is None:
        raise not_found()
    if target.role == role:
        return target
    previous = target.role
    revoked = 0
    if previous == "owner":
        _require_another_owner(db, workspace_id)
        # Links issued while they were an owner must not outlive that authority.
        revoked = _revoke_open_invitations(db, workspace_id, Invitation.created_by == user_id)
    target.role = role
    audit(
        db,
        actor,
        "member.role_changed",
        workspace_id,
        user_id=str(user_id),
        previous=previous,
        role=role,
        invitations_revoked=revoked,
    )
    return target


def remove_member(db: Session, actor: User, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    lock_as_owner(db, workspace_id, actor)
    target = membership(db, workspace_id, user_id)
    if target is None:
        raise not_found()
    if target.role == "owner":
        _require_another_owner(db, workspace_id)
    email = db.get_one(User, user_id).email
    revoked = _revoke_open_invitations(
        db, workspace_id, (Invitation.created_by == user_id) | (Invitation.email == email)
    )
    db.delete(target)
    audit(
        db,
        actor,
        "member.removed",
        workspace_id,
        user_id=str(user_id),
        role=target.role,
        invitations_revoked=revoked,
    )


# --- invitations ------------------------------------------------------------


def require_invites_enabled(settings: Settings) -> None:
    if not settings.invites_enabled:
        raise ApiError(503, "invites_disabled", "Invitations are temporarily disabled.")


def invitation_status(invitation: Invitation) -> str:
    if invitation.redeemed_at:
        return "redeemed"
    if invitation.revoked_at:
        return "revoked"
    if invitation.expires_at <= now():
        return "expired"
    return "pending"


def require_redeemable(invitation: Invitation | None) -> Invitation:
    if invitation is None:
        raise ApiError(404, "invite_not_found", "This invitation link is not valid.")
    problems = {
        "redeemed": ("invite_used", "This invitation has already been used."),
        "revoked": ("invite_revoked", "This invitation was revoked."),
        "expired": ("invite_expired", "This invitation has expired."),
    }
    status = invitation_status(invitation)
    if status in problems:
        raise ApiError(410, *problems[status])
    return invitation


def find_invitation(db: Session, token: str) -> Invitation | None:
    return db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))


def issue_invitation(
    db: Session,
    settings: Settings,
    actor: User | None,
    workspace_id: uuid.UUID,
    email: str,
    role: str,
) -> tuple[Invitation, str]:
    """The caller must hold the workspace lock and have authorized the actor."""
    require_invites_enabled(settings)
    email = normalize_email(email)
    user = find_user(db, email)
    if user and membership(db, workspace_id, user.id):
        raise ApiError(409, "already_member", "That person is already a member.")
    _revoke_open_invitations(db, workspace_id, Invitation.email == email)
    token = new_token()
    invitation = Invitation(
        workspace_id=workspace_id,
        email=email,
        role=role,
        token_hash=hash_token(token),
        created_by=actor.id if actor else None,
        created_at=now(),
        expires_at=now() + timedelta(hours=settings.invite_ttl_hours),
    )
    db.add(invitation)
    db.flush()
    audit(
        db,
        actor,
        "invitation.created",
        workspace_id,
        invitation_id=str(invitation.id),
        email=email,
        role=role,
    )
    # The token travels in the URL fragment, which browsers never send to servers.
    return invitation, f"{settings.public_origin.rstrip('/')}/invite#token={token}"


def provision_workspace(
    db: Session, settings: Settings, actor: User | None, name: str, owner_email: str
) -> tuple[Workspace, Invitation, str]:
    require_invites_enabled(settings)
    workspace = Workspace(name=name, created_at=now())
    db.add(workspace)
    db.flush()
    audit(db, actor, "workspace.provisioned", workspace.id, name=name)
    invitation, url = issue_invitation(db, settings, actor, workspace.id, owner_email, "owner")
    return workspace, invitation, url


def revoke_invitation(
    db: Session, actor: User, workspace_id: uuid.UUID, invitation_id: uuid.UUID, role=None
) -> None:
    """The caller must hold the workspace lock and have authorized the actor."""
    invitation = db.scalar(
        select(Invitation).where(
            Invitation.id == invitation_id, Invitation.workspace_id == workspace_id
        )
    )
    if invitation is None or (role and invitation.role != role):
        raise not_found()
    if invitation_status(invitation) != "pending":
        raise ApiError(409, "invite_not_pending", "Only a pending invitation can be revoked.")
    invitation.revoked_at = now()
    audit(db, actor, "invitation.revoked", workspace_id, invitation_id=str(invitation_id))


# --- password reset ---------------------------------------------------------


def issue_password_reset(db: Session, settings: Settings, user: User, verified_by: str) -> str:
    db.execute(
        update(PasswordReset)
        .where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
        .values(used_at=now())
    )
    token = new_token()
    db.add(
        PasswordReset(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=now() + timedelta(minutes=settings.reset_ttl_minutes),
        )
    )
    audit(db, None, "password_reset.issued", user_id=str(user.id), verified_by=verified_by)
    return f"{settings.public_origin.rstrip('/')}/reset-password#token={token}"


def reset_password(db: Session, token: str, password: str) -> None:
    invalid = ApiError(410, "reset_invalid", "This reset link is invalid, used or expired.")
    query = select(PasswordReset).where(PasswordReset.token_hash == hash_token(token))
    found = db.scalar(query)
    if found is None:
        raise invalid
    # Lock the account first: sign-in takes the same lock, so no old-password session
    # can slip in behind the revocation below.
    user = db.scalar(select(User).where(User.id == found.user_id).with_for_update())
    reset = db.scalar(query.with_for_update().execution_options(populate_existing=True))
    if reset.used_at or reset.expires_at <= now():
        raise invalid
    user.password_hash = hash_password(password)
    reset.used_at = now()
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    audit(db, user, "password_reset.used")
