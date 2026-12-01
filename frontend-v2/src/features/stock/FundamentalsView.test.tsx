// @vitest-environment jsdom
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { http, HttpResponse } from 'msw'
import { handlers } from '@/mocks/handlers'
import { fundamentalsFull, financialsFull } from '@/mocks/fixtures'
import { Providers } from '@/app/providers'
import { FundamentalsView } from './FundamentalsView'

/**
 * 基本面分析 · 已有 E2E（tests/e2e/w4b-pages.test.tsx）已守：完整态、全字段 null、
 * perf 9 字段全 null、perf 整体 null + rows 空、date:null 独立、fund 取数失败。
 * 本文件只补它**没覆盖**的边界：财报（fin）独立失败隔离、双日期双 null 不互兜底、
 * 非法 search.code 回落默认值、fin rows=[] 时主数据不受连累。
 */
vi.mock('@tanstack/react-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@tanstack/react-router')>()
  return {
    ...actual,
    Link: ({ children, className }: { children?: ReactNode; className?: string }) => (
      <a className={className}>{children}</a>
    ),
  }
})

// 页面新增「历史业绩趋势」图后，jsdom 无 canvas 会让真实 EChart 初始化抛错；
// 与 w4b-pages 等兄弟测试一致换轻量替身，不改变本文件任何取数/降级断言。
vi.mock('@/shared/charts/EChart', () => ({
  EChart: ({ height }: { height?: number }) => <div data-testid="echart" style={{ height }} />,
}))

const calls = vi.hoisted(() => ({ list: [] as string[] }))

const server = setupServer(...handlers)

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }))
afterEach(() => {
  server.resetHandlers()
  cleanup()
  calls.list.length = 0
})
afterAll(() => server.close())

const FIND = { timeout: 5000 }
const ok = (data: unknown) =>
  HttpResponse.json({ status: 'ok', code: 'ok', message: 'ok', data })

function recordFundamentals(data: unknown = fundamentalsFull) {
  server.use(
    http.get('/api/v2/read/fundamentals', ({ request }) => {
      calls.list.push(new URL(request.url).searchParams.get('code') ?? '')
      return ok(data)
    }),
  )
}

function renderView(search?: { code?: string }) {
  return render(
    <Providers>
      <FundamentalsView search={search} />
    </Providers>,
  )
}

describe('FundamentalsView · 已有 E2E 未覆盖的独立源/归一化边界', () => {
  it('⚠️ 财报源独立失败 → 财报卡显示错误 alert，主数据与 9 项指标照常渲染', async () => {
    recordFundamentals()
    server.use(
      http.get('/api/v2/read/financials', () =>
        HttpResponse.json(
          { status: 'error', code: 'boom', message: '财报接口 500', data: null },
          { status: 200 },
        ),
      ),
    )
    renderView()

    expect(await screen.findByText('财报接口 500', {}, FIND)).toBeTruthy()
    expect(screen.getByRole('alert')).toBeTruthy()
    expect(screen.getByText('权威数据日：2026-11-06')).toBeTruthy()
    expect(screen.getByTestId('perf-revenue_yi').textContent).not.toBe('缺失')
    // 副源失败不得让整页落进主错误态
    expect(screen.queryByText('暂无基本面数据')).toBeNull()
  })

  it('spot_date / kline_date 双 null → 各自显「—」，绝不互兜底或补日期', async () => {
    recordFundamentals({ ...fundamentalsFull, spot_date: null, kline_date: null })
    renderView()

    expect(
      await screen.findByText('行情快照日 spot_date：—', {}, FIND),
    ).toBeTruthy()
    expect(screen.getByText('K 线数据日 kline_date：—')).toBeTruthy()
    // 两个日期字段都不得借权威数据日 2026-11-06 冒充
    expect(screen.queryByText(/spot_date：2026/)).toBeNull()
    expect(screen.queryByText(/kline_date：2026/)).toBeNull()
  })

  it('非法 search.code → 回落默认 600519，且首帧只按 600519 请求', async () => {
    recordFundamentals()
    renderView({ code: 'abc' })

    await screen.findByText('权威数据日：2026-11-06', {}, FIND)
    expect(screen.getByText('代码 600519')).toBeTruthy()
    expect(calls.list[0]).toBe('600519')
    expect(calls.list).not.toContain('abc')
  })

  it('财报 rows=[] →「暂无财报数据」空态，主数据与 perf 不受连累', async () => {
    recordFundamentals()
    server.use(http.get('/api/v2/read/financials', () => ok({ ...financialsFull, rows: [] })))
    renderView()

    expect(await screen.findByText('暂无财报数据', {}, FIND)).toBeTruthy()
    expect(screen.getByText('rows 为空数组，未做填充')).toBeTruthy()
    expect(screen.getByText('权威数据日：2026-11-06')).toBeTruthy()
    expect(screen.getByTestId('perf-roe').textContent).not.toBe('缺失')
  })

  it('历史业绩趋势卡渲染 8 个可选指标（后端 numeric_cols 全集），切换新指标出图', async () => {
    recordFundamentals()
    renderView()

    await screen.findByText('权威数据日：2026-11-06', {}, FIND)
    const group = screen.getByRole('radiogroup', { name: '选择业绩指标' })
    const radios = within(group).getAllByRole('radio')
    expect(radios.length).toBe(8)
    // 新增的 5 个指标 tab 全部渲染
    for (const m of ['扣非净利润', '每股收益', '净资产收益率', '销售净利率', '销售毛利率', '每股经营现金流']) {
      expect(screen.getByTestId(`metric-${m}`)).toBeTruthy()
    }
    // fixture 已扩列：切换「每股收益」有真实数值 → 图表渲染而非空态
    fireEvent.click(within(group).getByTestId('metric-每股收益'))
    expect(await screen.findByTestId('echart', {}, FIND)).toBeTruthy()
    expect(screen.queryByText(/无有效数值/)).toBeNull()
  })
})
