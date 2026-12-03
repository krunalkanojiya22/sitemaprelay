import { GlobeIcon } from "lucide-react"
import type { ReactNode } from "react"
import { Link } from "react-router"
import { AddSiteButton } from "@/components/add-site"
import { HealthChip, InstallChip } from "@/components/health"
import { JobsList } from "@/components/jobs"
import { useOverview } from "@/components/overview-context"
import { PageHeader } from "@/components/page-header"
import { EmptyState, LoadError, Loading } from "@/components/states"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { semanticCoverage, stageLabel } from "@/lib/progress"
import { useWorkspace } from "./workspace"

function Tile({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardDescription>{label}</CardDescription>
        <CardTitle className="text-2xl">{value}</CardTitle>
      </CardHeader>
      {note && <CardContent className="text-xs text-muted-foreground">{note}</CardContent>}
    </Card>
  )
}

export function OverviewPage() {
  const { membership } = useWorkspace()
  const workspaceId = membership.workspace.id
  const { data, error, reload } = useOverview()

  const header = (
    <PageHeader
      title={membership.workspace.name}
      description="What your websites are doing right now."
      actions={<AddSiteButton workspaceId={workspaceId} />}
    />
  )
  if (error && !data)
    return (
      <>
        {header}
        <LoadError error={error} retry={reload} />
      </>
    )
  if (!data)
    return (
      <>
        {header}
        <Loading rows={4} />
      </>
    )

  const { totals, sites } = data
  if (sites.length === 0)
    return (
      <>
        {header}
        <EmptyState
          icon={<GlobeIcon />}
          title="Add your first website"
          description="Prove you own it with a DNS record, and we read its sitemap and build a search for it."
        />
      </>
    )

  const coverage = semanticCoverage(totals.embedded_passages, totals.passages)
  return (
    <>
      {header}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Tile
          label="Websites"
          value={`${totals.active_sites} active`}
          note={`${totals.sites} in this workspace`}
        />
        <Tile label="Pages indexed" value={totals.pages.toLocaleString()} />
        <Tile
          label="Smart search coverage"
          value={`${coverage}%`}
          note={
            <div className="grid gap-1.5">
              <Progress label="Smart search coverage" value={coverage} />
              {totals.embedded_passages.toLocaleString()} of {totals.passages.toLocaleString()}{" "}
              passages
            </div>
          }
        />
        <Tile
          label="Searches, last 7 days"
          value={totals.searches.toLocaleString()}
          note={
            totals.fallbacks > 0
              ? `${totals.fallbacks} used keywords only`
              : "All used smart search"
          }
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Now running</CardTitle>
          <CardDescription>Updates by itself while work is in progress.</CardDescription>
        </CardHeader>
        <CardContent>
          <JobsList workspaceId={workspaceId} sites={sites} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Websites</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="divide-y">
            {sites.map(({ site, health, installation, page_count: pages, progress }) => (
              <li key={site.id} className="flex flex-wrap items-center gap-x-6 gap-y-1 py-3">
                <Link
                  to={`/w/${workspaceId}/sites/${site.id}`}
                  className="min-w-0 flex-1 font-medium break-all underline-offset-4 hover:underline"
                >
                  {site.origin}
                </Link>
                <HealthChip health={health} />
                <span className="w-28 text-sm text-muted-foreground">{stageLabel[progress.stage]}</span>
                <span className="w-20 text-sm text-muted-foreground">
                  {pages} page{pages === 1 ? "" : "s"}
                </span>
                <InstallChip state={installation} />
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </>
  )
}
