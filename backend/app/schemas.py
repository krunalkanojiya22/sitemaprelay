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


class SiteCreateRequest(Request):
    origin: Annotated[str, Field(min_length=1, max_length=300)]
    sitemap_url: Annotated[str, Field(min_length=1, max_length=2000)] | None = None


class SiteUpdateRequest(Request):
    origin: Annotated[str, Field(min_length=1, max_length=300)] | None = None
    sitemap_url: Annotated[str, Field(min_length=1, max_length=2000)] | None = None


class HostRequest(Request):
    host: Annotated[str, Field(min_length=1, max_length=253)]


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


SourceState = Literal["pending", "indexed", "skipped", "failed"]


class Site(BaseModel):
    id: UUID
    origin: str
    status: Literal["pending_verification", "active", "disabled", "deleting"]
    created_at: datetime
    site_key: str
    sitemap_url: str | None
    verified_at: datetime | None
    last_successful_sync_at: datetime | None


class DnsChallenge(BaseModel):
    record_type: Literal["TXT"] = "TXT"
    record_name: str
    record_value: str
    expires_at: datetime
    expired: bool


class Host(BaseModel):
    id: UUID
    host: str
    is_primary: bool
    verified_at: datetime | None
    challenge: DnsChallenge | None


class SyncCounts(BaseModel):
    discovered: int
    pending: int
    indexed: int
    unchanged: int
    skipped: int
    failed: int
    removed: int


class SyncRun(BaseModel):
    id: UUID
    trigger: Literal["initial", "manual", "scheduled", "enabled"]
    status: Literal["queued", "running", "succeeded", "partial", "failed", "cancelled"]
    attempts: int
    discovery_complete: bool | None
    counts: SyncCounts
    failure_code: str | None
    failure_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    retry_at: datetime | None


class SearchResult(BaseModel):
    title: str
    url: str
    excerpt: str | None
    last_indexed_at: datetime


class SearchResponse(BaseModel):
    site_origin: str
    query: str
    mode: Literal["keyword", "hybrid"]
    index_status: Literal["ready", "indexing", "empty"]
    results: list[SearchResult]


class Snippet(BaseModel):
    id: Literal["head", "nextjs", "nginx"]
    label: str
    filename: str
    code: str
    note: str


class InstallationFinding(BaseModel):
    check: Literal[
        "homepage",
        "tags",
        "method",
        "endpoint",
        "documentation",
        "route",
        "content_type",
        "results",
    ]
    passed: bool
    message: str


class Installation(BaseModel):
    endpoint_template: str
    documentation_url: str
    snippets: list[Snippet]
    status: Literal["not_checked", "passed", "failed"]
    checked_at: datetime | None
    findings: list[InstallationFinding]


class SearchInfo(BaseModel):
    passages: int
    embedded_passages: int
    hybrid_searches: int
    keyword_searches: int
    fallbacks: int


ProgressStage = Literal["not_started", "queued", "crawling", "embedding", "ready", "disabled"]


class CrawlProgress(BaseModel):
    done: int
    total: int


class EmbeddingProgress(BaseModel):
    done: int
    total: int
    per_second: float | None
    eta_seconds: int | None


class Progress(BaseModel):
    stage: ProgressStage
    crawl: CrawlProgress
    embedding: EmbeddingProgress


class SiteSummary(BaseModel):
    site: Site
    page_count: int
    health: Literal["ok", "working", "attention", "inactive"]
    progress: Progress
    latest_sync: SyncRun | None
    installation: Literal["not_checked", "passed", "failed"]


class OverviewTotals(BaseModel):
    sites: int
    active_sites: int
    pages: int
    passages: int
    embedded_passages: int
    searches: int
    fallbacks: int


class WorkspaceOverview(BaseModel):
    totals: OverviewTotals
    sites: list[SiteSummary]


class SiteDetail(BaseModel):
    search: SearchInfo
    progress: Progress
    installation: Literal["not_checked", "passed", "failed"]
    site: Site
    hosts: list[Host]
    page_count: int
    latest_sync: SyncRun | None
    next_sync_at: datetime | None


class Source(BaseModel):
    id: UUID
    url: str
    state: SourceState
    reason_code: str | None
    reason: str | None
    page_url: str | None
    fetched_at: datetime | None


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
