// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  clearAccessToken,
  getAccessToken,
  hasAccessToken,
  restoreSession,
  setAccessToken,
} from '@/api/client'
import { clearAuth, requireAuth } from '@/app/guards'

/**
 * P2-8 守卫：access token 只存内存，刷新凭证走 HttpOnly Cookie。
 *
 * 评审结论：token 放 localStorage，任意 XSS 都能把 7 天续期凭证偷走。
 * 新契约：内存 access token + Cookie 刷新；刷新请求不得携带任何 JS 可见凭证。
 */
function okEnvelope(data: unknown) {
  return new Response(
    JSON.stringify({ status: 'ok', code: 'ok', message: 'ok', data }),
    { status: 200, headers: { 'Content-Type': 'application/json' } },
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
  clearAccessToken()
})

describe('token 存储（P2-8）', () => {
  it('access token 只在内存，不写 localStorage', () => {
    setAccessToken('abc')
    expect(getAccessToken()).toBe('abc')
    expect(hasAccessToken()).toBe(true)
    expect(localStorage.getItem('ss_token')).toBeNull()
    clearAccessToken()
    expect(hasAccessToken()).toBe(false)
  })

  it('restoreSession：无内存 token → 用 Cookie 刷新换新 token', async () => {
    localStorage.setItem('ss_user', '{"id":1}') // 登录过留下的非敏感痕迹
    const fetchMock = vi.fn(async () => okEnvelope({ token: 'restored-token' }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(restoreSession()).resolves.toBe(true)
    expect(getAccessToken()).toBe('restored-token')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toContain('/auth/refresh')
    expect(init.credentials).toBe('include')
    // 关键：不得把 refresh token 放进 body（JS 根本不该持有它）
    expect(init.body).toBeUndefined()
  })

  it('restoreSession：刷新失败 → 保持未登录，不抛错', async () => {
    localStorage.setItem('ss_user', '{"id":1}')
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 401 })))
    await expect(restoreSession()).resolves.toBe(false)
    expect(getAccessToken()).toBeNull()
  })

  it('restoreSession：首次访问（无 ss_user）直接判定未登录，不发请求', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    await expect(restoreSession()).resolves.toBe(false)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('已有内存 token 时 restoreSession 不再发请求', async () => {
    setAccessToken('alive')
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    await expect(restoreSession()).resolves.toBe(true)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('clearAuth：清内存 token + 历史 localStorage 凭证 + 当前用户', () => {
    setAccessToken('abc')
    localStorage.setItem('ss_token', 'legacy')
    localStorage.setItem('ss_refresh', 'legacy-refresh')
    localStorage.setItem('ss_user', '{"id":1}')
    clearAuth()
    expect(getAccessToken()).toBeNull()
    expect(localStorage.getItem('ss_token')).toBeNull()
    expect(localStorage.getItem('ss_refresh')).toBeNull()
    expect(localStorage.getItem('ss_user')).toBeNull()
  })

  it('requireAuth：无 token 抛 redirect，有 token 放行', () => {
    expect(() => requireAuth('/')).toThrow()
    setAccessToken('abc')
    expect(() => requireAuth('/')).not.toThrow()
  })
})
