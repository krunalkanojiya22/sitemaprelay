import { ArrowLeftIcon } from "lucide-react"
import { Link, useNavigate, useParams } from "react-router"
import { toast } from "sonner"
import { api, type SiteDetail } from "@/api/client"
import { ActionButton } from "@/components/action-button"
import { ConfirmButton } from "@/components/confirm-button"
import { HostsCard, VerificationCard } from "@/components/site-hosts"
import { InstallCard } from "@/components/site-install"
import { SearchCard } from "@/components/site-search"
import { SettingsCard } from "@/components/site-settings"
import { SyncPanel } from "@/components/site-sync"
import { LoadError, Loading } from "@/components/states"
import { SiteStatusBadge } from "@/components/status-badge"
import { Button } from "@/components/ui/button"
import { useInterval } from "@/hooks/use-interval"
import { useResource } from "@/hooks/use-resource"
import { isActiveRun } from "@/lib/sites"
import { useWorkspace } from "./workspace"

export function SitePage() {
  const { membership } = useWorkspace()
  const { siteId = "" } = useParams()
  const navigate = useNavigate()
  const base = `/api/workspaces/${membership.workspace.id}/sites/${encodeURIComponent(siteId)}`
  const { data, error, reload } = useResource<SiteDetail>(base)
  useInterval(reload, isActiveRun(data?.latest_sync) ? 3000 : null)

  if (error) return <LoadError error={error} retry={reload} />
  if (!data) return <Loading rows={5} />
  const { site, hosts } = data
  const primary = hosts.find((h) => h.is_primary)

  async function act(path: string, message: string) {
    await api("POST", `${base}${path}`)
    toast.success(message)
    reload()
  }

  return (
    <>
      <div className="grid gap-2">
        <Button asChild variant="ghost" size="sm" className="justify-self-start">
          <Link to={`/w/${membership.workspace.id}/sites`}>
            <ArrowLeftIcon />
            All websites
          </Link>
        </Button>
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-xl font-semibold break-all">{site.origin}</h2>
          <SiteStatusBadge status={site.status} />
          <div className="ml-auto flex gap-2">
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
                  navigate(`/w/${membership.workspace.id}/sites`)
                }}
              />
            )}
          </div>
        </div>
        <p className="text-sm text-muted-foreground">
          Public site key: <code className="break-all">{site.site_key}</code>
        </p>
      </div>

      {primary && !primary.verified_at && site.status !== "deleting" && (
        <VerificationCard base={base} host={primary} onChange={reload} />
      )}
      {site.verified_at && site.status !== "deleting" && <SearchCard detail={data} />}
      {site.status === "active" && <InstallCard key={site.origin} base={base} />}
      {site.verified_at && <SyncPanel base={base} detail={data} onChange={reload} />}
      {site.status !== "deleting" && (
        <>
          <HostsCard base={base} detail={data} onChange={reload} />
          <SettingsCard
            key={`${site.origin} ${site.sitemap_url}`}
            base={base}
            site={site}
            onChange={reload}
          />
        </>
      )}
    </>
  )
}
