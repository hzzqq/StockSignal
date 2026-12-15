import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AutoRefreshBar } from './AutoRefresh'

/**
 * 自动刷新（T-1331 / T-1332）：v1 盯盘类页面 60s 自动刷新，v2 补开关。
 * 锁五条：① 默认关，推进多久都不刷；② 开启后按间隔失效查询；
 * ③ 页面隐藏时暂停、切回来立即补一次；④ 关闭后停止，且「立即刷新」始终可用；
 * ⑤ 只刷 `['read', ...]` 数据查询，不碰登录态 / 搜索建议。
 */
function renderBar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const spy = vi.spyOn(client, 'invalidateQueries').mockImplementation(async () => undefined)
  render(
    <QueryClientProvider client={client}>
      <AutoRefreshBar />
    </QueryClientProvider>,
  )
  return spy
}

/** 选间隔（按钮组）：'60 秒' / '120 秒' / '关'。 */
function pick(label: string) {
  fireEvent.click(screen.getByRole('button', { name: label }))
}

/** 取最近一次 invalidateQueries 的 predicate 并求值（判断到底刷了哪些 query）。 */
function lastPredicateHits(spy: ReturnType<typeof renderBar>, key: unknown[]): boolean {
  const call = spy.mock.calls.at(-1)?.[0]
  const predicate = call?.predicate
  if (!predicate) throw new Error('未按 predicate 调用 invalidateQueries')
  return predicate({ queryKey: key } as never)
}

/** 模拟页面可见性（jsdom 默认 hidden=false）。 */
function setHidden(hidden: boolean) {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden })
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

/** 推进假时钟并把 React 的状态更新刷进 DOM（定时器回调在 act 外不会自动 flush）。 */
function advance(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms)
  })
}

beforeEach(() => {
  vi.useFakeTimers()
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => false })
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  cleanup()
})

describe('AutoRefreshBar', () => {
  it('默认关闭（「关」按下）：推进 10 分钟也不触发重取，并如实说明是快照', () => {
    const spy = renderBar()
    expect(screen.getByRole('button', { name: '关' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByText(/当前为进入页面时的快照，不会自己更新/)).toBeTruthy()
    advance(10 * 60_000)
    expect(spy).not.toHaveBeenCalled()
  })

  it('选 60 秒后按间隔重取：60s 一次、120s 两次，并显示上次刷新时刻', () => {
    const spy = renderBar()
    pick('60 秒')
    expect(screen.getByRole('button', { name: '60 秒' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByText(/每 60 秒重取/)).toBeTruthy()
    advance(60_000)
    expect(spy).toHaveBeenCalledTimes(1)
    advance(60_000)
    expect(spy).toHaveBeenCalledTimes(2)
    expect(screen.getByText(/上次刷新/)).toBeTruthy()
  })

  it('只刷只读数据查询：read 命中，登录态 / 搜索建议 / 健康检查不刷', () => {
    const spy = renderBar()
    pick('60 秒')
    advance(60_000)
    expect(lastPredicateHits(spy, ['read', 'watch'])).toBe(true)
    expect(lastPredicateHits(spy, ['read', 'fund-flow'])).toBe(true)
    expect(lastPredicateHits(spy, ['auth', 'me'])).toBe(false)
    expect(lastPredicateHits(spy, ['stock-search', '600519', 10])).toBe(false)
    expect(lastPredicateHits(spy, ['health'])).toBe(false)
  })

  it('页面隐藏时暂停，切回可见立即补刷一次', () => {
    const spy = renderBar()
    pick('60 秒')
    setHidden(true)
    advance(5 * 60_000)
    expect(spy).not.toHaveBeenCalled()
    // 回到前台：visibilitychange 触发立即补一次
    setHidden(false)
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('改回「关」后不再重取；「立即刷新」在关闭状态下仍可用', () => {
    const spy = renderBar()
    pick('60 秒')
    advance(60_000)
    expect(spy).toHaveBeenCalledTimes(1)
    pick('关')
    advance(10 * 60_000)
    expect(spy).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByText('立即刷新'))
    expect(spy).toHaveBeenCalledTimes(2)
  })
})
