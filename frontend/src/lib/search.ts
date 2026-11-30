export const MAX_QUERY = 256

export function searchApiPath(siteKey: string, query: string): string {
  const params = new URLSearchParams({ q: query })
  return `/api/public/sites/${encodeURIComponent(siteKey)}/search?${params}`
}

export const searchPagePath = (siteKey: string) => `/search/${encodeURIComponent(siteKey)}`

/** Index to focus after an arrow key; -1 means the search field. */
export function nextResult(current: number, key: string, count: number): number | null {
  if (key === "ArrowDown") return Math.min(current + 1, count - 1)
  if (key === "ArrowUp") return Math.max(current - 1, -1)
  return null
}
