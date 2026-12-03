import { Navigate, useLocation } from "react-router"
import { useSession } from "@/auth/context"
import { AppShell } from "@/components/app-shell"
import { EmptyState, Loading } from "@/components/states"
import { Button } from "@/components/ui/button"

export function RequireSession() {
  const { state, refresh } = useSession()
  const location = useLocation()

  if (state.status === "loading")
    return (
      <main className="mx-auto max-w-4xl p-6">
        <Loading />
      </main>
    )
  if (state.status === "error")
    return (
      <main className="mx-auto max-w-md p-6">
        <EmptyState title="Could not load" description={state.message}>
          <Button onClick={() => void refresh()}>Try again</Button>
        </EmptyState>
      </main>
    )
  if (state.status === "anonymous") {
    const next = location.pathname + location.search
    const keep = state.reason !== "signed_out" && next !== "/"
    return <Navigate replace to={keep ? `/sign-in?next=${encodeURIComponent(next)}` : "/sign-in"} />
  }
  return <AppShell key={state.session.user.id} />
}
