import { NavLink, useNavigate } from 'react-router'

import { useCurrentUser, useSignOut } from '../features/auth/hooks'
import { Button } from './ui'

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-lg px-3 py-1.5 text-sm whitespace-nowrap transition-colors ${
    isActive ? 'bg-green-tint font-medium text-accent' : 'text-muted hover:bg-raised hover:text-ink'
  }`

export function AppHeader() {
  const navigate = useNavigate()
  const user = useCurrentUser()
  const signOut = useSignOut()
  const signedIn = user.isSuccess

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-nav/90 backdrop-blur">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-3 sm:px-6">
        <NavLink to="/" className="text-xl font-semibold tracking-tight">
          Media<span className="text-accent">Flow</span>
        </NavLink>

        <nav className="flex flex-wrap items-center gap-1 sm:gap-2" aria-label="Main">
          <NavLink to="/" end className={linkClass}>
            Convert
          </NavLink>
          {signedIn ? (
            <>
              <NavLink to="/dashboard" className={linkClass}>
                Workspaces
              </NavLink>
              <span className="ml-1 hidden max-w-40 truncate text-sm text-muted lg:inline">
                {user.data.email}
              </span>
              <Button
                size="sm"
                variant="ghost"
                disabled={signOut.isPending}
                onClick={() =>
                  void signOut.mutateAsync().then(() => navigate('/sign-in', { replace: true }))
                }
              >
                {signOut.isPending ? 'Signing out…' : 'Sign out'}
              </Button>
            </>
          ) : (
            <>
              <NavLink to="/sign-in" className={linkClass}>
                Sign in
              </NavLink>
              <NavLink
                to="/sign-up"
                className="rounded-lg bg-accent px-3.5 py-1.5 text-sm font-medium whitespace-nowrap text-surface transition-colors hover:bg-accent-hover"
              >
                Sign up
              </NavLink>
            </>
          )}
        </nav>
      </div>
    </header>
  )
}
