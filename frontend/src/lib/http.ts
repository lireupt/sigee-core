import { useLoading } from '../composables/useLoading'

const DEFAULT_API_BASE_URL = 'http://localhost:8000'
const XSRF_COOKIE_NAME = 'XSRF-TOKEN'
const ACTING_CONTEXT_HEADER = 'X-Acting-Context'
const AUTH_PUBLIC_401_PATHS = [
  '/api/auth/business/login/',
  '/api/auth/company/login/',
  '/api/auth/school/login/',
  '/dj-rest-auth/google/'
]

type AuthSessionProvider = {
  getAccessToken?: () => string | null
  getSelectedContext?: () => string | null
  refreshAccess?: () => Promise<string>
  clearAuth?: () => void
}

let authSessionProvider: AuthSessionProvider | null = null

export class HttpError extends Error {
  status: number
  data: unknown

  constructor(message: string, status: number, data: unknown) {
    super(message)
    this.name = 'HttpError'
    this.status = status
    this.data = data
  }
}

type RequestOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  token?: string | null
  actingContext?: string | null
  globalLoading?: boolean
  loadingMessage?: string
  xsrf?: boolean
  headers?: HeadersInit
  _retried?: boolean
}

export type BinaryResponse = {
  blob: Blob
  contentType: string
  filename: string | null
}

export function configureHttpAuthSession(provider: AuthSessionProvider | null) {
  authSessionProvider = provider
}

function getCookie(name: string) {
  if (typeof document === 'undefined') {
    return null
  }

  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`))
  return match ? decodeURIComponent(match[1]) : null
}

function buildUrl(path: string) {
  const baseUrl = import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE_URL
  return new URL(path, baseUrl).toString()
}

function isFormDataBody(value: unknown): value is FormData {
  return typeof FormData !== 'undefined' && value instanceof FormData
}

async function parseResponse(response: Response) {
  const contentType = response.headers.get('content-type') || ''

  if (contentType.includes('application/json')) {
    return response.json()
  }

  const text = await response.text()
  return text ? { detail: text } : null
}

function buildRequestHeaders(options: RequestOptions) {
  const headers = new Headers(options.headers)
  const token = options.token ?? authSessionProvider?.getAccessToken?.() ?? null
  const actingContext = options.actingContext ?? authSessionProvider?.getSelectedContext?.() ?? null
  const isFormData = isFormDataBody(options.body)
  let requestBody: BodyInit | null | undefined

  if (options.body === undefined) {
    requestBody = undefined
  } else if (isFormDataBody(options.body)) {
    requestBody = options.body
  } else {
    requestBody = JSON.stringify(options.body)
  }

  if (options.body !== undefined && !isFormData) {
    headers.set('Content-Type', 'application/json')
  }

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  if (actingContext) {
    headers.set(ACTING_CONTEXT_HEADER, actingContext)
  }

  if (options.xsrf) {
    const xsrfToken = getCookie(XSRF_COOKIE_NAME)
    if (xsrfToken) {
      headers.set('X-XSRF-TOKEN', xsrfToken)
    }
  }

  return { headers, requestBody }
}

function extractFilenameFromContentDisposition(contentDisposition: string | null) {
  if (!contentDisposition) return null

  const utf8Match = contentDisposition.match(/filename\*=UTF-8''([^;]+)/i)
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].replace(/["']/g, ''))
    } catch {
      return utf8Match[1].replace(/["']/g, '')
    }
  }

  const simpleMatch = contentDisposition.match(/filename="?([^"]+)"?/i)
  return simpleMatch?.[1] || null
}

export async function httpRequest<T>(path: string, options: RequestOptions = {}) {
  const loading = useLoading()
  const shouldShowGlobalLoading = options.globalLoading === true
  if (shouldShowGlobalLoading) {
    loading.showLoading(options.loadingMessage)
  }

  const { headers, requestBody } = buildRequestHeaders(options)

  try {
    const response = await fetch(buildUrl(path), {
      method: options.method ?? (options.body === undefined ? 'GET' : 'POST'),
      credentials: 'include',
      headers,
      body: requestBody
    })

    const data = await parseResponse(response)

    if (!response.ok) {
      const isRefreshRequest = path.includes('/api/auth/refresh/')
      const isPublicAuthRequest = AUTH_PUBLIC_401_PATHS.some(publicPath => path.includes(publicPath))

      if (
        response.status === 401
        && !options._retried
        && !isRefreshRequest
        && !isPublicAuthRequest
        && authSessionProvider?.refreshAccess
      ) {
        try {
          const refreshedAccess = await authSessionProvider.refreshAccess()
          return httpRequest<T>(path, {
            ...options,
            token: refreshedAccess,
            _retried: true
          })
        } catch (refreshError) {
          authSessionProvider?.clearAuth?.()
          if (refreshError instanceof HttpError) {
            throw refreshError
          }
        }
      }

      const message
        = typeof data === 'object' && data !== null && 'detail' in data && typeof data.detail === 'string'
          ? data.detail
          : `HTTP ${response.status}`

      throw new HttpError(message, response.status, data)
    }

    return data as T
  } finally {
    if (shouldShowGlobalLoading) {
      loading.hideLoading()
    }
  }
}

export async function httpDownload(path: string, options: RequestOptions = {}) {
  const loading = useLoading()
  const shouldShowGlobalLoading = options.globalLoading === true
  if (shouldShowGlobalLoading) {
    loading.showLoading(options.loadingMessage)
  }

  const { headers, requestBody } = buildRequestHeaders(options)
  try {
    const response = await fetch(buildUrl(path), {
      method: options.method ?? (options.body === undefined ? 'GET' : 'POST'),
      credentials: 'include',
      headers,
      body: requestBody
    })

    if (!response.ok) {
      const data = await parseResponse(response)
      const isRefreshRequest = path.includes('/api/auth/refresh/')
      const isPublicAuthRequest = AUTH_PUBLIC_401_PATHS.some(publicPath => path.includes(publicPath))

      if (
        response.status === 401
        && !options._retried
        && !isRefreshRequest
        && !isPublicAuthRequest
        && authSessionProvider?.refreshAccess
      ) {
        try {
          const refreshedAccess = await authSessionProvider.refreshAccess()
          return httpDownload(path, {
            ...options,
            token: refreshedAccess,
            _retried: true
          })
        } catch (refreshError) {
          authSessionProvider?.clearAuth?.()
          if (refreshError instanceof HttpError) {
            throw refreshError
          }
        }
      }

      const message
        = typeof data === 'object' && data !== null && 'detail' in data && typeof data.detail === 'string'
          ? data.detail
          : `HTTP ${response.status}`

      throw new HttpError(message, response.status, data)
    }

    return {
      blob: await response.blob(),
      contentType: response.headers.get('content-type') || 'application/octet-stream',
      filename: extractFilenameFromContentDisposition(response.headers.get('content-disposition'))
    } satisfies BinaryResponse
  } finally {
    if (shouldShowGlobalLoading) {
      loading.hideLoading()
    }
  }
}
