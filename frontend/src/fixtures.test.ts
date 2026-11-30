import { expect, test } from "vitest"
import sitePage from "../../contracts/fixtures/SitePage.empty.json"
import type { components } from "./api/schema"

test("the empty site list fixture has the generated shape", () => {
  const page: components["schemas"]["SitePage"] = sitePage
  expect(page.items).toEqual([])
})
