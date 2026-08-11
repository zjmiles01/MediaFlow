import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { FORMATS, makeFile as makeUploadFile } from '../../test/renderHome'
import {
  WORKSPACE_ID,
  makeFile,
  makeFolder,
  makeJob,
  makeWorkspace,
  renderWorkspace,
} from '../../test/workspaceFixtures'

type Handlers = {
  detail?: () => Response
  post?: (url: string, init?: RequestInit) => Response | Promise<Response>
  patch?: (url: string) => Response
  del?: (url: string) => Response
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function mockApi(handlers: Handlers = {}) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method ?? 'GET'
    if (url.endsWith('/formats')) return json(FORMATS)
    if (url.endsWith('/download')) return new Response(new Blob(['zip']), { status: 200 })
    if (method === 'POST') return handlers.post ? handlers.post(url, init) : json({}, 201)
    if (method === 'PATCH') return handlers.patch ? handlers.patch(url) : json({})
    if (method === 'DELETE') return handlers.del ? handlers.del(url) : new Response(null, { status: 204 })
    return handlers.detail ? handlers.detail() : json(makeWorkspace())
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const deleteCalls = (mock: ReturnType<typeof mockApi>, fragment: string) =>
  mock.mock.calls.filter(
    ([url, init]) => init?.method === 'DELETE' && String(url).includes(fragment),
  )

const postCalls = (mock: ReturnType<typeof mockApi>, fragment: string) =>
  mock.mock.calls.filter(
    ([url, init]) => init?.method === 'POST' && String(url).includes(fragment),
  )

describe('TemporaryWorkspace', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the workspace name, expiry and empty state', async () => {
    mockApi()
    renderWorkspace()

    expect(await screen.findByRole('heading', { name: 'Holiday clips' })).toBeInTheDocument()
    expect(screen.getByText(/hour left/)).toBeInTheDocument()
    expect(screen.getByText(/No files here yet/)).toBeInTheDocument()
  })

  it('lists files with size and format', async () => {
    mockApi({ detail: () => json(makeWorkspace({ files: [makeFile()] })) })
    renderWorkspace()

    expect(await screen.findByText('tone.wav')).toBeInTheDocument()
    expect(screen.getByText(/WAV · 2.0 KB/)).toBeInTheDocument()
    expect(screen.getByText('Source file')).toBeInTheDocument()
  })

  it('warns that a temporary workspace is not saved', async () => {
    mockApi()
    renderWorkspace()

    expect(await screen.findByText(/not saved/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save it to an account' })).toBeInTheDocument()
  })

  it('does not warn about expiry inside a persistent workspace', async () => {
    mockApi()
    renderWorkspace('persistent')

    await screen.findByRole('heading', { name: 'Holiday clips' })
    expect(screen.queryByText(/not saved/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save this workspace' })).not.toBeInTheDocument()
  })

  it('opens a folder from the file list and shows the path', async () => {
    const folder = makeFolder()
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            folders: [folder],
            files: [makeFile({ id: 'in-folder', display_name: 'inside.wav', folder_id: folder.id })],
          }),
        ),
    })
    renderWorkspace()

    await userEvent.click(await screen.findByRole('button', { name: 'Open folder Raw' }))

    expect(await screen.findByText('inside.wav')).toBeInTheDocument()
    const path = screen.getByRole('navigation', { name: 'Folder path' })
    expect(within(path).getByRole('button', { name: 'Raw' })).toBeInTheDocument()

    await userEvent.click(within(path).getByRole('button', { name: 'All files' }))
    expect(screen.queryByText('inside.wav')).not.toBeInTheDocument()
  })

  it('uploads several files at once', async () => {
    const fetchMock = mockApi({
      post: () => json({ files: [makeFile()], rejected: [] }, 201),
    })
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(screen.getByLabelText('Upload media files'), [
      makeUploadFile('one.wav'),
      makeUploadFile('two.wav'),
    ])

    await waitFor(() => expect(postCalls(fetchMock, '/files')).toHaveLength(1))
    const body = postCalls(fetchMock, '/files')[0][1]?.body as FormData
    expect(body.getAll('files')).toHaveLength(2)
  })

  it('accepts dropped files', async () => {
    const fetchMock = mockApi({ post: () => json({ files: [], rejected: [] }, 201) })
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    fireEvent.drop(screen.getByTestId('workspace-drop-zone'), {
      dataTransfer: { files: [makeUploadFile('clip.mp4')] },
    })

    await waitFor(() => expect(postCalls(fetchMock, '/files')).toHaveLength(1))
  })

  it('reports files the backend rejected', async () => {
    mockApi({
      post: () =>
        json(
          {
            files: [],
            rejected: [
              { filename: 'notes.txt', code: 'probe_failed', message: 'Not a media file.' },
            ],
          },
          201,
        ),
    })
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(screen.getByLabelText('Upload media files'), makeUploadFile('notes.txt'))

    expect(await screen.findByText(/notes.txt: Not a media file./)).toBeInTheDocument()
  })

  it('surfaces a failed upload', async () => {
    mockApi({
      post: () =>
        json({ error: { code: 'workspace_storage_limit', message: 'No room left.' } }, 413),
    })
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.upload(screen.getByLabelText('Upload media files'), makeUploadFile('big.wav'))

    expect(await screen.findByRole('alert')).toHaveTextContent('No room left.')
  })

  it('creates a folder', async () => {
    const fetchMock = mockApi()
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.type(screen.getByLabelText('New folder name'), 'Raw')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))

    await waitFor(() => expect(postCalls(fetchMock, '/folders')).toHaveLength(1))
    expect(JSON.parse(String(postCalls(fetchMock, '/folders')[0][1]?.body))).toEqual({
      name: 'Raw',
      parent_id: null,
    })
  })

  it('navigating a folder filters the file list', async () => {
    const folder = makeFolder()
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            folders: [folder],
            files: [
              makeFile({ id: 'root-file', display_name: 'root.wav' }),
              makeFile({ id: 'in-folder', display_name: 'inside.wav', folder_id: folder.id }),
            ],
          }),
        ),
    })
    renderWorkspace()
    await screen.findByText('root.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Raw' }))

    expect(screen.getByText('inside.wav')).toBeInTheDocument()
    expect(screen.queryByText('root.wav')).not.toBeInTheDocument()
  })

  it('offers only formats supported by every selected file', async () => {
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [
              makeFile({ id: 'a', display_name: 'tone.wav', format: 'wav' }),
              makeFile({ id: 'b', display_name: 'clip.mp4', format: 'mp4', media_type: 'video' }),
            ],
          }),
        ),
    })
    renderWorkspace()
    await screen.findByText('tone.wav')

    await userEvent.click(screen.getByRole('checkbox', { name: 'Select tone.wav' }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select clip.mp4' }))

    const picker = screen.getByLabelText(/Convert 2 selected files to/)
    expect(within(picker).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Choose a format',
      'MP3',
    ])
  })

  it('offers no shared target when the selected files have nothing in common', async () => {
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [
              makeFile({ id: 'a', display_name: 'tone.wav' }),
              makeFile({ id: 'b', display_name: 'shot.png', format: 'png', media_type: 'image' }),
            ],
          }),
        ),
    })
    renderWorkspace()
    await screen.findByText('tone.wav')

    await userEvent.click(screen.getByRole('checkbox', { name: 'Select tone.wav' }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select shot.png' }))

    const picker = screen.getByLabelText(/Convert 2 selected files to/)
    expect(within(picker).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Choose a format',
    ])
    expect(picker).toBeDisabled()
  })

  it('groups the shared targets by category', async () => {
    mockApi({
      detail: () => json(makeWorkspace({ files: [makeFile({ display_name: 'clip.mp4', format: 'mp4', media_type: 'video' })] })),
    })
    renderWorkspace()
    await screen.findByText('clip.mp4')

    await userEvent.click(screen.getByRole('checkbox', { name: 'Select clip.mp4' }))

    const picker = screen.getByLabelText(/Convert 1 selected file to/)
    expect(
      within(picker)
        .getAllByRole('group')
        .map((group) => group.getAttribute('label')),
    ).toEqual(['Video', 'Audio'])
  })

  it('selects every eligible source file in the current view', async () => {
    const fetchMock = mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [
              makeFile({ id: 'a', display_name: 'one.wav' }),
              makeFile({ id: 'b', display_name: 'two.wav' }),
            ],
          }),
        ),
      post: () => json({ jobs: [makeJob()] }, 202),
    })
    renderWorkspace()
    await screen.findByText('one.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Select all' }))

    expect(screen.getByLabelText(/Convert 2 selected files to/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Select one.wav' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Select two.wav' })).toBeChecked()

    await userEvent.selectOptions(screen.getByLabelText(/Convert 2 selected files to/), 'mp3')
    await userEvent.click(screen.getByRole('button', { name: 'Convert selected' }))

    await waitFor(() => expect(postCalls(fetchMock, '/conversions')).toHaveLength(1))
    const body = JSON.parse(String(postCalls(fetchMock, '/conversions')[0][1]?.body))
    expect(body.items.map((item: { file_id: string }) => item.file_id).sort()).toEqual(['a', 'b'])
  })

  it('never selects converted outputs or files with no conversion targets', async () => {
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [
              makeFile({ id: 'a', display_name: 'one.wav' }),
              makeFile({ id: 'b', display_name: 'one.mp3', kind: 'output', format: 'mp3' }),
              makeFile({ id: 'c', display_name: 'odd.aiff', format: 'aiff' }),
            ],
          }),
        ),
    })
    renderWorkspace()
    await screen.findByText('one.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Select all' }))

    expect(screen.getByLabelText(/Convert 1 selected file to/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Select one.wav' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Select odd.aiff' })).not.toBeChecked()
    expect(screen.queryByRole('checkbox', { name: 'Select one.mp3' })).not.toBeInTheDocument()
  })

  it('only selects files in the folder being viewed', async () => {
    const folder = makeFolder()
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            folders: [folder],
            files: [
              makeFile({ id: 'root', display_name: 'root.wav' }),
              makeFile({ id: 'nested', display_name: 'inside.wav', folder_id: folder.id }),
            ],
          }),
        ),
    })
    renderWorkspace()
    await screen.findByText('root.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Open folder Raw' }))
    await screen.findByText('inside.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Select all' }))

    expect(screen.getByLabelText(/Convert 1 selected file to/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Select inside.wav' })).toBeChecked()
  })

  it('clears the selection with deselect all', async () => {
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [
              makeFile({ id: 'a', display_name: 'one.wav' }),
              makeFile({ id: 'b', display_name: 'two.wav' }),
            ],
          }),
        ),
    })
    renderWorkspace()
    await screen.findByText('one.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Select all' }))

    await userEvent.click(screen.getByRole('button', { name: 'Deselect all' }))

    expect(screen.getByLabelText(/Convert 0 selected files to/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Select one.wav' })).not.toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Select two.wav' })).not.toBeChecked()
  })

  it('disables each selection action when it would do nothing', async () => {
    mockApi({ detail: () => json(makeWorkspace({ files: [makeFile({ display_name: 'one.wav' })] })) })
    renderWorkspace()
    await screen.findByText('one.wav')

    expect(screen.getByRole('button', { name: 'Select all' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Deselect all' })).toBeDisabled()

    await userEvent.click(screen.getByRole('button', { name: 'Select all' }))

    expect(screen.getByRole('button', { name: 'Select all' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Deselect all' })).toBeEnabled()
  })

  it('disables select all when the view holds no eligible files', async () => {
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [makeFile({ id: 'b', display_name: 'one.mp3', kind: 'output', format: 'mp3' })],
          }),
        ),
    })
    renderWorkspace()
    await screen.findByText('one.mp3')

    expect(screen.getByRole('button', { name: 'Select all' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Deselect all' })).toBeDisabled()
  })

  it('deletes every selected file after one batch confirmation', async () => {
    const fetchMock = mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [
              makeFile({ id: 'a', display_name: 'one.wav' }),
              makeFile({ id: 'b', display_name: 'two.wav' }),
            ],
          }),
        ),
    })
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderWorkspace()
    await screen.findByText('one.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Select all' }))

    await userEvent.click(screen.getByRole('button', { name: 'Delete selected' }))

    await waitFor(() => expect(deleteCalls(fetchMock, '/files/')).toHaveLength(2))
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(confirm.mock.calls[0][0]).toMatch(/Delete 2 selected files\?/)
    expect(deleteCalls(fetchMock, '/files/').map(([url]) => String(url))).toEqual([
      expect.stringContaining('/files/a?cascade=true'),
      expect.stringContaining('/files/b?cascade=true'),
    ])
    await waitFor(() =>
      expect(screen.getByLabelText(/Convert 0 selected files to/)).toBeInTheDocument(),
    )
  })

  it('deletes nothing when the batch confirmation is dismissed', async () => {
    const fetchMock = mockApi({
      detail: () => json(makeWorkspace({ files: [makeFile({ display_name: 'one.wav' })] })),
    })
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    renderWorkspace()
    await screen.findByText('one.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Select all' }))

    await userEvent.click(screen.getByRole('button', { name: 'Delete selected' }))

    expect(deleteCalls(fetchMock, '/files/')).toHaveLength(0)
    expect(screen.getByLabelText(/Convert 1 selected file to/)).toBeInTheDocument()
  })

  it('keeps failed files selected and reports a partial deletion failure', async () => {
    const fetchMock = mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [
              makeFile({ id: 'a', display_name: 'one.wav' }),
              makeFile({ id: 'b', display_name: 'two.wav' }),
            ],
          }),
        ),
      del: (url: string) =>
        url.includes('/files/b')
          ? json({ error: { code: 'storage_deletion_failed', message: 'Storage is unavailable.' } }, 503)
          : new Response(null, { status: 204 }),
    })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderWorkspace()
    await screen.findByText('one.wav')
    await userEvent.click(screen.getByRole('button', { name: 'Select all' }))

    await userEvent.click(screen.getByRole('button', { name: 'Delete selected' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      '1 of 2 files could not be deleted. Storage is unavailable.',
    )
    expect(deleteCalls(fetchMock, '/files/')).toHaveLength(2)
    await waitFor(() =>
      expect(screen.getByLabelText(/Convert 1 selected file to/)).toBeInTheDocument(),
    )
    expect(screen.getByRole('checkbox', { name: 'Select two.wav' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Select one.wav' })).not.toBeChecked()
  })

  it('disables delete selected until something is selected', async () => {
    mockApi({ detail: () => json(makeWorkspace({ files: [makeFile({ display_name: 'one.wav' })] })) })
    renderWorkspace()
    await screen.findByText('one.wav')

    expect(screen.getByRole('button', { name: 'Delete selected' })).toBeDisabled()

    await userEvent.click(screen.getByRole('button', { name: 'Select all' }))

    expect(screen.getByRole('button', { name: 'Delete selected' })).toBeEnabled()
  })

  it('submits a conversion for the selected files', async () => {
    const fetchMock = mockApi({
      detail: () => json(makeWorkspace({ files: [makeFile()] })),
      post: () => json({ jobs: [makeJob()] }, 202),
    })
    renderWorkspace()
    await screen.findByText('tone.wav')

    await userEvent.click(screen.getByRole('checkbox', { name: 'Select tone.wav' }))
    await userEvent.selectOptions(screen.getByLabelText(/Convert 1 selected file to/), 'mp3')
    await userEvent.click(screen.getByRole('button', { name: 'Convert selected' }))

    await waitFor(() => expect(postCalls(fetchMock, '/conversions')).toHaveLength(1))
    expect(JSON.parse(String(postCalls(fetchMock, '/conversions')[0][1]?.body))).toEqual({
      items: [{ file_id: 'file-1', target_format: 'mp3' }],
    })
  })

  it('polls while a conversion is running and stops when it finishes', async () => {
    let calls = 0
    const fetchMock = mockApi({
      detail: () => {
        calls += 1
        return json(
          makeWorkspace({
            files: [makeFile()],
            jobs: [makeJob({ status: calls < 2 ? 'processing' : 'completed' })],
          }),
        )
      },
    })
    renderWorkspace()

    expect(await screen.findByText('Converting…')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByText('Source file')).toBeInTheDocument(), {
      timeout: 4000,
    })

    const detailCalls = fetchMock.mock.calls.filter(
      ([url, init]) => (init?.method ?? 'GET') === 'GET' && String(url).endsWith(WORKSPACE_ID),
    ).length
    await new Promise((resolve) => setTimeout(resolve, 2000))
    const afterCalls = fetchMock.mock.calls.filter(
      ([url, init]) => (init?.method ?? 'GET') === 'GET' && String(url).endsWith(WORKSPACE_ID),
    ).length
    expect(afterCalls).toBe(detailCalls)
  })

  it('shows the error message from a failed conversion', async () => {
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [makeFile()],
            jobs: [
              makeJob({
                status: 'failed',
                error_message: 'The conversion failed.',
                completed_at: '2026-08-03T12:00:05Z',
              }),
            ],
          }),
        ),
    })
    renderWorkspace()

    expect(await screen.findByText('The conversion failed.')).toBeInTheDocument()
  })

  it('shows progress and cancels one workspace job after confirmation', async () => {
    const fetchMock = mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [makeFile()],
            jobs: [makeJob({ progress_percent: 58, progress_stage: 'converting' })],
          }),
        ),
      post: () => json(makeJob({ status: 'cancelled', can_cancel: false })),
    })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderWorkspace()

    expect(await screen.findByText('Converting… 58%')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(window.confirm).toHaveBeenCalled()
    await waitFor(() => expect(postCalls(fetchMock, '/cancel')).toHaveLength(1))
  })

  it('shows a cancelled job without hiding unrelated completed output', async () => {
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [
              makeFile({ id: 'a', display_name: 'one.wav' }),
              makeFile({ id: 'b', display_name: 'two.wav' }),
              makeFile({ id: 'out', display_name: 'one.mp3', kind: 'output', format: 'mp3' }),
            ],
            jobs: [
              makeJob({ id: 'j1', status: 'completed', source_file_id: 'a', output_file_id: 'out' }),
              makeJob({ id: 'j2', status: 'cancelled', source_file_id: 'b', can_cancel: false }),
            ],
          }),
        ),
    })
    renderWorkspace()

    expect(await screen.findByText('Conversion cancelled')).toBeInTheDocument()
    expect(screen.getByText('Converted output')).toBeInTheDocument()
  })

  it('shows partial batch results when one job fails', async () => {
    mockApi({
      detail: () =>
        json(
          makeWorkspace({
            files: [
              makeFile({ id: 'a', display_name: 'one.wav' }),
              makeFile({ id: 'b', display_name: 'two.wav' }),
              makeFile({ id: 'out', display_name: 'one.mp3', kind: 'output', format: 'mp3' }),
            ],
            jobs: [
              makeJob({ id: 'j1', status: 'completed', source_file_id: 'a', output_file_id: 'out' }),
              makeJob({
                id: 'j2',
                status: 'failed',
                source_file_id: 'b',
                error_message: 'The conversion failed.',
              }),
            ],
          }),
        ),
    })
    renderWorkspace()

    expect(await screen.findByText('The conversion failed.')).toBeInTheDocument()
    expect(screen.getByText('Converted output')).toBeInTheDocument()
  })

  it('confirms before deleting a file', async () => {
    const fetchMock = mockApi({ detail: () => json(makeWorkspace({ files: [makeFile()] })) })
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    renderWorkspace()
    await screen.findByText('tone.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))

    expect(window.confirm).toHaveBeenCalled()
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === 'DELETE')).toHaveLength(0)
  })

  it('deletes a file once confirmed', async () => {
    const fetchMock = mockApi({ detail: () => json(makeWorkspace({ files: [makeFile()] })) })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderWorkspace()
    await screen.findByText('tone.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))

    await waitFor(() =>
      expect(
        fetchMock.mock.calls.filter(
          ([url, init]) => init?.method === 'DELETE' && String(url).includes('cascade=true'),
        ),
      ).toHaveLength(1),
    )
  })

  it('confirms before deleting a folder', async () => {
    const fetchMock = mockApi({ detail: () => json(makeWorkspace({ folders: [makeFolder()] })) })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderWorkspace()
    await screen.findByRole('button', { name: 'Raw' })

    await userEvent.click(screen.getByRole('button', { name: 'Delete Raw' }))

    await waitFor(() =>
      expect(
        fetchMock.mock.calls.filter(
          ([url, init]) => init?.method === 'DELETE' && String(url).includes('/folders/'),
        ),
      ).toHaveLength(1),
    )
  })

  it('downloads the workspace ZIP through an object URL', async () => {
    const createObjectURL = vi.fn(() => 'blob:mediaflow/zip')
    const revokeObjectURL = vi.fn()
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL, revokeObjectURL }))
    mockApi({ detail: () => json(makeWorkspace({ files: [makeFile()] })) })
    renderWorkspace()
    await screen.findByText('tone.wav')

    await userEvent.click(screen.getByRole('button', { name: 'Download ZIP' }))

    await waitFor(() => expect(createObjectURL).toHaveBeenCalledTimes(1))
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:mediaflow/zip')
  })

  it('shows an expired workspace screen', async () => {
    mockApi({
      detail: () =>
        json({ error: { code: 'workspace_expired', message: 'This workspace has expired.' } }, 410),
    })
    renderWorkspace()

    expect(await screen.findByText('This workspace has expired')).toBeInTheDocument()
  })

  it('shows a session screen when the session is gone', async () => {
    mockApi({
      detail: () =>
        json({ error: { code: 'session_expired', message: 'Your session expired.' } }, 401),
    })
    renderWorkspace()

    expect(await screen.findByText('This workspace session has ended')).toBeInTheDocument()
  })

  it('shows not found for another session workspace', async () => {
    mockApi({
      detail: () =>
        json({ error: { code: 'workspace_not_found', message: 'That workspace does not exist.' } }, 404),
    })
    renderWorkspace()

    expect(await screen.findByText('Workspace not found')).toBeInTheDocument()
  })

  it('saves a temporary workspace to the signed-in account', async () => {
    const fetchMock = mockApi({ post: () => json(makeWorkspace({ expires_at: null })) })
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.click(screen.getByRole('button', { name: 'Save this workspace' }))

    await waitFor(() => expect(postCalls(fetchMock, '/claim')).toHaveLength(1))
  })

  it('preserves a pending claim when sign-in is required', async () => {
    mockApi({
      post: () =>
        json({ error: { code: 'authentication_required', message: 'Sign in.' } }, 401),
    })
    renderWorkspace()
    await screen.findByRole('heading', { name: 'Holiday clips' })

    await userEvent.click(screen.getByRole('button', { name: 'Save this workspace' }))

    await waitFor(() =>
      expect(sessionStorage.getItem('mediaflow_claim_workspace')).toBe(WORKSPACE_ID),
    )
  })

  it('reuses the workspace UI without expiration for persistent workspaces', async () => {
    const fetchMock = mockApi({ detail: () => json(makeWorkspace({ expires_at: null })) })
    renderWorkspace('persistent')

    expect(await screen.findByText(/Saved workspace/)).toBeInTheDocument()
    expect(screen.queryByText(/hour left/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save this workspace' })).not.toBeInTheDocument()
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).endsWith(`/api/v1/workspaces/${WORKSPACE_ID}`)),
    ).toBe(true)
  })
})
