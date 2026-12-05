// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { EtfScreener as EtfScreenerData, EtfScreenerRow } from '@/api/schemas/read'
import {
  DEFAULT_FILTER,
  EtfScreener,
  buildEtfCsv,
  filterEtfs,
} from './EtfScreener'

vi.mock('@/lib/queries', () => ({ useEtfScreener: vi.fn() }))
vi.mock('@/shared/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel?: string }) => (
    <div data-testid="echart" aria-label={ariaLabel} />
  ),
}))

import { useEtfScreener } from '@/lib/queries'

const mocked = vi.mocked(useEtfScreener)
const setState = (o: Record<string, unknown>) =>
  o as unknown as ReturnType<typeof useEtfScreener>

const rows: EtfScreenerRow[] = [
  { code: '510300', name: '沪深300ETF', price: 3.92, change_pct: 0.45, amount_yi: 2850, turnover_rate: 0.15 },
  { code: '159915', name: '创业板ETF', price: 2.18, change_pct: 1.12, amount_yi: 980, turnover_rate: 0.21 },
  { code: '512760', name: '芯片ETF', price: 1.12, change_pct: 3.04, amount_yi: 176, turnover_rate: 0.5 },
  { code: '518880', name: '黄金ETF', price: 5.46, change_pct: -0.42, amount_yi: 320, turnover_rate: null },
  { code: '513100', name: '纳指ETF', price: null, change_pct: null, amount_yi: 130, turnover_rate: 0.6 },
]

const okData: EtfScreenerData = {
  available: true,
  reason: null,
  source: 'akshare fund_etf_spot_em',
  fetched_at: '2026-03-01T15:00:00',
  count: rows.length,
  rows,
  note: '实时 ETF 行情快照；缺失字段显「—」，不补 0。',
}

const unavailableData: EtfScreenerData = {
  available: false,
  reason: 'RuntimeError: network down',
  source: null,
  fetched_at: null,
  count: 0,
  rows: [],
  note: 'ETF 实时行情取数失败，未使用任何合成/示例数据。',
}

beforeEach(() => mocked.mockReset())

describe('EtfScreener · 页面四态', () => {
  it('loading 显示加载占位', () => {
    mocked.mockReturnValue(setState({ isLoading: true }))
    render(<EtfScreener />)
    expect(screen.getByRole('status')).toBeTruthy()
  })

  it('error 显示错误态', () => {
    mocked.mockReturnValue(setState({ isError: true, error: new Error('ETF 加载失败') }))
    render(<EtfScreener />)
    expect(screen.getByRole('alert').textContent).toContain('ETF 加载失败')
  })

  it('available=false → 诚实空态，不用合成样本兜底', () => {
    mocked.mockReturnValue(setState({ data: unavailableData }))
    render(<EtfScreener />)
    expect(screen.getByText(/暂无 ETF 行情/)).toBeTruthy()
    expect(screen.getByText(/network down/)).toBeTruthy()
  })

  it('ok 渲染统计/筛选控件/明细表；缺失字段显「—」，不补 0', () => {
    mocked.mockReturnValue(setState({ data: okData }))
    render(<EtfScreener />)
    expect(screen.getByText('ETF / 基金筛选器')).toBeTruthy()
    // 涨跌幅缺失（纳指）无法满足默认区间，不进入结果（与 v1 NaN 比较口径一致）
    expect(screen.getByText(/筛选结果（4 只）/)).toBeTruthy()
    // 黄金 ETF 换手率缺失 → 表格显「—」
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
    expect(screen.queryByText('0.00%')).toBeNull()
  })

  it('关键字筛选：输入「芯片」后只剩 1 只', () => {
    mocked.mockReturnValue(setState({ data: okData }))
    render(<EtfScreener />)
    const input = screen.getByPlaceholderText(/沪深300/)
    fireEvent.change(input, { target: { value: '芯片' } })
    expect(screen.getByText(/筛选结果（1 只）/)).toBeTruthy()
  })
})

describe('EtfScreener · 纯函数', () => {
  it('filterEtfs：关键字/涨跌幅/最小成交额过滤，缺失值排序置底', () => {
    const byKw = filterEtfs(rows, { ...DEFAULT_FILTER, keyword: '300' })
    expect(byKw.map((r) => r.code)).toEqual(['510300'])

    const byChg = filterEtfs(rows, { ...DEFAULT_FILTER, minChg: 1, maxChg: 10 })
    expect(byChg.map((r) => r.code)).toEqual(['159915', '512760'])

    const byAmt = filterEtfs(rows, { ...DEFAULT_FILTER, minAmount: 500 })
    expect(byAmt.map((r) => r.code)).toEqual(['510300', '159915'])

    // 涨跌幅缺失（纳指）无法满足区间条件，默认即被排除（与 v1 NaN 比较口径一致）
    expect(byChg.map((r) => r.code)).not.toContain('513100')

    // 按涨跌幅升序
    const asc = filterEtfs(rows, { ...DEFAULT_FILTER, sortKey: 'change_pct', asc: true })
    expect(asc[0].code).toBe('518880')
    expect(asc[asc.length - 1].code).toBe('512760')
  })

  it('buildEtfCsv：表头/缺失留空，不输出 null', () => {
    const csv = buildEtfCsv(rows)
    expect(csv.startsWith('\uFEFF')).toBe(true)
    expect(csv.split('\n')[0]).toBe('\uFEFF代码,名称,最新价,涨跌幅(%),成交额(亿元),换手率(%)')
    const last = csv.split('\n').find((l) => l.startsWith('513100')) ?? ''
    expect(last).toBe('513100,纳指ETF,,,130,0.6')
    expect(csv).not.toContain('null')
  })
})
