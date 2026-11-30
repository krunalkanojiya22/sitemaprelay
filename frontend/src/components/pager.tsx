import { Button } from "@/components/ui/button"

export function Pager(props: {
  total: number
  limit: number
  offset: number
  onChange: (offset: number) => void
}) {
  const { total, limit, offset, onChange } = props
  if (total <= limit && offset === 0) return null
  return (
    <nav className="flex items-center justify-end gap-3 text-sm" aria-label="Pagination">
      <span className="text-muted-foreground">
        {Math.min(offset + 1, total)}–{Math.min(offset + limit, total)} of {total}
      </span>
      <Button
        variant="outline"
        size="sm"
        disabled={offset === 0}
        onClick={() => onChange(Math.max(0, offset - limit))}
      >
        Previous
      </Button>
      <Button
        variant="outline"
        size="sm"
        disabled={offset + limit >= total}
        onClick={() => onChange(offset + limit)}
      >
        Next
      </Button>
    </nav>
  )
}
