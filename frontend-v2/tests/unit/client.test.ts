// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  apiFetch,
  ApiError,
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from '@/api/client'

/**
 * apiFetch 错误通道守卫。
 * 真实故障（2026-11-09）：非 JSON 的 502/504/HTML 网关错误页直接走 res.json()，
 * 抛 SyntaxError，HTTP 状态与响应片段全丢，页面只显示 "Unexpected token <"。
 */
function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, statusText: 'x', headers: { 'Content-Type': 'application/json' } })
}

function envelope(status: 'ok' | 'error', code: string, message: string, data: unknown) {
  return { status, code, message, data }
}

afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.clear()
  clearAccessToken()
})

describe('apiFetch · 非 JSON / 非信封错误必须保留 HTTP 状态', () => {
  it('502 HTML 网关错误页 → ApiError(http_error)，带状态码与响应片段', async () => {
    // 每个请求返回全新 Response：Response body 只能消费一次，复用会让守卫假失败。
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(
      new Response('<html><body>502 Bad Gateway</body></html>', { status: 502, statusText: 'Bad Gateway' }),
    )))
    const err = await apiFetch('/v2/read/daily-snapshot').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).code).toBe('http_error')
    expect((err as ApiError).message).toContain('HTTP 502')
    expect((err as ApiError).message).toContain('502 Bad Gateway')
  })

  it('504 空响应 → 明确写出「空响应」，不是 SyntaxError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(new Response('', { status: 504 }))))
    await expect(apiFetch('/whatever')).rejects.toMatchObject({
      code: 'http_error',
      message: expect.stringContaining('空响应'),
    })
  })

  it('502 空响应 → 保留状态码/片段，并提示拉起 5050 后端（2026-11-22 真机故障）', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(new Response('', { status: 502, statusText: 'Bad Gateway' }))))
    const err = await apiFetch('/v2/read/six-dim?code=600519').catch((e: unknown) => e)
    expect((err as ApiError).code).toBe('http_error')
    expect((err as ApiError).message).toContain('HTTP 502')
    expect((err as ApiError).message).toContain('空响应')
    expect((err as ApiError).message).toContain('start_frontend_v2.bat')
    expect((err as ApiError).message).toContain('5050')
  })

  it('502 非空 HTML 网关页 → 不追加「未启动」猜测（有响应体说明不是空响应场景）', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(
      new Response('<html>gateway</html>', { status: 502, statusText: 'Bad Gateway' }),
    )))
    const err = await apiFetch('/x').catch((e: unknown) => e)
    expect((err as ApiError).message).toContain('<html>')
    expect((err as ApiError).message).not.toContain('start_frontend_v2.bat')
  })

  it('200 但不是统一信封 → 带 HTTP 200 和原始片段，不静默当成功', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(jsonResponse(200, { foo: 1 }))))
    const err = await apiFetch('/whatever').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).code).toBe('http_error')
    expect((err as ApiError).message).toContain('HTTP 200')
    expect((err as ApiError).message).toContain('不符合统一信封')
  })
})

describe('apiFetch · 正常与业务错误通道不回退', () => {
  it('合法 ok 信封 → 原样返回 data', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(200, envelope('ok', 'ok', 'ok', { a: 1 }))))
    await expect(apiFetch<{ a: number }>('/x')).resolves.toEqual({ a: 1 })
  })

  it('后端业务错误信封 → ApiError 带后端 code 与 message', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(200, envelope('error', 'not_found', '数据文件缺失', null))))
    await expect(apiFetch('/x')).rejects.toMatchObject({
      code: 'not_found',
      message: '数据文件缺失',
    })
  })

  it('401 → 用 HttpOnly Cookie 刷新（不传 body）后重试，新 token 只进内存', async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = []
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init })
      if (calls.length === 1) return new Response('', { status: 401 })
      if (calls.length === 2) return jsonResponse(200, envelope('ok', 'ok', 'ok', { token: 'new-token' }))
      return jsonResponse(200, envelope('ok', 'ok', 'ok', { hit: true }))
    })
    vi.stubGlobal('fetch', fetchMock)
    await expect(apiFetch<{ hit: boolean }>('/x')).resolves.toEqual({ hit: true })
    expect(calls).toHaveLength(3)
    expect(calls[1].url).toContain('/auth/refresh')
    // 刷新凭证在 Cookie 里：不得再把 refresh token 塞进 body
    expect(calls[1].init?.body).toBeUndefined()
    expect(calls[1].init?.credentials).toBe('include')
    expect(getAccessToken()).toBe('new-token')
    expect(localStorage.getItem('ss_token')).toBeNull()
  })

  it('401 且刷新失败 → 清空内存 token 并抛 unauthorized', async () => {
    setAccessToken('stale')
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 401 })))
    await expect(apiFetch('/x')).rejects.toMatchObject({ code: 'unauthorized' })
    expect(getAccessToken()).toBeNull()
  })

  it('登录 401 是凭据错误：透传后端 message，且不触发 refresh（2026-12-09 交互回归缺陷）', async () => {
    const fetchMock = vi.fn(async () => jsonResponse(401, envelope('error', 'invalid_credentials', '用户名或密码错误', null)))
    vi.stubGlobal('fetch', fetchMock)
    await expect(apiFetch('/auth/login', { method: 'POST', body: '{}' })).rejects.toMatchObject({
      code: 'invalid_credentials',
      message: '用户名或密码错误',
    })
    // 只发一次登录请求，不得再发 /auth/refresh
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})

describe('ApiError 形态', () => {
  it('保留 code / reason 字段供上层分流', () => {
    const e = new ApiError('unauthorized', '请重新登录')
    expect(e).toBeInstanceOf(Error)
    expect(e.name).toBe('ApiError')
    expect(e.code).toBe('unauthorized')
    expect(e.reason).toBe('请重新登录')
  })
})

describe('apiFetch · Content-Type 只随 body 注入（P2-3）', () => {
  it('GET 不注入 Content-Type（避免跨域直连时触发 OPTIONS 预检）', async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(jsonResponse(200, envelope('ok', 'ok', 'ok', { x: 1 }))),
    )
    vi.stubGlobal('fetch', fetchMock)
    await apiFetch('/x')
    const init = fetchMock.mock.calls[0]?.[1] as RequestInit
    expect(new Headers(init.headers).get('Content-Type')).toBeNull()
  })

  it('带 body 的 POST 仍注入 application/json', async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(jsonResponse(200, envelope('ok', 'ok', 'ok', { x: 1 }))),
    )
    vi.stubGlobal('fetch', fetchMock)
    await apiFetch('/x', { method: 'POST', body: JSON.stringify({ a: 1 }) })
    const init = fetchMock.mock.calls[0]?.[1] as RequestInit
    expect(new Headers(init.headers).get('Content-Type')).toBe('application/json')
  })
})
