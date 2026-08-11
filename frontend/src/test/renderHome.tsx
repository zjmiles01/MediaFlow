import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'

import { Home } from '../features/home/Home'
import type { Conversion, FormatsResponse } from '../lib/types'

export const FORMATS: FormatsResponse = {
  inputs: [
    {
      name: 'wav',
      label: 'WAV',
      media_type: 'audio',
      extensions: ['.wav'],
      targets: ['mp3', 'flac'],
    },
    {
      name: 'mp4',
      label: 'MP4',
      media_type: 'video',
      extensions: ['.mp4'],
      targets: ['webm', 'mp3'],
    },
    {
      name: 'png',
      label: 'PNG',
      media_type: 'image',
      extensions: ['.png'],
      targets: ['jpg', 'webp'],
    },
    {
      name: 'docx',
      label: 'DOCX',
      media_type: 'document',
      extensions: ['.docx'],
      targets: ['pdf', 'md'],
    },
    {
      name: 'gz',
      label: 'GZ',
      media_type: 'archive',
      extensions: ['.gz'],
      targets: ['zip'],
    },
    {
      name: 'targz',
      label: 'TAR.GZ',
      media_type: 'archive',
      extensions: ['.tar.gz', '.tgz'],
      targets: ['zip'],
    },
  ],
  outputs: [
    { name: 'mp3', label: 'MP3', media_type: 'audio', extension: 'mp3', content_type: 'audio/mpeg' },
    {
      name: 'flac',
      label: 'FLAC',
      media_type: 'audio',
      extension: 'flac',
      content_type: 'audio/flac',
    },
    {
      name: 'webm',
      label: 'WebM (VP9 / Opus)',
      media_type: 'video',
      extension: 'webm',
      content_type: 'video/webm',
    },
    { name: 'jpg', label: 'JPEG', media_type: 'image', extension: 'jpg', content_type: 'image/jpeg' },
    {
      name: 'webp',
      label: 'WebP',
      media_type: 'image',
      extension: 'webp',
      content_type: 'image/webp',
    },
    {
      name: 'pdf',
      label: 'PDF',
      media_type: 'document',
      extension: 'pdf',
      content_type: 'application/pdf',
    },
    {
      name: 'md',
      label: 'Markdown',
      media_type: 'document',
      extension: 'md',
      content_type: 'text/markdown',
    },
    {
      name: 'zip',
      label: 'ZIP',
      media_type: 'archive',
      extension: 'zip',
      content_type: 'application/zip',
    },
  ],
  limits: {
    max_upload_bytes: 1024,
    conversion_timeout_seconds: 600,
    quick_workspace_ttl_minutes: 60,
  },
  uploads: {
    direct_upload_enabled: false,
    direct_upload_threshold_bytes: 512,
    direct_download_threshold_bytes: 8192,
    max_upload_bytes: 1024,
  },
}

export function directUploadFormats(): FormatsResponse {
  return {
    ...FORMATS,
    uploads: { ...FORMATS.uploads, direct_upload_enabled: true },
  }
}

export function makeConversion(overrides: Partial<Conversion> = {}): Conversion {
  return {
    id: 'f9d5a1de-0000-4000-8000-000000000001',
    status: 'pending',
    target_format: 'mp3',
    source: { filename: 'tone.wav', format: 'wav', media_type: 'audio', size_bytes: 120 },
    output: null,
    download_url: null,
    error_message: null,
    progress_percent: null,
    progress_stage: 'queued',
    attempt_count: 0,
    queued_at: '2026-08-03T12:00:00Z',
    can_cancel: true,
    expires_at: null,
    created_at: '2026-08-03T12:00:00Z',
    started_at: null,
    completed_at: null,
    ...overrides,
  }
}

export function completedConversion(): Conversion {
  return makeConversion({
    status: 'completed',
    output: { filename: 'tone.mp3', format: 'mp3', media_type: 'audio', size_bytes: 4096 },
    download_url: '/api/v1/conversions/f9d5a1de-0000-4000-8000-000000000001/download',
    started_at: '2026-08-03T12:00:01Z',
    completed_at: '2026-08-03T12:00:02Z',
  })
}

export function makeFile(name: string, size = 120): File {
  const file = new File(['x'], name, { type: 'application/octet-stream' })
  Object.defineProperty(file, 'size', { value: size })
  return file
}

function wrap(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return (
    <QueryClientProvider client={client}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>
  )
}

export function renderHome() {
  return render(wrap(<Home />))
}
