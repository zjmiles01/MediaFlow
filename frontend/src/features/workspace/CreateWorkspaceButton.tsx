import { useState } from 'react'
import { useNavigate } from 'react-router'

import { ArrowRightIcon } from '../../components/icons'
import { Button } from '../../components/ui'
import { ApiError } from '../../lib/api'
import { useCreateWorkspace } from './hooks'

type CreateWorkspaceButtonProps = {
  className?: string
  variant?: 'primary' | 'secondary'
}

export function CreateWorkspaceButton({
  className = '',
  variant = 'secondary',
}: CreateWorkspaceButtonProps) {
  const navigate = useNavigate()
  const createWorkspace = useCreateWorkspace()
  const [error, setError] = useState<string | null>(null)

  const start = async () => {
    if (createWorkspace.isPending) return
    setError(null)
    try {
      const workspace = await createWorkspace.mutateAsync(undefined)
      void navigate(`/workspace/temp/${workspace.id}`)
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'The workspace could not be created.')
    }
  }

  return (
    <div>
      <Button
        variant={variant}
        className={className}
        onClick={start}
        disabled={createWorkspace.isPending}
      >
        {createWorkspace.isPending ? 'Creating…' : 'Create workspace'}
        <ArrowRightIcon className="size-4" />
      </Button>
      {error ? (
        <p role="alert" className="mt-2 text-sm text-danger">
          {error}
        </p>
      ) : null}
    </div>
  )
}
