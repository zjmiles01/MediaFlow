import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { Panel } from './ui'

type RouteShellProps = {
  label: string
  title: string
  description: string
  unavailable?: boolean
  children?: ReactNode
}

export function RouteShell({
  label,
  title,
  description,
  unavailable = false,
  children,
}: RouteShellProps) {
  return (
    <Panel className="p-6 sm:p-8">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-xs font-medium tracking-widest text-accent uppercase">{label}</p>
        {unavailable ? (
          <span className="rounded-full border border-line px-2 py-0.5 text-xs text-muted">
            Not available yet
          </span>
        ) : null}
      </div>
      <h1 className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h1>
      <p className="mt-2 max-w-2xl text-muted">{description}</p>
      {children ? <div className="mt-6 text-sm text-muted">{children}</div> : null}
      {unavailable ? (
        <Link
          to="/"
          className="mt-6 inline-block text-sm text-accent underline underline-offset-4"
        >
          Convert a file with Quick Convert
        </Link>
      ) : null}
    </Panel>
  )
}
