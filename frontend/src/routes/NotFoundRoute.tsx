import { Link } from 'react-router'

import { RouteShell } from '../components/RouteShell'

export default function NotFoundRoute() {
  return (
    <RouteShell
      label="404"
      title="Page not found"
      description="That route does not exist in MediaFlow."
    >
      <Link to="/" className="text-accent underline underline-offset-4">
        Back to Quick Convert
      </Link>
    </RouteShell>
  )
}
