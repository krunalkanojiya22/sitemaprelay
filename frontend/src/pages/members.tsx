import { useState } from "react"
import { useNavigate } from "react-router"
import { toast } from "sonner"
import {
  api,
  errorMessage,
  type Invitation,
  type InvitationPage,
  type IssuedInvitation,
  type Member,
  type MemberPage,
  type Role,
} from "@/api/client"
import { useSignedIn } from "@/auth/context"
import { ConfirmButton } from "@/components/confirm-button"
import { ActionForm, TextField } from "@/components/form"
import { PageHeader } from "@/components/page-header"
import { InviteLinkDialog, type IssuedLink } from "@/components/invite-link"
import { Pager } from "@/components/pager"
import { RoleSelect } from "@/components/role-select"
import { EmptyState, LoadError, Loading } from "@/components/states"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Field, FieldLabel } from "@/components/ui/field"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useResource } from "@/hooks/use-resource"
import { formatDate } from "@/lib/format"
import { useWorkspace } from "./workspace"

const LIMIT = 50

export function MembersPage() {
  const { membership, reload: reloadWorkspace } = useWorkspace()
  const { session, refresh } = useSignedIn()
  const navigate = useNavigate()
  const base = `/api/workspaces/${membership.workspace.id}`
  const [memberOffset, setMemberOffset] = useState(0)
  const [inviteOffset, setInviteOffset] = useState(0)
  const members = useResource<MemberPage>(`${base}/members?limit=${LIMIT}&offset=${memberOffset}`)
  const invitations = useResource<InvitationPage>(
    `${base}/invitations?limit=${LIMIT}&offset=${inviteOffset}`,
  )

  const error = members.error ?? invitations.error
  if (error)
    return (
      <LoadError
        error={error}
        retry={() => {
          members.reload()
          invitations.reload()
        }}
      />
    )

  async function afterMembershipChange(userId: string) {
    if (userId === session.user.id) {
      // My own access changed: re-read it before showing anything else.
      await refresh()
      reloadWorkspace()
      navigate("/", { replace: true })
    } else {
      members.reload()
      invitations.reload()
    }
  }

  async function changeRole(member: Member, role: Role) {
    try {
      await api("PATCH", `${base}/members/${member.user_id}`, { role })
      toast.success(`${member.display_name} is now ${role}`)
      await afterMembershipChange(member.user_id)
    } catch (problem) {
      toast.error(errorMessage(problem))
      members.reload()
    }
  }

  return (
    <>
      <PageHeader title="Members" description="People who can manage this workspace." />
      <InviteCard base={base} onIssued={invitations.reload} />

      <section className="grid gap-3">
        <h2 className="text-lg font-medium">People</h2>
        {!members.data ? (
          <Loading />
        ) : (
          <>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Person</TableHead>
                  <TableHead>Role</TableHead>
                  <TableHead>Joined</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {members.data.items.map((member) => (
                  <TableRow key={member.user_id}>
                    <TableCell>
                      <div className="font-medium">{member.display_name}</div>
                      <div className="text-muted-foreground">{member.email}</div>
                    </TableCell>
                    <TableCell>
                      <RoleSelect
                        label={`Role of ${member.email}`}
                        value={member.role}
                        onChange={(role) => void changeRole(member, role)}
                      />
                    </TableCell>
                    <TableCell>{formatDate(member.joined_at)}</TableCell>
                    <TableCell className="text-right">
                      <ConfirmButton
                        label="Remove"
                        accessibleLabel={`Remove ${member.email}`}
                        title={`Remove ${member.display_name}?`}
                        description="They lose access to this workspace immediately."
                        onConfirm={async () => {
                          await api("DELETE", `${base}/members/${member.user_id}`)
                          toast.success("Member removed")
                          await afterMembershipChange(member.user_id)
                        }}
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <Pager {...members.data} onChange={setMemberOffset} />
          </>
        )}
      </section>

      <section className="grid gap-3">
        <h2 className="text-lg font-medium">Invitations</h2>
        {!invitations.data ? (
          <Loading />
        ) : invitations.data.total === 0 ? (
          <EmptyState title="No invitations" description="Links you issue appear here." />
        ) : (
          <>
            <InvitationTable
              items={invitations.data.items}
              onRevoke={async (invitation) => {
                await api("DELETE", `${base}/invitations/${invitation.id}`)
                toast.success("Invitation revoked")
                invitations.reload()
              }}
            />
            <Pager {...invitations.data} onChange={setInviteOffset} />
          </>
        )}
      </section>
    </>
  )
}

function InviteCard({ base, onIssued }: { base: string; onIssued: () => void }) {
  const [role, setRole] = useState<Role>("editor")
  const [link, setLink] = useState<IssuedLink>()
  return (
    <Card>
      <CardHeader>
        <CardTitle>Invite someone</CardTitle>
        <CardDescription>
          Owners manage members and sites. Editors manage all sites in this workspace.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ActionForm
          submitLabel="Create invitation link"
          onSubmit={async (values, form) => {
            const issued = await api<IssuedInvitation>("POST", `${base}/invitations`, {
              email: values.email,
              role,
            })
            form.reset()
            setLink({ email: issued.invitation.email, url: issued.invite_url })
            onIssued()
          }}
        >
          <TextField name="email" label="Email" type="email" autoComplete="off" />
          <Field>
            <FieldLabel htmlFor="invite-role">Role</FieldLabel>
            <RoleSelect
              id="invite-role"
              label="Role for the new member"
              value={role}
              onChange={setRole}
            />
          </Field>
        </ActionForm>
        <InviteLinkDialog link={link} onClose={() => setLink(undefined)} />
      </CardContent>
    </Card>
  )
}

function InvitationTable(props: {
  items: Invitation[]
  onRevoke: (invitation: Invitation) => Promise<void>
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Email</TableHead>
          <TableHead>Role</TableHead>
          <TableHead>Status</TableHead>
          <TableHead>Expires</TableHead>
          <TableHead className="text-right">Actions</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {props.items.map((invitation) => (
          <TableRow key={invitation.id}>
            <TableCell>{invitation.email}</TableCell>
            <TableCell>{invitation.role}</TableCell>
            <TableCell>
              <Badge variant={invitation.status === "pending" ? "default" : "secondary"}>
                {invitation.status}
              </Badge>
            </TableCell>
            <TableCell>{formatDate(invitation.expires_at)}</TableCell>
            <TableCell className="text-right">
              {invitation.status === "pending" && (
                <ConfirmButton
                  label="Revoke"
                  accessibleLabel={`Revoke invitation for ${invitation.email}`}
                  title="Revoke this invitation?"
                  description={`The link sent to ${invitation.email} stops working.`}
                  onConfirm={() => props.onRevoke(invitation)}
                />
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
