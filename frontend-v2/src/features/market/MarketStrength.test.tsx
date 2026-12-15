// @vitest-environment jsdom
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReactElement } from 'react'
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { MarketStrength as MarketStrengthData } from '@/api/schemas/read'
import {
  MarketStrength,
  buildStrengthCsv,
  computePercentile,
  computeSignal,
  movingAverage,
  normalizeWindow,
} from './MarketStrength'

vi.mock('@/lib/queries', () => ({
  useMarketStrength: vi.fn(),
  useWatchlistAvg: vi.fn(),
}))
vi.mock('@/shared/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel?: string }) => (
    <div data-testid="echart" aria-label={ariaLabel} />
  ),
}))

import { useMarketStrength, useWatchlistAvg } from '@/lib/queries'
/** 页面顶部有 AutoRefreshBar（用 useQueryClient），测试需提供 QueryClient。 */
function renderPage(node: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>)
}


const mocked = vi.mocked(useMarketStrength)
const mockedWl = vi.mocked(useWatchlistAvg)
const setState = (o: Record<string, unknown>) =>
  o as unknown as ReturnType<typeof useMarketStrength>
const setWl = (o: Record<string, unknown>) =>
  o as unknown as ReturnType<typeof useWatchlistAvg>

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

beforeEach(() => {
  mocked.mockReset()
  mockedWl.mockReset().mockReturnValue(
    setWl({ data: undefined, isLoading: false, isError: false, error: null }),
  )
})

describe('MarketStrength · 页面四态', () => {
  it('loading 显示加载占位（role=status）', () => {
    mocked.mockReturnValue(setState({ isLoading: true }))
    renderPage(<MarketStrength />)
    expect(screen.getByRole('status')).toBeTruthy()
    expect(screen.getByText(/加载中/)).toBeTruthy()
  })

  it('error 显示错误态（role=alert）', () => {
    mocked.mockReturnValue(setState({ isError: true, error: new Error('市场强弱加载失败') }))
    renderPage(<MarketStrength />)
    expect(screen.getByRole('alert').textContent).toContain('市场强弱加载失败')
  })

  it('available=false → 诚实空态，原因原文透出', () => {
    mocked.mockReturnValue(setState({ data: unavailableData }))
    renderPage(<MarketStrength />)
    expect(screen.getByText(/暂无市场强弱数据/)).toBeTruthy()
    expect(screen.getByText(/网络\/数据源均不可用/)).toBeTruthy()
  })

  it('ok 渲染信号灯/分位/图表/明细表，缺失值显「—」不补 0', () => {
    mocked.mockReturnValue(setState({ data: okData }))
    renderPage(<MarketStrength />)
    expect(screen.getByText('综合信号灯')).toBeTruthy()
    expect(screen.getAllByText(/历史分位/).length).toBeGreaterThan(0)
    expect(screen.getByTestId('echart').getAttribute('aria-label')).toContain('缺失值断线不补0')
    // 深证成指最后一日 null → 表格显示「—」
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
    expect(screen.queryByText('0')).toBeNull()
  })

  it('开启自选股均值叠加后展示覆盖数量，失败股票如实提示', async () => {
    mocked.mockReturnValue(setState({ data: okData }))
    mockedWl.mockReturnValue(setWl({
      data: {
        available: true,
        dates: ['2026-02-27', '2026-02-28', '2026-03-01'],
        values: [100, 101, 102],
        requested: 3,
        covered: 2,
        missing: ['000002'],
        note: '',
      },
      isLoading: false,
      isError: false,
      error: null,
    }))
    renderPage(<MarketStrength />)
    fireEvent.click(screen.getByLabelText('叠加我的自选股区间归一化均值'))
    expect(await screen.findByText(/已叠加 2\/3 只/)).toBeTruthy()
    expect(screen.getByText(/1 只取数失败已跳过/)).toBeTruthy()
    // 自选股均值只叠加到图表/表格，不参与信号灯（信号仍按原序列计算）
    expect(screen.getByText('综合信号灯')).toBeTruthy()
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

/** T-1335：?window= 深链。区间是唯一写进 URL 的看图维度，入边还原 + 改档回写必须双向成立。 */
describe('MarketStrength · 区间深链（T-1335）', () => {
  it('?window=60 打开即还原到 60 天区间（按钮选中态 + KPI 同步）', () => {
    mocked.mockReturnValue(setState({ data: okData }))
    renderPage(<MarketStrength search={{ window: 60 }} />)
    expect(screen.getByText('窗口 60 天')).toBeTruthy()
    expect(screen.getByText('近 60 天').getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByText('近 180 天').getAttribute('aria-pressed')).toBe('false')
  })

  it('改区间回写 URL；缺省 URL 时回默认 180 天', () => {
    mocked.mockReturnValue(setState({ data: okData }))
    const onChange = vi.fn()
    renderPage(<MarketStrength search={{ window: 30 }} onSearchChange={onChange} />)
    expect(screen.getByText('近 30 天').getAttribute('aria-pressed')).toBe('true')

    fireEvent.click(screen.getByText('近 90 天'))
    expect(onChange).toHaveBeenCalledWith({ window: 90 })
    expect(screen.getByText('窗口 90 天')).toBeTruthy()
  })

  it('不带 search 时默认 180 天（不写 URL 也不影响默认视图）', () => {
    mocked.mockReturnValue(setState({ data: okData }))
    renderPage(<MarketStrength />)
    expect(screen.getByText('窗口 180 天')).toBeTruthy()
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

  it('movingAverage：SMA 在有效值上滚动，null 位置保持断线', () => {
    // min_periods=max(2,floor(3/2))=2
    expect(movingAverage([100, 110, 120, 130], 3)).toEqual([null, 105, 110, 120])
    // null 不参与计算，也不补 0
    expect(movingAverage([100, null, 120, 130], 2)).toEqual([null, null, 110, 125])
    // period<=1 不产出均线
    expect(movingAverage([100, 110], 1)).toEqual([null, null])
  })

  it('movingAverage：EMA(span=p, adjust=False) 以首值为种子，min_periods 前为 null', () => {
    // p=3 → alpha=0.5；有效值 [10,20,30] → 10, 15, 22.5
    expect(movingAverage([10, 20, 30], 3, 'ema')).toEqual([null, 15, 22.5])
  })
})
