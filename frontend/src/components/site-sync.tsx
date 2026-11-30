import { useEffect, useState } from "react"
import { toast } from "sonner"
import {
  api,
  type SiteDetail,
  type SourcePage,
  type SourceState,
  type SyncRun,
  type SyncRunPage,
} from "@/api/client"
import { ActionButton } from "@/components/action-button"
import { Pager } from "@/components/pager"
import { EmptyState, ErrorAlert, LoadError, Loading } from "@/components/states"
import { SyncStatusBadge } from "@/components/status-badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useResource } from "@/hooks/use-resource"
import { formatDateTime } from "@/lib/format"
import { isActiveRun, triggerLabel } from "@/lib/sites"

interface Props {
  base: string
  detail: SiteDetail
  onChange: () => void
}

export function SyncPanel({ base, detail, onChange }: Props) {
  const { site, latest_sync: run } = detail
  const running = isActiveRun(run)
  // Changes whenever the latest run makes progress, so the lists below refetch.
  const progress = run ? `${run.id} ${run.status} ${run.counts.pending}` : ""

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>Indexing</CardTitle>
          <CardDescription>
            {detail.page_count} indexed page{detail.page_count === 1 ? "" : "s"} · last successful
            sync: {formatDateTime(site.last_successful_sync_at)} · next daily sync:{" "}
            {formatDateTime(detail.next_sync_at, "not scheduled")}
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {run ? <LatestRun run={run} /> : <p className="text-sm">No sync has run yet.</p>}
          <div className="flex flex-wrap gap-2">
            {site.status === "active" && (
              <ActionButton
                disabled={run?.status === "running"}
                action={async () => {
                  await api("POST", `${base}/syncs`)
                  toast.success("Sync queued")
                  onChange()
                }}
              >
                {run?.status === "queued" && run.retry_at ? "Retry now" : "Sync now"}
              </ActionButton>
            )}
            {run && running && (
              <ActionButton
                variant="outline"
                action={async () => {
                  await api("POST", `${base}/syncs/${run.id}/cancel`)
                  toast.success("Sync cancelled")
                  onChange()
                }}
              >
                Cancel sync
              </ActionButton>
            )}
          </div>
        </CardContent>
      </Card>
      <SourceList base={base} progress={progress} />
      <History base={base} progress={progress} />
    </>
  )
}

function LatestRun({ run }: { run: SyncRun }) {
  const counts = [
    ["Listed URLs", run.counts.discovered],
    ["Indexed", run.counts.indexed],
    ["Unchanged", run.counts.unchanged],
    ["Skipped", run.counts.skipped],
    ["Failed", run.counts.failed],
    ["Removed", run.counts.removed],
  ] as const
  return (
    <div className="grid gap-3" aria-live="polite">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span>{triggerLabel[run.trigger]}</span>
        <SyncStatusBadge status={run.status} />
        {run.status === "running" && <span>{run.counts.pending} URLs left</span>}
        {run.retry_at && <span>Retries {formatDateTime(run.retry_at)}</span>}
      </div>
      {run.failure_message && run.status !== "cancelled" && (
        <ErrorAlert message={run.failure_message} />
      )}
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-6">
        {counts.map(([label, value]) => (
          <div key={label} className="rounded-lg border p-3">
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="text-xl font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs text-muted-foreground">
        Counts are sitemap URLs; several URLs can share one indexed page. Unchanged URLs are also
        counted as indexed.
      </p>
    </div>
  )
}

const LIMIT = 20
const FILTERS: [SourceState | "all", string][] = [
  ["all", "All URLs"],
  ["indexed", "Indexed"],
  ["skipped", "Skipped"],
  ["failed", "Failed"],
  ["pending", "Pending"],
]

function SourceList({ base, progress }: { base: string; progress: string }) {
  const [filter, setFilter] = useState<SourceState | "all">("all")
  const [offset, setOffset] = useState(0)
  const query = filter === "all" ? "" : `&state=${filter}`
  const { data, error, reload } = useResource<SourcePage>(
    `${base}/sources?limit=${LIMIT}&offset=${offset}${query}`,
  )
  useEffect(() => reload(), [progress, reload])

  return (
    <section className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-lg font-medium">Sitemap URLs</h3>
        <Select
          value={filter}
          onValueChange={(value) => {
            setFilter(value as SourceState | "all")
            setOffset(0)
          }}
        >
          <SelectTrigger aria-label="Filter URLs by state" className="w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {FILTERS.map(([value, label]) => (
              <SelectItem key={value} value={value}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {error ? (
        <LoadError error={error} retry={reload} />
      ) : !data ? (
        <Loading />
      ) : data.total === 0 ? (
        <EmptyState title="No URLs" description="Nothing matches yet." />
      ) : (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>URL</TableHead>
                <TableHead>State</TableHead>
                <TableHead>Detail</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.items.map((source) => (
                <TableRow key={source.id}>
                  <TableCell className="max-w-80 break-all whitespace-normal">
                    {source.url}
                  </TableCell>
                  <TableCell>{source.state}</TableCell>
                  <TableCell className="whitespace-normal">
                    {source.reason}
                    {source.page_url && source.page_url !== source.url && (
                      <span className="break-all">Indexed as {source.page_url}</span>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Pager {...data} onChange={setOffset} />
        </>
      )}
    </section>
  )
}

function History({ base, progress }: { base: string; progress: string }) {
  const [offset, setOffset] = useState(0)
  const { data, error, reload } = useResource<SyncRunPage>(
    `${base}/syncs?limit=10&offset=${offset}`,
  )
  useEffect(() => reload(), [progress, reload])

  return (
    <section className="grid gap-3">
      <h3 className="text-lg font-medium">Sync history</h3>
      {error ? (
        <LoadError error={error} retry={reload} />
      ) : !data ? (
        <Loading />
      ) : data.total === 0 ? (
        <EmptyState title="No syncs yet" description="Runs appear here." />
      ) : (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Started</TableHead>
                <TableHead>Reason</TableHead>
                <TableHead>Result</TableHead>
                <TableHead className="text-right">Indexed</TableHead>
                <TableHead className="text-right">Skipped</TableHead>
                <TableHead className="text-right">Failed</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.items.map((run) => (
                <TableRow key={run.id}>
                  <TableCell>{formatDateTime(run.started_at, "Not started")}</TableCell>
                  <TableCell>{triggerLabel[run.trigger]}</TableCell>
                  <TableCell>
                    <SyncStatusBadge status={run.status} />
                  </TableCell>
                  <TableCell className="text-right">{run.counts.indexed}</TableCell>
                  <TableCell className="text-right">{run.counts.skipped}</TableCell>
                  <TableCell className="text-right">{run.counts.failed}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Pager {...data} onChange={setOffset} />
        </>
      )}
    </section>
  )
}
