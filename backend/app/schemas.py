from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Role = Literal["owner", "editor"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Email = Annotated[EmailStr, Field(max_length=254)]
Token = Annotated[str, Field(min_length=1, max_length=200)]
NewPassword = Annotated[str, Field(min_length=12, max_length=128)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SignInRequest(Request):
    email: Email
    password: Annotated[str, Field(min_length=1, max_length=128)]


class TokenRequest(Request):
    token: Token


class RedeemRequest(Request):
    token: Token
    display_name: Name | None = None
    password: NewPassword | None = None


class PasswordResetRequest(Request):
    token: Token
    password: NewPassword


class ProvisionRequest(Request):
    name: Name
    owner_email: Email


class EmailRequest(Request):
    email: Email


class InvitationRequest(Request):
    email: Email
    role: Role


class RoleRequest(Request):
    role: Role


class User(BaseModel):
    id: UUID
    email: str
    display_name: str
    is_operator: bool


class Workspace(BaseModel):
    id: UUID
    name: str
    created_at: datetime


class Membership(BaseModel):
    workspace: Workspace
    role: Role


class Session(BaseModel):
    user: User
    memberships: list[Membership]
    csrf_token: str
    expires_at: datetime


class Member(BaseModel):
    user_id: UUID
    email: str
    display_name: str
    role: Role
    joined_at: datetime


class Invitation(BaseModel):
    id: UUID
    email: str
    role: Role
    status: Literal["pending", "redeemed", "revoked", "expired"]
    created_at: datetime
    expires_at: datetime


class IssuedInvitation(BaseModel):
    invitation: Invitation
    invite_url: str


class InvitationPreview(BaseModel):
    email: str
    role: Role
    workspace_name: str
    account_exists: bool
    expires_at: datetime


class OperatorWorkspace(BaseModel):
    workspace: Workspace
    owner_count: int
    pending_owner_invitations: list[Invitation]


class ProvisionResult(BaseModel):
    workspace: Workspace
    invitation: Invitation
    invite_url: str


class Site(BaseModel):
    id: UUID
    origin: str
    status: Literal["pending_verification", "active", "disabled", "deleting"]
    created_at: datetime


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
