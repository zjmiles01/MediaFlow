import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { CreateWorkspaceButton } from './CreateWorkspaceButton'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderButton() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<CreateWorkspaceButton />} />
          <Route path="/workspace/temp/:workspaceId" element={<p>Workspace page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('CreateWorkspaceButton', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  it('starts a session, creates a workspace and navigates to it', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/sessions/anonymous')) return json({ active: true })
      return json({ id: 'ws-9', name: 'Untitled workspace' }, 201)
    })
    vi.stubGlobal('fetch', fetchMock)
    renderButton()

    await userEvent.click(screen.getByRole('button', { name: 'Create workspace' }))

    expect(await screen.findByText('Workspace page')).toBeInTheDocument()
    const urls = fetchMock.mock.calls.map(([url]) => String(url))
    expect(urls[0]).toContain('/sessions/anonymous')
    expect(urls[1]).toContain('/workspaces/temporary')
  })

  it('sends credentials so the session cookie travels with the request', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      json({ id: 'ws-9', name: 'Untitled workspace' }, 201),
    )
    vi.stubGlobal('fetch', fetchMock)
    renderButton()

    await userEvent.click(screen.getByRole('button', { name: 'Create workspace' }))

    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    for (const [, init] of fetchMock.mock.calls) {
      expect(init?.credentials).toBe('include')
    }
  })

  it('shows an error when the workspace cannot be created', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        if (String(input).endsWith('/sessions/anonymous')) return json({ active: true })
        return json({ error: { code: 'unexpected_error', message: 'Nope.' } }, 500)
      }),
    )
    renderButton()

    await userEvent.click(screen.getByRole('button', { name: 'Create workspace' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Nope.')
  })
})
