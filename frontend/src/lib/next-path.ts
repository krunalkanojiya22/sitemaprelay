/** Only same-origin paths are allowed as a post-sign-in destination. */
export function nextPath(raw: string | null): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\")) return "/"
  return raw
}

export function fragmentToken(hash: string): string {
  return new URLSearchParams(hash.slice(1)).get("token") ?? ""
}
