import { toast } from "sonner"

export async function copyText(value: string, label: string) {
  try {
    await navigator.clipboard.writeText(value)
    toast.success(`${label} copied`)
  } catch {
    toast.error("Copying is blocked. Select the text and copy it.")
  }
}
