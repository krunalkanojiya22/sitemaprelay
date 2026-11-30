import { createContext, useContext } from "react"
import type { Session } from "@/api/client"

export type SessionState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "anonymous"; reason?: "expired" | "signed_out" }
  | { status: "authenticated"; session: Session }

export interface SessionContextValue {
  state: SessionState
  accept: (session: Session) => void
  refresh: () => Promise<void>
  signOut: () => Promise<void>
}

export const SessionContext = createContext<SessionContextValue | null>(null)

export function useSession() {
  const value = useContext(SessionContext)
  if (!value) throw new Error("SessionProvider is missing")
  return value
}

/** For screens rendered inside RequireSession. */
export function useSignedIn() {
  const { state, ...rest } = useSession()
  if (state.status !== "authenticated") throw new Error("No session")
  return { session: state.session, ...rest }
}
