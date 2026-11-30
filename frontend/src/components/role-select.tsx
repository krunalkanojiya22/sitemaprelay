import type { Role } from "@/api/client"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

export function RoleSelect(props: {
  label: string
  value: Role
  onChange: (role: Role) => void
  id?: string
}) {
  return (
    <Select name="role" value={props.value} onValueChange={(v) => props.onChange(v as Role)}>
      <SelectTrigger id={props.id} aria-label={props.label} className="w-32">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value="owner">Owner</SelectItem>
        <SelectItem value="editor">Editor</SelectItem>
      </SelectContent>
    </Select>
  )
}
