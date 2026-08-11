import { useParams } from 'react-router'

import { TemporaryWorkspace } from '../features/workspace/TemporaryWorkspace'

export default function PersistentWorkspaceRoute() {
  const { workspaceId } = useParams<{ workspaceId: string }>()

  if (!workspaceId) return null
  return <TemporaryWorkspace workspaceId={workspaceId} kind="persistent" />
}
