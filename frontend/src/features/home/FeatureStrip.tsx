import type { ReactNode } from 'react'

import { BoltIcon, CloudIcon, FolderIcon, ShieldIcon } from '../../components/icons'
import { Panel } from '../../components/ui'

export function FeatureStrip({ expiry }: { expiry: string }) {
  const features: { icon: ReactNode; title: string; detail: string }[] = [
    {
      icon: <BoltIcon className="size-5" />,
      title: 'Fast Conversions',
      detail: 'Durable jobs run on a dedicated worker, not in the browser.',
    },
    {
      icon: <ShieldIcon className="size-5" />,
      title: 'Private & Secure',
      detail: `Quick Convert files are deleted automatically after ${expiry}.`,
    },
    {
      icon: <FolderIcon className="size-5" />,
      title: 'Organized Workspaces',
      detail: 'Group files in folders and convert them in batches.',
    },
    {
      icon: <CloudIcon className="size-5" />,
      title: 'Access Anywhere',
      detail: 'Save a workspace to an account and open it on any device.',
    },
  ]

  return (
    <Panel className="mt-6 grid gap-6 p-5 sm:grid-cols-2 sm:p-6 lg:grid-cols-4 lg:divide-x lg:divide-line-subtle">
      {features.map((feature) => (
        <div key={feature.title} className="flex gap-3 lg:px-4 lg:first:pl-0 lg:last:pr-0">
          <span className="text-accent">{feature.icon}</span>
          <div>
            <h3 className="text-sm font-semibold">{feature.title}</h3>
            <p className="mt-1 text-sm text-muted">{feature.detail}</p>
          </div>
        </div>
      ))}
    </Panel>
  )
}
