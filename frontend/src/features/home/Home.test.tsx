import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  FORMATS,
  completedConversion,
  makeConversion,
  makeFile,
  renderHome,
} from '../../test/renderHome'

const CONVERSIONS_URL = '/api/v1/conversions'

type RouteHandler = (url: string, init?: RequestInit) => Response | Promise<Response>

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function mockApi(handlers: {
  formats?: unknown
  post?: RouteHandler
  cancel?: RouteHandler
  get?: RouteHandler
}) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.endsWith('/formats')) return json(handlers.formats ?? FORMATS)
    if (init?.method === 'POST' && url.endsWith(CONVERSIONS_URL)) {
      return handlers.post ? handlers.post(url, init) : json(makeConversion(), 202)
    }
    if (init?.method === 'POST' && url.endsWith('/cancel')) {
      return handlers.cancel
        ? handlers.cancel(url, init)
        : json(makeConversion({ status: 'cancelled', can_cancel: false }))
    }
    if (url.endsWith('/download')) {
      return new Response(new Blob(['audio']), { status: 200 })
    }
    return handlers.get ? handlers.get(url, init) : json(makeConversion())
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function selectFile(name: string, size?: number) {
  const input = screen.getByLabelText('Select a file')
  await userEvent.upload(input, makeFile(name, size))
}

function dropFile(name: string, size?: number) {
  fireEvent.drop(screen.getByTestId('drop-zone'), {
    dataTransfer: { files: [makeFile(name, size)] },
  })
}

// mirrors the real registry, where a video input has enough targets to need search and tabs
function wideFormats() {
  const extra = ['mkv', 'mov', 'avi', 'm4v', 'wav', 'aac', 'opus'].map((name) => ({
    name,
    label: name.toUpperCase(),
    media_type: ['wav', 'aac', 'opus'].includes(name) ? ('audio' as const) : ('video' as const),
    extension: name,
    content_type: 'application/octet-stream',
  }))
  return {
    ...FORMATS,
    inputs: FORMATS.inputs.map((input) =>
      input.name === 'mp4'
        ? {
            ...input,
            targets: ['webm', 'mkv', 'mov', 'avi', 'm4v', 'mp3', 'wav', 'aac', 'opus'],
          }
        : input,
    ),
    outputs: [...FORMATS.outputs, ...extra],
  }
}

async function openFormats() {
  await userEvent.click(screen.getByRole('button', { name: /convert to|choose a format/i }))
  return screen.getByRole('listbox', { name: 'Output formats' })
}

async function targetNames() {
  return within(await openFormats())
    .getAllByRole('option')
    .map((option) => option.textContent)
}

describe('Home', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the drop zone once formats have loaded', async () => {
    mockApi({})
    renderHome()

    expect(await screen.findByText('Drag & drop a file here')).toBeInTheDocument()
    expect(
      screen.getByRole('heading', { name: 'Convert. Organize. Anywhere.' }),
    ).toBeInTheDocument()
    expect(screen.getByText(/deleted after 1 hour/)).toBeInTheDocument()
  })

  it('reports the detected format and size for a selected file', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    await selectFile('tone.wav', 512)

    expect(screen.getByText('tone.wav')).toBeInTheDocument()
    expect(screen.getByText('Audio · WAV · 512 B')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Convert now' })).toBeEnabled()
  })

  it('offers only the output formats allowed for the input', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    await selectFile('tone.wav')

    expect(await targetNames()).toEqual(['mp3MP3', 'flacFLAC'])
  })

  it('offers video targets for a video input', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    await selectFile('clip.mp4')

    expect(await targetNames()).toEqual(['mp3MP3', 'webmWebM (VP9 / Opus)'])
  })

  it('offers image targets for an image input', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    await selectFile('photo.png')

    expect(await targetNames()).toEqual(['jpgJPEG', 'webpWebP'])
  })

  it('matches the longest known extension for a compound archive name', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    await selectFile('backup.tar.gz')

    expect(screen.getByText(/Archive · TAR\.GZ/)).toBeInTheDocument()
    expect(await targetNames()).toEqual(['zipZIP'])
  })

  it('shows the detected source and the chosen target', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    await selectFile('tone.wav', 512)

    expect(screen.getByText('tone.wav')).toBeInTheDocument()
    expect(screen.getByText('Audio · WAV · 512 B')).toBeInTheDocument()
    expect(screen.getByText('Convert to')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /convert to.*mp3/i })).toBeInTheDocument()
  })

  it('searches and filters the target dropdown by category', async () => {
    mockApi({ formats: wideFormats() })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('clip.mp4')
    await openFormats()

    const tabs = screen.getByRole('group', { name: 'Format categories' })
    await userEvent.click(within(tabs).getByRole('button', { name: 'Audio' }))
    expect(
      within(screen.getByRole('listbox', { name: 'Output formats' }))
        .getAllByRole('option')
        .map((option) => option.textContent),
    ).toEqual(['mp3MP3', 'wavWAV', 'aacAAC', 'opusOPUS'])

    // search covers the format name and its label, so WebM (VP9 / Opus) matches too
    await userEvent.type(screen.getByLabelText('Search output formats'), 'op')
    expect(
      within(screen.getByRole('listbox', { name: 'Output formats' }))
        .getAllByRole('option')
        .map((option) => option.textContent),
    ).toEqual(['webmWebM (VP9 / Opus)', 'opusOPUS'])
  })

  it('picks a target from the dropdown and closes it', async () => {
    mockApi({ formats: wideFormats() })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('clip.mp4')
    const listbox = await openFormats()

    await userEvent.click(within(listbox).getByRole('option', { name: /^mkv/i }))

    expect(screen.queryByRole('listbox', { name: 'Output formats' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /convert to.*mkv/i })).toBeInTheDocument()
  })

  it('closes the target dropdown on Escape', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')
    await openFormats()

    await userEvent.keyboard('{Escape}')

    expect(screen.queryByRole('listbox', { name: 'Output formats' })).not.toBeInTheDocument()
  })

  it('prepares a catalog pair and preselects it when a matching file arrives', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    await userEvent.click(screen.getByRole('button', { name: /^png/i }))
    await userEvent.click(screen.getByRole('button', { name: 'webp' }))

    expect(screen.getByRole('status')).toHaveTextContent('Ready for PNG → webp')

    await selectFile('photo.png')

    const listbox = await openFormats()
    expect(within(listbox).getByRole('option', { name: /^webp/i })).toHaveAttribute(
      'aria-selected',
      'true',
    )
  })

  it('browses the catalog without a file and never starts a conversion from it', async () => {
    const fetchMock = mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    await userEvent.click(screen.getByRole('button', { name: /^docx/i }))
    await userEvent.click(screen.getByRole('button', { name: 'pdf' }))

    expect(screen.getByRole('button', { name: 'Convert now' })).toBeDisabled()
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(0)
  })

  it('returns to the drop zone after converting another file', async () => {
    mockApi({ get: () => json(completedConversion()) })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))
    await screen.findByRole('button', { name: 'Download tone.mp3' })

    await userEvent.click(screen.getByRole('button', { name: 'Convert another file' }))

    expect(await screen.findByText('Drag & drop a file here')).toBeInTheDocument()
    expect(screen.queryByText('tone.wav')).not.toBeInTheDocument()
  })

  it('rejects an unsupported file type before uploading', async () => {
    const fetchMock = mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    dropFile('installer.exe')

    expect(await screen.findByRole('alert')).toHaveTextContent('cannot convert exe files yet')
    expect(screen.getByRole('button', { name: 'Convert now' })).toBeDisabled()
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(0)
  })

  it('accepts a dragged and dropped file', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    dropFile('tone.wav', 512)

    expect(await screen.findByText('tone.wav')).toBeInTheDocument()
    expect(screen.getByText('Audio · WAV · 512 B')).toBeInTheDocument()
  })

  it('rejects a file over the size limit before uploading', async () => {
    const fetchMock = mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')

    await selectFile('tone.wav', 5000)

    expect(await screen.findByRole('alert')).toHaveTextContent('The limit is 1.0 KB')
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(0)
  })

  it('shows the uploading state and then the converting state', async () => {
    let releasePost: (value: Response) => void = () => {}
    mockApi({
      post: () => new Promise<Response>((resolve) => (releasePost = resolve)),
      get: () => json(makeConversion({ status: 'processing' })),
    })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))

    expect(await screen.findByRole('button', { name: 'Uploading…' })).toBeDisabled()

    releasePost(json(makeConversion(), 202))

    expect(await screen.findByRole('status')).toHaveTextContent('Converting…')
  })

  it('shows queued, retry, stage, and percentage progress', async () => {
    mockApi({
      get: () =>
        json(
          makeConversion({
            status: 'processing',
            progress_stage: 'probing',
            progress_percent: 42.4,
            attempt_count: 2,
          }),
        ),
    })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Inspecting media… · 42%')
    expect(screen.getByLabelText('42% complete')).toBeInTheDocument()
  })

  it('shows a scheduled retry while continuing to poll', async () => {
    mockApi({
      get: () => json(makeConversion({ status: 'pending', progress_stage: 'retrying' })),
    })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Retry scheduled…')
  })

  it('confirms cancellation and shows the cancelled result', async () => {
    const fetchMock = mockApi({
      get: () => json(makeConversion({ status: 'processing', progress_stage: 'converting' })),
    })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel conversion' }))

    expect(window.confirm).toHaveBeenCalled()
    expect(await screen.findByText(/Conversion cancelled/)).toBeInTheDocument()
    expect(
      fetchMock.mock.calls.filter(
        ([url, init]) => init?.method === 'POST' && String(url).endsWith('/cancel'),
      ),
    ).toHaveLength(1)
  })

  it('does not submit twice while a conversion is running', async () => {
    const fetchMock = mockApi({ get: () => json(makeConversion({ status: 'processing' })) })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')

    const convert = screen.getByRole('button', { name: 'Convert now' })
    await userEvent.click(convert)
    await screen.findByRole('status')

    expect(screen.queryByRole('button', { name: 'Convert now' })).not.toBeInTheDocument()
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1)
  })

  it('shows the download button when the conversion completes', async () => {
    mockApi({ get: () => json(completedConversion()) })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))

    expect(await screen.findByRole('button', { name: 'Download tone.mp3' })).toBeEnabled()
    expect(screen.getByRole('status')).toHaveTextContent('Converted to MP3 · 4.0 KB')
  })

  it('downloads through an object URL and revokes it afterwards', async () => {
    const createObjectURL = vi.fn(() => 'blob:mediaflow/test')
    const revokeObjectURL = vi.fn()
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL, revokeObjectURL }))
    mockApi({ get: () => json(completedConversion()) })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))

    await userEvent.click(await screen.findByRole('button', { name: 'Download tone.mp3' }))

    await waitFor(() => expect(createObjectURL).toHaveBeenCalledTimes(1))
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:mediaflow/test')
  })

  it('navigates straight to the download URL for a large output instead of buffering it', async () => {
    const createObjectURL = vi.fn(() => 'blob:mediaflow/test')
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() }))
    const clicks: string[] = []
    const originalClick = HTMLAnchorElement.prototype.click
    HTMLAnchorElement.prototype.click = function () {
      clicks.push(this.href)
    }
    const large = completedConversion()
    large.output = { ...large.output!, size_bytes: 64 * 1024 }
    const fetchMock = mockApi({ get: () => json(large) })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))

    await userEvent.click(await screen.findByRole('button', { name: 'Download tone.mp3' }))

    HTMLAnchorElement.prototype.click = originalClick
    expect(createObjectURL).not.toHaveBeenCalled()
    expect(clicks[0]).toContain('/api/v1/conversions/')
    expect(
      fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/download')),
    ).toHaveLength(0)
  })

  it('shows the backend message when the conversion fails', async () => {
    mockApi({
      get: () =>
        json(
          makeConversion({
            status: 'failed',
            error_message: 'The file could not be converted to MP3.',
            completed_at: '2026-08-03T12:00:02Z',
          }),
        ),
    })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The file could not be converted to MP3.',
    )
    expect(screen.queryByRole('button', { name: /Download/ })).not.toBeInTheDocument()
  })

  it('shows a backend validation error without starting a job', async () => {
    mockApi({
      post: () =>
        json({ error: { code: 'unsupported_conversion_pair', message: 'Not supported.' } }, 422),
    })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Not supported.')
    expect(screen.getByRole('button', { name: 'Convert now' })).toBeEnabled()
  })

  it('resets back to the drop zone after a completed conversion', async () => {
    mockApi({ get: () => json(completedConversion()) })
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Convert now' }))
    await screen.findByRole('button', { name: 'Download tone.mp3' })

    await userEvent.click(screen.getByRole('button', { name: 'Convert another file' }))

    expect(screen.getByText('Drag & drop a file here')).toBeInTheDocument()
    expect(screen.queryByText('tone.wav')).not.toBeInTheDocument()
  })

  it('lets the user pick a different file before converting', async () => {
    mockApi({})
    renderHome()
    await screen.findByText('Drag & drop a file here')
    await selectFile('tone.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Choose another file' }))

    expect(screen.getByText('Drag & drop a file here')).toBeInTheDocument()
  })

  it('reports when the backend is unreachable', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new TypeError('failed to fetch'))),
    )
    renderHome()

    expect(await screen.findByText('MediaFlow is unavailable')).toBeInTheDocument()
  })
})
