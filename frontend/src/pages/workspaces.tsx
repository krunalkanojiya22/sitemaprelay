import { Link, Navigate } from "react-router"
import { useSignedIn } from "@/auth/context"
import { EmptyState } from "@/components/states"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardHeader, CardTitle } from "@/components/ui/card"

export function WorkspacesPage() {
  const { session } = useSignedIn()
  const { memberships, user } = session

  if (memberships.length === 1 && !user.is_operator)
    return <Navigate replace to={`/w/${memberships[0].workspace.id}/sites`} />

  return (
    <>
      <h1 className="text-2xl font-semibold">Your workspaces</h1>
      {memberships.length === 0 ? (
        <EmptyState
          title="No workspaces"
          description={
            user.is_operator
              ? "Provision a workspace and send its owner the invitation link."
              : "Ask a workspace owner for an invitation link."
          }
        >
          {user.is_operator && (
            <Button asChild>
              <Link to="/operator">Open operator tools</Link>
            </Button>
          )}
        </EmptyState>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2">
          {memberships.map((m) => (
            <li key={m.workspace.id}>
              <Link to={`/w/${m.workspace.id}/sites`} className="block rounded-xl">
                <Card className="transition-colors hover:bg-muted">
                  <CardHeader className="flex items-center justify-between gap-3">
                    <CardTitle className="truncate">{m.workspace.name}</CardTitle>
                    <Badge variant="secondary">{m.role}</Badge>
                  </CardHeader>
                </Card>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
