import { NavLink, Outlet, useOutletContext, useParams } from "react-router"
import type { Membership } from "@/api/client"
import { LoadError, Loading } from "@/components/states"
import { Button } from "@/components/ui/button"
import { useResource } from "@/hooks/use-resource"

export interface WorkspaceContext {
  membership: Membership
  reload: () => void
}

// eslint-disable-next-line react-refresh/only-export-components
export const useWorkspace = () => useOutletContext<WorkspaceContext>()

export function WorkspaceLayout() {
  const { workspaceId = "" } = useParams()
  const { data, error, reload } = useResource<Membership>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}`,
  )
  if (error) return <LoadError error={error} retry={reload} />
  if (!data) return <Loading />

  const tabs = [
    { to: "sites", label: "Sites" },
    ...(data.role === "owner" ? [{ to: "members", label: "Members" }] : []),
  ]
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">{data.workspace.name}</h1>
        <nav className="flex gap-1" aria-label="Workspace">
          {tabs.map((tab) => (
            <Button key={tab.to} asChild variant="ghost" size="sm">
              <NavLink to={tab.to} className="aria-[current=page]:bg-muted">
                {tab.label}
              </NavLink>
            </Button>
          ))}
        </nav>
      </div>
      <Outlet
        key={data.workspace.id}
        context={{ membership: data, reload } satisfies WorkspaceContext}
      />
    </>
  )
}
