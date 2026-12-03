import { Outlet, useOutletContext, useParams } from "react-router"
import type { Membership } from "@/api/client"
import { LoadError, Loading } from "@/components/states"
import { useResource } from "@/hooks/use-resource"

export interface WorkspaceContext {
  membership: Membership
  reload: () => void
}

// eslint-disable-next-line react-refresh/only-export-components
export const useWorkspace = () => useOutletContext<WorkspaceContext>()

/** Loads the workspace once; the sidebar owns navigation and each page its own heading. */
export function WorkspaceLayout() {
  const { workspaceId = "" } = useParams()
  const { data, error, reload } = useResource<Membership>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}`,
  )
  if (error) return <LoadError error={error} retry={reload} />
  if (!data) return <Loading />
  return (
    <Outlet
      key={data.workspace.id}
      context={{ membership: data, reload } satisfies WorkspaceContext}
    />
  )
}
