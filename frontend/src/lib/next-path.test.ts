import { expect, test } from "vitest"
import { fragmentToken, nextPath } from "./next-path"

test("keeps only local destinations", () => {
  expect(nextPath("/w/1/sites")).toBe("/w/1/sites")
  for (const bad of [null, "", "https://evil.example", "//evil.example", "/\\evil.example"])
    expect(nextPath(bad)).toBe("/")
})

test("reads the token from the fragment", () => {
  expect(fragmentToken("#token=abc_-1")).toBe("abc_-1")
  expect(fragmentToken("")).toBe("")
})
