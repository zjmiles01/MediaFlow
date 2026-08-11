import { useEffect, useId, useMemo, useRef, useState } from 'react'

import { CategoryIcon, ChevronDownIcon, SearchIcon } from '../../components/icons'
import type { MediaCategory, OutputFormat } from '../../lib/types'
import { CATEGORIES, byPopularity, matchesSearch } from './formats'

type Tab = MediaCategory | 'popular'

type FormatSelectProps = {
  options: OutputFormat[]
  value: string
  labelId: string
  disabled?: boolean
  onChange: (name: string) => void
}

export function FormatSelect({
  options,
  value,
  labelId,
  disabled = false,
  onChange,
}: FormatSelectProps) {
  const listId = useId()
  const triggerId = useId()
  const container = useRef<HTMLDivElement>(null)
  const searchRef = useRef<HTMLInputElement>(null)
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [tab, setTab] = useState<Tab>('popular')

  const selected = options.find((option) => option.name === value) ?? null
  const tabs = useMemo<{ id: Tab; label: string }[]>(
    () => [
      { id: 'popular', label: 'Popular' },
      ...CATEGORIES.filter((entry) => options.some((o) => o.media_type === entry.id)),
    ],
    [options],
  )

  const visible = useMemo(() => {
    const matching = options.filter((option) => matchesSearch(search, option.name, option.label))
    if (search.trim() || tab === 'popular') return byPopularity(matching).slice(0, search ? 60 : 12)
    return matching.filter((option) => option.media_type === tab)
  }, [options, search, tab])

  useEffect(() => {
    if (!open) return
    searchRef.current?.focus()
    const onPointerDown = (event: MouseEvent) => {
      if (!container.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    return () => document.removeEventListener('mousedown', onPointerDown)
  }, [open])

  useEffect(() => {
    if (!tabs.some((entry) => entry.id === tab)) setTab('popular')
  }, [tabs, tab])

  const moveFocus = (from: HTMLElement, delta: number) => {
    const items = [...(container.current?.querySelectorAll<HTMLElement>('[role="option"]') ?? [])]
    const next = items[items.indexOf(from) + delta]
    next?.focus()
  }

  const choose = (name: string) => {
    onChange(name)
    setOpen(false)
    setSearch('')
  }

  return (
    <div ref={container} className="relative">
      <button
        type="button"
        id={triggerId}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-labelledby={`${labelId} ${triggerId}`}
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        onClick={() => setOpen((current) => !current)}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown' || event.key === 'Enter') setOpen(true)
        }}
        className="flex h-12 w-full items-center gap-3 rounded-lg border border-line bg-inset px-3.5 text-left transition-colors hover:border-green-deep disabled:opacity-50"
      >
        {selected ? (
          <CategoryIcon category={selected.media_type} className="size-5 text-accent" />
        ) : null}
        <span className="min-w-0 flex-1">
          <span
            className={`block truncate text-sm font-medium ${selected ? 'uppercase' : 'text-muted'}`}
          >
            {selected?.name ?? 'Choose a format'}
          </span>
          {selected ? (
            <span className="block truncate text-xs text-muted">{selected.label}</span>
          ) : null}
        </span>
        <ChevronDownIcon className={`size-4 text-muted transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>

      {open ? (
        <div className="absolute top-full right-0 left-0 z-20 mt-2 flex max-h-96 min-w-72 flex-col overflow-hidden rounded-xl border border-line bg-panel shadow-2xl shadow-black/50">
          <div className="border-b border-line p-2">
            <div className="relative">
              <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
              <input
                ref={searchRef}
                type="search"
                value={search}
                placeholder="Search format…"
                aria-label="Search output formats"
                onChange={(event) => setSearch(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Escape') setOpen(false)
                  if (event.key === 'ArrowDown') {
                    event.preventDefault()
                    container.current?.querySelector<HTMLElement>('[role="option"]')?.focus()
                  }
                }}
                className="field h-9 pl-9"
              />
            </div>
          </div>

          <div
            role="group"
            aria-label="Format categories"
            className="flex gap-1 overflow-x-auto border-b border-line px-2 py-2"
          >
            {tabs.map((entry) => (
              <button
                key={entry.id}
                type="button"
                aria-pressed={tab === entry.id && !search}
                onClick={() => {
                  setTab(entry.id)
                  setSearch('')
                }}
                className={`rounded-full px-2.5 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
                  tab === entry.id && !search
                    ? 'bg-green-tint text-accent'
                    : 'text-muted hover:bg-raised hover:text-ink'
                }`}
              >
                {entry.label}
              </button>
            ))}
          </div>

          {visible.length === 0 ? (
            <p className="px-4 py-6 text-center text-sm text-muted">No format matches that search.</p>
          ) : (
            <div
              id={listId}
              role="listbox"
              aria-label="Output formats"
              className="grid grid-cols-2 gap-1 overflow-y-auto p-2 sm:grid-cols-3"
            >
              {visible.map((option) => (
                <button
                  key={option.name}
                  type="button"
                  role="option"
                  aria-selected={option.name === value}
                  onClick={() => choose(option.name)}
                  onKeyDown={(event) => {
                    if (event.key === 'Escape') setOpen(false)
                    if (event.key === 'ArrowDown' || event.key === 'ArrowRight') {
                      event.preventDefault()
                      moveFocus(event.currentTarget, 1)
                    }
                    if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') {
                      event.preventDefault()
                      moveFocus(event.currentTarget, -1)
                    }
                  }}
                  className={`flex items-center gap-2 rounded-lg px-2.5 py-2 text-left transition-colors ${
                    option.name === value
                      ? 'bg-green-tint text-accent'
                      : 'text-ink hover:bg-raised'
                  }`}
                >
                  <CategoryIcon
                    category={option.media_type}
                    className={`size-4 ${option.name === value ? 'text-accent' : 'text-muted'}`}
                  />
                  <span className="min-w-0">
                    <span className="block truncate text-xs font-medium uppercase">{option.name}</span>
                    <span className="block truncate text-[0.6875rem] text-muted">{option.label}</span>
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      ) : null}
    </div>
  )
}
