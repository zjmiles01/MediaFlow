import { Button, EmptyState } from '../../components/ui'
import type { WorkspaceFile, WorkspaceFolder, WorkspaceJob } from '../../lib/types'
import { buildFolderTree, flattenFolders, formatBytes } from './helpers'

type FileTableProps = {
  files: WorkspaceFile[]
  folders: WorkspaceFolder[]
  childFolders: WorkspaceFolder[]
  jobs: WorkspaceJob[]
  selected: Set<string>
  busy: boolean
  onOpenFolder: (folderId: string) => void
  onToggle: (fileId: string) => void
  onRename: (fileId: string, name: string) => void
  onMove: (fileId: string, folderId: string | null) => void
  onDelete: (file: WorkspaceFile) => void
  onDownload: (file: WorkspaceFile) => void
  onCancel: (jobId: string) => void
  cancellingJobId: string | null
}

type Status = { label: string; tone: 'muted' | 'active' | 'error' }

function fileStatus(file: WorkspaceFile, jobs: WorkspaceJob[]): Status {
  if (file.kind === 'output') return { label: 'Converted output', tone: 'muted' }
  const active = jobs.filter((job) => job.source_file_id === file.id)
  const running = active.find((job) => job.status === 'pending' || job.status === 'processing')
  if (running) {
    if (running.progress_stage === 'retrying') {
      return { label: `Retry scheduled · attempt ${running.attempt_count}`, tone: 'active' }
    }
    if (running.status === 'pending') return { label: 'Queued…', tone: 'active' }
    const percent =
      running.progress_percent === null ? '' : ` ${Math.round(running.progress_percent)}%`
    const stages: Record<string, string> = {
      probing: 'Inspecting…',
      preparing: 'Preparing…',
      converting: 'Converting…',
      finalizing: 'Saving…',
    }
    return { label: `${stages[running.progress_stage] ?? 'Converting…'}${percent}`, tone: 'active' }
  }
  const latest = active.at(-1)
  if (latest?.status === 'cancelled') return { label: 'Conversion cancelled', tone: 'muted' }
  if (latest?.status === 'failed') {
    return { label: latest.error_message ?? 'Conversion failed', tone: 'error' }
  }
  return { label: 'Source file', tone: 'muted' }
}

const TONES: Record<Status['tone'], string> = {
  muted: 'text-muted',
  active: 'text-accent',
  error: 'text-danger',
}

export function FileTable({
  files,
  folders,
  childFolders,
  jobs,
  selected,
  busy,
  onOpenFolder,
  onToggle,
  onRename,
  onMove,
  onDelete,
  onDownload,
  onCancel,
  cancellingJobId,
}: FileTableProps) {
  const folderOptions = flattenFolders(buildFolderTree(folders))

  if (files.length === 0 && childFolders.length === 0) {
    return (
      <EmptyState
        title="No files here yet"
        detail="Drop media into this folder, or upload from your device to get started."
      />
    )
  }

  return (
    <div className="overflow-hidden rounded-xl border border-line">
      <ul className="divide-y divide-line-subtle">
        {childFolders.map((folder) => (
          <li key={folder.id}>
            <button
              type="button"
              aria-label={`Open folder ${folder.name}`}
              onClick={() => onOpenFolder(folder.id)}
              className="flex w-full items-center gap-3 px-3 py-3 text-left transition-colors hover:bg-raised"
            >
              <Glyph tone="folder">Dir</Glyph>
              <span className="min-w-0 flex-1 truncate text-sm font-medium">{folder.name}</span>
              <span className="text-xs text-muted" aria-hidden="true">
                Open →
              </span>
            </button>
          </li>
        ))}

        {files.map((file) => {
          const cancellable = jobs.find((job) => job.source_file_id === file.id && job.can_cancel)
          const status = fileStatus(file, jobs)
          return (
            <li key={file.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-3">
              <div className="flex w-6 shrink-0 justify-center">
                {file.kind === 'source' ? (
                  <input
                    type="checkbox"
                    checked={selected.has(file.id)}
                    onChange={() => onToggle(file.id)}
                    aria-label={`Select ${file.display_name}`}
                    className="size-4"
                  />
                ) : null}
              </div>

              <Glyph tone={file.kind === 'output' ? 'output' : 'file'}>{file.format}</Glyph>

              <div className="min-w-0 flex-1 basis-48">
                <p className="truncate text-sm font-medium" title={file.display_name}>
                  {file.display_name}
                </p>
                <p className="mt-0.5 truncate text-xs">
                  <span className="text-muted">
                    {file.format.toUpperCase()} · {formatBytes(file.size_bytes)} ·{' '}
                  </span>
                  <span className={TONES[status.tone]}>{status.label}</span>
                </p>
              </div>

              <div className="flex flex-wrap items-center justify-end gap-1">
                <Button size="sm" variant="ghost" onClick={() => onDownload(file)}>
                  Download
                </Button>
                {cancellable ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={cancellingJobId === cancellable.id}
                    onClick={() => onCancel(cancellable.id)}
                  >
                    {cancellingJobId === cancellable.id ? 'Cancelling…' : 'Cancel'}
                  </Button>
                ) : null}
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => {
                    const next = window.prompt('File name', file.display_name)
                    if (next?.trim()) onRename(file.id, next.trim())
                  }}
                >
                  Rename
                </Button>
                <label className="sr-only" htmlFor={`move-${file.id}`}>
                  Move {file.display_name}
                </label>
                <select
                  id={`move-${file.id}`}
                  value={file.folder_id ?? ''}
                  disabled={busy}
                  onChange={(event) => onMove(file.id, event.target.value || null)}
                  className="max-w-36 rounded-md border border-line bg-inset px-1.5 py-1 text-xs disabled:opacity-50"
                >
                  <option value="">All files</option>
                  {folderOptions.map((folder) => (
                    <option key={folder.id} value={folder.id}>
                      {'– '.repeat(folder.depth)}
                      {folder.name}
                    </option>
                  ))}
                </select>
                <Button
                  size="sm"
                  variant="danger"
                  disabled={busy}
                  onClick={() => onDelete(file)}
                >
                  Delete
                </Button>
              </div>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function Glyph({ tone, children }: { tone: 'folder' | 'file' | 'output'; children: string }) {
  const tones = {
    folder: 'bg-green-tint text-accent',
    file: 'bg-raised text-muted',
    output: 'bg-green-tint text-accent',
  }
  return (
    <span
      aria-hidden="true"
      className={`flex size-8 shrink-0 items-center justify-center rounded-lg text-[0.625rem] font-semibold uppercase ${tones[tone]}`}
    >
      {children.slice(0, 4)}
    </span>
  )
}
