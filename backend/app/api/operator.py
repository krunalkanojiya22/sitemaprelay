import uuid

from fastapi import APIRouter, Response
from sqlalchemy import func, select

from app import identity, schemas, views
from app.deps import Config, Db, Operator, Pagination
from app.models import Invitation, Membership, Workspace

router = APIRouter(prefix="/api/operator/workspaces")


@router.get("")
def list_all_workspaces(
    auth: Operator, db: Db, page: Pagination
) -> schemas.Page[schemas.OperatorWorkspace]:
    total = db.scalar(select(func.count()).select_from(Workspace))
    rows = db.scalars(
        select(Workspace)
        .order_by(Workspace.created_at.desc(), Workspace.id)
        .limit(page.limit)
        .offset(page.offset)
    ).all()
    ids = [w.id for w in rows]
    owners = dict(
        db.execute(
            select(Membership.workspace_id, func.count())
            .where(Membership.workspace_id.in_(ids), Membership.role == "owner")
            .group_by(Membership.workspace_id)
        ).all()
    )
    pending = db.scalars(
        select(Invitation)
        .where(
            Invitation.workspace_id.in_(ids),
            Invitation.role == "owner",
            Invitation.redeemed_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > identity.now(),
        )
        .order_by(Invitation.created_at, Invitation.id)
    ).all()
    items = [
        schemas.OperatorWorkspace(
            workspace=views.workspace(w),
            owner_count=owners.get(w.id, 0),
            pending_owner_invitations=[
                views.invitation(i) for i in pending if i.workspace_id == w.id
            ],
        )
        for w in rows
    ]
    return schemas.Page(items=items, total=total, limit=page.limit, offset=page.offset)


@router.post("", status_code=201)
def provision_workspace(
    body: schemas.ProvisionRequest, auth: Operator, db: Db, settings: Config
) -> schemas.ProvisionResult:
    workspace, invitation, url = identity.provision_workspace(
        db, settings, auth.user, body.name, body.owner_email
    )
    db.commit()
    return schemas.ProvisionResult(
        workspace=views.workspace(workspace),
        invitation=views.invitation(invitation),
        invite_url=url,
    )


@router.post("/{workspace_id}/owner-invitations", status_code=201)
def create_owner_invitation(
    workspace_id: uuid.UUID,
    body: schemas.EmailRequest,
    auth: Operator,
    db: Db,
    settings: Config,
) -> schemas.IssuedInvitation:
    identity.lock_workspace(db, workspace_id)
    invitation, url = identity.issue_invitation(
        db, settings, auth.user, workspace_id, body.email, "owner"
    )
    db.commit()
    return schemas.IssuedInvitation(invitation=views.invitation(invitation), invite_url=url)


@router.delete("/{workspace_id}/owner-invitations/{invitation_id}", status_code=204)
def revoke_owner_invitation(
    workspace_id: uuid.UUID, invitation_id: uuid.UUID, auth: Operator, db: Db
):
    identity.lock_workspace(db, workspace_id)
    identity.revoke_invitation(db, auth.user, workspace_id, invitation_id, role="owner")
    db.commit()
    return Response(status_code=204)
