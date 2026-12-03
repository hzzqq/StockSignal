/**
 * 客户端异常上报（P1-6）。
 *
 * 目标：页面渲染失败 / 未捕获异常 / Promise 拒绝不再只躺在 console 里，
 * 统一上报到后端 `POST /api/client-log`（JSONL 落盘，见 backend/api/client_log_routes.py）。
 *
 * 红线：
 *  - 上报本身**永不抛错、永不阻塞**用户操作（fetch 失败静默）；
 *  - 同一 message + route 在 10s 内只报一次，避免错误风暴刷爆后端；
 *  - 只发白名单字段（message/stack/route/userAgent/source），不发 token/cookie。
 */
import { postClientLog } from '@/api/clientLog'

const DEDUPE_MS = 10_000
const MAX_MESSAGE = 2000
const MAX_STACK = 6000
const MAX_ROUTE = 500
const MAX_UA = 500
const MAX_SOURCE = 100

const seen = new Map<string, number>()

function clip(value: unknown, limit: number): string {
  return typeof value === 'string' ? value.slice(0, limit) : ''
}

export interface ClientErrorContext {
  route?: string
  source?: string
}

/** 上报一条前端异常；任何情况下都不抛错。 */
export function reportClientError(error: unknown, context: ClientErrorContext = {}): void {
  try {
    const message = error instanceof Error ? error.message : String(error ?? '未知错误')
    const stack = error instanceof Error ? (error.stack ?? '') : ''
    const route = context.route ?? (typeof window !== 'undefined' ? window.location.pathname : '')
    const key = `${message}|${route}`
    const now = Date.now()
    const last = seen.get(key)
    if (last !== undefined && now - last < DEDUPE_MS) return
    seen.set(key, now)
    // 有界清理，避免长会话下 Map 只增不减
    if (seen.size > 200) {
      for (const [k, t] of seen) {
        if (now - t >= DEDUPE_MS) seen.delete(k)
      }
    }
    void postClientLog({
      message: clip(message, MAX_MESSAGE),
      stack: clip(stack, MAX_STACK),
      route: clip(route, MAX_ROUTE),
      userAgent: clip(typeof navigator !== 'undefined' ? navigator.userAgent : '', MAX_UA),
      source: clip(context.source ?? '', MAX_SOURCE),
    }).catch(() => {
      /* 上报失败静默：日志链路不得影响页面 */
    })
  } catch {
    /* 上报自身异常同样静默 */
  }
}

/** 安装 window 级兜底监听（error + unhandledrejection），返回卸载函数。 */
export function installGlobalErrorReporting(): () => void {
  if (typeof window === 'undefined') return () => {}
  const onError = (event: ErrorEvent) => {
    reportClientError(event.error ?? event.message, { source: 'window.onerror' })
  }
  const onRejection = (event: PromiseRejectionEvent) => {
    reportClientError(event.reason, { source: 'unhandledrejection' })
  }
  window.addEventListener('error', onError)
  window.addEventListener('unhandledrejection', onRejection)
  return () => {
    window.removeEventListener('error', onError)
    window.removeEventListener('unhandledrejection', onRejection)
  }
}

/** 测试接缝：清空去重表。 */
export function _resetErrorReportStateForTest(): void {
  seen.clear()
}
