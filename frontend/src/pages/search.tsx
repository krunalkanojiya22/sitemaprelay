import { SearchIcon, SearchXIcon } from "lucide-react"
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react"
import { useParams, useSearchParams } from "react-router"
import type { SearchResponse } from "@/api/client"
import { EmptyState } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { useResource } from "@/hooks/use-resource"
import { formatDate } from "@/lib/format"
import { MAX_QUERY, nextResult, searchApiPath } from "@/lib/search"

export function SearchPage() {
  const { siteKey = "" } = useParams()
  const [params, setParams] = useSearchParams()
  const query = (params.get("q") ?? "").trim().slice(0, MAX_QUERY)
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLOListElement>(null)
  // Submitting the same query again should search again.
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    document.title = query ? `${query} · Search` : "Search"
  }, [query])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = (input.current?.value ?? "").trim()
    if (next === query) setAttempt((n) => n + 1)
    else setParams(next ? { q: next } : {})
  }

  function moveFocus(event: KeyboardEvent) {
    const links = [...(list.current?.querySelectorAll("a") ?? [])]
    const current = links.indexOf(document.activeElement as HTMLAnchorElement)
    const next = nextResult(current, event.key, links.length)
    if (next === null) return
    event.preventDefault()
    if (next < 0) input.current?.focus()
    else links[next].focus()
  }

  return (
    <main className="mx-auto grid max-w-2xl gap-6 px-4 py-8" onKeyDown={moveFocus}>
      <h1 className="text-2xl font-semibold">Search</h1>
      <form role="search" onSubmit={submit} className="flex gap-2">
        {/* Remount on navigation so Back and Forward restore the field. */}
        <Input
          key={query}
          ref={input}
          type="search"
          name="q"
          aria-label="Search this website"
          placeholder="Search this website"
          defaultValue={query}
          maxLength={MAX_QUERY}
          autoFocus
          required
        />
        <Button type="submit">
          <SearchIcon />
          Search
        </Button>
      </form>
      {query ? (
        <Results key={attempt} siteKey={siteKey} query={query} listRef={list} />
      ) : (
        <p className="text-sm text-muted-foreground">Enter words or a question.</p>
      )}
    </main>
  )
}

function Results({
  siteKey,
  query,
  listRef,
}: {
  siteKey: string
  query: string
  listRef: React.RefObject<HTMLOListElement | null>
}) {
  const { data, error, reload } = useResource<SearchResponse>(searchApiPath(siteKey, query))

  if (error)
    return error.status === 404 ? (
      <EmptyState
        icon={<SearchXIcon />}
        title="Search is not available"
        description="This website is not offering search."
      />
    ) : (
      <EmptyState title="Search failed" description={error.message}>
        <Button onClick={reload}>Try again</Button>
      </EmptyState>
    )
  if (!data)
    return (
      <div className="grid gap-3" role="status" aria-label="Searching">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-28 w-full" />
        ))}
      </div>
    )
  if (data.results.length === 0) {
    const waiting = data.index_status === "indexing"
    return (
      <EmptyState
        icon={<SearchXIcon />}
        title={data.index_status === "ready" ? "No results" : "Nothing indexed yet"}
        description={
          data.index_status === "ready"
            ? "Try different or fewer words."
            : waiting
              ? "The first indexing run is still in progress."
              : "No pages of this website have been indexed."
        }
      >
        {waiting && <Button onClick={reload}>Check again</Button>}
      </EmptyState>
    )
  }
  return (
    <section className="grid gap-3" aria-live="polite">
      <p className="text-sm text-muted-foreground">
        {data.results.length} result{data.results.length === 1 ? "" : "s"} from {data.site_origin}
      </p>
      <ol ref={listRef} className="grid gap-3">
        {data.results.map((result) => (
          <li key={result.url}>
            <Card>
              <CardHeader>
                <CardTitle>
                  <h2>
                    <a
                      href={result.url}
                      rel="noopener noreferrer"
                      className="underline underline-offset-4"
                    >
                      {result.title}
                    </a>
                  </h2>
                </CardTitle>
              </CardHeader>
              <CardContent className="grid gap-2 text-sm">
                {result.excerpt && <p>{result.excerpt}</p>}
                <p className="text-muted-foreground">
                  <span className="break-all">{result.url}</span> ·{" "}
                  <span className="whitespace-nowrap">
                    indexed {formatDate(result.last_indexed_at)}
                  </span>
                </p>
              </CardContent>
            </Card>
          </li>
        ))}
      </ol>
    </section>
  )
}
