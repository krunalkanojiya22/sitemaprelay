import { CircleAlertIcon, LockIcon, SearchXIcon } from "lucide-react"
import type { ReactNode } from "react"
import { Link } from "react-router"
import type { ApiError } from "@/api/client"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"
import { Skeleton } from "@/components/ui/skeleton"

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="grid gap-3" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </div>
  )
}

export function EmptyState(props: {
  title: string
  description: string
  icon?: ReactNode
  children?: ReactNode
}) {
  return (
    <Empty className="border">
      <EmptyHeader>
        {props.icon && <EmptyMedia variant="icon">{props.icon}</EmptyMedia>}
        <EmptyTitle>{props.title}</EmptyTitle>
        <EmptyDescription>{props.description}</EmptyDescription>
      </EmptyHeader>
      {props.children && <EmptyContent>{props.children}</EmptyContent>}
    </Empty>
  )
}

export function ErrorAlert({ title, message }: { title?: string; message: string }) {
  return (
    <Alert variant="destructive">
      <CircleAlertIcon />
      {title && <AlertTitle>{title}</AlertTitle>}
      <AlertDescription>{message}</AlertDescription>
    </Alert>
  )
}

/** Full-area state for a failed page load: forbidden, not found, or retryable. */
export function LoadError({ error, retry }: { error: ApiError; retry: () => void }) {
  const home = (
    <Button asChild variant="outline">
      <Link to="/">Back to workspaces</Link>
    </Button>
  )
  if (error.status === 403)
    return (
      <EmptyState
        icon={<LockIcon />}
        title="You do not have access"
        description="Only a workspace owner can open this page."
      >
        {home}
      </EmptyState>
    )
  if (error.status === 404 || error.status === 422)
    return (
      <EmptyState
        icon={<SearchXIcon />}
        title="Not found"
        description="This page does not exist, or you are not a member of the workspace."
      >
        {home}
      </EmptyState>
    )
  return (
    <EmptyState icon={<CircleAlertIcon />} title="Could not load" description={error.message}>
      <Button onClick={retry}>Try again</Button>
    </EmptyState>
  )
}
