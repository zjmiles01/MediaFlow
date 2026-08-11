import { useParams } from 'react-router'

import { RouteShell } from '../components/RouteShell'
import { TemporaryWorkspace } from '../features/workspace/TemporaryWorkspace'

export default function TemporaryWorkspaceRoute() {
  const { workspaceId } = useParams<{ workspaceId: string }>()

  if (!workspaceId) {
    return (
      <RouteShell
        label="Temporary Workspace"
        title="No workspace selected"
        description="Create a temporary workspace from the home page."
      />
    )
  }

  return <TemporaryWorkspace workspaceId={workspaceId} />
}
