import { expect, test } from "vitest"
import pending from "../../../contracts/fixtures/SiteDetail.pending.json"
import type { SiteDetail } from "@/api/client"
import { pipelineSteps } from "./pipeline"

const base = pending as SiteDetail
const run = {
  id: "0f1e2d3c-4b5a-4968-8776-655443322110",
  trigger: "manual" as const,
  status: "succeeded" as const,
  attempts: 1,
  discovery_complete: true,
  counts: { discovered: 13, pending: 0, indexed: 13, unchanged: 0, skipped: 0, failed: 0, removed: 0 },
  failure_code: null,
  failure_message: null,
  created_at: "2026-12-01T09:00:00Z",
  started_at: "2026-12-01T09:00:01Z",
  finished_at: "2026-12-01T09:00:10Z",
  retry_at: null,
}
const active = { ...base.site, status: "active" as const, verified_at: "2026-12-01T08:00:00Z" }
const states = (detail: SiteDetail) => pipelineSteps(detail).map((s) => s.state)

test("an unverified site is waiting on the DNS record", () => {
  expect(states(base)).toEqual(["active", "waiting", "waiting", "waiting", "waiting"])
})

test("crawling shows the read step as active with its counts", () => {
  const detail: SiteDetail = {
    ...base,
    site: active,
    latest_sync: { ...run, status: "running" },
    progress: { ...base.progress, stage: "crawling", crawl: { done: 4, total: 13 } },
  }
  expect(states(detail)).toEqual(["done", "active", "waiting", "waiting", "waiting"])
  expect(pipelineSteps(detail)[1].note).toBe("4 of 13 URLs")
})

test("embedding shows keyword search already working", () => {
  const detail: SiteDetail = {
    ...base,
    site: active,
    page_count: 13,
    latest_sync: run,
    progress: {
      stage: "embedding",
      crawl: { done: 13, total: 13 },
      embedding: { done: 10, total: 35, per_second: 1, eta_seconds: 25 },
    },
  }
  expect(states(detail)).toEqual(["done", "done", "active", "done", "waiting"])
  expect(pipelineSteps(detail)[3].note).toBe("By keywords")
})

test("a fully prepared and installed site is all done", () => {
  const detail: SiteDetail = {
    ...base,
    site: active,
    page_count: 13,
    latest_sync: run,
    installation: "passed",
    progress: {
      stage: "ready",
      crawl: { done: 13, total: 13 },
      embedding: { done: 35, total: 35, per_second: null, eta_seconds: null },
    },
  }
  expect(states(detail)).toEqual(["done", "done", "done", "done", "done"])
})

test("a failed sync and a failed installation check are problems", () => {
  const detail: SiteDetail = {
    ...base,
    site: active,
    latest_sync: { ...run, status: "failed" },
    installation: "failed",
    progress: { ...base.progress, stage: "ready" },
  }
  const result = states(detail)
  expect(result[1]).toBe("problem")
  expect(result[4]).toBe("problem")
})

test("a disabled site is not searchable", () => {
  const detail: SiteDetail = {
    ...base,
    site: { ...active, status: "disabled" },
    page_count: 13,
    latest_sync: run,
    progress: { ...base.progress, stage: "disabled" },
  }
  expect(pipelineSteps(detail)[3]).toMatchObject({ note: "Closed", state: "waiting" })
})
