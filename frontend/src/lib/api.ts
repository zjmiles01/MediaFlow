import { API_BASE_URL, API_V1_URL, CSRF_COOKIE_NAME } from './env'

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

type ErrorEnvelope = { error?: { code?: string; message?: string } }

const NETWORK_ERROR = 'MediaFlow could not be reached. Check your connection and try again.'

// issued and cleared alongside the account session cookie, so it doubles as a readable signed-in hint
export function csrfToken(): string | null {
  const value = document.cookie
    .split('; ')
    .find((item) => item.startsWith(`${CSRF_COOKIE_NAME}=`))
    ?.slice(CSRF_COOKIE_NAME.length + 1)
  return value ? decodeURIComponent(value) : null
}

async function send(path: string, init?: RequestInit, absolute = false): Promise<Response> {
  const url = absolute ? `${API_BASE_URL}${path}` : `${API_V1_URL}${path}`
  let response: Response
  try {
    const headers = new Headers(init?.headers)
    const method = init?.method?.toUpperCase() ?? 'GET'
    if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
      const csrf = csrfToken()
      if (csrf) headers.set('X-CSRF-Token', csrf)
    }
    response = await fetch(url, { credentials: 'include', ...init, headers })
  } catch {
    throw new ApiError(0, 'network_error', NETWORK_ERROR)
  }

  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as ErrorEnvelope | null
    throw new ApiError(
      response.status,
      body?.error?.code ?? 'unexpected_error',
      body?.error?.message ?? `Request failed with status ${response.status}.`,
    )
  }
  return response
}

async function sendJson<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await send(path, {
    method,
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T)
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await send(path, { headers: { Accept: 'application/json' }, signal })
  return (await response.json()) as T
}

export function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return sendJson<T>('POST', path, body)
}

export function apiPatch<T>(path: string, body: unknown): Promise<T> {
  return sendJson<T>('PATCH', path, body)
}

export function apiDelete<T = void>(path: string, body?: unknown): Promise<T> {
  return sendJson<T>('DELETE', path, body)
}

export async function apiPostForm<T>(path: string, body: FormData): Promise<T> {
  const response = await send(path, { method: 'POST', body })
  return (await response.json()) as T
}

export async function apiGetBlob(path: string): Promise<Blob> {
  return (await send(path, undefined, true)).blob()
}

export function absoluteUrl(path: string): string {
  return path.startsWith('http') ? path : `${API_BASE_URL}${path}`
}

// streams the request body to object storage and reports progress, which fetch cannot do
export function putToStorage(
  url: string,
  file: File,
  headers: Record<string, string>,
  onProgress?: (uploadedBytes: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('PUT', url, true)
    for (const [name, value] of Object.entries(headers)) request.setRequestHeader(name, value)
    request.upload.onprogress = (event) => onProgress?.(event.loaded)
    request.onload = () =>
      request.status >= 200 && request.status < 300
        ? resolve()
        : reject(new ApiError(request.status, 'storage_upload_failed', UPLOAD_ERROR))
    request.onerror = () => reject(new ApiError(0, 'storage_upload_failed', UPLOAD_ERROR))
    request.onabort = () => reject(new ApiError(0, 'storage_upload_failed', UPLOAD_ERROR))
    request.send(file)
  })
}

const UPLOAD_ERROR = 'The file could not be uploaded to storage. Try again.'
