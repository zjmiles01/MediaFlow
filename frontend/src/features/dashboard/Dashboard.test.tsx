import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { Dashboard } from './Dashboard'

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderDashboard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/sign-in" element={<p>Sign-in page</p>} />
          <Route path="/workspaces/:id" element={<p>Workspace page</p>} />
          <Route path="/" element={<p>Home page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function signedInCookie() {
  document.cookie = 'mediaflow_csrf=test-token'
}

describe('Dashboard', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    document.cookie = 'mediaflow_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT'
  })

  it('redirects an unauthenticated visitor to sign-in', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(json({ error: {} }, 401))))
    renderDashboard()

    expect(await screen.findByText('Sign-in page')).toBeInTheDocument()
  })

  it('shows a useful empty workspace state', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) =>
        Promise.resolve(String(input).endsWith('/auth/me') ? json({ email: 'person@example.com' }) : json([])),
      ),
    )
    signedInCookie()
    renderDashboard()

    expect(await screen.findByText('No saved workspaces yet')).toBeInTheDocument()
    expect(screen.getByText(/Create one above/)).toBeInTheDocument()
  })

  it('lists, creates, and deletes workspaces', async () => {
    const workspace = {
      id: 'ws-1',
      name: 'Saved clips',
      expires_at: null,
      created_at: '2026-08-03T12:00:00Z',
      updated_at: '2026-08-03T12:00:00Z',
      file_count: 2,
    }
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/auth/me')) return Promise.resolve(json({ email: 'person@example.com' }))
      if (init?.method === 'POST') return Promise.resolve(json({ ...workspace, id: 'ws-2' }, 201))
      if (init?.method === 'DELETE') return Promise.resolve(new Response(null, { status: 204 }))
      return Promise.resolve(json([workspace]))
    })
    vi.stubGlobal('fetch', fetchMock)
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    signedInCookie()
    renderDashboard()

    expect(await screen.findByText('Saved clips')).toBeInTheDocument()
    expect(screen.getByText(/2 files/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) => String(url).endsWith('/workspaces/ws-1') && init?.method === 'DELETE',
        ),
      ).toBe(true),
    )
    await userEvent.type(screen.getByLabelText('Workspace name'), 'New project')
    await userEvent.click(screen.getByRole('button', { name: 'Create workspace' }))
    expect(await screen.findByText('Workspace page')).toBeInTheDocument()
  })

  it('supports confirmed account deletion', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith('/auth/me')) return Promise.resolve(json({ email: 'person@example.com' }))
      if ((init?.method ?? 'GET') === 'GET') return Promise.resolve(json([]))
      return Promise.resolve(new Response(null, { status: 204 }))
    })
    vi.stubGlobal('fetch', fetchMock)
    vi.spyOn(window, 'prompt').mockReturnValue('correct horse')
    signedInCookie()
    renderDashboard()
    await screen.findByRole('button', { name: 'Delete account' })

    await userEvent.click(screen.getByRole('button', { name: 'Delete account' }))

    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url, init]) => String(url).endsWith('/account') && init?.method === 'DELETE')).toBe(true),
    )
    expect(screen.getByText('Home page')).toBeInTheDocument()
  })

  it('shows a CSRF rejection from an authenticated action', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).endsWith('/auth/me')) {
          return Promise.resolve(json({ email: 'person@example.com' }))
        }
        if (init?.method === 'POST') {
          return Promise.resolve(
            json({ error: { code: 'csrf_rejected', message: 'Refresh and try again.' } }, 403),
          )
        }
        return Promise.resolve(json([]))
      }),
    )
    signedInCookie()
    renderDashboard()
    await screen.findByLabelText('Workspace name')

    await userEvent.type(screen.getByLabelText('Workspace name'), 'Blocked')
    await userEvent.click(screen.getByRole('button', { name: 'Create workspace' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Refresh and try again.')
  })
})
