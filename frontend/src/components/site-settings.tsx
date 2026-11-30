import { toast } from "sonner"
import { api, type Site } from "@/api/client"
import { ActionForm, TextField } from "@/components/form"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"

export function SettingsCard(props: { base: string; site: Site; onChange: () => void }) {
  const { base, site, onChange } = props
  return (
    <Card>
      <CardHeader>
        <CardTitle>Settings</CardTitle>
        <CardDescription>
          Changing the website address removes indexed pages and requires verification again.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ActionForm
          submitLabel="Save settings"
          onSubmit={async (values) => {
            const originChanged = values.origin !== site.origin
            const sitemap = values.sitemap_url || null
            const changes: Record<string, string | null> = {}
            if (originChanged) changes.origin = values.origin
            if (sitemap !== site.sitemap_url) changes.sitemap_url = sitemap
            if (Object.keys(changes).length === 0) return
            await api("PATCH", base, changes)
            toast.success("Settings saved")
            onChange()
          }}
        >
          <TextField name="origin" label="Website address" defaultValue={site.origin} />
          <TextField
            name="sitemap_url"
            label="Sitemap URL (optional)"
            required={false}
            defaultValue={site.sitemap_url ?? ""}
            hint="Leave empty to use robots.txt, then /sitemap.xml."
          />
        </ActionForm>
      </CardContent>
    </Card>
  )
}
