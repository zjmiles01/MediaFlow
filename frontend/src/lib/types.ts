export type MediaCategory =
  | 'video'
  | 'audio'
  | 'image'
  | 'document'
  | 'spreadsheet'
  | 'presentation'
  | 'archive'
  | 'other'

export type ConversionStatus = 'pending' | 'processing' | 'completed' | 'failed' | 'cancelled'

export type InputFormat = {
  name: string
  label: string
  media_type: MediaCategory
  extensions: string[]
  targets: string[]
}

export type OutputFormat = {
  name: string
  label: string
  media_type: MediaCategory
  extension: string
  content_type: string
}

export type ConversionLimits = {
  max_upload_bytes: number
  conversion_timeout_seconds: number
  quick_workspace_ttl_minutes: number
}

export type UploadCapabilities = {
  direct_upload_enabled: boolean
  direct_upload_threshold_bytes: number
  direct_download_threshold_bytes: number
  max_upload_bytes: number
}

export type FormatsResponse = {
  inputs: InputFormat[]
  outputs: OutputFormat[]
  limits: ConversionLimits
  uploads: UploadCapabilities
}

export type DirectUploadInstructions = {
  upload_id: string
  url: string
  method: string
  headers: Record<string, string>
  expires_at: string
  complete_url: string
}

export type ConversionFile = {
  filename: string
  format: string
  media_type: MediaCategory
  size_bytes: number
}

export type Conversion = {
  id: string
  status: ConversionStatus
  target_format: string
  source: ConversionFile
  output: ConversionFile | null
  download_url: string | null
  error_message: string | null
  progress_percent: number | null
  progress_stage: string
  attempt_count: number
  queued_at: string
  can_cancel: boolean
  expires_at: string | null
  created_at: string
  started_at: string | null
  completed_at: string | null
}

export const TERMINAL_STATUSES: ConversionStatus[] = ['completed', 'failed', 'cancelled']

export function isTerminal(status: ConversionStatus): boolean {
  return TERMINAL_STATUSES.includes(status)
}

export type MediaFileKind = 'source' | 'output'

export type WorkspaceSummary = {
  id: string
  name: string
  expires_at: string | null
  created_at: string
  updated_at: string
  file_count: number
}

export type AuthUser = { email: string }

export type WorkspaceFolder = {
  id: string
  name: string
  parent_id: string | null
  created_at: string
}

export type WorkspaceFile = {
  id: string
  display_name: string
  original_name: string
  folder_id: string | null
  kind: MediaFileKind
  media_type: MediaCategory
  format: string
  size_bytes: number
  created_at: string
  download_url: string
}

export type WorkspaceJob = {
  id: string
  status: ConversionStatus
  target_format: string
  source_file_id: string
  output_file_id: string | null
  error_message: string | null
  progress_percent: number | null
  progress_stage: string
  attempt_count: number
  queued_at: string
  can_cancel: boolean
  created_at: string
  started_at: string | null
  completed_at: string | null
}

export type WorkspaceDetail = WorkspaceSummary & {
  usage: { file_count: number; total_bytes: number }
  limits: {
    max_files_per_workspace: number
    max_files_per_upload: number
    max_upload_bytes: number
    max_workspace_bytes: number
  }
  folders: WorkspaceFolder[]
  files: WorkspaceFile[]
  jobs: WorkspaceJob[]
  download_url: string
}

export type RejectedUpload = { filename: string; code: string; message: string }

export type UploadResponse = { files: WorkspaceFile[]; rejected: RejectedUpload[] }
