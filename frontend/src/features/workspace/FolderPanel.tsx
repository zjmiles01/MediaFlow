import { useState } from 'react'

import { Button } from '../../components/ui'
import type { WorkspaceFolder } from '../../lib/types'
import { buildFolderTree, flattenFolders } from './helpers'

type FolderPanelProps = {
  folders: WorkspaceFolder[]
  selectedId: string | null
  busy: boolean
  onSelect: (folderId: string | null) => void
  onCreate: (name: string, parentId: string | null) => void
  onRename: (folderId: string, name: string) => void
  onDelete: (folderId: string) => void
}

export function FolderPanel({
  folders,
  selectedId,
  busy,
  onSelect,
  onCreate,
  onRename,
  onDelete,
}: FolderPanelProps) {
  const [name, setName] = useState('')
  const nodes = flattenFolders(buildFolderTree(folders))

  const submit = () => {
    const trimmed = name.trim()
    if (!trimmed || busy) return
    onCreate(trimmed, selectedId)
    setName('')
  }

  const itemClass = (active: boolean) =>
    `flex-1 truncate rounded-md py-1.5 pr-2 text-left text-sm transition-colors ${
      active ? 'bg-green-tint font-medium text-accent' : 'text-muted hover:bg-raised hover:text-ink'
    }`

  return (
    <aside className="rounded-xl border border-line bg-panel p-4">
      <h2 className="text-sm font-semibold">Folders</h2>
      <ul className="mt-3 space-y-0.5">
        <li>
          <button
            type="button"
            onClick={() => onSelect(null)}
            aria-current={selectedId === null}
            className={`w-full px-2 ${itemClass(selectedId === null)}`}
          >
            All files
          </button>
        </li>
        {nodes.map((node) => (
          <li key={node.id} className="group flex items-center gap-0.5">
            <button
              type="button"
              onClick={() => onSelect(node.id)}
              aria-current={selectedId === node.id}
              style={{ paddingLeft: `${0.5 + node.depth * 0.75}rem` }}
              className={itemClass(selectedId === node.id)}
            >
              {node.name}
            </button>
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Rename ${node.name}`}
              title={`Rename ${node.name}`}
              disabled={busy}
              className="shrink-0 px-1.5 opacity-0 focus-visible:opacity-100 group-hover:opacity-100"
              onClick={() => {
                const next = window.prompt('Folder name', node.name)
                if (next?.trim()) onRename(node.id, next.trim())
              }}
            >
              <span aria-hidden="true">✎</span>
            </Button>
            <Button
              size="sm"
              variant="danger"
              aria-label={`Delete ${node.name}`}
              title={`Delete ${node.name}`}
              disabled={busy}
              className="shrink-0 px-1.5 opacity-0 focus-visible:opacity-100 group-hover:opacity-100"
              onClick={() => {
                if (window.confirm(`Delete "${node.name}" and everything inside it?`)) {
                  onDelete(node.id)
                }
              }}
            >
              <span aria-hidden="true">✕</span>
            </Button>
          </li>
        ))}
      </ul>

      <div className="mt-4 flex gap-2">
        <label className="sr-only" htmlFor="new-folder">
          New folder name
        </label>
        <input
          id="new-folder"
          value={name}
          onChange={(event) => setName(event.target.value)}
          onKeyDown={(event) => event.key === 'Enter' && submit()}
          placeholder="New folder"
          className="field h-9"
        />
        <Button size="sm" onClick={submit} disabled={busy || !name.trim()}>
          Add
        </Button>
      </div>
    </aside>
  )
}
