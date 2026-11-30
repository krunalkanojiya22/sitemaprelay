from fastapi import APIRouter, Request, Response
from sqlalchemy.exc import IntegrityError

from app import identity, ratelimit, schemas, views
from app.deps import (
    ClientIp,
    Config,
    Db,
    MaybeAuth,
    SignedIn,
    require_csrf,
    set_session_cookie,
)
from app.errors import ApiError
from app.models import Membership, User, Workspace
from app.security import hash_password, hasher, normalize_email, verify_password

router = APIRouter(prefix="/api")


def _limit_tokens(settings, ip: str) -> None:
    ratelimit.hit(settings, f"token:{ip}", settings.auth_limit_per_ip)


@router.get("/auth/session")
def get_session(auth: SignedIn, db: Db) -> schemas.Session:
    return views.session(db, auth.user, auth.session, auth.token)


@router.post("/auth/sign-in")
def sign_in(
    body: schemas.SignInRequest,
    response: Response,
    db: Db,
    settings: Config,
    ip: ClientIp,
    current: MaybeAuth,
) -> schemas.Session:
    email = normalize_email(body.email)
    pair = f"signin:{email}:{ip}"
    ratelimit.hit(settings, f"signin-ip:{ip}", settings.auth_limit_per_ip)
    ratelimit.hit(settings, pair, settings.auth_limit_per_account)
    ratelimit.hit(settings, f"signin-account:{email}", settings.auth_limit_per_account * 10)
    user = identity.find_user(db, email, lock=True)
    if not verify_password(user.password_hash if user else None, body.password):
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect.")
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    token, row = identity.start_session(
        db, settings, user, replaces=current.token if current else None
    )
    db.commit()
    ratelimit.clear(pair)
    set_session_cookie(response, settings, token)
    return views.session(db, user, row, token)


@router.post("/auth/sign-out", status_code=204)
def sign_out(auth: SignedIn, db: Db, settings: Config):
    identity.end_session(db, auth.token)
    db.commit()
    response = Response(status_code=204)
    response.delete_cookie(
        settings.session_cookie, path="/", secure=settings.secure_cookies, httponly=True
    )
    return response


@router.post("/invitations/preview")
def preview_invitation(
    body: schemas.TokenRequest, db: Db, settings: Config, ip: ClientIp
) -> schemas.InvitationPreview:
    _limit_tokens(settings, ip)
    invitation = identity.require_redeemable(identity.find_invitation(db, body.token))
    return schemas.InvitationPreview(
        email=invitation.email,
        role=invitation.role,
        workspace_name=db.get_one(Workspace, invitation.workspace_id).name,
        account_exists=identity.find_user(db, invitation.email) is not None,
        expires_at=invitation.expires_at,
    )


@router.post("/invitations/redeem")
def redeem_invitation(
    body: schemas.RedeemRequest,
    request: Request,
    response: Response,
    db: Db,
    settings: Config,
    ip: ClientIp,
    current: MaybeAuth,
) -> schemas.Session:
    _limit_tokens(settings, ip)
    identity.require_invites_enabled(settings)
    found = identity.require_redeemable(identity.find_invitation(db, body.token))
    identity.lock_workspace(db, found.workspace_id)
    db.refresh(found, with_for_update=True)  # re-read: another request may have won
    invitation = identity.require_redeemable(found)

    user = identity.find_user(db, invitation.email)
    if user:
        if current is None:
            raise ApiError(401, "sign_in_required", "Sign in as the invited email to accept.")
        if current.user.id != user.id:
            raise ApiError(403, "wrong_account", "This invitation is for a different account.")
        require_csrf(request, current)
        if identity.membership(db, invitation.workspace_id, user.id):
            raise ApiError(409, "already_member", "You are already a member of this workspace.")
    else:
        if not body.display_name or not body.password:
            raise ApiError(422, "validation_error", "Enter your name and a password.")
        user = User(
            email=invitation.email,
            display_name=body.display_name,
            password_hash=hash_password(body.password),
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError as exc:
            raise ApiError(
                409, "account_exists", "This account already exists. Sign in to accept."
            ) from exc

    db.add(Membership(workspace_id=invitation.workspace_id, user_id=user.id, role=invitation.role))
    invitation.redeemed_at = identity.now()
    invitation.redeemed_by = user.id
    identity.audit(
        db,
        user,
        "invitation.redeemed",
        invitation.workspace_id,
        invitation_id=str(invitation.id),
        role=invitation.role,
    )
    token, row = identity.start_session(
        db, settings, user, replaces=current.token if current else None
    )
    db.commit()
    set_session_cookie(response, settings, token)
    return views.session(db, user, row, token)


@router.post("/password-reset", status_code=204)
def password_reset(body: schemas.PasswordResetRequest, db: Db, settings: Config, ip: ClientIp):
    _limit_tokens(settings, ip)
    identity.reset_password(db, body.token, body.password)
    db.commit()
    return Response(status_code=204)
