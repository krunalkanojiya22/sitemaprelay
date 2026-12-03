import { expect, test } from "vitest"
import overview from "../../../contracts/fixtures/WorkspaceOverview.working.json"
import type { components } from "@/api/schema"
import { currentActivity, formatEta, isWorking, percent, semanticCoverage } from "./progress"

type Overview = components["schemas"]["WorkspaceOverview"]
const [working, ready] = (overview as Overview).sites

test("the overview fixture has the generated shape", () => {
  expect(working.progress.stage).toBe("embedding")
  expect(ready.health).toBe("ok")
})

test("percent stays between 0 and 100 and handles empty totals", () => {
  expect(percent(0, 0)).toBe(0)
  expect(percent(1515, 2484)).toBe(61)
  expect(percent(5, 3)).toBe(100)
  expect(percent(-1, 10)).toBe(0)
})

test("time left reads naturally at every scale", () => {
  expect(formatEta(null)).toBe("estimating time left")
  expect(formatEta(20)).toBe("under a minute left")
  expect(formatEta(881)).toBe("about 15 min left")
  expect(formatEta(3600)).toBe("about 1 h left")
  expect(formatEta(3900)).toBe("about 1 h 5 min left")
})

test("the embedding activity shows speed and time left", () => {
  const activity = currentActivity(working.progress)
  expect(activity).toMatchObject({ done: 1515, total: 2484, unit: "passages" })
  expect(activity?.detail).toBe("1.1 passages per second · about 15 min left")
})

test("an embedding stage without a measured rate says it is starting", () => {
  const progress = {
    ...working.progress,
    embedding: { ...working.progress.embedding, per_second: null, eta_seconds: null },
  }
  expect(currentActivity(progress)?.detail).toBe("starting up · estimating time left")
})

test("crawl and queue activities, and nothing when ready", () => {
  const crawling = { ...working.progress, stage: "crawling" as const }
  expect(currentActivity(crawling)).toMatchObject({ title: "Reading your pages", done: 96 })
  expect(currentActivity({ ...working.progress, stage: "queued" })?.title).toMatch(/Waiting/)
  expect(currentActivity(ready.progress)).toBeNull()
})

test("only queued, crawling and embedding count as working", () => {
  expect(isWorking(working.progress)).toBe(true)
  expect(isWorking(ready.progress)).toBe(false)
  expect(isWorking({ ...ready.progress, stage: "disabled" })).toBe(false)
})

test("a workspace with no passages counts as fully covered", () => {
  expect(semanticCoverage(0, 0)).toBe(100)
  expect(semanticCoverage(1515, 2519)).toBe(60)
})
