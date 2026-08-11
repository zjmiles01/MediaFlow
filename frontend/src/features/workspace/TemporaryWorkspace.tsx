import { useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'

import { Alert, Button, Spinner } from '../../components/ui'
import { ApiError } from '../../lib/api'
import type { OutputFormat, RejectedUpload, WorkspaceFile } from '../../lib/types'
import { CATEGORIES } from '../quick-convert/formats'
import { useFormats, useObjectUrlDownload } from '../quick-convert/hooks'
import { FileTable } from './FileTable'
import { FolderPanel } from './FolderPanel'
import {
  convertibleSources,
  folderTrail,
  formatBytes,
  sharedTargets,
  timeRemaining,
} from './helpers'
import {
  useAddFiles,
  useConvertFiles,
  useCancelWorkspaceJob,
  useClaimWorkspace,
  useCreateFolder,
  useDeleteFile,
  useDeleteFiles,
  useDeleteFolder,
  useRenameFolder,
  useUpdateFile,
  useWorkspace,
} from './hooks'
import type { WorkspaceKind } from './hooks'

type TemporaryWorkspaceProps = { workspaceId: string; kind?: WorkspaceKind }

export function TemporaryWorkspace({ workspaceId, kind = 'temporary' }: TemporaryWorkspaceProps) {
  const navigate = useNavigate()
  const persistent = kind === 'persistent'
  const workspace = useWorkspace(workspaceId, kind)
  const formats = useFormats()
  const upload = useAddFiles(workspaceId, kind, formats.data?.uploads)
  const createFolder = useCreateFolder(workspaceId, kind)
  const renameFolder = useRenameFolder(workspaceId, kind)
  const deleteFolder = useDeleteFolder(workspaceId, kind)
  const updateFile = useUpdateFile(workspaceId, kind)
  const deleteFile = useDeleteFile(workspaceId, kind)
  const deleteFiles = useDeleteFiles(workspaceId, kind)
  const convert = useConvertFiles(workspaceId, kind)
  const cancelJob = useCancelWorkspaceJob(workspaceId, kind)
  const claim = useClaimWorkspace(workspaceId)
  const download = useObjectUrlDownload(formats.data?.uploads.direct_download_threshold_bytes)

  const fileInput = useRef<HTMLInputElement>(null)
  const [folderId, setFolderId] = useState<string | null>(null)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [targetFormat, setTargetFormat] = useState('')
  const [rejected, setRejected] = useState<RejectedUpload[]>([])
  const [actionError, setActionError] = useState<string | null>(null)
  const [isDraggingOver, setDraggingOver] = useState(false)

  const detail = workspace.data
  const visibleFiles = useMemo(
    () => (detail ? detail.files.filter((file) => file.folder_id === folderId) : []),
    [detail, folderId],
  )
  const childFolders = useMemo(
    () =>
      detail
        ? detail.folders
            .filter((folder) => folder.parent_id === folderId)
            .sort((a, b) => a.name.localeCompare(b.name))
        : [],
    [detail, folderId],
  )
  const trail = useMemo(
    () => (detail ? folderTrail(detail.folders, folderId) : []),
    [detail, folderId],
  )
  const selectedFiles = useMemo(
    () => (detail ? detail.files.filter((file) => selected.has(file.id)) : []),
    [detail, selected],
  )
  const targets = useMemo(
    () => (formats.data ? sharedTargets(selectedFiles, formats.data) : []),
    [selectedFiles, formats.data],
  )
  const targetOptions = useMemo(
    () =>
      targets
        .map((name) => formats.data?.outputs.find((output) => output.name === name))
        .filter((output): output is OutputFormat => output !== undefined),
    [targets, formats.data],
  )
  const selectableFiles = useMemo(
    () => convertibleSources(visibleFiles, formats.data),
    [visibleFiles, formats.data],
  )
  const allSelected = selectableFiles.every((file) => selected.has(file.id))

  const busy =
    upload.isUploading ||
    createFolder.isPending ||
    renameFolder.isPending ||
    deleteFolder.isPending ||
    updateFile.isPending ||
    deleteFile.isPending ||
    deleteFiles.isPending ||
    convert.isPending

  const run = async (action: Promise<unknown>) => {
    setActionError(null)
    try {
      await action
    } catch (cause) {
      setActionError(cause instanceof ApiError ? cause.message : 'That action failed.')
    }
  }

  const addFiles = async (files: File[]) => {
    if (files.length === 0 || upload.isUploading) return
    setActionError(null)
    setRejected([])
    try {
      setRejected(await upload.addFiles(files, folderId))
    } catch (cause) {
      setActionError(cause instanceof ApiError ? cause.message : 'The upload failed.')
    }
  }

  const openFolder = (next: string | null) => {
    setFolderId(next)
    setSelected(new Set())
  }

  const removeFile = (file: WorkspaceFile) => {
    const cascade = file.kind === 'source'
    const message = cascade
      ? `Delete "${file.display_name}" and any converted outputs made from it?`
      : `Delete "${file.display_name}"?`
    if (window.confirm(message)) {
      void run(deleteFile.mutateAsync({ id: file.id, cascade }))
      setSelected(new Set())
    }
  }

  const deleteSelected = async () => {
    const count = selectedFiles.length
    if (count === 0) return
    const message = `Delete ${count} selected file${count === 1 ? '' : 's'}? Any converted outputs made from them will be deleted too.`
    if (!window.confirm(message)) return

    setActionError(null)
    try {
      const failed = await deleteFiles.mutateAsync(
        selectedFiles.map((file) => ({
          id: file.id,
          name: file.display_name,
          cascade: file.kind === 'source',
        })),
      )
      setSelected(new Set(failed.map((item) => item.id)))
      if (failed.length > 0) {
        setActionError(
          `${failed.length} of ${count} files could not be deleted. ${failed[0].message}`,
        )
      }
    } catch (cause) {
      setActionError(cause instanceof ApiError ? cause.message : 'The files could not be deleted.')
    }
  }

  const saveWorkspace = async () => {
    setActionError(null)
    try {
      await claim.mutateAsync()
      void navigate(`/workspaces/${workspaceId}`, { replace: true })
    } catch (cause) {
      if (cause instanceof ApiError && cause.code === 'authentication_required') {
        sessionStorage.setItem('mediaflow_claim_workspace', workspaceId)
        void navigate('/sign-in')
        return
      }
      setActionError(cause instanceof ApiError ? cause.message : 'The workspace could not be saved.')
    }
  }

  if (workspace.isPending) {
    return (
      <Notice title="">
        <Spinner label="Loading workspace…" />
      </Notice>
    )
  }

  if (workspace.isError) {
    const error = workspace.error
    const code = error instanceof ApiError ? error.code : 'unexpected_error'
    if (persistent && (code === 'authentication_required' || code === 'account_session_expired')) {
      return <Navigate to="/sign-in" replace />
    }
    if (code === 'workspace_expired') {
      return (
        <Notice
          title="This workspace has expired"
          detail="Temporary workspaces are deleted automatically along with their files."
          action
        />
      )
    }
    if (!persistent && (code === 'session_required' || code === 'session_expired')) {
      return (
        <Notice
          title="This workspace session has ended"
          detail="Temporary workspaces live in one browser session only."
          action
        />
      )
    }
    return (
      <Notice
        title="Workspace not found"
        detail={error instanceof ApiError ? error.message : undefined}
        action
      />
    )
  }

  if (!detail) return <Notice title="Workspace not found" action />

  return (
    <section className="space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="truncate text-2xl font-semibold tracking-tight">{detail.name}</h1>
          <p className="mt-1 text-sm text-muted">
            {persistent ? 'Saved workspace' : `Temporary · ${timeRemaining(detail.expires_at)}`} ·{' '}
            {detail.usage.file_count} files · {formatBytes(detail.usage.total_bytes)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {!persistent ? (
            <Button variant="primary" onClick={() => void saveWorkspace()} disabled={claim.isPending}>
              {claim.isPending ? 'Saving…' : 'Save this workspace'}
            </Button>
          ) : null}
          <Button
            onClick={() => void download.download(detail.download_url, `${detail.name}.zip`)}
            disabled={download.isDownloading || detail.usage.file_count === 0}
          >
            {download.isDownloading ? 'Preparing…' : 'Download ZIP'}
          </Button>
        </div>
      </header>

      {!persistent ? (
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-lg border border-line bg-raised px-4 py-3 text-sm text-muted">
          <p>
            This temporary workspace is not saved. It and its files are deleted automatically when
            it expires, and it is only available in this browser.
          </p>
          <button
            type="button"
            onClick={() => void saveWorkspace()}
            className="font-medium text-accent underline underline-offset-4"
          >
            Save it to an account
          </button>
        </div>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[15rem_1fr]">
        <FolderPanel
          folders={detail.folders}
          selectedId={folderId}
          busy={busy}
          onSelect={openFolder}
          onCreate={(name, parentId) => void run(createFolder.mutateAsync({ name, parentId }))}
          onRename={(id, name) => void run(renameFolder.mutateAsync({ id, name }))}
          onDelete={(id) => {
            void run(deleteFolder.mutateAsync({ id }))
            if (folderId === id) openFolder(null)
          }}
        />

        <div className="min-w-0 space-y-4">
          <nav aria-label="Folder path" className="flex flex-wrap items-center gap-1 text-sm">
            <button
              type="button"
              onClick={() => openFolder(null)}
              className={`rounded px-1.5 py-0.5 ${folderId === null ? 'font-medium' : 'text-muted hover:text-ink'}`}
            >
              All files
            </button>
            {trail.map((folder, index) => (
              <span key={folder.id} className="flex items-center gap-1">
                <span aria-hidden="true" className="text-muted">
                  /
                </span>
                <button
                  type="button"
                  onClick={() => openFolder(folder.id)}
                  className={`rounded px-1.5 py-0.5 ${
                    index === trail.length - 1 ? 'font-medium' : 'text-muted hover:text-ink'
                  }`}
                >
                  {folder.name}
                </button>
              </span>
            ))}
          </nav>

          <div
            data-testid="workspace-drop-zone"
            onDragOver={(event) => {
              event.preventDefault()
              setDraggingOver(true)
            }}
            onDragLeave={() => setDraggingOver(false)}
            onDrop={(event) => {
              event.preventDefault()
              setDraggingOver(false)
              void addFiles(Array.from(event.dataTransfer.files))
            }}
            className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border-2 border-dashed px-4 py-4 transition-colors ${
              isDraggingOver ? 'border-accent bg-green-tint' : 'border-green-deep bg-inset'
            }`}
          >
            <p className="text-sm text-muted">
              Drop media into <strong className="text-ink">{trail.at(-1)?.name ?? 'All files'}</strong>
            </p>
            <Button
              variant="primary"
              size="sm"
              onClick={() => fileInput.current?.click()}
              disabled={upload.isUploading}
            >
              {upload.isUploading ? 'Uploading…' : 'Upload files'}
            </Button>
            <input
              ref={fileInput}
              type="file"
              multiple
              className="sr-only"
              aria-label="Upload media files"
              onChange={(event) => {
                void addFiles(Array.from(event.target.files ?? []))
                event.target.value = ''
              }}
            />
          </div>

          {upload.progress.length > 0 ? (
            <ul
              data-testid="upload-progress"
              className="space-y-2 rounded-xl border border-line bg-panel px-4 py-3"
            >
              {upload.progress.map((item) => {
                const percent = Math.floor((item.uploadedBytes / Math.max(1, item.totalBytes)) * 100)
                return (
                  <li key={item.name} className="text-sm">
                    <div className="flex justify-between gap-3">
                      <span className="truncate">{item.name}</span>
                      <span className="shrink-0 text-muted">
                        {formatBytes(item.uploadedBytes)} of {formatBytes(item.totalBytes)} (
                        {percent}%)
                      </span>
                    </div>
                    <div className="mt-1 h-1 overflow-hidden rounded-full bg-line">
                      <div
                        className="h-full bg-accent transition-[width]"
                        style={{ width: `${percent}%` }}
                      />
                    </div>
                  </li>
                )
              })}
            </ul>
          ) : null}

          {actionError ? <Alert tone="error">{actionError}</Alert> : null}

          {rejected.length > 0 ? (
            <ul role="alert" className="space-y-1 rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm">
              {rejected.map((item) => (
                <li key={`${item.filename}-${item.code}`} className="text-danger">
                  {item.filename}: {item.message}
                </li>
              ))}
            </ul>
          ) : null}

          <div className="flex flex-wrap items-end gap-3 rounded-xl border border-line bg-panel p-4">
            <div className="min-w-0 flex-1 basis-48">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                <label htmlFor="target-format" className="text-sm font-medium">
                  Convert {selected.size} selected file{selected.size === 1 ? '' : 's'} to
                </label>
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={selectableFiles.length === 0 || allSelected}
                    onClick={() => setSelected(new Set(selectableFiles.map((file) => file.id)))}
                  >
                    Select all
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={selected.size === 0}
                    onClick={() => setSelected(new Set())}
                  >
                    Deselect all
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    disabled={selected.size === 0 || deleteFiles.isPending}
                    onClick={() => void deleteSelected()}
                  >
                    {deleteFiles.isPending ? 'Deleting…' : 'Delete selected'}
                  </Button>
                </div>
              </div>
              <select
                id="target-format"
                value={targetFormat}
                disabled={targets.length === 0 || busy}
                onChange={(event) => setTargetFormat(event.target.value)}
                className="field mt-1.5 h-10 disabled:opacity-60"
              >
                <option value="">Choose a format</option>
                {CATEGORIES.map((category) => {
                  const group = targetOptions.filter(
                    (output) => output.media_type === category.id,
                  )
                  if (group.length === 0) return null
                  return (
                    <optgroup key={category.id} label={category.label}>
                      {group.map((output) => (
                        <option key={output.name} value={output.name}>
                          {output.label}
                        </option>
                      ))}
                    </optgroup>
                  )
                })}
              </select>
            </div>
            <Button
              variant="primary"
              disabled={busy || selected.size === 0 || !targetFormat}
              onClick={() => {
                void run(convert.mutateAsync({ fileIds: [...selected], targetFormat })).then(() =>
                  setSelected(new Set()),
                )
              }}
            >
              {convert.isPending ? 'Starting…' : 'Convert selected'}
            </Button>
          </div>

          <FileTable
            files={visibleFiles}
            folders={detail.folders}
            childFolders={childFolders}
            jobs={detail.jobs}
            selected={selected}
            busy={busy}
            onOpenFolder={openFolder}
            onToggle={(fileId) =>
              setSelected((current) => {
                const next = new Set(current)
                if (next.has(fileId)) next.delete(fileId)
                else next.add(fileId)
                return next
              })
            }
            onRename={(id, displayName) => void run(updateFile.mutateAsync({ id, displayName }))}
            onMove={(id, target) =>
              void run(updateFile.mutateAsync({ id, folderId: target, move: true }))
            }
            onDelete={removeFile}
            onDownload={(file) =>
              void download.download(file.download_url, file.display_name, file.size_bytes)
            }
            onCancel={(jobId) => {
              if (window.confirm('Cancel this conversion? Any partial output will be removed.')) {
                void run(cancelJob.mutateAsync(jobId))
              }
            }}
            cancellingJobId={cancelJob.isPending || cancelJob.isSuccess ? cancelJob.variables : null}
          />
          {download.error ? <Alert tone="error">{download.error}</Alert> : null}
        </div>
      </div>
    </section>
  )
}

function Notice({
  title,
  detail,
  action = false,
  children,
}: {
  title: string
  detail?: string
  action?: boolean
  children?: ReactNode
}) {
  return (
    <section className="mx-auto max-w-xl rounded-2xl border border-line bg-panel p-8 text-center">
      {title ? <p className="font-medium">{title}</p> : null}
      {children}
      {detail ? <p className="mt-2 text-sm text-muted">{detail}</p> : null}
      {action ? (
        <Link
          to="/"
          className="mt-5 inline-block text-sm text-accent underline underline-offset-4"
        >
          Back to MediaFlow
        </Link>
      ) : null}
    </section>
  )
}
