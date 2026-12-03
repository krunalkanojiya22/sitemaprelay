import type { Installation } from "@/api/client"

export const installStatusLabel: Record<Installation["status"], string> = {
  not_checked: "Not checked",
  passed: "Installed",
  failed: "Needs attention",
}
