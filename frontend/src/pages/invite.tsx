import { useState } from "react"
import { Link, useLocation, useNavigate } from "react-router"
import { toast } from "sonner"
import { api, errorMessage, type InvitationPreview, type Session } from "@/api/client"
import { useSession } from "@/auth/context"
import { AuthCard } from "@/components/auth-card"
import { ActionForm, NewPasswordFields, TextField } from "@/components/form"
import { ErrorAlert, Loading } from "@/components/states"
import { Button } from "@/components/ui/button"
import { useInvitationPreview } from "@/hooks/use-invitation-preview"
import { fragmentToken } from "@/lib/next-path"
import { SignInForm } from "./sign-in"

export function InvitePage() {
  const token = fragmentToken(useLocation().hash)
  return <Invite key={token} token={token} />
}

function Invite({ token }: { token: string }) {
  const { preview, error, retry } = useInvitationPreview(token)

  if (error)
    return (
      <AuthCard title="Invitation unavailable">
        <ErrorAlert message={error.message} />
        <p className="text-sm text-muted-foreground">
          Ask the person who invited you for a new link.
        </p>
        {error.status !== 410 && error.status !== 404 && (
          <Button onClick={retry}>Try again</Button>
        )}
        <Button asChild variant="outline">
          <Link to="/">Go to SitemapRelay</Link>
        </Button>
      </AuthCard>
    )
  if (!preview)
    return (
      <AuthCard title="Checking invitation">
        <Loading />
      </AuthCard>
    )
  return (
    <AuthCard
      title={`Join ${preview.workspace_name}`}
      description={
        <>
          <strong>{preview.email}</strong> is invited as {preview.role}.
        </>
      }
    >
      <Accept token={token} preview={preview} />
    </AuthCard>
  )
}

function Accept({ token, preview }: { token: string; preview: InvitationPreview }) {
  const { state, accept, signOut } = useSession()
  const navigate = useNavigate()
  // Captured on arrival: redeeming creates the account.
  const [accountExists] = useState(preview.account_exists)

  async function redeem(body: Record<string, string> = {}) {
    accept(await api<Session>("POST", "/api/invitations/redeem", { token, ...body }))
    toast.success(`You joined ${preview.workspace_name}`)
    navigate("/", { replace: true })
  }

  if (state.status === "loading") return <Loading />
  const current = state.status === "authenticated" ? state.session.user.email : undefined

  if (!accountExists)
    return (
      <>
        {current && (
          <p className="text-sm text-muted-foreground">
            Creating this account signs out {current}.
          </p>
        )}
        <ActionForm
          submitLabel="Create account and join"
          onSubmit={(v) => redeem({ display_name: v.display_name, password: v.password })}
        >
          <TextField name="display_name" label="Your name" autoComplete="name" maxLength={80} />
          <NewPasswordFields />
        </ActionForm>
      </>
    )
  if (current === preview.email)
    return (
      <ActionForm submitLabel="Accept invitation" onSubmit={() => redeem()}>
        <p className="text-sm text-muted-foreground">You are signed in as {current}.</p>
      </ActionForm>
    )
  if (current)
    return (
      <>
        <ErrorAlert message={`You are signed in as ${current}. Sign out to use this link.`} />
        <Button onClick={() => void signOut().catch((e) => toast.error(errorMessage(e)))}>
          Sign out
        </Button>
      </>
    )
  return (
    <>
      <p className="text-sm text-muted-foreground">
        You already have an account. Sign in to accept.
      </p>
      <SignInForm email={preview.email} />
    </>
  )
}
