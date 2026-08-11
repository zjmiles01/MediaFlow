import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'

import { Alert, Button, EmptyState, Spinner } from '../../components/ui'
import { ApiError, apiDelete, apiGet, apiPost } from '../../lib/api'
import type { WorkspaceSummary } from '../../lib/types'
import { useCurrentUser, useDeleteAccount } from '../auth/hooks'

const workspacesKey = ['persistent-workspaces']

export function Dashboard() {
  const navigate = useNavigate()
  const client = useQueryClient()
  const user = useCurrentUser()
  const workspaces = useQuery({
    queryKey: workspacesKey,
    queryFn: ({ signal }) => apiGet<WorkspaceSummary[]>('/workspaces', signal),
    enabled: user.isSuccess,
    retry: false,
  })
  const createWorkspace = useMutation({
    mutationFn: (name: string) => apiPost<WorkspaceSummary>('/workspaces', { name }),
    onSuccess: (workspace) => {
      void client.invalidateQueries({ queryKey: workspacesKey })
      void navigate(`/workspaces/${workspace.id}`)
    },
  })
  const deleteWorkspace = useMutation({
    mutationFn: (id: string) => apiDelete(`/workspaces/${id}`),
    onSuccess: () => client.invalidateQueries({ queryKey: workspacesKey }),
  })
  const deleteAccount = useDeleteAccount()
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)

  if (user.isLoading) {
    return (
      <div className="rounded-xl border border-line bg-panel p-6">
        <Spinner label="Loading your account…" />
      </div>
    )
  }
  if (!user.isSuccess) return <Navigate to="/sign-in" replace />

  const run = async (action: Promise<unknown>) => {
    setError(null)
    try {
      await action
      return true
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'That action failed.')
      return false
    }
  }

  const list = workspaces.data ?? []

  return (
    <section className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Your workspaces</h1>
        <p className="mt-1 text-sm text-muted">
          Saved workspaces keep their files, folders and conversions until you delete them.
        </p>
      </header>

      <form
        className="flex max-w-xl flex-wrap gap-2 rounded-xl border border-line bg-panel p-4"
        onSubmit={(event) => {
          event.preventDefault()
          if (name.trim()) {
            void run(createWorkspace.mutateAsync(name.trim())).then((ok) => ok && setName(''))
          }
        }}
      >
        <label className="sr-only" htmlFor="workspace-name">
          Workspace name
        </label>
        <input
          id="workspace-name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="New workspace name"
          className="field h-10 min-w-0 flex-1 basis-48"
        />
        <Button
          type="submit"
          variant="primary"
          disabled={!name.trim() || createWorkspace.isPending}
        >
          {createWorkspace.isPending ? 'Creating…' : 'Create workspace'}
        </Button>
      </form>

      {error ? <Alert tone="error">{error}</Alert> : null}

      {workspaces.isPending ? (
        <div className="rounded-xl border border-line bg-panel p-6">
          <Spinner label="Loading workspaces…" />
        </div>
      ) : null}

      {workspaces.isError ? (
        <Alert tone="error">
          Your workspaces could not be loaded. Refresh the page to try again.
        </Alert>
      ) : null}

      {workspaces.isSuccess && list.length === 0 ? (
        <EmptyState
          title="No saved workspaces yet"
          detail="Create one above to upload files, organize them in folders and convert in batches."
        />
      ) : null}

      {list.length > 0 ? (
        <ul className="grid gap-3 sm:grid-cols-2">
          {list.map((workspace) => (
            <li
              key={workspace.id}
              className="flex flex-col justify-between rounded-xl border border-line bg-panel p-4 transition-colors hover:border-green-deep"
            >
              <div className="min-w-0">
                <Link
                  to={`/workspaces/${workspace.id}`}
                  className="truncate font-medium hover:text-accent"
                >
                  {workspace.name}
                </Link>
                <p className="mt-1 text-sm text-muted">
                  {workspace.file_count} {workspace.file_count === 1 ? 'file' : 'files'} · Updated{' '}
                  {new Date(workspace.updated_at).toLocaleDateString()}
                </p>
              </div>
              <div className="mt-3 flex items-center gap-1">
                <Button size="sm" variant="ghost" onClick={() => navigate(`/workspaces/${workspace.id}`)}>
                  Open
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  onClick={() => {
                    if (window.confirm(`Delete "${workspace.name}" and all of its files?`)) {
                      void run(deleteWorkspace.mutateAsync(workspace.id))
                    }
                  }}
                >
                  Delete
                </Button>
              </div>
            </li>
          ))}
        </ul>
      ) : null}

      <div className="border-t border-line pt-5">
        <Button
          size="sm"
          variant="danger"
          disabled={deleteAccount.isPending}
          onClick={() => {
            const password = window.prompt('Enter your password to permanently delete your account')
            if (password) {
              void run(deleteAccount.mutateAsync(password)).then((ok) => ok && navigate('/'))
            }
          }}
        >
          Delete account
        </Button>
      </div>
    </section>
  )
}
