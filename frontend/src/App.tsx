import { BrowserRouter, Outlet, Route, Routes } from "react-router"
import { SessionProvider } from "@/auth/SessionProvider"
import { RequireSession } from "@/components/layout"
import { EmptyState } from "@/components/states"
import { Toaster } from "@/components/ui/sonner"
import { InvitePage } from "@/pages/invite"
import { MembersPage } from "@/pages/members"
import { OperatorPage } from "@/pages/operator"
import { OverviewPage } from "@/pages/overview"
import { ResetPasswordPage } from "@/pages/reset-password"
import { SearchPage } from "@/pages/search"
import { SignInPage } from "@/pages/sign-in"
import { SitePage } from "@/pages/site"
import { SitesPage } from "@/pages/sites"
import { WorkspaceLayout } from "@/pages/workspace"
import { WorkspacesPage } from "@/pages/workspaces"

function Dashboard() {
  return (
    <SessionProvider>
      <Outlet />
    </SessionProvider>
  )
}

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Public: visitors have no account, so no session is requested. */}
        <Route path="search/:siteKey" element={<SearchPage />} />
        <Route element={<Dashboard />}>
          <Route path="sign-in" element={<SignInPage />} />
          <Route path="invite" element={<InvitePage />} />
          <Route path="reset-password" element={<ResetPasswordPage />} />
          <Route element={<RequireSession />}>
            <Route index element={<WorkspacesPage />} />
            <Route path="operator" element={<OperatorPage />} />
            <Route path="w/:workspaceId" element={<WorkspaceLayout />}>
              <Route index element={<OverviewPage />} />
              <Route path="sites" element={<SitesPage />} />
              <Route path="sites/:siteId" element={<SitePage />} />
              <Route path="members" element={<MembersPage />} />
            </Route>
            <Route
              path="*"
              element={<EmptyState title="Not found" description="This page does not exist." />}
            />
          </Route>
        </Route>
      </Routes>
      <Toaster />
    </BrowserRouter>
  )
}
