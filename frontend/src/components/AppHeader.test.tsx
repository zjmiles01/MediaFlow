import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppHeader } from './AppHeader'

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderHeader() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="*" element={<AppHeader />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('AppHeader', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    document.cookie = 'mediaflow_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT'
  })

  it('offers sign in and sign up to an anonymous visitor', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(json({ error: {} }, 401))))
    renderHeader()

    expect(await screen.findByRole('link', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Sign up' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Workspaces' })).not.toBeInTheDocument()
  })

  it('does not probe the account endpoint without a session cookie', async () => {
    const fetchMock = vi.fn((_input: RequestInfo | URL) =>
      Promise.resolve(json({ error: {} }, 401)),
    )
    vi.stubGlobal('fetch', fetchMock)
    renderHeader()

    expect(await screen.findByRole('link', { name: 'Sign in' })).toBeInTheDocument()
    expect(fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/auth/me'))).toHaveLength(0)
  })

  it('shows the account and workspaces once signed in', async () => {
    document.cookie = 'mediaflow_csrf=test-token'
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(json({ email: 'person@example.com' }))))
    renderHeader()

    expect(await screen.findByRole('link', { name: 'Workspaces' })).toBeInTheDocument()
    expect(screen.getByText('person@example.com')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Sign up' })).not.toBeInTheDocument()
  })

  it('signs out through the header', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) =>
      Promise.resolve(
        String(input).endsWith('/auth/sign-out')
          ? new Response(null, { status: 204 })
          : json({ email: 'person@example.com' }),
      ),
    )
    document.cookie = 'mediaflow_csrf=test-token'
    vi.stubGlobal('fetch', fetchMock)
    renderHeader()

    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))

    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([url]) => String(url).endsWith('/auth/sign-out')),
      ).toBe(true),
    )
  })
})
