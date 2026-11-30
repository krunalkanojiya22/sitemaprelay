import { Navigate, useSearchParams } from "react-router"
import { api, type Session } from "@/api/client"
import { useSession } from "@/auth/context"
import { AuthCard } from "@/components/auth-card"
import { ActionForm, TextField } from "@/components/form"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { nextPath } from "@/lib/next-path"

export function SignInForm({ email }: { email?: string }) {
  const { accept } = useSession()
  return (
    <ActionForm
      submitLabel="Sign in"
      onSubmit={async (values) => {
        accept(
          await api<Session>("POST", "/api/auth/sign-in", {
            email: values.email,
            password: values.password,
          }),
        )
      }}
    >
      <TextField
        name="email"
        label="Email"
        type="email"
        autoComplete="username"
        defaultValue={email}
        readOnly={!!email}
      />
      <TextField
        name="password"
        label="Password"
        type="password"
        autoComplete="current-password"
      />
    </ActionForm>
  )
}

export function SignInPage() {
  const { state } = useSession()
  const [params] = useSearchParams()
  if (state.status === "authenticated")
    return <Navigate replace to={nextPath(params.get("next"))} />

  return (
    <AuthCard title="Sign in" description="Access is by invitation.">
      {state.status === "anonymous" && state.reason === "expired" && !params.has("reset") && (
        <Alert>
          <AlertDescription>Your session expired. Sign in again.</AlertDescription>
        </Alert>
      )}
      {params.has("reset") && (
        <Alert>
          <AlertDescription>Password changed. Sign in with the new one.</AlertDescription>
        </Alert>
      )}
      <SignInForm />
      <p className="text-sm text-muted-foreground">
        Forgot your password? Ask the platform operator for a reset link.
      </p>
    </AuthCard>
  )
}
