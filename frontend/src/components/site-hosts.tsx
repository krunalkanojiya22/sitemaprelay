import { CopyIcon } from "lucide-react"
import { toast } from "sonner"
import { api, type SiteDetail, type SiteHost } from "@/api/client"
import { ActionButton } from "@/components/action-button"
import { ConfirmButton } from "@/components/confirm-button"
import { ActionForm, TextField } from "@/components/form"
import { ErrorAlert } from "@/components/states"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Separator } from "@/components/ui/separator"
import { copyText } from "@/lib/copy"
import { formatDateTime } from "@/lib/format"

function CopyField({ id, label, value }: { id: string; label: string; value: string }) {
  return (
    <div className="grid gap-1">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex gap-2">
        <Input id={id} readOnly value={value} onFocus={(e) => e.currentTarget.select()} />
        <Button
          variant="outline"
          aria-label={`Copy ${label.toLowerCase()}`}
          onClick={() => void copyText(value, label)}
        >
          <CopyIcon />
        </Button>
      </div>
    </div>
  )
}

interface Props {
  base: string
  host: SiteHost
  onChange: () => void
}

function Challenge({ base, host, onChange }: Props) {
  const challenge = host.challenge
  if (!challenge) return null
  const path = `${base}/hosts/${host.id}`
  return (
    <div className="grid gap-3">
      <p className="text-sm">
        Add a <strong>{challenge.record_type}</strong> record at your DNS provider, then check it.
      </p>
      <CopyField id={`name-${host.id}`} label="Record name" value={challenge.record_name} />
      <CopyField id={`value-${host.id}`} label="Record value" value={challenge.record_value} />
      {challenge.expired ? (
        <ErrorAlert message="This record expired. Issue a new one." />
      ) : (
        <p className="text-sm text-muted-foreground">
          Valid until {formatDateTime(challenge.expires_at)}.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <ActionButton
          disabled={challenge.expired}
          action={async () => {
            await api("POST", `${path}/verify`)
            toast.success(`${host.host} verified`)
            onChange()
          }}
        >
          Check DNS record
        </ActionButton>
        <ActionButton
          variant="outline"
          action={async () => {
            await api("POST", `${path}/challenge`)
            toast.success("New record issued")
            onChange()
          }}
        >
          Issue new record
        </ActionButton>
      </div>
    </div>
  )
}

export function VerificationCard(props: Props) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Verify ownership of {props.host.host}</CardTitle>
        <CardDescription>Nothing is crawled until this check passes.</CardDescription>
      </CardHeader>
      <CardContent>
        <Challenge {...props} />
      </CardContent>
    </Card>
  )
}

export function HostsCard(props: { base: string; detail: SiteDetail; onChange: () => void }) {
  const { base, detail, onChange } = props
  const extra = detail.hosts.filter((h) => !h.is_primary)
  return (
    <Card>
      <CardHeader>
        <CardTitle>Additional hostnames</CardTitle>
        <CardDescription>
          Pages on other hostnames, such as www or a blog, are indexed only after each one is
          verified.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        {extra.map((host) => (
          <div key={host.id} className="grid gap-3">
            <div className="flex items-center gap-3">
              <span className="font-medium break-all">{host.host}</span>
              <Badge variant="secondary">{host.verified_at ? "Verified" : "Unverified"}</Badge>
              <div className="ml-auto">
                <ConfirmButton
                  label="Remove"
                  accessibleLabel={`Remove ${host.host}`}
                  title={`Remove ${host.host}?`}
                  description="Its indexed pages are removed and any running sync stops."
                  onConfirm={async () => {
                    await api("DELETE", `${base}/hosts/${host.id}`)
                    toast.success("Hostname removed")
                    onChange()
                  }}
                />
              </div>
            </div>
            {!host.verified_at && detail.site.verified_at && (
              <Challenge base={base} host={host} onChange={onChange} />
            )}
            {!host.verified_at && !detail.site.verified_at && (
              <p className="text-sm text-muted-foreground">Verify the primary hostname first.</p>
            )}
            <Separator />
          </div>
        ))}
        <ActionForm
          submitLabel="Add hostname"
          onSubmit={async (values, form) => {
            await api("POST", `${base}/hosts`, { host: values.host })
            form.reset()
            onChange()
          }}
        >
          <TextField name="host" label="Hostname" placeholder="www.example.com" />
        </ActionForm>
      </CardContent>
    </Card>
  )
}
