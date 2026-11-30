import { useState, type ComponentProps } from "react"
import { toast } from "sonner"
import { errorMessage } from "@/api/client"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"

/** A button for one request: busy while it runs, errors shown as a toast. */
export function ActionButton({
  action,
  children,
  disabled,
  ...props
}: Omit<ComponentProps<typeof Button>, "onClick"> & { action: () => Promise<void> }) {
  const [busy, setBusy] = useState(false)
  async function run() {
    setBusy(true)
    try {
      await action()
    } catch (problem) {
      toast.error(errorMessage(problem))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Button {...props} disabled={disabled || busy} onClick={() => void run()}>
      {busy && <Spinner />}
      {children}
    </Button>
  )
}
