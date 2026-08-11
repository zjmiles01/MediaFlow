import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'

import { absoluteUrl, apiGet, apiGetBlob, apiPost, apiPostForm } from '../../lib/api'
import type { Conversion, FormatsResponse } from '../../lib/types'
import { isTerminal } from '../../lib/types'

const POLL_INTERVAL_MS = 1000

export function useFormats() {
  return useQuery({
    queryKey: ['formats'],
    queryFn: ({ signal }) => apiGet<FormatsResponse>('/formats', signal),
    staleTime: Infinity,
  })
}

export function useCreateConversion() {
  return useMutation({
    mutationFn: ({ file, targetFormat }: { file: File; targetFormat: string }) => {
      const body = new FormData()
      body.append('file', file)
      body.append('target_format', targetFormat)
      return apiPostForm<Conversion>('/conversions', body)
    },
  })
}

export function useConversion(jobId: string | null) {
  return useQuery({
    queryKey: ['conversion', jobId],
    queryFn: ({ signal }) => apiGet<Conversion>(`/conversions/${jobId}`, signal),
    enabled: jobId !== null,
    refetchInterval: (query) =>
      query.state.data && isTerminal(query.state.data.status) ? false : POLL_INTERVAL_MS,
    // conversions keep running server-side, so keep polling while the tab is in the background
    refetchIntervalInBackground: true,
    retry: false,
  })
}

export function useCancelConversion(jobId: string | null) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiPost<Conversion>(`/conversions/${jobId}/cancel`),
    onSuccess: (conversion) => queryClient.setQueryData(['conversion', jobId], conversion),
  })
}

function navigateToDownload(url: string, filename: string): void {
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.rel = 'noopener'
  document.body.append(anchor)
  anchor.click()
  anchor.remove()
}

export function useObjectUrlDownload(directDownloadThreshold = Infinity) {
  const urlRef = useRef<string | null>(null)
  const [isDownloading, setDownloading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const release = useCallback(() => {
    if (urlRef.current) {
      URL.revokeObjectURL(urlRef.current)
      urlRef.current = null
    }
  }, [])

  useEffect(() => release, [release])

  const download = useCallback(
    async (path: string, filename: string, sizeBytes?: number) => {
      // large files stream straight from the browser instead of through an in-memory Blob
      if (sizeBytes !== undefined && sizeBytes >= directDownloadThreshold) {
        navigateToDownload(absoluteUrl(path), filename)
        return
      }
      setDownloading(true)
      setError(null)
      try {
        const blob = await apiGetBlob(path)
        release()
        const url = URL.createObjectURL(blob)
        urlRef.current = url
        navigateToDownload(url, filename)
        release()
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : 'The download failed.')
      } finally {
        setDownloading(false)
      }
    },
    [release, directDownloadThreshold],
  )

  return { download, isDownloading, error }
}
