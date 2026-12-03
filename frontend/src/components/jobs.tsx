import { ActivityIcon, CheckCircle2Icon } from "lucide-react"
import { Link } from "react-router"
import type { SiteSummary } from "@/api/client"
import { useOverview } from "@/components/overview-context"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet"
import { Spinner } from "@/components/ui/spinner"
import { currentActivity, percent } from "@/lib/progress"

/** One running job: which site, what it is doing, how far along, how long left. */
export function JobRow({ workspaceId, summary }: { workspaceId: string; summary: SiteSummary }) {
  const activity = currentActivity(summary.progress)
  if (!activity) return null
  const known = activity.total > 0
  return (
    <li className="grid gap-2 rounded-lg border p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Link
          to={`/w/${workspaceId}/sites/${summary.site.id}`}
          className="font-medium break-all underline-offset-4 hover:underline"
        >
          {summary.site.origin}
        </Link>
        <span className="text-sm text-muted-foreground">{activity.title}</span>
      </div>
      <Progress
        label={`${activity.title} for ${summary.site.origin}`}
        value={percent(activity.done, activity.total)}
        indeterminate={!known}
      />
      <p className="text-xs text-muted-foreground">
        {known &&
          `${activity.done.toLocaleString()} of ${activity.total.toLocaleString()} ${activity.unit}`}
        {known && activity.detail && " · "}
        {activity.detail}
      </p>
    </li>
  )
}

export function JobsList({ workspaceId, sites }: { workspaceId: string; sites: SiteSummary[] }) {
  const running = sites.filter((s) => s.health === "working")
  if (running.length === 0)
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <CheckCircle2Icon className="size-4 text-emerald-600" />
        Nothing is running. Sites refresh by themselves once a day.
      </p>
    )
  return (
    <ul className="grid gap-3" aria-live="polite">
      {running.map((summary) => (
        <JobRow key={summary.site.id} workspaceId={workspaceId} summary={summary} />
      ))}
    </ul>
  )
}

/** The Jobs button that is always on screen, with a drawer of what is running. */
export function JobsSheet({ workspaceId }: { workspaceId: string }) {
  const { data } = useOverview()
  const sites = data?.sites ?? []
  const running = sites.filter((s) => s.health === "working").length
  return (
    <Sheet>
      <SheetTrigger asChild>
        <Button variant="outline" size="sm" className="justify-start">
          {running > 0 ? <Spinner role="presentation" aria-label={undefined} aria-hidden /> : <ActivityIcon />}
          Jobs
          {running > 0 && <Badge className="ml-auto">{running}</Badge>}
        </Button>
      </SheetTrigger>
      <SheetContent>
        <SheetTitle>Background jobs</SheetTitle>
        <SheetDescription>
          Reading pages and preparing smart search for your websites.
        </SheetDescription>
        <JobsList workspaceId={workspaceId} sites={sites} />
      </SheetContent>
    </Sheet>
  )
}
