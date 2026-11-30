import type { Site, SyncRun } from "@/api/client"
import { Badge } from "@/components/ui/badge"
import { siteStatusLabel, syncStatusLabel } from "@/lib/sites"

export function SiteStatusBadge({ status }: { status: Site["status"] }) {
  return (
    <Badge variant={status === "active" ? "default" : "secondary"}>
      {siteStatusLabel[status]}
    </Badge>
  )
}

export function SyncStatusBadge({ status }: { status: SyncRun["status"] }) {
  const variant =
    status === "failed" ? "destructive" : status === "succeeded" ? "default" : "secondary"
  return <Badge variant={variant}>{syncStatusLabel[status]}</Badge>
}
