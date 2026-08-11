import { useEffect, useId, useMemo, useState } from 'react'

import {
  ArrowRightIcon,
  BoltIcon,
  CategoryIcon,
  CheckIcon,
  ShieldIcon,
  TrashIcon,
} from '../../components/icons'
import { Alert, Button, Panel } from '../../components/ui'
import { ApiError } from '../../lib/api'
import type { Conversion, FormatsResponse, InputFormat } from '../../lib/types'
import { isTerminal } from '../../lib/types'
import { FileDropZone } from './FileDropZone'
import { FormatSelect } from './FormatSelect'
import { acceptAttribute, categoryLabel, formatBytes, matchInputFormat, targetsFor } from './formats'
import {
  useCancelConversion,
  useConversion,
  useCreateConversion,
  useObjectUrlDownload,
} from './hooks'

type Selection = { file: File; input: InputFormat }
type Prepared = { source: string; target: string } | null

type ConvertPanelProps = {
  formats: FormatsResponse
  retention: string
  prepared: Prepared
}

export function ConvertPanel({ formats, retention, prepared }: ConvertPanelProps) {
  const targetLabelId = useId()
  const createConversion = useCreateConversion()
  const [selection, setSelection] = useState<Selection | null>(null)
  const [targetFormat, setTargetFormat] = useState('')
  const [selectionError, setSelectionError] = useState<string | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)

  const conversion = useConversion(jobId)
  const cancel = useCancelConversion(jobId)
  const download = useObjectUrlDownload(formats.uploads.direct_download_threshold_bytes)

  const targets = useMemo(
    () => (selection ? targetsFor(selection.input, formats) : []),
    [selection, formats],
  )

  useEffect(() => {
    if (targets.length > 0 && !targets.some((target) => target.name === targetFormat)) {
      const wanted = targets.find((target) => target.name === prepared?.target)
      setTargetFormat((wanted ?? targets[0]).name)
    }
  }, [targets, targetFormat, prepared])

  const job = conversion.data ?? null
  const isConverting = job !== null && !isTerminal(job.status)
  const isBusy = createConversion.isPending || isConverting

  const reset = () => {
    setSelection(null)
    setTargetFormat('')
    setSelectionError(null)
    setJobId(null)
    createConversion.reset()
    cancel.reset()
  }

  const selectFile = (file: File) => {
    setJobId(null)
    createConversion.reset()
    cancel.reset()
    setSelectionError(null)

    const limit = formats.limits.max_upload_bytes
    if (file.size > limit) {
      setSelection(null)
      setSelectionError(
        `That file is ${formatBytes(file.size)}. The limit is ${formatBytes(limit)}.`,
      )
      return
    }
    const input = matchInputFormat(file.name, formats.inputs)
    if (!input) {
      setSelection(null)
      setSelectionError(
        `MediaFlow cannot convert ${file.name.split('.').pop() ?? 'that'} files yet.`,
      )
      return
    }
    setSelection({ file, input })
  }

  const submit = () => {
    if (!selection || !targetFormat || isBusy) return
    createConversion.mutate(
      { file: selection.file, targetFormat },
      { onSuccess: (created: Conversion) => setJobId(created.id) },
    )
  }

  const preparedSource = prepared
    ? formats.inputs.find((input) => input.name === prepared.source)
    : undefined
  const submitError = createConversion.error

  return (
    <Panel id="quick-convert" className="scroll-mt-24 p-5 sm:p-7">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="flex items-center gap-2.5">
          <BoltIcon className="size-5 text-accent" />
          <h2 className="text-lg font-semibold tracking-tight">Quick Convert</h2>
        </div>
        {selection || job ? (
          <Button size="sm" variant="ghost" onClick={reset} disabled={createConversion.isPending}>
            Clear
            <TrashIcon className="size-4" />
          </Button>
        ) : null}
      </div>
      <p className="mt-1 text-sm text-muted">Convert a file in just a few clicks.</p>

      <div className="mt-5 grid gap-4 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] lg:items-center">
        <div>
          {selection ? (
            <SelectedFile selection={selection} onClear={reset} disabled={isBusy} />
          ) : (
            <FileDropZone
              accept={acceptAttribute(formats.inputs)}
              disabled={isBusy}
              retention={retention}
              onSelect={selectFile}
            />
          )}
        </div>

        <div className="flex justify-center" aria-hidden="true">
          <span className="flex size-10 items-center justify-center rounded-full border border-line bg-raised text-muted">
            <ArrowRightIcon className="size-4 rotate-90 lg:rotate-0" />
          </span>
        </div>

        <div>
          {job ? (
            <ConversionState
              job={job}
              isDownloading={download.isDownloading}
              downloadError={download.error}
              onDownload={() =>
                job.output && job.download_url
                  ? download.download(job.download_url, job.output.filename, job.output.size_bytes)
                  : undefined
              }
              onReset={reset}
              isCancelling={cancel.isPending || cancel.isSuccess}
              onCancel={() => {
                if (window.confirm('Cancel this conversion? Any partial output will be removed.')) {
                  cancel.mutate()
                }
              }}
            />
          ) : (
            <div className="space-y-3">
              <p id={targetLabelId} className="text-sm font-medium">
                Convert to
              </p>
              <FormatSelect
                options={targets}
                value={targetFormat}
                labelId={targetLabelId}
                disabled={isBusy || targets.length === 0}
                onChange={setTargetFormat}
              />
              <Button
                variant="primary"
                size="lg"
                className="w-full"
                onClick={submit}
                disabled={isBusy || !selection || !targetFormat}
              >
                {createConversion.isPending ? 'Uploading…' : 'Convert now'}
                <ArrowRightIcon className="size-4" />
              </Button>
              <p className="flex items-center justify-center gap-1.5 text-xs text-muted">
                <ShieldIcon className="size-3.5 text-accent" />
                Fast, secure, and private
              </p>
            </div>
          )}
        </div>
      </div>

      {selectionError ? (
        <div className="mt-4">
          <Alert tone="error">{selectionError}</Alert>
        </div>
      ) : null}

      {submitError && !job ? (
        <div className="mt-4">
          <Alert tone="error">
            {submitError instanceof ApiError
              ? submitError.message
              : 'The conversion could not be started.'}
          </Alert>
        </div>
      ) : null}

      {!selection && !job && preparedSource ? (
        <p role="status" className="mt-4 text-sm text-muted">
          Ready for <span className="font-medium text-ink">{preparedSource.label}</span> →{' '}
          <span className="font-medium text-accent uppercase">{prepared?.target}</span>. Select a
          matching file to start.
        </p>
      ) : null}
    </Panel>
  )
}

function SelectedFile({
  selection,
  onClear,
  disabled,
}: {
  selection: Selection
  onClear: () => void
  disabled: boolean
}) {
  return (
    <div className="flex h-full flex-col justify-center rounded-xl border border-line bg-inset px-5 py-6">
      <div className="flex items-center gap-3">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-xl border border-green-deep/70 bg-green-tint text-accent">
          <CategoryIcon category={selection.input.media_type} className="size-5" />
        </span>
        <div className="min-w-0">
          <p className="truncate font-medium" title={selection.file.name}>
            {selection.file.name}
          </p>
          <p className="mt-0.5 truncate text-sm text-muted">
            {`${categoryLabel(selection.input.media_type)} · ${selection.input.label} · ${formatBytes(selection.file.size)}`}
          </p>
        </div>
      </div>
      <Button size="sm" variant="ghost" onClick={onClear} disabled={disabled} className="mt-4 self-start">
        Choose another file
      </Button>
    </div>
  )
}

type ConversionStateProps = {
  job: Conversion
  isDownloading: boolean
  downloadError: string | null
  onDownload: () => void
  onReset: () => void
  isCancelling: boolean
  onCancel: () => void
}

function ConversionState({
  job,
  isDownloading,
  downloadError,
  onDownload,
  onReset,
  isCancelling,
  onCancel,
}: ConversionStateProps) {
  if (!isTerminal(job.status)) {
    const percent = job.progress_percent === null ? null : Math.round(job.progress_percent)
    return (
      <div className="space-y-3">
        <p role="status" className="flex items-center gap-2.5 text-sm text-muted">
          <span className="size-2 animate-pulse rounded-full bg-accent" aria-hidden="true" />
          {stageLabel(job.progress_stage, job.status)}
          {percent === null ? '' : ` · ${percent}%`}
        </p>
        {percent === null ? (
          <div className="h-1.5 overflow-hidden rounded-full bg-inset" aria-hidden="true">
            <div className="h-full w-full animate-pulse bg-accent/40" />
          </div>
        ) : (
          <div
            className="h-1.5 overflow-hidden rounded-full bg-inset"
            aria-label={`${percent}% complete`}
          >
            <div className="h-full bg-accent transition-[width]" style={{ width: `${percent}%` }} />
          </div>
        )}
        {job.can_cancel ? (
          <Button size="sm" onClick={onCancel} disabled={isCancelling}>
            {isCancelling ? 'Cancelling…' : 'Cancel conversion'}
          </Button>
        ) : null}
      </div>
    )
  }

  if (job.status === 'completed' && job.output) {
    return (
      <div className="space-y-3">
        <p
          role="status"
          className="flex items-center gap-2 rounded-lg border border-green-deep bg-green-tint px-4 py-3 text-sm font-medium text-accent"
        >
          <CheckIcon className="size-4" />
          Converted to {job.output.format.toUpperCase()} · {formatBytes(job.output.size_bytes)}
        </p>
        {downloadError ? <Alert tone="error">{downloadError}</Alert> : null}
        <Button
          variant="primary"
          size="lg"
          className="w-full"
          onClick={onDownload}
          disabled={isDownloading}
        >
          {isDownloading ? 'Preparing…' : `Download ${job.output.filename}`}
        </Button>
        <Button size="sm" variant="ghost" onClick={onReset}>
          Convert another file
        </Button>
      </div>
    )
  }

  if (job.status === 'cancelled') {
    return (
      <div className="space-y-3">
        <Alert tone="warning">Conversion cancelled. No output was saved.</Alert>
        <Button onClick={onReset}>Convert another file</Button>
      </div>
    )
  }

  return (
    <div className="space-y-3">
      <Alert tone="error">{job.error_message ?? 'The conversion failed.'}</Alert>
      <Button onClick={onReset}>Try another file</Button>
    </div>
  )
}

function stageLabel(stage: string, status: Conversion['status']): string {
  if (stage === 'retrying') return 'Retry scheduled…'
  if (status === 'pending') return 'Queued for conversion…'
  const labels: Record<string, string> = {
    probing: 'Inspecting media…',
    preparing: 'Preparing conversion…',
    converting: 'Converting…',
    finalizing: 'Saving output…',
  }
  return labels[stage] ?? 'Converting…'
}
