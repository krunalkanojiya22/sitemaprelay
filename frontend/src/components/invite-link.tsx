import { CopyIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { copyText } from "@/lib/copy"

export interface IssuedLink {
  email: string
  url: string
}

export function InviteLinkDialog({ link, onClose }: { link?: IssuedLink; onClose: () => void }) {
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
          <Button onClick={() => link && void copyText(link.url, "Link")}>
            <CopyIcon />
            Copy
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
