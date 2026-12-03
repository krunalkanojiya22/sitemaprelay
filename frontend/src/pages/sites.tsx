import { GlobeIcon } from "lucide-react"
import { Link } from "react-router"
import { AddSiteButton } from "@/components/add-site"
import { HealthChip, InstallChip } from "@/components/health"
import { useOverview } from "@/components/overview-context"
import { PageHeader } from "@/components/page-header"
import { EmptyState, LoadError, Loading } from "@/components/states"
import { Progress } from "@/components/ui/progress"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { formatDateTime } from "@/lib/format"
import { currentActivity, percent, stageLabel } from "@/lib/progress"
import { siteStatusLabel } from "@/lib/sites"
import { useWorkspace } from "./workspace"

export function SitesPage() {
  const { membership } = useWorkspace()
  const workspaceId = membership.workspace.id
  const { data, error, reload } = useOverview()

  return (
    <>
      <PageHeader
        title="Websites"
        description="Every website in this workspace and what it is doing."
        actions={<AddSiteButton workspaceId={workspaceId} />}
      />
      {error && !data ? (
        <LoadError error={error} retry={reload} />
      ) : !data ? (
        <Loading />
      ) : data.sites.length === 0 ? (
        <EmptyState
          icon={<GlobeIcon />}
          title="No websites yet"
          description="Add a website to get started."
        />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Website</TableHead>
              <TableHead>Health</TableHead>
              <TableHead className="min-w-48">Progress</TableHead>
              <TableHead className="text-right">Pages</TableHead>
              <TableHead>Installation</TableHead>
              <TableHead>Last sync</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.sites.map(({ site, health, progress, page_count: pages, installation }) => {
              const activity = currentActivity(progress)
              return (
                <TableRow key={site.id}>
                  <TableCell>
                    <Link
                      to={site.id}
                      className="font-medium break-all underline underline-offset-4"
                    >
                      {site.origin}
                    </Link>
                    {site.status !== "active" && (
                      <div className="text-xs text-muted-foreground">
                        {siteStatusLabel[site.status]}
                      </div>
                    )}
                  </TableCell>
                  <TableCell>
                    <HealthChip health={health} />
                  </TableCell>
                  <TableCell>
                    {activity ? (
                      <div className="grid gap-1">
                        <Progress
                          label={`${activity.title} for ${site.origin}`}
                          value={percent(activity.done, activity.total)}
                          indeterminate={activity.total === 0}
                        />
                        <span className="text-xs text-muted-foreground">
                          {activity.title}
                          {activity.total > 0 && ` · ${percent(activity.done, activity.total)}%`}
                        </span>
                      </div>
                    ) : (
                      <span className="text-sm text-muted-foreground">
                        {stageLabel[progress.stage]}
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="text-right">{pages}</TableCell>
                  <TableCell>
                    <InstallChip state={installation} />
                  </TableCell>
                  <TableCell>{formatDateTime(site.last_successful_sync_at)}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      )}
    </>
  )
}
