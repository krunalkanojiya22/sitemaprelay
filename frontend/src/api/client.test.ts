import { afterEach, expect, test, vi } from "vitest"
import expired from "../../../contracts/fixtures/Error.invite-expired.json"
import { api, ApiError, errorMessage, onAuthProblem, setCsrfToken } from "./client"

function respond(status: number, body: unknown) {
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }))
  vi.stubGlobal("fetch", fetch)
  return fetch
}

afterEach(() => {
  vi.unstubAllGlobals()
  setCsrfToken(null)
  onAuthProblem(null)
})

test("sends the CSRF token only on state changes", async () => {
  const fetch = respond(200, {})
  setCsrfToken("token")
  await api("GET", "/api/x")
  expect(fetch.mock.lastCall![1].headers).not.toHaveProperty("X-CSRF-Token")
  fetch.mockResolvedValue(new Response(null, { status: 204 }))
  await api("POST", "/api/x")
  expect(fetch.mock.lastCall![1].headers).toHaveProperty("X-CSRF-Token", "token")
})

test("turns a contract error into an ApiError", async () => {
  respond(410, expired)
  const error = await api("POST", "/api/invitations/preview", {}).catch((e: unknown) => e)
  expect(error).toBeInstanceOf(ApiError)
  expect(error).toMatchObject({ status: 410, code: "invite_expired" })
  expect(errorMessage(error)).toBe(expired.error.message)
})

test("reports an expired session to the listener", async () => {
  respond(401, { error: { code: "unauthenticated", message: "Sign in to continue." } })
  const seen = vi.fn()
  onAuthProblem(seen)
  await expect(api("GET", "/api/x")).rejects.toThrow()
  expect(seen).toHaveBeenCalledWith("unauthenticated")
})

test("explains network and non-JSON failures", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")))
  await expect(api("GET", "/api/x")).rejects.toMatchObject({ code: "network_error" })
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>", { status: 502 })))
  await expect(api("GET", "/api/x")).rejects.toMatchObject({ status: 502 })
})
