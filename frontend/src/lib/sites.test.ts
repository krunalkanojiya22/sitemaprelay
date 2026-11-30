import { expect, test } from "vitest"
import page from "../../../contracts/fixtures/SyncRunPage.partial.json"
import type { SyncRun } from "@/api/client"
import { isActiveRun } from "./sites"

test("only queued and running syncs are polled", () => {
  const run = page.items[0] as SyncRun
  expect(isActiveRun(run)).toBe(false)
  expect(isActiveRun({ ...run, status: "queued" })).toBe(true)
  expect(isActiveRun({ ...run, status: "running" })).toBe(true)
  expect(isActiveRun(null)).toBe(false)
})
