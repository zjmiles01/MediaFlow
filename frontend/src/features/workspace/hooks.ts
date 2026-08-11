import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useState } from 'react'

import { ApiError, apiDelete, apiGet, apiPatch, apiPost, apiPostForm, putToStorage } from '../../lib/api'
import type {
  DirectUploadInstructions,
  RejectedUpload,
  UploadCapabilities,
  UploadResponse,
  WorkspaceDetail,
  WorkspaceFile,
  WorkspaceSummary,
} from '../../lib/types'
import { isTerminal } from '../../lib/types'

const POLL_INTERVAL_MS = 1500

export type WorkspaceKind = 'temporary' | 'persistent'

export const workspaceKey = (id: string, kind: WorkspaceKind = 'temporary') => [
  'workspace',
  kind,
  id,
]

const base = (id: string, kind: WorkspaceKind = 'temporary') =>
  kind === 'persistent' ? `/workspaces/${id}` : `/workspaces/temporary/${id}`

export function useCreateWorkspace() {
  return useMutation({
    mutationFn: async (name?: string) => {
      await apiPost<unknown>('/sessions/anonymous')
      return apiPost<WorkspaceSummary>('/workspaces/temporary', { name: name ?? null })
    },
  })
}

export function useWorkspace(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  return useQuery({
    queryKey: workspaceKey(workspaceId, kind),
    queryFn: ({ signal }) => apiGet<WorkspaceDetail>(base(workspaceId, kind), signal),
    refetchInterval: (query) => {
      const jobs = query.state.data?.jobs ?? []
      return jobs.some((job) => !isTerminal(job.status)) ? POLL_INTERVAL_MS : false
    },
    // conversions keep running server-side, so keep polling while the tab is in the background
    refetchIntervalInBackground: true,
    retry: false,
  })
}

function useWorkspaceMutation<TArgs, TResult>(
  workspaceId: string,
  kind: WorkspaceKind,
  mutationFn: (args: TArgs) => Promise<TResult>,
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: workspaceKey(workspaceId, kind) }),
  })
}

export function useUploadFiles(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  return useWorkspaceMutation(
    workspaceId,
    kind,
    ({ files, folderId }: { files: File[]; folderId: string | null }) => {
      const body = new FormData()
      for (const file of files) body.append('files', file)
      if (folderId) body.append('folder_id', folderId)
      return apiPostForm<UploadResponse>(`${base(workspaceId, kind)}/files`, body)
    },
  )
}

export type UploadProgress = { name: string; uploadedBytes: number; totalBytes: number }

function useDirectUpload(workspaceId: string, kind: WorkspaceKind) {
  return useCallback(
    async (file: File, folderId: string | null, onProgress: (bytes: number) => void) => {
      const instructions = await apiPost<DirectUploadInstructions>(
        `${base(workspaceId, kind)}/uploads`,
        { filename: file.name, size_bytes: file.size },
      )
      await putToStorage(instructions.url, file, instructions.headers, onProgress)
      return apiPost<WorkspaceFile>(
        `${base(workspaceId, kind)}/uploads/${instructions.upload_id}/complete`,
        { folder_id: folderId },
      )
    },
    [workspaceId, kind],
  )
}

export function useAddFiles(
  workspaceId: string,
  kind: WorkspaceKind = 'temporary',
  capabilities?: UploadCapabilities,
) {
  const queryClient = useQueryClient()
  const multipart = useUploadFiles(workspaceId, kind)
  const direct = useDirectUpload(workspaceId, kind)
  const [progress, setProgress] = useState<UploadProgress[]>([])
  const [isUploading, setUploading] = useState(false)

  const directEnabled = Boolean(capabilities?.direct_upload_enabled)
  const directThreshold = capabilities?.direct_upload_threshold_bytes ?? Infinity

  const addFiles = useCallback(
    async (files: File[], folderId: string | null): Promise<RejectedUpload[]> => {
      const usesDirect = (file: File) => directEnabled && file.size >= directThreshold
      const large = files.filter(usesDirect)
      const small = files.filter((file) => !usesDirect(file))
      const rejected: RejectedUpload[] = []
      setUploading(true)
      setProgress(
        large.map((file) => ({ name: file.name, uploadedBytes: 0, totalBytes: file.size })),
      )
      try {
        for (const file of large) {
          try {
            await direct(file, folderId, (uploadedBytes) =>
              setProgress((current) =>
                current.map((item) =>
                  item.name === file.name ? { ...item, uploadedBytes } : item,
                ),
              ),
            )
          } catch (cause) {
            rejected.push({
              filename: file.name,
              code: cause instanceof ApiError ? cause.code : 'upload_failed',
              message: cause instanceof ApiError ? cause.message : 'The upload failed.',
            })
          }
        }
        if (small.length > 0) {
          const result = await multipart.mutateAsync({ files: small, folderId })
          rejected.push(...result.rejected)
        }
      } finally {
        setUploading(false)
        setProgress([])
        await queryClient.invalidateQueries({ queryKey: workspaceKey(workspaceId, kind) })
      }
      return rejected
    },
    [direct, multipart, queryClient, workspaceId, kind, directEnabled, directThreshold],
  )

  return { addFiles, isUploading: isUploading || multipart.isPending, progress }
}

export function useCreateFolder(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  return useWorkspaceMutation(
    workspaceId,
    kind,
    ({ name, parentId }: { name: string; parentId: string | null }) =>
      apiPost(`${base(workspaceId, kind)}/folders`, { name, parent_id: parentId }),
  )
}

export function useRenameFolder(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  return useWorkspaceMutation(workspaceId, kind, ({ id, name }: { id: string; name: string }) =>
    apiPatch(`${base(workspaceId, kind)}/folders/${id}`, { name }),
  )
}

export function useDeleteFolder(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  return useWorkspaceMutation(workspaceId, kind, ({ id }: { id: string }) =>
    apiDelete(`${base(workspaceId, kind)}/folders/${id}?recursive=true`),
  )
}

export function useUpdateFile(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  return useWorkspaceMutation(
    workspaceId,
    kind,
    ({ id, displayName, folderId, move }: UpdateFileArgs) =>
      apiPatch(`${base(workspaceId, kind)}/files/${id}`, {
        display_name: displayName ?? null,
        folder_id: folderId ?? null,
        move: move ?? false,
      }),
  )
}

type UpdateFileArgs = {
  id: string
  displayName?: string
  folderId?: string | null
  move?: boolean
}

export function useDeleteFile(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  return useWorkspaceMutation(
    workspaceId,
    kind,
    ({ id, cascade }: { id: string; cascade: boolean }) =>
      apiDelete(`${base(workspaceId, kind)}/files/${id}?cascade=${cascade}`),
  )
}

export type FileDeletionFailure = { id: string; name: string; message: string }

export function useDeleteFiles(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (files: { id: string; name: string; cascade: boolean }[]) => {
      const failed: FileDeletionFailure[] = []
      for (const file of files) {
        try {
          await apiDelete(`${base(workspaceId, kind)}/files/${file.id}?cascade=${file.cascade}`)
        } catch (cause) {
          failed.push({
            id: file.id,
            name: file.name,
            message: cause instanceof ApiError ? cause.message : 'The file could not be deleted.',
          })
        }
      }
      return failed
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: workspaceKey(workspaceId, kind) }),
  })
}

export function useConvertFiles(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  return useWorkspaceMutation(
    workspaceId,
    kind,
    ({ fileIds, targetFormat }: { fileIds: string[]; targetFormat: string }) =>
      apiPost(`${base(workspaceId, kind)}/conversions`, {
        items: fileIds.map((fileId) => ({ file_id: fileId, target_format: targetFormat })),
      }),
  )
}

export function useCancelWorkspaceJob(workspaceId: string, kind: WorkspaceKind = 'temporary') {
  return useWorkspaceMutation(workspaceId, kind, (jobId: string) =>
    apiPost(`${base(workspaceId, kind)}/conversions/${jobId}/cancel`),
  )
}

export function useClaimWorkspace(workspaceId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiPost<WorkspaceSummary>(`/workspaces/temporary/${workspaceId}/claim`),
    onSuccess: () => {
      void queryClient.removeQueries({ queryKey: workspaceKey(workspaceId, 'temporary') })
    },
  })
}
