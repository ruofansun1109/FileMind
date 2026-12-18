export interface Rule {
  kind: 'keyword' | 'content' | 'extension'
  match: string
  folder: string
  template: string
  enabled: boolean
}
export interface Prefs {
  rename: boolean
  theme: 'system' | 'light' | 'dark'
  model: string
  rules: Rule[]
  pins: string[]
}
export interface Setup {
  prefs: Prefs
  locations: Record<string, string>
  categories: string[]
}
export interface Row {
  source: string
  name: string
  folder: string
  method: 'rule' | 'ai' | 'local' | 'manual'
  review: boolean
  reason: string
  size: number
  stamp: number
  error: string
  note: string
  checked?: boolean
}
export interface Scan {
  id: string
  path: string
  label: string
  rows: Row[]
  skipped: number
  sample: boolean
  model: string
  fallback: boolean
  errors: number
}
export interface RecordBatch {
  id: string
  root: string
  created: number
  count: number
  remaining: number
  items: { source: string; target: string; undone: boolean }[]
}
export interface Result {
  id: string
  done: number
  failed: { source: string; error: string }[]
}
export type Page = 'home' | 'rules' | 'history' | 'settings'
export type Save = (p: Prefs) => Promise<void>
export type Warn = (message: string) => void
declare global {
  interface Window {
    pywebview?: {
      api: {
        call: (action: string, data: unknown) => Promise<{ ok: boolean; error: string; value: any }>
      }
    }
  }
}
export async function api<T>(action: string, data: unknown = {}): Promise<T> {
  const bridge = window.pywebview?.api
  if (!bridge) throw new Error('请通过 FileMind 桌面程序打开此界面。')
  const answer = await bridge.call(action, data)
  if (!answer.ok) throw new Error(answer.error)
  return answer.value
}
export const message = (e: unknown) => (e instanceof Error ? e.message : '操作未完成，请重试。')
export const basename = (p: string) => p.split(/[\\/]/).pop() || p
export const bytes = (n: number) =>
  n < 1024
    ? n + ' B'
    : n < 1048576
      ? (n / 1024).toFixed(1) + ' KB'
      : (n / 1048576).toFixed(1) + ' MB'
export const when = (n: number) =>
  new Date(n * 1000).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
export const target = (r: Row) => [r.folder, r.name].filter(Boolean).join('/')
