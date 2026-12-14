// @vitest-environment jsdom
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { http, HttpResponse } from 'msw'
import { handlers } from '@/mocks/handlers'
import { fundamentalsFull, financialsFull } from '@/mocks/fixtures'
import { Providers } from '@/app/providers'
import { FundamentalsView } from './FundamentalsView'

/**
 * 基本面分析 · 已有 E2E（tests/integration/w4b-pages.test.tsx）已守：完整态、全字段 null、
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
// v2.1 起页面含 1 主图 + 8 迷你图，mock 透出 data-aria 供按语义定位。
vi.mock('@/shared/charts/EChart', () => ({
  EChart: ({ height, ariaLabel }: { height?: number; ariaLabel?: string }) => (
    <div data-testid="echart" data-aria={ariaLabel ?? null} style={{ height }} />
  ),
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
    expect(screen.getByText('该标的暂无财报数据（未做任何填充，不代表业绩为 0）')).toBeTruthy()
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
    // 页面含 1 主图 + 8 迷你图，按主图 aria 语义断言（waitFor 轮询等待切换生效）
    await waitFor(
      () => {
        expect(
          screen
            .getAllByTestId('echart')
            .some((el) => el.getAttribute('data-aria')?.includes('历史每股收益柱状图与同比折线')),
        ).toBe(true)
      },
      { timeout: 5000 },
    )
    expect(screen.queryByText(/无有效数值/)).toBeNull()
  }, 10000)

  it('八指标总览对比：默认渲染 8 个小倍数格；某指标全缺 → 该格空态不画空图', async () => {
    recordFundamentals()
    const first = renderView()

    await screen.findByText('权威数据日：2026-11-06', {}, FIND)
    // fixture 8 指标全有值 → 8 格标题全渲染、无空态
    for (const m of ['营业总收入', '归母净利润', '扣非净利润', '每股收益', '净资产收益率', '销售净利率', '销售毛利率', '每股经营现金流']) {
      expect(screen.getByTestId(`mini-title-${m}`)).toBeTruthy()
    }
    expect(screen.queryAllByText('无有效数值').length).toBe(0)
    first.unmount()

    // rows 缺新指标列 → 对应格诚实空态，其余格照常
    server.use(
      http.get('/api/v2/read/financials', () =>
        ok({
          ...financialsFull,
          rows: financialsFull.rows.map((r: Record<string, unknown>) => {
            const slim: Record<string, unknown> = {}
            for (const k of Object.keys(r)) {
              if (!['扣非净利润', '每股收益', '销售净利率', '销售毛利率', '每股经营现金流'].includes(k)) slim[k] = r[k]
            }
            return slim
          }),
        }),
      ),
    )
    renderView()
    await screen.findByText('权威数据日：2026-11-06', {}, FIND)
    expect(screen.getAllByText('无有效数值').length).toBe(5)
    expect(screen.getByTestId('mini-title-营业总收入')).toBeTruthy()
  }, 10000)
})

describe('FundamentalsView · 时间选择器（近8期 / 近12期 / 全部）', () => {
  const PERIODS12 = [
    '2026-09-30', '2026-06-30', '2026-03-31', '2025-12-31', '2025-09-30', '2025-06-30',
    '2025-03-31', '2024-12-31', '2024-09-30', '2024-06-30', '2024-03-31', '2023-12-31',
  ]

  function makeRows(n: number): Record<string, unknown>[] {
    // 后端倒序口径；值齐全便于聚焦「期数切片」而非诚实空态
    return PERIODS12.slice(0, n).map((p, i) => ({
      报告期: p,
      标签: p,
      营业总收入: 1000 + i * 10,
      营业总收入_同比: 1 + i,
    }))
  }

  function recordFinancials(rows: Record<string, unknown>[]) {
    recordFundamentals()
    server.use(http.get('/api/v2/read/financials', () => ok({ ...financialsFull, rows })))
  }

  it('渲染 3 档范围单选（默认近8期），12 期源默认只显示 8 期', async () => {
    recordFinancials(makeRows(12))
    renderView()

    await screen.findByText('权威数据日：2026-11-06', {}, FIND)
    const group = screen.getByRole('radiogroup', { name: '选择时间范围' })
    const radios = within(group).getAllByRole('radio')
    expect(radios.length).toBe(3)
    for (const key of ['8', '12', 'all']) {
      expect(screen.getByTestId(`range-${key}`)).toBeTruthy()
    }
    expect(screen.getByTestId('range-8').getAttribute('aria-checked')).toBe('true')
    expect(screen.getByTestId('trend-range-status').textContent).toBe(
      '图表范围：近8期（显示 8/12 期）',
    )
  }, 10000)

  it('切换「全部」→ 显示 12/12 期；切换回「近12期」→ 12/12；行数少于档位时如实显示 2/2', async () => {
    recordFinancials(makeRows(12))
    renderView()
    await screen.findByText('权威数据日：2026-11-06', {}, FIND)

    fireEvent.click(screen.getByTestId('range-all'))
    await waitFor(
      () => {
        expect(screen.getByTestId('trend-range-status').textContent).toBe(
          '图表范围：全部（显示 12/12 期）',
        )
      },
      { timeout: 5000 },
    )
    expect(screen.getByTestId('range-all').getAttribute('aria-checked')).toBe('true')

    fireEvent.click(screen.getByTestId('range-12'))
    await waitFor(
      () => {
        expect(screen.getByTestId('trend-range-status').textContent).toBe(
          '图表范围：近12期（显示 12/12 期）',
        )
      },
      { timeout: 5000 },
    )
  }, 10000)

  it('源仅 2 期 → 默认近8期档如实显示 2/2（行数少于档位不虚报）', async () => {
    recordFundamentals() // financials 走默认 fixture（2 期）
    renderView()
    await screen.findByText('权威数据日：2026-11-06', {}, FIND)
    expect(screen.getByTestId('trend-range-status').textContent).toBe(
      '图表范围：近8期（显示 2/2 期）',
    )
  }, 10000)
})
