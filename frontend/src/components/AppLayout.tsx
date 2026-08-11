import { Outlet } from 'react-router'

import { AppHeader } from './AppHeader'

export function AppLayout() {
  return (
    <div className="flex min-h-dvh flex-col">
      <AppHeader />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 pt-8 pb-16 sm:px-6">
        <Outlet />
      </main>
    </div>
  )
}
