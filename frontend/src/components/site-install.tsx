import { CopyIcon } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"
import { api, type Installation } from "@/api/client"
import { ActionButton } from "@/components/action-button"
import { LoadError, Loading } from "@/components/states"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { useResource } from "@/hooks/use-resource"
import { copyText } from "@/lib/copy"
import { formatDateTime } from "@/lib/format"
import { installStatusLabel } from "@/lib/install"

export function InstallCard({ base }: { base: string }) {
  const { data, error, reload } = useResource<Installation>(`${base}/installation`)
  return (
    <Card>
      <CardHeader>
        <CardTitle>Agent installation</CardTitle>
        <CardDescription>
          Add the discovery tags, then one proxy so agents can search on your own domain.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4 text-sm">
        {error ? (
          <LoadError error={error} retry={reload} />
        ) : !data ? (
          <Loading />
        ) : (
          <Details base={base} data={data} onChecked={reload} />
        )}
      </CardContent>
    </Card>
  )
}

function Details(props: { base: string; data: Installation; onChecked: () => void }) {
  const { base, data, onChecked } = props
  const [proxy, setProxy] = useState<"nextjs" | "nginx">("nginx")
  const shown = data.snippets.filter((s) => s.id === "head" || s.id === proxy)
  return (
    <>
      <p>
        Agents will call <code className="break-all">{data.endpoint_template}</code>
      </p>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Proxy type">
        {data.snippets
          .filter((s) => s.id !== "head")
          .map((s) => (
            <Button
              key={s.id}
              size="sm"
              variant={s.id === proxy ? "default" : "outline"}
              aria-pressed={s.id === proxy}
              onClick={() => setProxy(s.id as "nextjs" | "nginx")}
            >
              {s.label}
            </Button>
          ))}
      </div>
      {shown.map((snippet) => (
        <div key={snippet.id} className="grid min-w-0 gap-2">
          <div className="flex items-center justify-between gap-2">
            <h4 className="font-medium">
              {snippet.label} <code className="text-muted-foreground">{snippet.filename}</code>
            </h4>
            <Button
              variant="outline"
              size="sm"
              aria-label={`Copy ${snippet.label}`}
              onClick={() => void copyText(snippet.code, snippet.label)}
            >
              <CopyIcon />
              Copy
            </Button>
          </div>
          <p className="text-muted-foreground">{snippet.note}</p>
          <pre
            tabIndex={0}
            className="max-h-64 overflow-auto rounded-lg border bg-muted p-3 text-xs"
          >
            {snippet.code}
          </pre>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-3" aria-live="polite">
        <Badge variant={data.status === "failed" ? "destructive" : "secondary"}>
          {installStatusLabel[data.status]}
        </Badge>
        <span className="text-muted-foreground">
          Last checked: {formatDateTime(data.checked_at)}
        </span>
        <ActionButton
          size="sm"
          action={async () => {
            await api("POST", `${base}/installation/check`)
            toast.success("Check finished")
            onChecked()
          }}
        >
          Check installation
        </ActionButton>
      </div>
      {data.findings.length > 0 && (
        <ul className="grid gap-1">
          {data.findings.map((finding) => (
            <li key={finding.check} className="flex gap-2">
              <span className={finding.passed ? "" : "font-medium text-destructive"}>
                {finding.passed ? "Passed" : "Failed"}
              </span>
              <span className="break-all">{finding.message}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
