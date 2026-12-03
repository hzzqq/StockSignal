/**
 * 认证失效统一出口单测：注册 / 通知 / 注销。
 *
 * 该模块是 providers 与 router 之间的解耦点——providers 只调 notifyUnauthorized，
 * 具体清态与跳转由 main.tsx 注入，避免 providers 静态依赖 router 拖崩既有测试。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { notifyUnauthorized, setUnauthorizedHandler } from './unauthorized'

describe('unauthorized 统一出口', () => {
  beforeEach(() => {
    setUnauthorizedHandler(null)
  })

  it('未注册 handler 时静默 no-op，不抛错', () => {
    expect(() => notifyUnauthorized('/stock/research')).not.toThrow()
  })

  it('注册后把来源路径原样透传给 handler', () => {
    const calls: string[] = []
    setUnauthorizedHandler((from) => calls.push(from))

    notifyUnauthorized('/stock/research?code=600519')

    expect(calls).toEqual(['/stock/research?code=600519'])
  })

  it('注销后不再回调', () => {
    const fn = vi.fn()
    setUnauthorizedHandler(fn)
    setUnauthorizedHandler(null)

    notifyUnauthorized('/portfolio')

    expect(fn).not.toHaveBeenCalled()
  })
})
