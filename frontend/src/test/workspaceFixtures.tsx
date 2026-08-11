import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'

import { TemporaryWorkspace } from '../features/workspace/TemporaryWorkspace'
import type { WorkspaceKind } from '../features/workspace/hooks'
import type { WorkspaceDetail, WorkspaceFile, WorkspaceFolder, WorkspaceJob } from '../lib/types'

export const WORKSPACE_ID = 'ws-1'

export function makeFolder(overrides: Partial<WorkspaceFolder> = {}): WorkspaceFolder {
  return {
    id: 'folder-1',
    name: 'Raw',
    parent_id: null,
    created_at: '2026-08-03T12:00:00Z',
    ...overrides,
  }
}

export function makeFile(overrides: Partial<WorkspaceFile> = {}): WorkspaceFile {
  const id = overrides.id ?? 'file-1'
  return {
    id,
    display_name: 'tone.wav',
    original_name: 'tone.wav',
    folder_id: null,
    kind: 'source',
    media_type: 'audio',
    format: 'wav',
    size_bytes: 2048,
    created_at: '2026-08-03T12:00:00Z',
    download_url: `/api/v1/workspaces/temporary/${WORKSPACE_ID}/files/${id}/download`,
    ...overrides,
  }
}

export function makeJob(overrides: Partial<WorkspaceJob> = {}): WorkspaceJob {
  return {
    id: 'job-1',
    status: 'processing',
    target_format: 'mp3',
    source_file_id: 'file-1',
    output_file_id: null,
    error_message: null,
    progress_percent: null,
    progress_stage: 'converting',
    attempt_count: 1,
    queued_at: '2026-08-03T12:00:00Z',
    can_cancel: true,
    created_at: '2026-08-03T12:00:00Z',
    started_at: '2026-08-03T12:00:01Z',
    completed_at: null,
    ...overrides,
  }
}

export function makeWorkspace(overrides: Partial<WorkspaceDetail> = {}): WorkspaceDetail {
  const files = overrides.files ?? []
  return {
    id: WORKSPACE_ID,
    name: 'Holiday clips',
    expires_at: new Date(Date.now() + 3_600_000).toISOString(),
    created_at: '2026-08-03T12:00:00Z',
    updated_at: '2026-08-03T12:00:00Z',
    file_count: files.length,
    usage: {
      file_count: files.length,
      total_bytes: files.reduce((total, file) => total + file.size_bytes, 0),
    },
    limits: {
      max_files_per_workspace: 100,
      max_files_per_upload: 20,
      max_upload_bytes: 1024 * 1024,
      max_workspace_bytes: 10 * 1024 * 1024,
    },
    folders: [],
    jobs: [],
    download_url: `/api/v1/workspaces/temporary/${WORKSPACE_ID}/download`,
    ...overrides,
    files,
  }
}

export function renderWorkspace(kind: WorkspaceKind = 'temporary') {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TemporaryWorkspace workspaceId={WORKSPACE_ID} kind={kind} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}
