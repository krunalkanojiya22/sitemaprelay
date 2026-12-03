import { ArrowLeftIcon, ExternalLinkIcon } from "lucide-react"
import { Link, useNavigate, useParams, useSearchParams } from "react-router"
import { toast } from "sonner"
import { api, type SiteDetail } from "@/api/client"
import { ActionButton } from "@/components/action-button"
import { ConfirmButton } from "@/components/confirm-button"
import { HealthChip } from "@/components/health"
import { useOverview } from "@/components/overview-context"
import { PageHeader } from "@/components/page-header"
import { PipelineStrip } from "@/components/pipeline"
import { HostsCard, VerificationCard } from "@/components/site-hosts"
import { InstallCard } from "@/components/site-install"
import { SearchCard } from "@/components/site-search"
import { SettingsCard } from "@/components/site-settings"
import { History, SourceList, SyncCard } from "@/components/site-sync"
import { LoadError, Loading } from "@/components/states"
import { SiteStatusBadge } from "@/components/status-badge"
import { Button } from "@/components/ui/button"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useInterval } from "@/hooks/use-interval"
import { useResource } from "@/hooks/use-resource"
import { isWorking } from "@/lib/progress"
import { progressKey } from "@/lib/sites"
import { searchPagePath } from "@/lib/search"
import { useWorkspace } from "./workspace"

const TABS = [
  ["overview", "Overview"],
  ["pages", "Pages"],
  ["syncs", "Syncs"],
  ["install", "Install"],
  ["settings", "Settings"],
] as const
type Tab = (typeof TABS)[number][0]

export function SitePage() {
  const { membership } = useWorkspace()
  const { siteId = "" } = useParams()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const overview = useOverview()
  const workspaceId = membership.workspace.id
  const base = `/api/workspaces/${workspaceId}/sites/${encodeURIComponent(siteId)}`
  const { data, error, reload } = useResource<SiteDetail>(base)
  useInterval(reload, data && isWorking(data.progress) ? 3000 : null)

  if (error) return <LoadError error={error} retry={reload} />
  if (!data) return <Loading rows={5} />
  const { site, hosts } = data
  const primary = hosts.find((h) => h.is_primary)
  const requested = params.get("tab")
  const tab: Tab = TABS.some(([id]) => id === requested) ? (requested as Tab) : "overview"
  const refresh = () => {
    reload()
    overview.reload()
  }

  async function act(path: string, message: string) {
    await api("POST", `${base}${path}`)
    toast.success(message)
    refresh()
  }

  const health =
    site.status === "active"
      ? (overview.data?.sites.find((s) => s.site.id === site.id)?.health ?? "ok")
      : "inactive"

  return (
    <>
      <Button asChild variant="ghost" size="sm" className="-mb-3 justify-self-start">
        <Link to={`/w/${workspaceId}/sites`}>
          <ArrowLeftIcon />
          All websites
        </Link>
      </Button>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            {site.origin}
            <SiteStatusBadge status={site.status} />
          </span>
        }
        description={
          <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <HealthChip health={health} />
            <span>
              Public site key: <code className="break-all">{site.site_key}</code>
            </span>
          </span>
        }
        actions={
          <>
            {site.status === "active" && (
              <Button asChild variant="outline" size="sm">
                <a href={searchPagePath(site.site_key)} target="_blank" rel="noopener">
                  <ExternalLinkIcon />
                  Open search page
                </a>
              </Button>
            )}
            {site.status === "active" && (
              <ActionButton
                size="sm"
                disabled={detailRunning(data)}
                action={() => act("/syncs", "Sync queued")}
              >
                Sync now
              </ActionButton>
            )}
            {site.status === "active" && (
              <ConfirmButton
                label="Disable"
                accessibleLabel="Disable website"
                title="Disable this website?"
                description="Scheduled syncs pause and any running sync stops. Indexed pages are kept."
                onConfirm={() => act("/disable", "Website disabled")}
              />
            )}
            {site.status === "disabled" && (
              <ActionButton size="sm" action={() => act("/enable", "Website enabled")}>
                Enable
              </ActionButton>
            )}
            {site.status !== "deleting" && (
              <ConfirmButton
                label="Delete"
                accessibleLabel="Delete website"
                title="Delete this website?"
                description="Syncing stops now and the indexed data is removed. This cannot be undone."
                onConfirm={async () => {
                  await api("DELETE", base)
                  toast.success("Website is being deleted")
                  overview.reload()
                  navigate(`/w/${workspaceId}/sites`)
                }}
              />
            )}
          </>
        }
      />

      {primary && !primary.verified_at && site.status !== "deleting" && (
        <VerificationCard base={base} host={primary} onChange={refresh} />
      )}
      {site.verified_at && site.status !== "deleting" && <PipelineStrip detail={data} />}

      {site.status !== "deleting" && (
        <Tabs value={tab} onValueChange={(value) => setParams({ tab: value }, { replace: true })}>
          <TabsList>
            {TABS.map(([id, label]) => (
              <TabsTrigger key={id} value={id}>
                {label}
              </TabsTrigger>
            ))}
          </TabsList>
          <TabsContent value="overview">
            {site.verified_at && <SearchCard detail={data} />}
            {site.verified_at && <SyncCard base={base} detail={data} onChange={refresh} />}
          </TabsContent>
          <TabsContent value="pages">
            <SourceList base={base} progress={progressKey(data.latest_sync)} />
          </TabsContent>
          <TabsContent value="syncs">
            <History base={base} progress={progressKey(data.latest_sync)} />
          </TabsContent>
          <TabsContent value="install">
            {site.status === "active" ? (
              <InstallCard key={site.origin} base={base} />
            ) : (
              <p className="text-sm text-muted-foreground">
                Installation help appears once the website is active.
              </p>
            )}
          </TabsContent>
          <TabsContent value="settings">
            <HostsCard base={base} detail={data} onChange={refresh} />
            <SettingsCard
              key={`${site.origin} ${site.sitemap_url}`}
              base={base}
              site={site}
              onChange={refresh}
            />
          </TabsContent>
        </Tabs>
      )}
    </>
  )
}

const detailRunning = (detail: SiteDetail) => detail.latest_sync?.status === "running"
