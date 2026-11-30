import { Link, useLocation, useNavigate } from "react-router"
import { api } from "@/api/client"
import { useSession } from "@/auth/context"
import { AuthCard } from "@/components/auth-card"
import { ActionForm, NewPasswordFields } from "@/components/form"
import { ErrorAlert } from "@/components/states"
import { Button } from "@/components/ui/button"
import { fragmentToken } from "@/lib/next-path"

export function ResetPasswordPage() {
  const token = fragmentToken(useLocation().hash)
  const navigate = useNavigate()
  const { refresh } = useSession()

  return (
    <AuthCard title="Set a new password" description="This signs you out on every device.">
      {token ? (
        <ActionForm
          submitLabel="Change password"
          onSubmit={async (values) => {
            await api("POST", "/api/password-reset", { token, password: values.password })
            await refresh()
            navigate("/sign-in?reset=1", { replace: true })
          }}
        >
          <NewPasswordFields />
        </ActionForm>
      ) : (
        <ErrorAlert message="This reset link is incomplete." />
      )}
      <Button asChild variant="ghost">
        <Link to="/sign-in">Back to sign in</Link>
      </Button>
    </AuthCard>
  )
}
