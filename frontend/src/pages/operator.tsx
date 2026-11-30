import { useState } from "react"
import { toast } from "sonner"
import {
  api,
  type IssuedInvitation,
  type OperatorWorkspace,
  type OperatorWorkspacePage,
  type ProvisionResult,
} from "@/api/client"
import { useSignedIn } from "@/auth/context"
import { ConfirmButton } from "@/components/confirm-button"
import { ActionForm, TextField } from "@/components/form"
import { InviteLinkDialog, type IssuedLink } from "@/components/invite-link"
import { Pager } from "@/components/pager"
import { EmptyState, LoadError, Loading } from "@/components/states"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { useResource } from "@/hooks/use-resource"
import { formatDate } from "@/lib/format"

const LIMIT = 20
const BASE = "/api/operator/workspaces"

export function OperatorPage() {
  const { session } = useSignedIn()
  if (!session.user.is_operator)
    return (
      <EmptyState
        title="You do not have access"
        description="Only the platform operator can open this page."
      />
    )
  return <Operator />
}

function Operator() {
  const [offset, setOffset] = useState(0)
  const [link, setLink] = useState<IssuedLink>()
  const { data, error, reload } = useResource<OperatorWorkspacePage>(
    `${BASE}?limit=${LIMIT}&offset=${offset}`,
  )

  function show(issued: IssuedInvitation) {
    setLink({ email: issued.invitation.email, url: issued.invite_url })
    reload()
  }

  return (
    <>
      <h1 className="text-2xl font-semibold">Operator</h1>
      <Card>
        <CardHeader>
          <CardTitle>Provision a workspace</CardTitle>
          <CardDescription>Creates the workspace and a one-time owner invitation.</CardDescription>
        </CardHeader>
        <CardContent>
          <ActionForm
            submitLabel="Create workspace"
            onSubmit={async (values, form) => {
              const result = await api<ProvisionResult>("POST", BASE, {
                name: values.name,
                owner_email: values.owner_email,
              })
              form.reset()
              show(result)
            }}
          >
            <TextField name="name" label="Workspace name" maxLength={80} />
            <TextField name="owner_email" label="Owner email" type="email" autoComplete="off" />
          </ActionForm>
        </CardContent>
      </Card>

      <section className="grid gap-3">
        <h2 className="text-lg font-medium">All workspaces</h2>
        {error ? (
          <LoadError error={error} retry={reload} />
        ) : !data ? (
          <Loading />
        ) : data.total === 0 ? (
          <EmptyState title="No workspaces yet" description="Create the first one above." />
        ) : (
          <>
            {data.items.map((item) => (
              <WorkspaceRow
                key={item.workspace.id}
                item={item}
                onIssued={show}
                onRevoked={reload}
              />
            ))}
            <Pager {...data} onChange={setOffset} />
          </>
        )}
      </section>
      <InviteLinkDialog link={link} onClose={() => setLink(undefined)} />
    </>
  )
}

function WorkspaceRow(props: {
  item: OperatorWorkspace
  onIssued: (issued: IssuedInvitation) => void
  onRevoked: () => void
}) {
  const { workspace, owner_count, pending_owner_invitations } = props.item
  const base = `${BASE}/${workspace.id}/owner-invitations`
  return (
    <Card>
      <CardHeader>
        <CardTitle>{workspace.name}</CardTitle>
        <CardDescription>
          {owner_count} owner{owner_count === 1 ? "" : "s"} · created{" "}
          {formatDate(workspace.created_at)}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        {pending_owner_invitations.map((invitation) => (
          <div key={invitation.id} className="flex items-center justify-between gap-3 text-sm">
            <span>
              Pending: {invitation.email}, expires {formatDate(invitation.expires_at)}
            </span>
            <ConfirmButton
              label="Revoke"
              accessibleLabel={`Revoke invitation for ${invitation.email}`}
              title="Revoke this invitation?"
              description={`The link sent to ${invitation.email} stops working.`}
              onConfirm={async () => {
                await api("DELETE", `${base}/${invitation.id}`)
                toast.success("Invitation revoked")
                props.onRevoked()
              }}
            />
          </div>
        ))}
        <details>
          <summary className="cursor-pointer text-sm">Invite an owner</summary>
          <div className="pt-3">
            <ActionForm
              submitLabel="Create owner link"
              onSubmit={async (values, form) => {
                const issued = await api<IssuedInvitation>("POST", base, { email: values.email })
                form.reset()
                props.onIssued(issued)
              }}
            >
              <TextField
                id={`owner-${workspace.id}`}
                name="email"
                label="Email"
                type="email"
                autoComplete="off"
              />
            </ActionForm>
          </div>
        </details>
      </CardContent>
    </Card>
  )
}
