// API client: short-lived access token in memory, refresh token in an httpOnly cookie.
let accessToken = null
let refreshing = null
let expiredHandler = null

export class ApiError extends Error {
  constructor(status, code, message, details) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
}

export const getToken = () => accessToken
export const setToken = (token) => { accessToken = token }
export const onSessionExpired = (fn) => { expiredHandler = fn }

/** Exchange the refresh cookie for a new access token. Resolves to the session or null. */
// Non-sensitive hint that a refresh cookie probably exists (the cookie itself is httpOnly).
const HINT = 'legalai.session'
export const markSession = (on) => { try { if (on) localStorage.setItem(HINT, '1'); else localStorage.removeItem(HINT) } catch { /* private mode */ } }
const hasSessionHint = () => { try { return localStorage.getItem(HINT) === '1' } catch { return true } }

let refreshError = null
export const getRefreshError = () => refreshError

async function rotateSession() {
  try {
    const res = await fetch('/api/auth/refresh', { method: 'POST', credentials: 'include' })
    if (!res.ok) {
      if (res.status !== 401 && res.status !== 403) throw await toError(res)
      accessToken = null
      markSession(false)
      refreshError = null
      return null
    }
    const data = await res.json()
    accessToken = data.access_token
    markSession(true)
    refreshError = null
    return data
  } catch (err) {
    // A temporary outage or rate limit is not an invalidated refresh cookie.
    refreshError = err instanceof ApiError ? err : new ApiError(0, 'network', 'Could not reach the server.')
    return null
  }
}

export function refreshSession({ initial = false } = {}) {
  if (initial && !hasSessionHint()) return Promise.resolve(null)
  if (!refreshing) {
    // Concurrent tabs share a single rotating cookie. Serialize refreshes to prevent replay detection.
    const locks = navigator.locks
    const pending = locks ? locks.request('legalai-session-refresh', rotateSession) : rotateSession()
    refreshing = pending.finally(() => { refreshing = null })
  }
  return refreshing
}

function buildUrl(path, query) {
  const url = new URL(`/api${path}`, window.location.origin)
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, v)
    }
  }
  return url.pathname + url.search
}

async function toError(res) {
  const data = await res.json().catch(() => null)
  const err = data?.error
  return new ApiError(res.status, err?.code, err?.message || 'Something went wrong. Please try again.', err?.details)
}

/**
 * api('/cases', { method, body, form, query, raw })
 * - body: JSON payload; form: FormData; raw: return the Response (for streams / files)
 */
export async function api(path, { method = 'GET', body, form, query, signal, keepalive = false, raw = false } = {}) {
  const url = buildUrl(path, query)
  const send = () => {
    const headers = {}
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`
    let payload
    if (form) payload = form
    else if (body !== undefined) {
      headers['Content-Type'] = 'application/json'
      payload = JSON.stringify(body)
    }
    // keepalive lets a request (e.g. hanging up) finish even while the page is closing.
    return fetch(url, { method, headers, body: payload, credentials: 'include', signal, keepalive })
  }
  let res
  try {
    res = await send()
  } catch (e) {
    if (e.name === 'AbortError') throw e
    throw new ApiError(0, 'network', "Can't reach the server. Check your connection and try again.")
  }
  if (res.status === 401 && !path.startsWith('/auth/login') && !path.startsWith('/auth/register')) {
    await res.text().catch(() => {}) // release the first response before retrying
    const session = await refreshSession()
    if (session) res = await send()
    else if (refreshError) throw refreshError
    else if (accessToken === null && expiredHandler) expiredHandler()
  }
  if (raw) {
    if (!res.ok) throw await toError(res)
    return res
  }
  if (res.status === 204) { await res.text().catch(() => {}); return null }
  if (!res.ok) throw await toError(res)
  return res.json()
}

/** Download a file from an authenticated endpoint (Word exports, CSV tables). */
export async function downloadFile(path, fallbackName = 'download', query, body) {
  const res = await api(path, { raw: true, query, body, method: body === undefined ? 'GET' : 'POST' })
  const blob = await res.blob()
  const cd = res.headers.get('Content-Disposition') || ''
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i) || cd.match(/filename="?([^";]+)"?/i)
  const name = m ? decodeURIComponent(m[1]) : fallbackName
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}

/** Read an NDJSON stream, calling onEvent for each JSON line. */
export async function readNdjson(res, onEvent) {
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let idx
    while ((idx = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, idx).trim()
      buffer = buffer.slice(idx + 1)
      if (line) onEvent(JSON.parse(line))
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer))
}
