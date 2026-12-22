// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render } from '@testing-library/react'
import {
  createMemoryHistory,
  createRouter,
  RouterProvider,
} from '@tanstack/react-router'
import { router as prodRouter, searchSerialization } from '@/app/router'
import { Providers } from '@/app/providers'
import { setAccessToken } from '@/api/client'

/**
 * B6 · /legacy 兼容层已随 v1 退役删除 —— 本文件由 W4-B 的 redirect 正向断言
 * 适配为负断言（不再注册 /legacy 路由），防止兼容层静默回潮。
 *
 * 保留的两组正向用例：
 *  - 直达 /stock/research 的 search 序列化（字符串 code 不丢）；
 *  - 生产 searchSerialization 的纯函数证据。
 */
afterEach(() => cleanup())

/** 用生产同一份 routeTree + 序列化配置构造独立 router，渲染 RouterProvider。 */
async function runFrom(initial: string) {
  setAccessToken('test-token') // 让 appRoute 的 requireAuth 通过，不跳 /login
  const history = createMemoryHistory({ initialEntries: [initial] })
  const router = createRouter({
    routeTree: prodRouter.routeTree,
    history,
    ...searchSerialization,
  })
  render(
    <Providers>
      <RouterProvider router={router as never} />
    </Providers>,
  )
  // 给 router 渲染留出稳定窗口（若 /legacy 被重新注册，这里会发生 redirect）
  for (let i = 0; i < 5; i++) {
    await new Promise((r) => setTimeout(r, 20))
  }
  return { router, history }
}

describe('B6 · /legacy 兼容层已删除（负断言：不再注册该路由）', () => {
  it('/legacy 不再 redirect 到 /stock/research，也不存在 view/code 映射', async () => {
    const { history } = await runFrom('/legacy?pick_stock=600519')
    // 未注册路径走 notFound，pathname 保持原样；绝不发生 W4-B 的 redirect 行为
    expect(history.location.pathname).not.toBe('/stock/research')
    expect(history.location.search).not.toContain('view=')
    expect(history.location.search).not.toContain('code=')
  })

  it('/legacy?hub_gyj_view=🔬 深度分析 同样无映射入口', async () => {
    const { history } = await runFrom('/legacy?hub_gyj_view=' + encodeURIComponent('🔬 深度分析'))
    expect(history.location.pathname).not.toBe('/stock/research')
    // hub_gyj_view 字面量含 'view='，须按独立键名断言映射键不存在
    expect(history.location.search).not.toMatch(/[?&]view=(quick|deep)/)
    expect(history.location.search).not.toMatch(/[?&]code=/)
  })
})

describe('B6 · 保留的序列化证据（生产 searchSerialization）', () => {
  it('直达 /stock/research?view=deep&code=600519：URL 不被 rewrite，首帧 search 拿到字符串 code', async () => {
    const { router, history } = await runFrom('/stock/research?view=deep&code=600519')
    expect(history.location.pathname).toBe('/stock/research')
    expect(history.location.search).toBe('?view=deep&code=600519')
    const search = router.state.location.search as Record<string, unknown>
    expect(search.view).toBe('deep')
    expect(search.code).toBe('600519') // 字符串，不是 number
  })

  it('parseSearch 把纯数字 code 保持为字符串（不再 JSON.parse 成 number）', () => {
    expect(searchSerialization.parseSearch('?pick_stock=600519&code=600519')).toEqual({
      pick_stock: '600519',
      code: '600519',
    })
    expect(searchSerialization.parseSearch('?pick_stock=000001')).toEqual({
      pick_stock: '000001',
    })
  })

  it('stringifySearch 不给纯数字串加 JSON 引号', () => {
    expect(searchSerialization.stringifySearch({ view: 'quick', code: '600519' })).toBe(
      '?view=quick&code=600519',
    )
    expect(searchSerialization.stringifySearch({ view: 'deep' })).toBe('?view=deep')
  })
})
