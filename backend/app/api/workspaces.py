import uuid

from fastapi import APIRouter, Response
from sqlalchemy import func, select

from app import identity, schemas, views
from app.deps import Config, Db, MemberAccess, Owner, Pagination
from app.models import Invitation, Membership, User, Workspace

router = APIRouter(prefix="/api/workspaces/{workspace_id}")


def _member(row: Membership, user: User) -> schemas.Member:
    return schemas.Member(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=row.role,
        joined_at=row.created_at,
    )


@router.get("")
def get_workspace(workspace_id: uuid.UUID, access: MemberAccess, db: Db) -> schemas.Membership:
    workspace = db.get_one(Workspace, workspace_id)
    return schemas.Membership(workspace=views.workspace(workspace), role=access[1].role)


@router.get("/members")
def list_members(
    workspace_id: uuid.UUID, auth: Owner, db: Db, page: Pagination
) -> schemas.Page[schemas.Member]:
    where = Membership.workspace_id == workspace_id
    total = db.scalar(select(func.count()).select_from(Membership).where(where))
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(where)
        .order_by(Membership.created_at, User.id)
        .limit(page.limit)
        .offset(page.offset)
    ).all()
    return schemas.Page(
        items=[_member(m, u) for m, u in rows], total=total, limit=page.limit, offset=page.offset
    )


@router.patch("/members/{user_id}")
def update_member_role(
    workspace_id: uuid.UUID, user_id: uuid.UUID, body: schemas.RoleRequest, auth: Owner, db: Db
) -> schemas.Member:
    row = identity.change_role(db, auth.user, workspace_id, user_id, body.role)
    result = _member(row, db.get_one(User, user_id))
    db.commit()
    return result


@router.delete("/members/{user_id}", status_code=204)
def remove_member(workspace_id: uuid.UUID, user_id: uuid.UUID, auth: Owner, db: Db):
    identity.remove_member(db, auth.user, workspace_id, user_id)
    db.commit()
    return Response(status_code=204)


@router.get("/invitations")
def list_invitations(
    workspace_id: uuid.UUID, auth: Owner, db: Db, page: Pagination
) -> schemas.Page[schemas.Invitation]:
    where = Invitation.workspace_id == workspace_id
    total = db.scalar(select(func.count()).select_from(Invitation).where(where))
    rows = db.scalars(
        select(Invitation)
        .where(where)
        .order_by(Invitation.created_at.desc(), Invitation.id)
        .limit(page.limit)
        .offset(page.offset)
    )
    return schemas.Page(
        items=[views.invitation(i) for i in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post("/invitations", status_code=201)
def create_invitation(
    workspace_id: uuid.UUID,
    body: schemas.InvitationRequest,
    auth: Owner,
    db: Db,
    settings: Config,
) -> schemas.IssuedInvitation:
    identity.lock_as_owner(db, workspace_id, auth.user)
    invitation, url = identity.issue_invitation(
        db, settings, auth.user, workspace_id, body.email, body.role
    )
    db.commit()
    return schemas.IssuedInvitation(invitation=views.invitation(invitation), invite_url=url)


@router.delete("/invitations/{invitation_id}", status_code=204)
def revoke_invitation(workspace_id: uuid.UUID, invitation_id: uuid.UUID, auth: Owner, db: Db):
    identity.lock_as_owner(db, workspace_id, auth.user)
    identity.revoke_invitation(db, auth.user, workspace_id, invitation_id)
    db.commit()
    return Response(status_code=204)


@router.get("/sites")
def list_sites(
    workspace_id: uuid.UUID, access: MemberAccess, page: Pagination
) -> schemas.Page[schemas.Site]:
    # Phase 2 adds sites. Owners and editors can both read this list.
    return schemas.Page(items=[], total=0, limit=page.limit, offset=page.offset)
