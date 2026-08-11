import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { FORMATS, directUploadFormats, makeFile as makeUploadFile } from '../../test/renderHome'
import { WORKSPACE_ID, makeFile, makeWorkspace, renderWorkspace } from '../../test/workspaceFixtures'

const LARGE = 4096
const SMALL = 16

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

type Options = { direct?: boolean; complete?: () => Response }

function mockApi({ direct = true, complete }: Options = {}) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method ?? 'GET'
    if (url.endsWith('/formats')) return json(direct ? directUploadFormats() : FORMATS)
    if (method === 'POST' && url.endsWith('/complete')) {
      return complete ? complete() : json(makeFile({ display_name: 'big.wav' }), 201)
    }
    if (method === 'POST' && url.endsWith('/uploads')) {
      return json(
        {
          upload_id: 'upload-1',
          url: 'https://s3.test/bucket/uploads/big.wav',
          method: 'PUT',
          headers: { 'Content-Type': 'application/octet-stream' },
          expires_at: '2026-08-03T13:00:00Z',
          complete_url: `/api/v1/workspaces/temporary/${WORKSPACE_ID}/uploads/upload-1/complete`,
        },
        201,
      )
    }
    if (method === 'POST' && url.endsWith('/files')) return json({ files: [], rejected: [] }, 201)
    if (method === 'POST') return json({}, 201)
    return json(makeWorkspace())
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

type FakeUpload = { url: string; body: unknown; progress: (loaded: number) => void }

function mockXhr(behaviour: 'ok' | 'fail' = 'ok') {
  const uploads: FakeUpload[] = []
  class FakeXhr {
    status = 0
    upload = { onprogress: (_event: { loaded: number }) => {} }
    onload: (() => void) | null = null
    onerror: (() => void) | null = null
    onabort: (() => void) | null = null
    private url = ''

    open(_method: string, url: string) {
      this.url = url
    }

    setRequestHeader() {}

    send(body: unknown) {
      uploads.push({
        url: this.url,
        body,
        progress: (loaded) => this.upload.onprogress({ loaded }),
      })
      queueMicrotask(() => {
        if (behaviour === 'fail') {
          this.status = 403
          this.onerror?.()
          return
        }
        this.upload.onprogress({ loaded: LARGE })
        this.status = 200
        this.onload?.()
      })
    }
  }
  vi.stubGlobal('XMLHttpRequest', FakeXhr)
  return uploads
}

const postCalls = (mock: ReturnType<typeof mockApi>, fragment: string) =>
  mock.mock.calls.filter(([url, init]) => init?.method === 'POST' && String(url).includes(fragment))

describe('workspace direct upload', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  it('sends a small file through the multipart endpoint', async () => {
    const fetchMock = mockApi()
    const uploads = mockXhr()
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(
      screen.getByLabelText('Upload media files'),
      makeUploadFile('small.wav', SMALL),
    )

    await waitFor(() => expect(postCalls(fetchMock, '/files')).toHaveLength(1))
    expect(postCalls(fetchMock, '/uploads')).toHaveLength(0)
    expect(uploads).toHaveLength(0)
  })

  it('requests signed instructions and finalizes a large file', async () => {
    const fetchMock = mockApi()
    const uploads = mockXhr()
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(
      screen.getByLabelText('Upload media files'),
      makeUploadFile('big.wav', LARGE),
    )

    await waitFor(() => expect(postCalls(fetchMock, '/uploads/upload-1/complete')).toHaveLength(1))
    const request = JSON.parse(String(postCalls(fetchMock, '/uploads')[0][1]?.body))
    expect(request).toEqual({ filename: 'big.wav', size_bytes: LARGE })
    expect(uploads[0].url).toBe('https://s3.test/bucket/uploads/big.wav')
    expect(uploads[0].body).toBeInstanceOf(File)
    expect(postCalls(fetchMock, '/files')).toHaveLength(0)
  })

  it('keeps using multipart when the backend has direct upload disabled', async () => {
    const fetchMock = mockApi({ direct: false })
    const uploads = mockXhr()
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(
      screen.getByLabelText('Upload media files'),
      makeUploadFile('big.wav', LARGE),
    )

    await waitFor(() => expect(postCalls(fetchMock, '/files')).toHaveLength(1))
    expect(uploads).toHaveLength(0)
  })

  it('reports a finalize validation failure without adding the file', async () => {
    mockApi({
      complete: () =>
        json({ error: { code: 'invalid_media', message: 'The file could not be read as media.' } }, 422),
    })
    mockXhr()
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(
      screen.getByLabelText('Upload media files'),
      makeUploadFile('big.wav', LARGE),
    )

    expect(
      await screen.findByText(/big.wav: The file could not be read as media./),
    ).toBeInTheDocument()
  })

  it('reports a storage upload failure and does not finalize', async () => {
    const fetchMock = mockApi()
    mockXhr('fail')
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(
      screen.getByLabelText('Upload media files'),
      makeUploadFile('big.wav', LARGE),
    )

    expect(await screen.findByText(/big.wav: .*could not be uploaded/)).toBeInTheDocument()
    expect(postCalls(fetchMock, '/complete')).toHaveLength(0)
  })

  it('continues past a failed file in a mixed batch', async () => {
    let attempts = 0
    const fetchMock = mockApi({
      complete: () => {
        attempts += 1
        return attempts === 1
          ? json({ error: { code: 'invalid_media', message: 'Not media.' } }, 422)
          : json(makeFile({ display_name: 'second.wav' }), 201)
      },
    })
    mockXhr()
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(screen.getByLabelText('Upload media files'), [
      makeUploadFile('first.wav', LARGE),
      makeUploadFile('second.wav', LARGE),
      makeUploadFile('small.wav', SMALL),
    ])

    expect(await screen.findByText(/first.wav: Not media./)).toBeInTheDocument()
    expect(postCalls(fetchMock, '/complete')).toHaveLength(2)
    expect(postCalls(fetchMock, '/files')).toHaveLength(1)
  })

  it('shows uploaded bytes while a direct upload runs', async () => {
    mockApi()
    const uploads: FakeUpload[] = []
    class SlowXhr {
      status = 0
      upload = { onprogress: (_event: { loaded: number }) => {} }
      onload: (() => void) | null = null
      onerror: (() => void) | null = null
      onabort: (() => void) | null = null
      private url = ''
      open(_method: string, url: string) {
        this.url = url
      }
      setRequestHeader() {}
      send(body: unknown) {
        uploads.push({ url: this.url, body, progress: (loaded) => this.upload.onprogress({ loaded }) })
      }
    }
    vi.stubGlobal('XMLHttpRequest', SlowXhr)
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(
      screen.getByLabelText('Upload media files'),
      makeUploadFile('big.wav', LARGE),
    )
    await waitFor(() => expect(uploads).toHaveLength(1))
    uploads[0].progress(2048)

    const panel = await screen.findByTestId('upload-progress')
    await waitFor(() => expect(panel).toHaveTextContent('2.0 KB of 4.0 KB (50%)'))
  })
})
