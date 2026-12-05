// @vitest-environment jsdom
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { MarketStrength as MarketStrengthData } from '@/api/schemas/read'
import {
  MarketStrength,
  buildStrengthCsv,
  computePercentile,
  computeSignal,
  normalizeWindow,
} from './MarketStrength'

vi.mock('@/lib/queries', () => ({ useMarketStrength: vi.fn() }))
vi.mock('@/shared/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel?: string }) => (
    <div data-testid="echart" aria-label={ariaLabel} />
  ),
}))

import { useMarketStrength } from '@/lib/queries'

const mocked = vi.mocked(useMarketStrength)
const setState = (o: Record<string, unknown>) =>
  o as unknown as ReturnType<typeof useMarketStrength>

const okData: MarketStrengthData = {
  available: true,
  reason: null,
  days: 180,
  dates: ['2026-02-27', '2026-02-28', '2026-03-01'],
  series: [
    { key: 'sh000001', name: '上证指数', unit: '点', values: [3000, 3030, 3060] },
    { key: 'sz399001', name: '深证成指', unit: '点', values: [10000, 10080, null] },
    { key: 'margin_balance', name: '融资余额', unit: '亿元', values: [18000, 18050, 18120] },
  ],
  data_as_of: '2026-03-01',
  note: '原始序列由前端按区间首个有效值=100 归一化叠加；缺失值断线不补 0。',
}

const unavailableData: MarketStrengthData = {
  available: false,
  reason: '无任何可用序列（网络/数据源均不可用）',
  days: 180,
  dates: [],
  series: [],
  data_as_of: null,
  note: '市场强弱序列加载失败，未编造任何序列。',
}

beforeEach(() => mocked.mockReset())

describe('MarketStrength · 页面四态', () => {
  it('loading 显示加载占位（role=status）', () => {
    mocked.mockReturnValue(setState({ isLoading: true }))
    render(<MarketStrength />)
    expect(screen.getByRole('status')).toBeTruthy()
    expect(screen.getByText(/加载中/)).toBeTruthy()
  })

  it('error 显示错误态（role=alert）', () => {
    mocked.mockReturnValue(setState({ isError: true, error: new Error('市场强弱加载失败') }))
    render(<MarketStrength />)
    expect(screen.getByRole('alert').textContent).toContain('市场强弱加载失败')
  })

  it('available=false → 诚实空态，原因原文透出', () => {
    mocked.mockReturnValue(setState({ data: unavailableData }))
    render(<MarketStrength />)
    expect(screen.getByText(/暂无市场强弱数据/)).toBeTruthy()
    expect(screen.getByText(/网络\/数据源均不可用/)).toBeTruthy()
  })

  it('ok 渲染信号灯/分位/图表/明细表，缺失值显「—」不补 0', () => {
    mocked.mockReturnValue(setState({ data: okData }))
    render(<MarketStrength />)
    expect(screen.getByText('综合信号灯')).toBeTruthy()
    expect(screen.getAllByText(/历史分位/).length).toBeGreaterThan(0)
    expect(screen.getByTestId('echart').getAttribute('aria-label')).toContain('缺失值断线不补0')
    // 深证成指最后一日 null → 表格显示「—」
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
    expect(screen.queryByText('0')).toBeNull()
  })

  it('源码不回流禁用 class，且含 .flow 与派生说明', () => {
    const src = readFileSync(
      resolve(process.cwd(), 'src/features/market/MarketStrength.tsx'),
      'utf8',
    )
    const sep = '-'
    const banned = [
      `text${sep}ss${sep}up`, `text${sep}ss${sep}down`,
      `bg${sep}ss${sep}up`, `bg${sep}ss${sep}down`,
      `bg${sep}sf${sep}card`,
      `rounded${sep}xl`,
    ]
    for (const token of banned) {
      expect(src, `禁用 class 回流：${token}`).not.toContain(token)
    }
    expect(src).toContain('className="flow"')
    expect(src).toContain('派生')
  })
})

describe('MarketStrength · 纯函数', () => {
  it('normalizeWindow 首个有效非零值=100；null 保留；全空返回全 null', () => {
    expect(normalizeWindow([40, 50, 45])).toEqual([100, 125, 112.5])
    expect(normalizeWindow([null, 10, 20])).toEqual([null, 100, 200])
    expect(normalizeWindow([null, null])).toEqual([null, null])
  })

  it('computeSignal：综合偏离 >2 强势 / <-2 弱势 / 其余震荡', () => {
    const up = computeSignal([
      { key: 'a', name: 'A', unit: '', values: [100, 105] },
      { key: 'b', name: 'B', unit: '', values: [100, 106] },
    ])
    expect(up?.level).toBe('strong')
    expect(up?.label).toBe('强势')

    const down = computeSignal([
      { key: 'a', name: 'A', unit: '', values: [100, 95] },
      { key: 'b', name: 'B', unit: '', values: [100, 94] },
    ])
    expect(down?.level).toBe('weak')

    const flat = computeSignal([
      { key: 'a', name: 'A', unit: '', values: [100, 101] },
      { key: 'b', name: 'B', unit: '', values: [100, 100] },
    ])
    expect(flat?.level).toBe('range')

    // 样本不足（<2 个有效值）→ null，不补默认结论
    expect(computeSignal([{ key: 'a', name: 'A', unit: '', values: [100] }])).toBeNull()
  })

  it('computePercentile：单调走强→区间最高位（严格小于计数），单调走弱→0，样本不足→null', () => {
    const rising = computePercentile([
      { key: 'a', name: 'A', unit: '', values: [100, 101, 102, 103] },
      { key: 'b', name: 'B', unit: '', values: [100, 102, 104, 106] },
    ])
    // 4 个样本、当前为最大值：严格小于它的有 3 个 → 75（与 v1 `(comp < cur).sum()` 同口径）
    expect(rising).toBe(75)

    const falling = computePercentile([
      { key: 'a', name: 'A', unit: '', values: [100, 99, 98, 97] },
      { key: 'b', name: 'B', unit: '', values: [100, 98, 96, 94] },
    ])
    expect(falling).toBe(0)

    expect(computePercentile([{ key: 'a', name: 'A', unit: '', values: [100, 101] }])).toBeNull()
  })

  it('buildStrengthCsv 缺失留空、不补 0', () => {
    const csv = buildStrengthCsv(okData.dates, okData.series)
    expect(csv.startsWith('\uFEFF')).toBe(true)
    expect(csv.split('\n')[0]).toContain('日期,上证指数(点),深证成指(点),融资余额(亿元)')
    const line = csv.split('\n').find((l) => l.startsWith('2026-03-01')) ?? ''
    expect(line).toBe('2026-03-01,3060,,18120')
    expect(csv).not.toContain('null')
  })
})
