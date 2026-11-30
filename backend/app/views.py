from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import identity, models, schemas
from app.security import csrf_token


def user(row: models.User) -> schemas.User:
    return schemas.User.model_validate(row, from_attributes=True)


def workspace(row: models.Workspace) -> schemas.Workspace:
    return schemas.Workspace.model_validate(row, from_attributes=True)


def invitation(row: models.Invitation) -> schemas.Invitation:
    return schemas.Invitation(
        id=row.id,
        email=row.email,
        role=row.role,
        status=identity.invitation_status(row),
        created_at=row.created_at,
        expires_at=row.expires_at,
    )


def session(db: Session, account: models.User, row: models.UserSession, token: str):
    memberships = db.execute(
        select(models.Workspace, models.Membership.role)
        .join(models.Membership, models.Membership.workspace_id == models.Workspace.id)
        .where(models.Membership.user_id == account.id)
        .order_by(func.lower(models.Workspace.name), models.Workspace.id)
    ).all()
    return schemas.Session(
        user=user(account),
        memberships=[schemas.Membership(workspace=workspace(w), role=r) for w, r in memberships],
        csrf_token=csrf_token(token),
        expires_at=row.expires_at,
    )
