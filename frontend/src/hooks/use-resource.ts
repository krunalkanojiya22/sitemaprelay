import { useCallback, useEffect, useState } from "react"
import { api, ApiError } from "@/api/client"

interface Result<T> {
  key: string
  data?: T
  error?: ApiError
}

/** GET a path; reload() refetches while keeping the current data on screen. */
export function useResource<T>(path: string) {
  const [version, setVersion] = useState(0)
  const [result, setResult] = useState<Result<T>>({ key: "" })

  useEffect(() => {
    let stale = false
    api<T>("GET", path).then(
      (data) => !stale && setResult({ key: path, data }),
      (error: ApiError) => !stale && setResult({ key: path, error }),
    )
    return () => {
      stale = true
    }
  }, [path, version])

  const reload = useCallback(() => setVersion((v) => v + 1), [])
  const current = result.key === path ? result : undefined
  return { data: current?.data, error: current?.error, loading: !current, reload }
}
