import type { FormatsResponse, InputFormat, MediaCategory, OutputFormat } from '../../lib/types'

export const CATEGORIES: { id: MediaCategory; label: string }[] = [
  { id: 'video', label: 'Video' },
  { id: 'audio', label: 'Audio' },
  { id: 'image', label: 'Image' },
  { id: 'document', label: 'Document' },
  { id: 'spreadsheet', label: 'Spreadsheet' },
  { id: 'presentation', label: 'Presentation' },
  { id: 'archive', label: 'Archive' },
]

// ordering hint for the "Popular" tabs; only names the registry actually returns are ever shown
export const POPULAR_FORMATS = [
  'mp4',
  'mp3',
  'png',
  'jpg',
  'pdf',
  'webp',
  'wav',
  'docx',
  'mov',
  'mkv',
  'webm',
  'gif',
  'xlsx',
  'zip',
]

export function categoryLabel(category: MediaCategory): string {
  return CATEGORIES.find((entry) => entry.id === category)?.label ?? 'Other'
}

export function byPopularity<T extends { name: string }>(items: T[]): T[] {
  const rank = (name: string) => {
    const index = POPULAR_FORMATS.indexOf(name)
    return index === -1 ? POPULAR_FORMATS.length : index
  }
  return [...items].sort((a, b) => rank(a.name) - rank(b.name))
}

// compound extensions such as .tar.gz must win over the shorter .gz
export function matchInputFormat(filename: string, formats: InputFormat[]): InputFormat | null {
  const lowered = filename.toLowerCase()
  let match: { format: InputFormat; length: number } | null = null
  for (const format of formats) {
    for (const extension of format.extensions) {
      if (lowered.endsWith(extension) && (!match || extension.length > match.length)) {
        match = { format, length: extension.length }
      }
    }
  }
  return match?.format ?? null
}

export function targetsFor(input: InputFormat, formats: FormatsResponse): OutputFormat[] {
  return input.targets
    .map((name) => formats.outputs.find((output) => output.name === name))
    .filter((output): output is OutputFormat => output !== undefined)
}

export function acceptAttribute(formats: InputFormat[]): string {
  return formats.flatMap((format) => format.extensions).join(',')
}

export function matchesSearch(term: string, ...values: string[]): boolean {
  const needle = term.trim().toLowerCase()
  return needle.length === 0 || values.some((value) => value.toLowerCase().includes(needle))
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

export function describeExpiry(minutes: number): string {
  if (minutes < 60) return `${minutes} minutes`
  const hours = Math.round(minutes / 60)
  return hours === 1 ? '1 hour' : `${hours} hours`
}
