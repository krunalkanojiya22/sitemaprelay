import { cn } from "cn"
import type { SiteSummary } from "@/api/client"
import { healthLabel, installationLabel } from "@/lib/progress"

const dot: Record<SiteSummary["health"], string> = {
  ok: "bg-emerald-500",
  working: "bg-sky-500 animate-pulse",
  attention: "bg-amber-500",
  inactive: "bg-muted-foreground/40",
}

/** A coloured dot and a word, so state never depends on colour alone. */
export function HealthChip({ health }: { health: SiteSummary["health"] }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm">
      <span aria-hidden className={cn("size-2 rounded-full", dot[health])} />
      {healthLabel[health]}
    </span>
  )
}

export function InstallChip({ state }: { state: SiteSummary["installation"] }) {
  const tone =
    state === "passed"
      ? "text-emerald-700"
      : state === "failed"
        ? "text-amber-700"
        : "text-muted-foreground"
  return <span className={cn("text-sm", tone)}>{installationLabel[state]}</span>
}
