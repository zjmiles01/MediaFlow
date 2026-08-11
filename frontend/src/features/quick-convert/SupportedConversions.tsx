import { useId, useMemo, useState } from 'react'

import { ArrowRightIcon, CategoryIcon, SearchIcon } from '../../components/icons'
import { Panel } from '../../components/ui'
import type { FormatsResponse, InputFormat, MediaCategory } from '../../lib/types'
import { CATEGORIES, byPopularity, categoryLabel, matchesSearch } from './formats'

type Tab = MediaCategory | 'popular'

const POPULAR_TARGETS = 10

type SupportedConversionsProps = {
  formats: FormatsResponse
  onPrepare: (source: InputFormat, target: string) => void
}

export function SupportedConversions({ formats, onPrepare }: SupportedConversionsProps) {
  const searchId = useId()
  const [search, setSearch] = useState('')
  const [tab, setTab] = useState<Tab>('popular')
  const [selected, setSelected] = useState<string | null>(null)
  const [showAllTargets, setShowAllTargets] = useState(false)
  const [showAllSources, setShowAllSources] = useState(false)

  const tabs = useMemo<{ id: Tab; label: string }[]>(
    () => [
      { id: 'popular', label: 'Popular' },
      ...CATEGORIES.filter((entry) => formats.inputs.some((i) => i.media_type === entry.id)),
    ],
    [formats.inputs],
  )

  const sources = useMemo(() => {
    const matching = formats.inputs.filter((input) =>
      matchesSearch(search, input.name, input.label, ...input.extensions),
    )
    if (search.trim()) return byPopularity(matching).slice(0, 40)
    if (tab === 'popular') return byPopularity(matching).slice(0, showAllSources ? matching.length : 6)
    return matching.filter((input) => input.media_type === tab)
  }, [formats.inputs, search, tab, showAllSources])

  const source = sources.find((input) => input.name === selected) ?? sources[0] ?? null
  const pairs = formats.inputs.reduce((total, input) => total + input.targets.length, 0)
  const targets = source ? byPopularity(source.targets.map((name) => ({ name }))) : []
  const shown = showAllTargets ? targets : targets.slice(0, POPULAR_TARGETS)

  const pick = (name: string) => {
    setSelected(name)
    setShowAllTargets(false)
  }

  return (
    <Panel className="mt-6 p-5 sm:p-7">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Supported conversions</h2>
          <p className="mt-1 text-sm text-muted">
            Explore our most popular conversions or search all formats.
          </p>
        </div>
        <p className="text-sm text-accent">
          {formats.inputs.length} source formats • {pairs} conversions
        </p>
      </div>

      <div className="relative mt-5">
        <label htmlFor={searchId} className="sr-only">
          Search supported formats
        </label>
        <SearchIcon className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted" />
        <input
          id={searchId}
          type="search"
          value={search}
          placeholder="Search formats (e.g. mov, mp4, pdf)"
          onChange={(event) => setSearch(event.target.value)}
          className="field h-11 pl-10"
        />
      </div>

      <div className="mt-3 flex gap-1.5 overflow-x-auto pb-1" role="group" aria-label="Source categories">
        {tabs.map((entry) => (
          <button
            key={entry.id}
            type="button"
            aria-pressed={tab === entry.id && !search}
            onClick={() => {
              setTab(entry.id)
              setSearch('')
              setSelected(null)
              setShowAllSources(false)
            }}
            className={`rounded-lg border px-3 py-1.5 text-sm whitespace-nowrap transition-colors ${
              tab === entry.id && !search
                ? 'border-green-deep bg-green-tint font-medium text-accent'
                : 'border-line text-muted hover:border-green-deep hover:text-ink'
            }`}
          >
            {entry.label}
          </button>
        ))}
      </div>

      {source === null ? (
        <p className="mt-6 text-sm text-muted">No supported format matches that search.</p>
      ) : (
        <div className="mt-4 grid gap-4 lg:grid-cols-[13rem_1fr_12rem]">
          <div>
            <ul className="max-h-72 space-y-1 overflow-y-auto pr-1" aria-label="Source formats">
              {sources.map((input) => (
                <li key={input.name}>
                  <button
                    type="button"
                    aria-pressed={source.name === input.name}
                    onClick={() => pick(input.name)}
                    className={`flex w-full items-baseline justify-between gap-2 rounded-lg px-3 py-2 text-left transition-colors ${
                      source.name === input.name
                        ? 'bg-green-tint text-accent'
                        : 'text-ink hover:bg-raised'
                    }`}
                  >
                    <span className="text-sm font-medium uppercase">{input.name}</span>
                    <span className="truncate text-xs text-muted">{input.extensions[0]}</span>
                  </button>
                </li>
              ))}
            </ul>
            {tab === 'popular' && !search ? (
              <button
                type="button"
                onClick={() => setShowAllSources((current) => !current)}
                className="mt-2 inline-flex items-center gap-1.5 px-3 text-sm text-accent transition-colors hover:text-accent-bright"
              >
                {showAllSources ? 'Show popular formats' : 'View all formats'}
                <ArrowRightIcon className="size-3.5" />
              </button>
            ) : null}
          </div>

          <div className="min-w-0 rounded-xl border border-line-subtle bg-inset p-4">
            <h3 className="text-lg font-semibold">
              <span className="uppercase">{source.name}</span>{' '}
              <span className="text-sm font-normal text-muted">
                ({categoryLabel(source.media_type)} · {source.extensions.join(', ')})
              </span>
            </h3>
            <p className="mt-1 text-sm text-muted">
              Convert {source.name.toUpperCase()} files to {source.targets.length} format
              {source.targets.length === 1 ? '' : 's'}.
            </p>

            <p className="mt-4 text-xs font-medium tracking-wide text-muted uppercase">
              {showAllTargets ? 'All conversions' : 'Popular conversions'}
            </p>
            <ul className="mt-2 flex flex-wrap gap-1.5" aria-label={`Targets for ${source.label}`}>
              {shown.map((target) => (
                <li key={target.name}>
                  <button
                    type="button"
                    onClick={() => onPrepare(source, target.name)}
                    title={`Prepare ${source.name.toUpperCase()} to ${target.name.toUpperCase()} in Quick Convert`}
                    className="rounded-lg border border-line bg-raised px-3 py-1.5 text-xs font-medium uppercase transition-colors hover:border-green-deep hover:bg-green-tint hover:text-accent"
                  >
                    {target.name}
                  </button>
                </li>
              ))}
            </ul>

            {targets.length > POPULAR_TARGETS ? (
              <button
                type="button"
                onClick={() => setShowAllTargets((current) => !current)}
                className="mt-4 inline-flex items-center gap-1.5 text-sm text-accent transition-colors hover:text-accent-bright"
              >
                {showAllTargets
                  ? 'Show popular conversions'
                  : `View all ${source.name.toUpperCase()} conversions`}
                <ArrowRightIcon className="size-3.5" />
              </button>
            ) : null}
          </div>

          <FormatArt category={source.media_type} name={source.name} />
        </div>
      )}
    </Panel>
  )
}

function FormatArt({ category, name }: { category: MediaCategory; name: string }) {
  return (
    <div className="hidden items-center justify-center lg:flex" aria-hidden="true">
      <div className="relative flex h-40 w-32 items-center justify-center rounded-xl rounded-tr-3xl border border-line bg-inset">
        <span className="absolute top-0 right-0 size-8 rounded-tr-3xl border-b border-l border-line" />
        <span className="flex size-14 items-center justify-center rounded-full border border-green-deep bg-green-tint text-accent">
          <CategoryIcon category={category} className="size-7" />
        </span>
        <span className="absolute -bottom-3 rounded-lg border border-green-deep bg-green-tint px-2.5 py-1 text-xs font-semibold text-accent uppercase">
          {name}
        </span>
      </div>
    </div>
  )
}
