import { GlobeIcon } from "lucide-react"
import type { SitePage } from "@/api/client"
import { EmptyState, LoadError, Loading } from "@/components/states"
import { useResource } from "@/hooks/use-resource"
import { useWorkspace } from "./workspace"

export function SitesPage() {
  const { membership } = useWorkspace()
  const { data, error, reload } = useResource<SitePage>(
    `/api/workspaces/${membership.workspace.id}/sites`,
  )
  if (error) return <LoadError error={error} retry={reload} />
  if (!data) return <Loading />
  // The list stays empty until site registration ships in Phase 2.
  return (
    <EmptyState
      icon={<GlobeIcon />}
      title="No sites yet"
      description="Adding and verifying websites is not available yet."
    />
  )
}
