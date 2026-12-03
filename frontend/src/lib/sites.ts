import type { Site, SyncRun } from "@/api/client"

export const siteStatusLabel: Record<Site["status"], string> = {
  pending_verification: "Awaiting verification",
  active: "Active",
  disabled: "Disabled",
  deleting: "Deleting",
}

export const syncStatusLabel: Record<SyncRun["status"], string> = {
  queued: "Queued",
  running: "Running",
  succeeded: "Succeeded",
  partial: "Partly done",
  failed: "Failed",
  cancelled: "Cancelled",
}

export const triggerLabel: Record<SyncRun["trigger"], string> = {
  initial: "First sync",
  manual: "Manual",
  scheduled: "Daily",
  enabled: "Re-enabled",
}

export const isActiveRun = (run: SyncRun | null | undefined) =>
  run?.status === "queued" || run?.status === "running"

/** Changes whenever the latest run makes progress, so lists that depend on it refetch. */
export const progressKey = (run: SyncRun | null | undefined) =>
  run ? `${run.id} ${run.status} ${run.counts.pending}` : ""
