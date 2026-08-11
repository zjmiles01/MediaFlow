import { useState } from 'react'
import type { ReactNode } from 'react'

import { Panel, Spinner } from '../../components/ui'
import { ApiError } from '../../lib/api'
import type { InputFormat } from '../../lib/types'
import { ConvertPanel } from '../quick-convert/ConvertPanel'
import { SupportedConversions } from '../quick-convert/SupportedConversions'
import { describeExpiry } from '../quick-convert/formats'
import { useFormats } from '../quick-convert/hooks'
import { FeatureStrip } from './FeatureStrip'
import { Hero } from './Hero'
import { ModeCards } from './ModeCards'

export function Home() {
  const formats = useFormats()
  const [prepared, setPrepared] = useState<{ source: string; target: string } | null>(null)

  if (formats.isPending) {
    return (
      <StatusCard>
        <Spinner label="Loading supported formats…" />
      </StatusCard>
    )
  }

  if (formats.isError || !formats.data) {
    return (
      <StatusCard>
        <p className="font-medium">MediaFlow is unavailable</p>
        <p className="mt-2 text-sm text-muted">
          {formats.error instanceof ApiError
            ? formats.error.message
            : 'The conversion service could not be reached.'}
        </p>
      </StatusCard>
    )
  }

  const retention = describeExpiry(formats.data.limits.quick_workspace_ttl_minutes)

  const prepare = (source: InputFormat, target: string) => {
    setPrepared({ source: source.name, target })
    document.getElementById('quick-convert')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <>
      <Hero />
      <ModeCards />
      <div className="mt-6">
        <ConvertPanel formats={formats.data} retention={retention} prepared={prepared} />
      </div>
      <SupportedConversions formats={formats.data} onPrepare={prepare} />
      <FeatureStrip expiry={retention} />
    </>
  )
}

function StatusCard({ children }: { children: ReactNode }) {
  return (
    <Panel className="mx-auto w-full max-w-2xl p-8 text-center">{children}</Panel>
  )
}
