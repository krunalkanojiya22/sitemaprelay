import type { components } from "./schema"

type Schemas = components["schemas"]
export type Session = Schemas["Session"]
export type Membership = Schemas["Membership"]
export type Role = Schemas["Role"]
export type Member = Schemas["Member"]
export type Invitation = Schemas["Invitation"]
export type IssuedInvitation = Schemas["IssuedInvitation"]
export type InvitationPreview = Schemas["InvitationPreview"]
export type MemberPage = Schemas["MemberPage"]
export type InvitationPage = Schemas["InvitationPage"]
export type SitePage = Schemas["SitePage"]
export type Site = Schemas["Site"]
export type SiteDetail = Schemas["SiteDetail"]
export type Progress = Schemas["Progress"]
export type SiteSummary = Schemas["SiteSummary"]
export type WorkspaceOverview = Schemas["WorkspaceOverview"]
export type SiteHost = Schemas["Host"]
export type SyncRun = Schemas["SyncRun"]
export type SyncRunPage = Schemas["SyncRunPage"]
export type SourcePage = Schemas["SourcePage"]
export type SourceState = Schemas["SourceState"]
export type SearchResponse = Schemas["SearchResponse"]
export type Installation = Schemas["Installation"]
export type SearchResult = Schemas["SearchResult"]
export type OperatorWorkspace = Schemas["OperatorWorkspace"]
export type OperatorWorkspacePage = Schemas["OperatorWorkspacePage"]
export type ProvisionResult = Schemas["ProvisionResult"]
type ErrorBody = Schemas["Error"]["error"]
export type ErrorCode = ErrorBody["code"] | "network_error"

export class ApiError extends Error {
  status: number
  code: ErrorCode
  fields: NonNullable<ErrorBody["fields"]>

  constructor(status: number, code: ErrorCode, message: string, fields: ErrorBody["fields"] = []) {
    super(message)
    this.status = status
    this.code = code
    this.fields = fields ?? []
  }
}

type Listener = (code: "unauthenticated" | "csrf_failed") => void
let csrfToken: string | null = null
let listener: Listener | null = null

export function setCsrfToken(token: string | null) {
  csrfToken = token
}

export function onAuthProblem(next: Listener | null) {
  listener = next
}

export async function api<T = void>(
  method: "GET" | "POST" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = {}
  if (body !== undefined) headers["Content-Type"] = "application/json"
  if (csrfToken && method !== "GET") headers["X-CSRF-Token"] = csrfToken

  let response: Response
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
    })
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the server. Check your connection.")
  }

  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (response.ok && data !== null) return data as T

  const error: ErrorBody | undefined = data?.error
  if (error?.code === "unauthenticated" || error?.code === "csrf_failed") listener?.(error.code)
  throw new ApiError(
    response.status,
    error?.code ?? "service_unavailable",
    error?.message ?? "The server returned an unexpected response.",
    error?.fields,
  )
}

export function errorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "Something went wrong. Try again."
  if (error.fields.length === 0) return error.message
  return error.fields.map((f) => `${f.field.replaceAll("_", " ")}: ${f.message}`).join(". ")
}
