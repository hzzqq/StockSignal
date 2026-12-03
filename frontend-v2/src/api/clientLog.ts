/**
 * 前端异常上报端点的唯一出口（P1-6）。
 *
 * ⚠️ 刻意**不走** apiFetch / apiMutate：那套会做 401 单飞刷新，刷新失败还会
 * clearAuth 并跳登录——一条后台日志上报绝不能把用户踢下线。因此这里用裸 fetch，
 * 失败由调用方静默吞掉（见 lib/errorReport.ts）。
 * 守卫 tests/unit/backend-write-coverage.test.ts 的 LEGACY 清单已登记本文件。
 */
const CLIENT_LOG_PATH = '/client-log'

export interface ClientLogPayload {
  message: string
  stack: string
  route: string
  userAgent: string
  source: string
}

export function postClientLog(payload: ClientLogPayload): Promise<Response> {
  const base: string = import.meta.env.VITE_API_BASE ?? '/api'
  return fetch(`${base}${CLIENT_LOG_PATH}`, {
    method: 'POST',
    credentials: 'include',
    keepalive: true,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}
