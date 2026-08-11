import { useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { ApiError, apiPost } from '../../lib/api'
import { useSignIn, useSignUp } from './hooks'

type AuthFormProps = { mode: 'sign-in' | 'sign-up' }

export function AuthForm({ mode }: AuthFormProps) {
  const navigate = useNavigate()
  const signIn = useSignIn()
  const signUp = useSignUp()
  const mutation = mode === 'sign-in' ? signIn : signUp
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [error, setError] = useState<string | null>(null)

  const submit = async () => {
    if (mutation.isPending) return
    setError(null)
    if (!email.includes('@')) {
      setError('Enter a valid email address.')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters.')
      return
    }
    if (mode === 'sign-up' && password !== confirmation) {
      setError('Passwords do not match.')
      return
    }
    try {
      await mutation.mutateAsync({ email, password })
      const pendingClaim = sessionStorage.getItem('mediaflow_claim_workspace')
      if (pendingClaim) {
        try {
          await apiPost(`/workspaces/temporary/${pendingClaim}/claim`)
          sessionStorage.removeItem('mediaflow_claim_workspace')
          void navigate(`/workspaces/${pendingClaim}`, { replace: true })
          return
        } catch (cause) {
          if (cause instanceof ApiError && cause.code === 'workspace_already_claimed') {
            sessionStorage.removeItem('mediaflow_claim_workspace')
            void navigate(`/workspaces/${pendingClaim}`, { replace: true })
            return
          }
          throw cause
        }
      }
      void navigate('/dashboard', { replace: true })
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'The request failed.')
    }
  }

  const signingUp = mode === 'sign-up'
  const claiming = sessionStorage.getItem('mediaflow_claim_workspace') !== null
  return (
    <section className="mx-auto max-w-md rounded-2xl border border-line bg-panel p-6 sm:p-8">
      <h1 className="text-2xl font-semibold">{signingUp ? 'Create your account' : 'Sign in'}</h1>
      <p className="mt-2 text-sm text-muted">
        {signingUp ? 'Save workspaces and keep your media projects.' : 'Open your saved workspaces.'}
      </p>
      {claiming ? (
        <p className="mt-4 rounded-lg border border-green-deep bg-green-tint px-4 py-3 text-sm text-ink">
          {signingUp ? 'Create an account' : 'Sign in'} to keep your temporary workspace. Its files
          and conversions move over and stop expiring.
        </p>
      ) : null}
      <form
        className="mt-6 space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          void submit()
        }}
      >
        <Field label="Email" type="email" value={email} onChange={setEmail} />
        <Field label="Password" type="password" value={password} onChange={setPassword} />
        {signingUp ? (
          <Field
            label="Confirm password"
            type="password"
            value={confirmation}
            onChange={setConfirmation}
          />
        ) : null}
        {error ? (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        ) : null}
        <button
          type="submit"
          disabled={mutation.isPending}
          className="h-11 w-full rounded-lg bg-accent text-sm font-medium text-surface transition-colors hover:bg-accent-hover disabled:opacity-50"
        >
          {mutation.isPending ? 'Submitting…' : signingUp ? 'Create account' : 'Sign in'}
        </button>
      </form>
      <p className="mt-5 text-center text-sm text-muted">
        {signingUp ? 'Already have an account?' : 'Need an account?'}{' '}
        <Link className="text-accent underline underline-offset-4" to={signingUp ? '/sign-in' : '/sign-up'}>
          {signingUp ? 'Sign in' : 'Sign up'}
        </Link>
      </p>
    </section>
  )
}

function Field({
  label,
  type,
  value,
  onChange,
}: {
  label: string
  type: string
  value: string
  onChange: (value: string) => void
}) {
  return (
    <label className="block text-sm font-medium">
      {label}
      <input
        required
        type={type}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="field mt-1.5 h-11 font-normal"
      />
    </label>
  )
}
