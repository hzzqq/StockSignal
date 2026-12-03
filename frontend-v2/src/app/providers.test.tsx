/**
 * providers 全局 401 兜底单测。
 *
 * 背景：client.ts 在 refresh 也失败时抛 `ApiError('unauthorized')`，此前没有全局处理，
 * 用户会停在原页面看满屏「登录已过期」而不回登录页。本文件锁三条行为：
 *  1. 并发多个 401 只通知一次，保留首个来源路径；
 *  2. 已在 /login 时不通知（避免登录页自身 401 触发跳转循环）；
 *  3. 非 unauthorized 错误原样放过，不吞其他错误。
 *
 * 跳转实现由 main.tsx 注入（src/lib/unauthorized.ts），本测只验证识别与去重，
 * 因此不 import 真实 router，避免拖崩 mock 了 TanStack Router 的其他测试。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const notifyUnauthorized = vi.fn((_from: string) => {})

vi.mock('@/lib/unauthorized', () => ({
  notifyUnauthorized: (from: string) => notifyUnauthorized(from),
}))

let mod: typeof import('./providers')
let ApiErrorCls: typeof import('@/api/client').ApiError

beforeEach(async () => {
  vi.clearAllMocks()
  vi.resetModules()
  // 与 providers 在同一模块注册周期内取 ApiError，保证 instanceof 判定成立。
  ApiErrorCls = (await import('@/api/client')).ApiError
  mod = await import('./providers')
})

afterEach(() => {
  window.history.pushState({}, '', '/')
})

describe('handleUnauthorized', () => {
  it('并发多次 401 只通知一次，保留首个来源', () => {
    mod.handleUnauthorized('/stock/research?code=600519')
    mod.handleUnauthorized('/portfolio')

    expect(notifyUnauthorized).toHaveBeenCalledTimes(1)
    expect(notifyUnauthorized).toHaveBeenCalledWith('/stock/research?code=600519')
  })

  it('已在登录页时不通知', () => {
    window.history.pushState({}, '', '/login')
    mod.handleUnauthorized('/x')

    expect(notifyUnauthorized).not.toHaveBeenCalled()
  })
})

describe('handleQueryError', () => {
  it('非 unauthorized 错误原样放过，不通知', () => {
    mod.handleQueryError(new Error('boom'))
    mod.handleQueryError({ code: 'unauthorized' }) // 不是 ApiError 实例，不能误判

    expect(notifyUnauthorized).not.toHaveBeenCalled()
  })

  it('ApiError(unauthorized) 触发通知，来源为当前路径', () => {
    mod.handleQueryError(new ApiErrorCls('unauthorized', '登录已过期，请重新登录'))

    expect(notifyUnauthorized).toHaveBeenCalledTimes(1)
    expect(notifyUnauthorized).toHaveBeenCalledWith('/')
  })
})
