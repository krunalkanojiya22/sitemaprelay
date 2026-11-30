import { CopyIcon } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"

export interface IssuedLink {
  email: string
  url: string
}

export function InviteLinkDialog({ link, onClose }: { link?: IssuedLink; onClose: () => void }) {
  async function copy(url: string) {
    try {
      await navigator.clipboard.writeText(url)
      toast.success("Link copied")
    } catch {
      toast.error("Copying is blocked. Select the link and copy it.")
    }
  }

  return (
    <Dialog open={!!link} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Copy the invitation link</DialogTitle>
          <DialogDescription>
            Send it to {link?.email} yourself. It works once and is not shown again.
          </DialogDescription>
        </DialogHeader>
        <div className="flex gap-2">
          <Input
            readOnly
            aria-label="Invitation link"
            value={link?.url ?? ""}
            onFocus={(e) => e.currentTarget.select()}
          />
          <Button onClick={() => link && void copy(link.url)}>
            <CopyIcon />
            Copy
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
