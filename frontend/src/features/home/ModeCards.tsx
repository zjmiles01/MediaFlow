import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { ArrowRightIcon, FileIcon, FolderIcon, StackIcon } from '../../components/icons'
import { Badge, Panel } from '../../components/ui'
import { useCurrentUser } from '../auth/hooks'
import { CreateWorkspaceButton } from '../workspace/CreateWorkspaceButton'

const actionClass =
  'inline-flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-accent text-sm font-medium text-surface transition-colors hover:bg-accent-hover'

export function ModeCards() {
  const user = useCurrentUser()
  const signedIn = user.isSuccess

  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      <ModeCard
        icon={<FileIcon className="size-6" />}
        title="Single File"
        description="Convert one file quickly and download instantly."
        badge="No account required"
        action={
          <a href="#quick-convert" className={actionClass}>
            Convert a file
            <ArrowRightIcon className="size-4" />
          </a>
        }
      />
      <ModeCard
        icon={<FolderIcon className="size-6" />}
        title="Temporary Workspace"
        description="Work with multiple files and folders. Expires automatically and stays in this browser."
        badge="No account required"
        action={<CreateWorkspaceButton variant="primary" className="h-11 w-full" />}
      />
      <ModeCard
        icon={<StackIcon className="size-6" />}
        title="Workspaces"
        description="Save your work permanently and access it anywhere."
        badge="Account required"
        action={
          <Link to={signedIn ? '/dashboard' : '/sign-up'} className={actionClass}>
            {signedIn ? 'View workspaces' : 'Create an account'}
            <ArrowRightIcon className="size-4" />
          </Link>
        }
      />
    </div>
  )
}

type ModeCardProps = {
  icon: ReactNode
  title: string
  description: string
  badge: string
  action: ReactNode
}

function ModeCard({ icon, title, description, badge, action }: ModeCardProps) {
  return (
    <Panel className="flex flex-col gap-4 p-5">
      <div className="flex items-start gap-3">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-xl border border-green-deep/70 bg-green-tint text-accent">
          {icon}
        </span>
        <div className="min-w-0">
          <h2 className="font-semibold">{title}</h2>
          <p className="mt-1 text-sm text-muted">{description}</p>
        </div>
      </div>
      <div className="mt-auto space-y-4">
        <Badge>{badge}</Badge>
        <div>{action}</div>
      </div>
    </Panel>
  )
}
