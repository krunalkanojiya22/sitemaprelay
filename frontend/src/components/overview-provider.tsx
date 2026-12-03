import { useEffect, useMemo, useRef, type ReactNode } from "react"
import { toast } from "sonner"
import type { WorkspaceOverview } from "@/api/client"
import { OverviewContext } from "@/components/overview-context"
import { useInterval } from "@/hooks/use-interval"
import { useResource } from "@/hooks/use-resource"

const BUSY_MS = 3000
const IDLE_MS = 20000

/** Shares one overview of the active workspace with the whole dashboard. */
export function OverviewProvider({
  workspaceId,
  children,
}: {
  workspaceId?: string
  children: ReactNode
}) {
  if (!workspaceId) return <OverviewContext value={{ reload: () => {} }}>{children}</OverviewContext>
  return (
    <Polling key={workspaceId} workspaceId={workspaceId}>
      {children}
    </Polling>
  )
}

function Polling({ workspaceId, children }: { workspaceId: string; children: ReactNode }) {
  const { data, error, reload } = useResource<WorkspaceOverview>(
    `/api/workspaces/${encodeURIComponent(workspaceId)}/overview`,
  )
  const busy = data?.sites.some((site) => site.health === "working") ?? false
  useInterval(reload, busy ? BUSY_MS : IDLE_MS)
  useAnnounceFinished(data)
  const value = useMemo(() => ({ data, error, reload }), [data, error, reload])
  return <OverviewContext value={value}>{children}</OverviewContext>
}

/** Tell the user when a job they may have walked away from finishes. */
function useAnnounceFinished(data: WorkspaceOverview | undefined) {
  const before = useRef<Map<string, string>>(new Map())
  useEffect(() => {
    if (!data) return
    const next = new Map<string, string>()
    for (const { site, health } of data.sites) {
      next.set(site.id, health)
      if (before.current.get(site.id) !== "working") continue
      if (health === "ok") toast.success(`${site.origin} is ready`)
      if (health === "attention") toast.warning(`${site.origin} needs attention`)
    }
    before.current = next
  }, [data])
}
