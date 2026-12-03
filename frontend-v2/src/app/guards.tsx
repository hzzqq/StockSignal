import { redirect } from '@tanstack/react-router'
import { clearCurrentUser } from '@/lib/auth'
import { clearAccessToken, hasAccessToken } from '@/api/client'

/**
 * 鉴权守卫。
 * 登录判据是内存里的 access token（P2-8：不再读 localStorage）。
 * 页面刷新后由 main.tsx 在首帧前 restoreSession()（HttpOnly Cookie 换新），
 * 换不到才判定未登录。
 */

/** 未登录则重定向到 /login，并保留来源路由到 search.from */
export function requireAuth(from: string): void {
  if (!hasAccessToken()) {
    throw redirect({ to: '/login', search: { from } })
  }
}

/** 登出：清空内存 token、历史遗留的 localStorage 凭证与当前用户对象 */
export function clearAuth(): void {
  clearAccessToken()
  // 清理历史版本残留（旧实现把 token 写在这里，留着就是 XSS 的现成凭证）
  localStorage.removeItem('ss_token')
  localStorage.removeItem('ss_refresh')
  clearCurrentUser()
}
