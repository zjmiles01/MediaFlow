import type { FormatsResponse, WorkspaceFile, WorkspaceFolder } from '../../lib/types'

export type FolderNode = WorkspaceFolder & { children: FolderNode[]; depth: number }

export function buildFolderTree(folders: WorkspaceFolder[]): FolderNode[] {
  const nodes = new Map<string, FolderNode>(
    folders.map((folder) => [folder.id, { ...folder, children: [], depth: 0 }]),
  )
  const roots: FolderNode[] = []

  for (const node of nodes.values()) {
    const parent = node.parent_id ? nodes.get(node.parent_id) : undefined
    if (parent) parent.children.push(node)
    else roots.push(node)
  }

  const assignDepth = (list: FolderNode[], depth: number) => {
    for (const node of list) {
      node.depth = depth
      node.children.sort((a, b) => a.name.localeCompare(b.name))
      assignDepth(node.children, depth + 1)
    }
  }
  roots.sort((a, b) => a.name.localeCompare(b.name))
  assignDepth(roots, 0)
  return roots
}

export function flattenFolders(nodes: FolderNode[]): FolderNode[] {
  return nodes.flatMap((node) => [node, ...flattenFolders(node.children)])
}

export function folderTrail(
  folders: WorkspaceFolder[],
  folderId: string | null,
): WorkspaceFolder[] {
  if (!folderId) return []
  const byId = new Map(folders.map((folder) => [folder.id, folder]))
  const trail: WorkspaceFolder[] = []
  let current = byId.get(folderId)
  while (current && trail.length < 32) {
    trail.unshift(current)
    current = current.parent_id ? byId.get(current.parent_id) : undefined
  }
  return trail
}

export function convertibleSources(
  files: WorkspaceFile[],
  formats: FormatsResponse | undefined,
): WorkspaceFile[] {
  if (!formats) return []
  return files.filter(
    (file) =>
      file.kind === 'source' &&
      (formats.inputs.find((input) => input.name === file.format)?.targets.length ?? 0) > 0,
  )
}

export function sharedTargets(files: WorkspaceFile[], formats: FormatsResponse): string[] {
  const sources = files.filter((file) => file.kind === 'source')
  if (sources.length === 0) return []
  const perFile = sources.map(
    (file) => formats.inputs.find((input) => input.name === file.format)?.targets ?? [],
  )
  return perFile.reduce((shared, targets) => shared.filter((name) => targets.includes(name)))
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB']
  let value = bytes / 1024
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`
}

export function timeRemaining(expiresAt: string | null, now = Date.now()): string {
  if (!expiresAt) return 'no expiry'
  const remaining = new Date(expiresAt).getTime() - now
  if (remaining <= 0) return 'expired'
  const minutes = Math.round(remaining / 60_000)
  if (minutes < 60) return `${minutes} min left`
  const hours = Math.round(minutes / 60)
  return hours === 1 ? '1 hour left' : `${hours} hours left`
}
