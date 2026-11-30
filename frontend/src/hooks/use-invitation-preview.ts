import { useCallback, useEffect, useState } from "react"
import { api, ApiError, type InvitationPreview } from "@/api/client"

export function useInvitationPreview(token: string) {
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{ preview?: InvitationPreview; error?: ApiError }>({})

  useEffect(() => {
    if (!token) return
    let stale = false
    api<InvitationPreview>("POST", "/api/invitations/preview", { token }).then(
      (preview) => !stale && setResult({ preview }),
      (error: ApiError) => !stale && setResult({ error }),
    )
    return () => {
      stale = true
    }
  }, [token, attempt])

  const retry = useCallback(() => {
    setResult({})
    setAttempt((n) => n + 1)
  }, [])
  const missing = token
    ? undefined
    : new ApiError(404, "invite_not_found", "This invitation link is incomplete.")
  return { preview: result.preview, error: missing ?? result.error, retry }
}
