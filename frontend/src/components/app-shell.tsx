import {
  ChevronsUpDownIcon,
  GlobeIcon,
  LayoutDashboardIcon,
  LogOutIcon,
  MenuIcon,
  ShieldIcon,
  UsersIcon,
  type LucideIcon,
} from "lucide-react"
import { Link, NavLink, Outlet, useMatch, useNavigate } from "react-router"
import { toast } from "sonner"
import { errorMessage } from "@/api/client"
import { useSignedIn } from "@/auth/context"
import { JobsSheet } from "@/components/jobs"
import { OverviewProvider } from "@/components/overview-provider"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
}

/** Sidebar on wide screens; a compact top bar with a menu on narrow ones. */
export function AppShell() {
  const { session, signOut } = useSignedIn()
  const navigate = useNavigate()
  const activeId = useMatch("/w/:workspaceId/*")?.params.workspaceId
  const active = session.memberships.find((m) => m.workspace.id === activeId)
  const base = active ? `/w/${active.workspace.id}` : undefined

  const items: NavItem[] = [
    ...(base
      ? [
          { to: base, label: "Overview", icon: LayoutDashboardIcon, end: true },
          { to: `${base}/sites`, label: "Websites", icon: GlobeIcon },
          ...(active?.role === "owner"
            ? [{ to: `${base}/members`, label: "Members", icon: UsersIcon }]
            : []),
        ]
      : [{ to: "/", label: "Workspaces", icon: LayoutDashboardIcon, end: true }]),
    ...(session.user.is_operator ? [{ to: "/operator", label: "Operator", icon: ShieldIcon }] : []),
  ]

  const switcher = session.memberships.length > 0 && (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="w-full justify-between">
          <span className="truncate">{active?.workspace.name ?? "Choose workspace"}</span>
          <ChevronsUpDownIcon />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-52">
        <DropdownMenuLabel>Workspaces</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {session.memberships.map((m) => (
          <DropdownMenuItem key={m.workspace.id} onSelect={() => navigate(`/w/${m.workspace.id}`)}>
            {m.workspace.name}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )

  const links = items.map(({ to, label, icon: Icon, end }) => (
    <NavLink
      key={to}
      to={to}
      end={end}
      className="flex items-center gap-2 rounded-md px-2.5 py-2 text-sm font-medium text-sidebar-foreground hover:bg-sidebar-accent aria-[current=page]:bg-sidebar-accent aria-[current=page]:text-sidebar-accent-foreground"
    >
      <Icon className="size-4" />
      {label}
    </NavLink>
  ))

  const signOutButton = (
    <Button
      variant="ghost"
      size="sm"
      className="justify-start"
      onClick={() => void signOut().catch((e) => toast.error(errorMessage(e)))}
    >
      <LogOutIcon />
      Sign out
    </Button>
  )

  return (
    <OverviewProvider workspaceId={active?.workspace.id}>
      <div className="min-h-svh md:grid md:grid-cols-[15rem_1fr]">
        <aside className="sticky top-0 hidden h-svh flex-col gap-4 border-r bg-sidebar p-3 md:flex">
          <Link to="/" className="px-2.5 py-1 text-lg font-semibold">
            SitemapRelay
          </Link>
          {switcher}
          <nav aria-label="Main" className="grid gap-1">
            {links}
          </nav>
          <div className="mt-auto grid gap-2">
            {active && <JobsSheet workspaceId={active.workspace.id} />}
            <p className="truncate px-2.5 text-xs text-muted-foreground">{session.user.email}</p>
            {signOutButton}
          </div>
        </aside>

        <div className="min-w-0">
          <header className="flex items-center gap-2 border-b px-4 py-2 md:hidden">
            <Link to="/" className="font-semibold">
              SitemapRelay
            </Link>
            <div className="ml-auto flex items-center gap-2">
              {active && <JobsSheet workspaceId={active.workspace.id} />}
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="outline" size="icon" aria-label="Menu">
                    <MenuIcon />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="min-w-56">
                  {session.memberships.map((m) => (
                    <DropdownMenuItem
                      key={m.workspace.id}
                      onSelect={() => navigate(`/w/${m.workspace.id}`)}
                    >
                      {m.workspace.name}
                    </DropdownMenuItem>
                  ))}
                  <DropdownMenuSeparator />
                  {items.map(({ to, label }) => (
                    <DropdownMenuItem key={to} onSelect={() => navigate(to)}>
                      {label}
                    </DropdownMenuItem>
                  ))}
                  <DropdownMenuSeparator />
                  <DropdownMenuItem
                    onSelect={() => void signOut().catch((e) => toast.error(errorMessage(e)))}
                  >
                    Sign out ({session.user.email})
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </header>
          <main className="mx-auto grid w-full max-w-6xl gap-6 px-4 py-6 md:px-8">
            <Outlet />
          </main>
        </div>
      </div>
    </OverviewProvider>
  )
}
