import { useEffect } from "react"

/** Call `tick` every `delay` ms; null pauses. */
export function useInterval(tick: () => void, delay: number | null) {
  useEffect(() => {
    if (delay === null) return
    const id = setInterval(tick, delay)
    return () => clearInterval(id)
  }, [tick, delay])
}
