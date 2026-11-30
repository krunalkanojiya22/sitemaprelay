import { CopyIcon, ExternalLinkIcon } from "lucide-react"
import type { SiteDetail } from "@/api/client"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { copyText } from "@/lib/copy"
import { searchPagePath } from "@/lib/search"

export function SearchCard({ detail }: { detail: SiteDetail }) {
  const { site, search } = detail
  const api = `${window.location.origin}/api/public/sites/${site.site_key}/search?q=`
  const total = search.keyword_searches + search.hybrid_searches
  return (
    <Card>
      <CardHeader>
        <CardTitle>Search</CardTitle>
        <CardDescription>
          {site.status === "active"
            ? "Anyone with these addresses can search the indexed pages."
            : "Public search is closed while the website is not active."}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4 text-sm">
        {site.status === "active" && (
          <>
            <Button asChild variant="outline" className="justify-self-start">
              <a href={searchPagePath(site.site_key)} target="_blank" rel="noopener">
                <ExternalLinkIcon />
                Open search page
              </a>
            </Button>
            <div className="flex gap-2">
              <Input readOnly aria-label="JSON search address" value={api} />
              <Button
                variant="outline"
                aria-label="Copy JSON search address"
                onClick={() => void copyText(api, "Address")}
              >
                <CopyIcon />
              </Button>
            </div>
          </>
        )}
        <p>
          Semantic search covers {search.embedded_passages} of {search.passages} passages.
          Keyword search covers all of them.
        </p>
        <p className="text-muted-foreground">
          Last 7 days: {total} search{total === 1 ? "" : "es"}, {search.hybrid_searches} hybrid,{" "}
          {search.fallbacks} fell back to keywords.
        </p>
      </CardContent>
    </Card>
  )
}
