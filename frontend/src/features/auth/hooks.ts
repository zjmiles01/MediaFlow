import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiDelete, apiGet, apiPost, csrfToken } from '../../lib/api'
import type { AuthUser } from '../../lib/types'

export const authKey = ['auth', 'me']

export function useCurrentUser() {
  // without the session's CSRF cookie the probe can only 401, so skip it and stay anonymous
  return useQuery({
    queryKey: authKey,
    queryFn: ({ signal }) => apiGet<AuthUser>('/auth/me', signal),
    enabled: csrfToken() !== null,
    retry: false,
    staleTime: 30_000,
  })
}

export function useSignUp() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (payload: { email: string; password: string }) =>
      apiPost<AuthUser>('/auth/sign-up', payload),
    onSuccess: (user) => client.setQueryData(authKey, user),
  })
}

export function useSignIn() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (payload: { email: string; password: string }) =>
      apiPost<AuthUser>('/auth/sign-in', payload),
    onSuccess: (user) => client.setQueryData(authKey, user),
  })
}

export function useSignOut() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => apiPost<void>('/auth/sign-out'),
    onSuccess: () => client.removeQueries({ queryKey: authKey }),
  })
}

export function useDeleteAccount() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (password: string) => apiDelete<void>('/account', { password }),
    onSuccess: () => client.removeQueries({ queryKey: authKey }),
  })
}
