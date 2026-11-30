import { ChevronsUpDownIcon, LogOutIcon } from "lucide-react"
import { Link, Navigate, Outlet, useLocation, useMatch, useNavigate } from "react-router"
import { toast } from "sonner"
import { errorMessage } from "@/api/client"
import { useSession, useSignedIn } from "@/auth/context"
import { EmptyState, Loading } from "@/components/states"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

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
  return <Shell key={state.session.user.id} />
}

function Shell() {
  const { session, signOut } = useSignedIn()
  const navigate = useNavigate()
  const activeId = useMatch("/w/:workspaceId/*")?.params.workspaceId
  const active = session.memberships.find((m) => m.workspace.id === activeId)

  return (
    <div className="min-h-svh">
      <header className="border-b">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center gap-3 px-4 py-3">
          <Link to="/" className="font-semibold">
            SitemapRelay
          </Link>
          {session.memberships.length > 0 && (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" size="sm">
                  <span className="max-w-40 truncate">
                    {active?.workspace.name ?? "Choose workspace"}
                  </span>
                  <ChevronsUpDownIcon />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="min-w-52">
                <DropdownMenuLabel>Workspaces</DropdownMenuLabel>
                <DropdownMenuSeparator />
                {session.memberships.map((m) => (
                  <DropdownMenuItem
                    key={m.workspace.id}
                    onSelect={() => navigate(`/w/${m.workspace.id}/sites`)}
                  >
                    {m.workspace.name}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          )}
          <div className="ml-auto flex items-center gap-3">
            {session.user.is_operator && (
              <Button asChild variant="ghost" size="sm">
                <Link to="/operator">Operator</Link>
              </Button>
            )}
            <span className="hidden text-sm text-muted-foreground sm:inline">
              {session.user.email}
            </span>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void signOut().catch((e) => toast.error(errorMessage(e)))}
            >
              <LogOutIcon />
              Sign out
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto grid max-w-4xl gap-6 px-4 py-6">
        <Outlet />
      </main>
    </div>
  )
}
