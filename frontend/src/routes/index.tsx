import { Route, Routes } from 'react-router'

import { AppLayout } from '../components/AppLayout'
import DashboardRoute from './DashboardRoute'
import NotFoundRoute from './NotFoundRoute'
import PersistentWorkspaceRoute from './PersistentWorkspaceRoute'
import QuickConvertRoute from './QuickConvertRoute'
import SignInRoute from './SignInRoute'
import SignUpRoute from './SignUpRoute'
import TemporaryWorkspaceRoute from './TemporaryWorkspaceRoute'

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<QuickConvertRoute />} />
        <Route path="workspace/temp/:workspaceId" element={<TemporaryWorkspaceRoute />} />
        <Route path="dashboard" element={<DashboardRoute />} />
        <Route path="workspaces/:workspaceId" element={<PersistentWorkspaceRoute />} />
        <Route path="sign-in" element={<SignInRoute />} />
        <Route path="sign-up" element={<SignUpRoute />} />
        <Route path="*" element={<NotFoundRoute />} />
      </Route>
    </Routes>
  )
}
