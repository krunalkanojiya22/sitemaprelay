import type { SiteDetail } from "@/api/client"

export type State = "done" | "active" | "waiting" | "problem"
export interface Step {
  title: string
  note: string
  state: State
}

/** The five steps from "added" to "agents can use it", derived from the site detail. */
export function pipelineSteps(detail: SiteDetail): Step[] {
  const { site, progress, page_count: pages, installation, latest_sync: run } = detail
  const verified = Boolean(site.verified_at)
  const stage = progress.stage
  const crawling = stage === "queued" || stage === "crawling"
  const failed = run?.status === "failed"
  const crawled = verified && !crawling && (run?.status === "succeeded" || run?.status === "partial")
  const smart = crawled && stage !== "embedding" && progress.embedding.done >= progress.embedding.total
  return [
    {
      title: "Verified",
      note: verified ? "Ownership proven" : "Add the DNS record",
      state: verified ? "done" : "active",
    },
    {
      title: "Read",
      note: failed
        ? "Last sync failed"
        : crawled
          ? `${pages} page${pages === 1 ? "" : "s"}`
          : crawling
            ? `${progress.crawl.done} of ${progress.crawl.total} URLs`
            : "Waiting",
      state: crawling ? "active" : failed ? "problem" : crawled ? "done" : "waiting",
    },
    {
      title: "Smart search",
      note: stage === "embedding" ? "Preparing" : smart ? "Meaning and keywords" : "Waiting",
      state: stage === "embedding" ? "active" : smart ? "done" : "waiting",
    },
    {
      title: "Searchable",
      note: site.status !== "active" ? "Closed" : pages > 0 ? (smart ? "Fully" : "By keywords") : "Waiting",
      state: site.status === "active" && pages > 0 ? "done" : "waiting",
    },
    {
      title: "Installed",
      note:
        installation === "passed"
          ? "Agents can find it"
          : installation === "failed"
            ? "Check failed"
            : "Not checked yet",
      state: installation === "passed" ? "done" : installation === "failed" ? "problem" : "waiting",
    },
  ]
}
