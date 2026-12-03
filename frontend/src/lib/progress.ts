import type { Progress, SiteSummary } from "@/api/client"

export const stageLabel: Record<Progress["stage"], string> = {
  not_started: "Not started",
  queued: "Waiting to start",
  crawling: "Reading pages",
  embedding: "Preparing smart search",
  ready: "Ready",
  disabled: "Disabled",
}

export const healthLabel: Record<SiteSummary["health"], string> = {
  ok: "Healthy",
  working: "Working",
  attention: "Needs attention",
  inactive: "Inactive",
}

export const installationLabel: Record<SiteSummary["installation"], string> = {
  not_checked: "Not checked",
  passed: "Installed",
  failed: "Needs fixing",
}

/** 0 to 100; 0 when there is nothing to count yet. */
export function percent(done: number, total: number): number {
  if (total <= 0) return 0
  return Math.max(0, Math.min(100, Math.round((done / total) * 100)))
}

/** A readable time left; null means the rate is not known yet. */
export function formatEta(seconds: number | null): string {
  if (seconds === null) return "estimating time left"
  if (seconds < 60) return "under a minute left"
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `about ${minutes} min left`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest ? `about ${hours} h ${rest} min left` : `about ${hours} h left`
}

export const isWorking = (progress: Progress) =>
  progress.stage === "queued" || progress.stage === "crawling" || progress.stage === "embedding"

export interface Activity {
  title: string
  done: number
  total: number
  unit: string
  /** Extra facts such as speed and time left. */
  detail: string
}

/** What is happening right now, or null when nothing is running. */
export function currentActivity(progress: Progress): Activity | null {
  if (progress.stage === "queued")
    return { title: "Waiting for a free worker", done: 0, total: 0, unit: "URLs", detail: "" }
  if (progress.stage === "crawling")
    return {
      title: "Reading your pages",
      done: progress.crawl.done,
      total: progress.crawl.total,
      unit: "URLs",
      detail: "",
    }
  if (progress.stage === "embedding") {
    const { done, total, per_second: rate, eta_seconds: eta } = progress.embedding
    const speed = rate ? `${rate.toFixed(1)} passages per second` : "starting up"
    return {
      title: "Preparing smart search",
      done,
      total,
      unit: "passages",
      detail: `${speed} · ${formatEta(eta)}`,
    }
  }
  return null
}

/** Coverage of semantic search over the whole workspace, 0 to 100. */
export const semanticCoverage = (embedded: number, passages: number) =>
  passages === 0 ? 100 : percent(embedded, passages)
