import { cn } from "cn"

interface Props {
  /** 0 to 100. Ignored when indeterminate. */
  value: number
  label: string
  /** Work is running but its size is not known yet. */
  indeterminate?: boolean
  className?: string
}

function Progress({ value, label, indeterminate = false, className }: Props) {
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={indeterminate ? undefined : value}
      data-slot="progress"
      className={cn("h-2 w-full overflow-hidden rounded-full bg-muted", className)}
    >
      <div
        className={cn(
          "h-full rounded-full bg-primary transition-[width] duration-500",
          indeterminate && "w-1/3 animate-pulse",
        )}
        style={indeterminate ? undefined : { width: `${value}%` }}
      />
    </div>
  )
}

export { Progress }
