import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AuthForm } from './AuthForm'

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderForm(mode: 'sign-in' | 'sign-up') {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/${mode}`]}>
        <Routes>
          <Route path={`/${mode}`} element={<AuthForm mode={mode} />} />
          <Route path="/dashboard" element={<p>Dashboard page</p>} />
          <Route path="/workspaces/:id" element={<p>Claimed workspace page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('AuthForm', () => {
  beforeEach(() => vi.unstubAllGlobals())

  it('signs up and redirects to the dashboard', async () => {
    const fetchMock = vi.fn((_input: RequestInfo | URL, _init?: RequestInit) =>
      Promise.resolve(json({ email: 'person@example.com' }, 201)),
    )
    vi.stubGlobal('fetch', fetchMock)
    renderForm('sign-up')

    await userEvent.type(screen.getByLabelText('Email'), 'person@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'correct horse')
    await userEvent.type(screen.getByLabelText('Confirm password'), 'correct horse')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
    const [, init] = fetchMock.mock.calls[0]
    expect(String(fetchMock.mock.calls[0][0])).toContain('/auth/sign-up')
    expect(JSON.parse(String(init?.body))).toEqual({
      email: 'person@example.com',
      password: 'correct horse',
    })
  })

  it('validates password confirmation before sign-up', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    renderForm('sign-up')

    await userEvent.type(screen.getByLabelText('Email'), 'person@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'correct horse')
    await userEvent.type(screen.getByLabelText('Confirm password'), 'different password')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Passwords do not match')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('shows a generic sign-in error and prevents duplicate submission', async () => {
    let resolveRequest: (response: Response) => void = () => undefined
    const fetchMock = vi.fn(
      () => new Promise<Response>((resolve) => { resolveRequest = resolve }),
    )
    vi.stubGlobal('fetch', fetchMock)
    renderForm('sign-in')

    await userEvent.type(screen.getByLabelText('Email'), 'person@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'wrong password')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('button', { name: 'Submitting…' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Submitting…' }))
    expect(fetchMock).toHaveBeenCalledTimes(1)

    resolveRequest(json({ error: { code: 'invalid_credentials', message: 'Incorrect.' } }, 401))
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Incorrect.'))
  })

  it('finishes a pending temporary-workspace claim after sign-in', async () => {
    sessionStorage.setItem('mediaflow_claim_workspace', 'ws-9')
    const fetchMock = vi.fn((input: RequestInfo | URL) =>
      Promise.resolve(
        String(input).includes('/claim')
          ? json({ id: 'ws-9', expires_at: null })
          : json({ email: 'person@example.com' }),
      ),
    )
    vi.stubGlobal('fetch', fetchMock)
    renderForm('sign-in')

    await userEvent.type(screen.getByLabelText('Email'), 'person@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'correct horse')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText('Claimed workspace page')).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/claim'))).toBe(true)
    expect(sessionStorage.getItem('mediaflow_claim_workspace')).toBeNull()
  })
})
