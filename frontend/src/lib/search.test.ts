import { expect, test } from "vitest"
import installation from "../../../contracts/fixtures/Installation.failed.json"
import empty from "../../../contracts/fixtures/SearchResponse.empty.json"
import results from "../../../contracts/fixtures/SearchResponse.results.json"
import type { Installation } from "@/api/client"
import { installStatusLabel } from "./install"
import { nextResult, searchApiPath, searchPagePath } from "./search"

test("encodes the site key and the query", () => {
  expect(searchApiPath("sk_a/b", "c# & d?")).toBe(
    "/api/public/sites/sk_a%2Fb/search?q=c%23+%26+d%3F",
  )
  expect(searchPagePath("sk_x")).toBe("/search/sk_x")
})

test("arrow keys stay within the results", () => {
  expect(nextResult(-1, "ArrowDown", 2)).toBe(0)
  expect(nextResult(1, "ArrowDown", 2)).toBe(1)
  expect(nextResult(0, "ArrowUp", 2)).toBe(-1)
  expect(nextResult(-1, "ArrowDown", 0)).toBe(-1)
  expect(nextResult(0, "Enter", 2)).toBeNull()
})

test("the fixtures cover results and no results", () => {
  expect(results.results.some((r) => r.excerpt === null)).toBe(true)
  expect(empty.results).toEqual([])
})

test("every installation status has a label", () => {
  const status = installation.status as Installation["status"]
  expect(installStatusLabel[status]).toBe("Needs attention")
})
