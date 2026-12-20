import { reactive } from 'vue'

const BASE = '/api/v1'
const TOKEN_KEY = 'pra.token'
const USER_KEY = 'pra.user'

export interface User { id: number; username: string; email: string; role: string }

function read(key: string): string | null {
  try { return localStorage.getItem(key) } catch { return null }
}
function write(key: string, value: string | null) {
  try { value === null ? localStorage.removeItem(key) : localStorage.setItem(key, value) } catch { /* storage unavailable */ }
}

export const session = reactive<{ token: string | null; user: User | null }>({
  token: read(TOKEN_KEY),
  user: (() => { try { return JSON.parse(read(USER_KEY) || 'null') } catch { return null } })(),
})

export function setSession(token: string | null, user: User | null) {
  session.token = token
  session.user = user
  write(TOKEN_KEY, token)
  write(USER_KEY, user ? JSON.stringify(user) : null)
}

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public extra: Record<string, unknown> = {}) {
    super(message)
  }
}

let onUnauthorized: () => void = () => {}
export function setUnauthorizedHandler(handler: () => void) { onUnauthorized = handler }

async function request<T>(method: string, path: string, body?: unknown, raw = false): Promise<T> {
  const headers: Record<string, string> = {}
  if (session.token) headers.Authorization = `Bearer ${session.token}`
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  let response: Response
  try {
    response = await fetch(BASE + path, { method, headers, body: payload })
  } catch {
    throw new ApiError(0, 'network_error', '无法连接服务器，请检查后端是否已启动。')
  }
  if (!response.ok) {
    let error = { code: 'http_error', message: `请求失败（${response.status}）` } as Record<string, any>
    try { error = (await response.json()).error ?? error } catch { /* not JSON */ }
    if (response.status === 401 && path !== '/auth/login') {
      setSession(null, null)
      onUnauthorized()
    }
    const { code, message, ...extra } = error
    throw new ApiError(response.status, code, message, extra)
  }
  if (raw) return response as unknown as T
  const type = response.headers.get('content-type') || ''
  return (type.includes('application/json') ? await response.json() : await response.text()) as T
}

export const api = {
  get: <T = any>(path: string) => request<T>('GET', path),
  post: <T = any>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  put: <T = any>(path: string, body?: unknown) => request<T>('PUT', path, body ?? {}),
  patch: <T = any>(path: string, body?: unknown) => request<T>('PATCH', path, body ?? {}),
  delete: <T = any>(path: string) => request<T>('DELETE', path),
  upload: <T = any>(path: string, form: FormData) => request<T>('POST', path, form),
  blob: async (path: string) => (await request<Response>('GET', path, undefined, true)).blob(),
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return String(error)
}

export function download(name: string, content: string | Blob, type = 'text/markdown;charset=utf-8') {
  const blob = content instanceof Blob ? content : new Blob([content], { type })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
