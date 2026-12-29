import { reactive } from 'vue'
import { i18n, t } from './i18n'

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
  const headers: Record<string, string> = { 'Accept-Language': i18n.locale === 'en' ? 'en' : 'zh-CN' }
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
    throw new ApiError(0, 'network_error', t('无法连接服务器，请检查后端是否已启动。', 'Cannot reach the server. Make sure the backend is running.'))
  }
  if (!response.ok) {
    let error = { code: 'http_error', message: t(`请求失败（${response.status}）`, `Request failed (${response.status})`) } as Record<string, any>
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

const SERVER_MESSAGE_EN: Record<string, string> = {
  '原文锚点未通过核验。': 'The source anchor failed verification.',
  '请选择不同节点和有效关系类型。': 'Choose two different nodes and a valid relation type.',
  '此类科研关系需要可定位的原文证据。': 'This relation type requires citable source evidence.',
  '请通过文献标签或 Wiki 链接修改此关系。': 'Edit this relation via paper tags or Wiki links.',
  '文献不存在。': 'Document not found.',
  '证据必须属于当前文献。': 'Evidence must belong to the current document.',
  '请先在后端配置 LLM_BASE_URL 和 LLM_MODEL。手工 Wiki 和图谱正常可用。': 'Configure LLM_BASE_URL and LLM_MODEL on the backend first. Manual Wiki and graph editing still work.',
  '候选不存在或已处理。': 'This proposal does not exist or has already been handled.',
  '原文证据已失效。': 'Source evidence is no longer valid.',
  '对应论文不存在。': 'The related paper does not exist.',
  'Wiki 已更新，请拒绝旧建议并重新提交。': 'The Wiki changed. Reject this proposal and submit it again.',
  '对应论文 Wiki 不存在。': 'The related paper Wiki does not exist.',
  '任务当前不可重试。': 'This task cannot be retried right now.',
  '外部元数据服务暂不可用，请重试或直接上传本地论文。': 'External metadata service is unavailable. Try again or upload the PDF directly.',
  '请输入有效 DOI。': 'Enter a valid DOI.',
  '笔记不存在。': 'Note not found.',
  '综述已更新，请重新加载最新版本。': 'The review changed. Reload the latest version.',
  '知识节点不存在。': 'Knowledge node not found.',
  'Wiki 页面不存在。': 'Wiki page not found.',
  '请选择节点类型并填写名称。': 'Choose a node type and enter a name.',
  '页面已更新，请重新加载最新版本。': 'This page changed. Reload the latest version.',
  '原文位置无效。': 'Invalid source location.',
  '证据摘录与原文不一致。': 'The evidence excerpt does not match the source.',
  '关系不存在。': 'Relation not found.',
  '请先选择要比较的论文。': 'Select the papers to compare first.',
  '至少需要两篇已索引论文。': 'At least two indexed papers are required.',
  '请选择至少两篇已索引文献。': 'Select at least two indexed documents.',
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (i18n.locale === 'en') return SERVER_MESSAGE_EN[error.message] || error.message
    return error.message
  }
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
