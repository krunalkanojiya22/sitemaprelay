import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react"
import { api, ApiError, errorMessage, onAuthProblem, setCsrfToken, type Session } from "@/api/client"
import { SessionContext, type SessionState } from "./context"

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: "loading" })

  const accept = useCallback((session: Session) => {
    setCsrfToken(session.csrf_token)
    setState({ status: "authenticated", session })
  }, [])

  const drop = useCallback((reason?: "expired" | "signed_out") => {
    setCsrfToken(null)
    setState((current) => {
      if (reason === "signed_out") return { status: "anonymous", reason }
      if (current.status === "authenticated") return { status: "anonymous", reason: "expired" }
      return current.status === "anonymous" ? current : { status: "anonymous" }
    })
  }, [])

  const refresh = useCallback(async () => {
    try {
      accept(await api<Session>("GET", "/api/auth/session"))
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) drop()
      else setState({ status: "error", message: errorMessage(error) })
    }
  }, [accept, drop])

  const signOut = useCallback(async () => {
    try {
      await api("POST", "/api/auth/sign-out")
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error
    }
    drop("signed_out")
  }, [drop])

  useEffect(() => {
    onAuthProblem((code) => {
      if (code === "unauthenticated") drop("expired")
      else void refresh() // another tab changed the session
    })
    // eslint-disable-next-line react-hooks/set-state-in-effect -- state is set after the request
    void refresh()
    return () => onAuthProblem(null)
  }, [drop, refresh])

  const value = useMemo(
    () => ({ state, accept, refresh, signOut }),
    [state, accept, refresh, signOut],
  )
  return <SessionContext value={value}>{children}</SessionContext>
}
