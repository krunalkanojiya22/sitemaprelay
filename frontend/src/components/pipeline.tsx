import { AlertTriangleIcon, CheckIcon, CircleDashedIcon } from "lucide-react"
import type { ReactNode } from "react"
import { cn } from "cn"
import type { SiteDetail } from "@/api/client"
import { Progress } from "@/components/ui/progress"
import { Spinner } from "@/components/ui/spinner"
import { pipelineSteps, type State } from "@/lib/pipeline"
import { currentActivity, percent } from "@/lib/progress"

const icon: Record<State, ReactNode> = {
  done: <CheckIcon className="size-3.5" />,
  active: <Spinner className="size-3.5" />,
  waiting: <CircleDashedIcon className="size-3.5" />,
  problem: <AlertTriangleIcon className="size-3.5" />,
}
const tone: Record<State, string> = {
  done: "border-emerald-600 bg-emerald-600 text-white",
  active: "border-sky-600 text-sky-700",
  waiting: "border-border text-muted-foreground",
  problem: "border-amber-600 bg-amber-100 text-amber-800",
}

export function PipelineStrip({ detail }: { detail: SiteDetail }) {
  const steps = pipelineSteps(detail)
  const activity = currentActivity(detail.progress)
  return (
    <section aria-label="Progress" className="grid gap-4 rounded-xl border p-4">
      <ol className="grid gap-3 sm:grid-cols-5">
        {steps.map((step) => (
          <li key={step.title} className="flex items-start gap-2.5">
            <span
              className={cn(
                "mt-0.5 grid size-6 shrink-0 place-items-center rounded-full border",
                tone[step.state],
              )}
            >
              {icon[step.state]}
            </span>
            <span className="grid">
              <span className="text-sm font-medium">{step.title}</span>
              <span className="text-xs text-muted-foreground">{step.note}</span>
            </span>
          </li>
        ))}
      </ol>
      {activity && (
        <div className="grid gap-2 border-t pt-3" aria-live="polite">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="text-sm font-medium">{activity.title}</span>
            {activity.total > 0 && (
              <span className="text-sm text-muted-foreground">
                {percent(activity.done, activity.total)}%
              </span>
            )}
          </div>
          <Progress
            label={activity.title}
            value={percent(activity.done, activity.total)}
            indeterminate={activity.total === 0}
          />
          <p className="text-xs text-muted-foreground">
            {activity.total > 0 &&
              `${activity.done.toLocaleString()} of ${activity.total.toLocaleString()} ${activity.unit}`}
            {activity.total > 0 && activity.detail && " · "}
            {activity.detail}
          </p>
        </div>
      )}
    </section>
  )
}
