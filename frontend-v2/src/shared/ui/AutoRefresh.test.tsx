import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { QueryKey } from '@tanstack/react-query'
import { AutoRefreshBar } from './AutoRefresh'

/**
 * 自动刷新（T-1331）：v1 盯盘页 60s 自动刷新，v2 补开关。
 * 锁四条：① 默认关，推进多久都不刷；② 开启后按间隔失效查询；
 * ③ 页面隐藏时暂停、切回来立即补一次；④ 关闭后停止，且「立即刷新」始终可用。
 */
const KEYS: QueryKey[] = [['read', 'watch']]

function renderBar(onInvalidate: () => void) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  vi.spyOn(client, 'invalidateQueries').mockImplementation(async () => {
    onInvalidate()
    return undefined
  })
  const utils = render(
    <QueryClientProvider client={client}>
      <AutoRefreshBar queryKeys={KEYS} />
    </QueryClientProvider>,
  )
  return { client, ...utils }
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
  it('默认关闭：推进 10 分钟也不触发任何重取，并如实说明是快照', () => {
    const spy = vi.fn()
    renderBar(spy)
    expect(screen.getByText(/当前为进入页面时的快照，不会自己更新/)).toBeTruthy()
    advance(10 * 60_000)
    expect(spy).not.toHaveBeenCalled()
  })

  it('选 60 秒后按间隔重取：60s 一次、120s 两次，并显示上次刷新时刻', () => {
    const spy = vi.fn()
    renderBar(spy)
    fireEvent.change(screen.getByLabelText('自动刷新间隔'), { target: { value: '60000' } })
    expect(screen.getByText(/每 60 秒重取/)).toBeTruthy()
    advance(60_000)
    expect(spy).toHaveBeenCalledTimes(1)
    advance(60_000)
    expect(spy).toHaveBeenCalledTimes(2)
    expect(screen.getByText(/上次刷新/)).toBeTruthy()
  })

  it('页面隐藏时暂停，切回可见立即补刷一次', () => {
    const spy = vi.fn()
    renderBar(spy)
    fireEvent.change(screen.getByLabelText('自动刷新间隔'), { target: { value: '60000' } })
    setHidden(true)
    advance(5 * 60_000)
    expect(spy).not.toHaveBeenCalled()
    // 回到前台：visibilitychange 触发立即补一次
    setHidden(false)
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('改回关闭后不再重取；「立即刷新」在关闭状态下仍可用', () => {
    const spy = vi.fn()
    renderBar(spy)
    fireEvent.change(screen.getByLabelText('自动刷新间隔'), { target: { value: '60000' } })
    advance(60_000)
    expect(spy).toHaveBeenCalledTimes(1)
    fireEvent.change(screen.getByLabelText('自动刷新间隔'), { target: { value: '0' } })
    advance(10 * 60_000)
    expect(spy).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByText('立即刷新'))
    expect(spy).toHaveBeenCalledTimes(2)
  })
})
