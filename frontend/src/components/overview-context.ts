import { createContext, useContext } from "react"
import type { ApiError, WorkspaceOverview } from "@/api/client"

export interface OverviewState {
  data?: WorkspaceOverview
  error?: ApiError
  /** Refetch now, for example after the user starts a sync. */
  reload: () => void
}

export const OverviewContext = createContext<OverviewState>({ reload: () => {} })

export const useOverview = () => useContext(OverviewContext)
