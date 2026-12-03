import { PlusIcon } from "lucide-react"
import { useState } from "react"
import { useNavigate } from "react-router"
import { api, type SiteDetail } from "@/api/client"
import { useOverview } from "@/components/overview-context"
import { ActionForm, TextField } from "@/components/form"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"

/** The Add website button and its form; opens the new site's page when done. */
export function AddSiteButton({ workspaceId }: { workspaceId: string }) {
  const [open, setOpen] = useState(false)
  const navigate = useNavigate()
  const { reload } = useOverview()
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <PlusIcon />
          Add website
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add a website</DialogTitle>
          <DialogDescription>
            You prove ownership with a DNS record before anything is crawled.
          </DialogDescription>
        </DialogHeader>
        <ActionForm
          submitLabel="Add website"
          onSubmit={async (values) => {
            const created = await api<SiteDetail>(
              "POST",
              `/api/workspaces/${encodeURIComponent(workspaceId)}/sites`,
              { origin: values.origin, sitemap_url: values.sitemap_url || null },
            )
            reload()
            setOpen(false)
            navigate(`/w/${workspaceId}/sites/${created.site.id}`)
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
      </DialogContent>
    </Dialog>
  )
}
