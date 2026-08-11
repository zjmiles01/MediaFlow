import { useRef, useState } from 'react'

import { LockIcon, UploadIcon } from '../../components/icons'
import { Button } from '../../components/ui'

type FileDropZoneProps = {
  accept: string
  disabled: boolean
  retention: string
  onSelect: (file: File) => void
}

export function FileDropZone({ accept, disabled, retention, onSelect }: FileDropZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const dragDepth = useRef(0)
  const [isDraggingOver, setDraggingOver] = useState(false)

  const stopDragging = () => {
    dragDepth.current = 0
    setDraggingOver(false)
  }

  const handleFiles = (files: ArrayLike<File> | null) => {
    const file = files?.[0]
    if (file) onSelect(file)
  }

  return (
    <div
      data-testid="drop-zone"
      onDragEnter={(event) => {
        event.preventDefault()
        dragDepth.current += 1
        if (!disabled) setDraggingOver(true)
      }}
      onDragOver={(event) => event.preventDefault()}
      onDragLeave={() => {
        dragDepth.current -= 1
        if (dragDepth.current <= 0) stopDragging()
      }}
      onDrop={(event) => {
        event.preventDefault()
        stopDragging()
        if (!disabled) handleFiles(event.dataTransfer.files)
      }}
      className={`flex h-full flex-col items-center justify-center rounded-xl border border-dashed px-6 py-10 text-center transition-colors ${
        isDraggingOver ? 'border-accent bg-green-tint' : 'border-green-deep bg-inset'
      } ${disabled ? 'opacity-60' : ''}`}
    >
      <UploadIcon className="size-9 text-accent" />
      <p className="mt-3 font-medium">
        {isDraggingOver ? 'Drop to select this file' : 'Drag & drop a file here'}
      </p>
      <p className="mt-1 text-sm text-muted">or</p>
      <Button
        disabled={disabled}
        onClick={() => inputRef.current?.click()}
        className="mt-3"
      >
        Select file
      </Button>
      <p className="mt-5 flex items-center gap-1.5 text-xs text-muted">
        <LockIcon className="size-3.5" />
        Files are secure and deleted after {retention}.
      </p>
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        className="sr-only"
        aria-label="Select a file"
        onChange={(event) => {
          handleFiles(event.target.files)
          event.target.value = ''
        }}
      />
    </div>
  )
}
