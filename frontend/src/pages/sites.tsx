import { GlobeIcon } from "lucide-react"
import { useState } from "react"
import { Link, useNavigate } from "react-router"
import { api, type SiteDetail, type SitePage } from "@/api/client"
import { ActionForm, TextField } from "@/components/form"
import { Pager } from "@/components/pager"
import { EmptyState, LoadError, Loading } from "@/components/states"
import { SiteStatusBadge } from "@/components/status-badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useInterval } from "@/hooks/use-interval"
import { useResource } from "@/hooks/use-resource"
import { formatDateTime } from "@/lib/format"
import { useWorkspace } from "./workspace"

const LIMIT = 20

export function SitesPage() {
  const { membership } = useWorkspace()
  const base = `/api/workspaces/${membership.workspace.id}/sites`
  const navigate = useNavigate()
  const [offset, setOffset] = useState(0)
  const { data, error, reload } = useResource<SitePage>(`${base}?limit=${LIMIT}&offset=${offset}`)
  // Deletion finishes in the background; refresh until the row is gone.
  const deleting = data?.items.some((site) => site.status === "deleting")
  useInterval(reload, deleting ? 2000 : null)
  if (error) return <LoadError error={error} retry={reload} />

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>Add a website</CardTitle>
          <CardDescription>
            You prove ownership with a DNS record before anything is crawled.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ActionForm
            submitLabel="Add website"
            onSubmit={async (values) => {
              const created = await api<SiteDetail>("POST", base, {
                origin: values.origin,
                sitemap_url: values.sitemap_url || null,
              })
              navigate(created.site.id)
            }}
          >
            <TextField name="origin" label="Website address" placeholder="https://example.com" />
            <TextField
              name="sitemap_url"
              label="Sitemap URL (optional)"
              required={false}
              hint="Leave empty to use robots.txt, then /sitemap.xml."
            />
          </ActionForm>
        </CardContent>
      </Card>

      <section className="grid gap-3">
        <h2 className="text-lg font-medium">Websites</h2>
        {!data ? (
          <Loading />
        ) : data.total === 0 ? (
          <EmptyState
            icon={<GlobeIcon />}
            title="No sites yet"
            description="Add a website to get started."
          />
        ) : (
          <>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Website</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Last successful sync</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((site) => (
                  <TableRow key={site.id}>
                    <TableCell>
                      <Link to={site.id} className="font-medium underline underline-offset-4">
                        {site.origin}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <SiteStatusBadge status={site.status} />
                    </TableCell>
                    <TableCell>{formatDateTime(site.last_successful_sync_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <Pager {...data} onChange={setOffset} />
          </>
        )}
      </section>
    </>
  )
}
