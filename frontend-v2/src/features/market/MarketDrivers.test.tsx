// @vitest-environment jsdom
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { MarketDriversHistory } from '@/api/schemas/read'
import { MarketDrivers, buildHistoryCsv, deriveCorrelation, normalizeSeries } from './MarketDrivers'

// mock hook（而非真发请求）：三态 + 缺失空态全部由返回值驱动。
vi.mock('@/lib/queries', () => ({ useMarketDriversHistory: vi.fn() }))
// EChart 在 jsdom 下会动态 import 图表包；这里只验证 ariaLabel 与挂载，不渲染 canvas。
vi.mock('@/shared/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel?: string }) => (
    <div data-testid="echart" aria-label={ariaLabel} />
  ),
}))

import { useMarketDriversHistory } from '@/lib/queries'

const mocked = vi.mocked(useMarketDriversHistory)
const setState = (o: Record<string, unknown>) =>
  o as unknown as ReturnType<typeof useMarketDriversHistory>

const okData: MarketDriversHistory = {
  available: true,
  reason: null,
  days: 180,
  dates: ['2026-02-27', '2026-02-28', '2026-03-01'],
  series: [
    { key: 'margin_net', name: '融资净买入额', dim: '资金', unit: '亿元', values: [43.5, 40.2, 46.8] },
    { key: 'north_net', name: '北向净买额', dim: '资金', unit: '亿元', values: [12.3, null, 15.6] },
    { key: 'adr', name: 'ADR', dim: '情绪', unit: '', values: [1.1, 1.25, 1.2] },
  ],
  ref: { key: 'ref', name: '上证(参考)', values: [3000, 3010, 3020] },
  dims: ['资金', '情绪', '估值', '宏观', '技术'],
  unavailable: [{ dim: '宏观', key: 'pmi', reason: 'akshare 限流' }],
  data_as_of: '2026-03-01',
  temperature: 45.5,
  level: { label: '中性', emoji: '⚖️', color: '#2b8aef' },
  swr_stale: null,
  swr_age_s: null,
  swr_note: null,
  cache_fallback: false,
  note: '180 天原始序列按各指标首个有效值=100 归一化叠加；上证为参考线；缺失值不补 0。',
}

const unavailableData: MarketDriversHistory = {
  available: false,
  reason: '无任何可用指标（网络与缓存均不可用）',
  days: 180,
  dates: [],
  series: [],
  ref: null,
  dims: ['资金', '情绪', '估值', '宏观', '技术'],
  unavailable: [],
  data_as_of: null,
  temperature: null,
  level: null,
  note: '市场驱动力 180 天面板加载失败',
}

const missingData: MarketDriversHistory = {
  ...okData,
  data_as_of: null,
  temperature: null,
  level: null,
  series: [okData.series[0]],
  dims: ['资金', '情绪'],
}

beforeEach(() => mocked.mockReset())

describe('MarketDrivers · 180 天原始面板', () => {
  it('loading 显示加载占位（role=status）', () => {
    mocked.mockReturnValue(setState({ isLoading: true }))
    render(<MarketDrivers />)
    expect(screen.getByRole('status')).toBeTruthy()
    expect(screen.getByText(/加载中/)).toBeTruthy()
  })

  it('error 显示错误态（role=alert）', () => {
    mocked.mockReturnValue(setState({ isError: true, error: new Error('市场驱动力加载失败') }))
    render(<MarketDrivers />)
    expect(screen.getByRole('alert').textContent).toContain('市场驱动力加载失败')
  })

  it('available=false → 诚实空态，原因原文透出', () => {
    mocked.mockReturnValue(setState({ data: unavailableData }))
    render(<MarketDrivers />)
    expect(screen.getByText(/暂无市场驱动力数据/)).toBeTruthy()
    expect(screen.getByText(/网络与缓存均不可用/)).toBeTruthy()
  })

  it('ok 渲染五维原始面板 + 上证参考线 + 相关热力 + 不可用指标', () => {
    mocked.mockReturnValue(setState({ data: okData }))
    render(<MarketDrivers />)

    expect(screen.getByText('资金维度 · 归一化叠加（180 天）')).toBeTruthy()
    expect(screen.getByText('情绪维度 · 归一化叠加（180 天）')).toBeTruthy()
    expect(screen.getByText(/口径说明（真实序列，非 40 点派生）/)).toBeTruthy()
    expect(screen.getByText(/akshare 限流/)).toBeTruthy()
    const charts = screen.getAllByTestId('echart')
    expect(charts.length).toBeGreaterThanOrEqual(3)
    expect(charts.some((c) => (c.getAttribute('aria-label') ?? '').includes('上证参考线'))).toBe(true)
    for (const c of charts) expect((c.getAttribute('aria-label') ?? '').length).toBeGreaterThan(8)
  })

  it('SWR 旧值/缓存降级 → 醒目提示，不伪装成实时', () => {
    mocked.mockReturnValue(
      setState({ data: { ...okData, swr_stale: true, swr_note: '进程缓存已过期 42s，展示旧值' } }),
    )
    render(<MarketDrivers />)
    expect(screen.getByText(/进程缓存已过期 42s/)).toBeTruthy()
  })

  it('缺失显「—」：数据日/温度不可得不补 0，空维度显式标注', () => {
    mocked.mockReturnValue(setState({ data: missingData }))
    render(<MarketDrivers />)
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
    expect(screen.getByText(/该维度暂无可用指标/)).toBeTruthy()
    expect(screen.queryByText('0.0')).toBeNull()
  })

  it('无涨跌色黑名单 class、保留 .flow 与多 ariaLabel（真扫源码）', () => {
    const src = readFileSync(
      resolve(process.cwd(), 'src/features/market/MarketDrivers.tsx'),
      'utf8',
    )
    const sep = '-'
    const banned = [
      `text${sep}ss${sep}up`, `text${sep}ss${sep}down`,
      `bg${sep}ss${sep}up`, `bg${sep}ss${sep}down`,
      `border${sep}ss${sep}up`, `border${sep}ss${sep}down`,
      `focus:border${sep}ss${sep}up`,
      `bg${sep}sf${sep}card`,
      `rounded${sep}xl`,
      `border${sep}sf${sep}line${sep}strong`,
    ]
    for (const token of banned) {
      expect(src, `禁用 class 回流：${token}`).not.toContain(token)
    }
    expect(src).toContain('className="flow"')
    expect(src).toContain('派生')
    expect((src.match(/ariaLabel=/g) ?? []).length).toBeGreaterThanOrEqual(2)
  })
})

describe('MarketDrivers · 纯函数', () => {
  it('normalizeSeries 首个有效非零值=100；null 保留；全空返回全 null', () => {
    expect(normalizeSeries([40, 50, 45])).toEqual([100, 125, 112.5])
    expect(normalizeSeries([null, 10, 20])).toEqual([null, 100, 200])
    expect(normalizeSeries([null, null, null])).toEqual([null, null, null])
  })

  it('deriveCorrelation 按日收益率：完全正相关=1，样本不足/常量序列为 null', () => {
    const series = [
      { key: 'a', name: 'A', dim: '资金', unit: '', values: [1, 2, 3, 4] },
      { key: 'b', name: 'B', dim: '资金', unit: '', values: [2, 4, 6, 8] },
      { key: 'c', name: 'C', dim: '情绪', unit: '', values: [1, 1, 1, 1] },
    ]
    const { data } = deriveCorrelation(series)
    const ab = data.find(([x, y]) => x === 1 && y === 0)
    expect(ab?.[2]).toBeCloseTo(1, 5)
    const ac = data.find(([x, y]) => x === 2 && y === 0)
    expect(ac?.[2]).toBeNull()

    const short = deriveCorrelation([
      { ...series[0], values: [1] },
      { ...series[1], values: [2] },
    ]).data.find(([x, y]) => x === 1 && y === 0)
    expect(short?.[2]).toBeNull()
  })

  it('buildHistoryCsv 缺失留空、不补 0，含上证参考列', () => {
    const csv = buildHistoryCsv(okData)
    expect(csv.startsWith('\uFEFF')).toBe(true)
    expect(csv.split('\n')[0]).toContain('日期,上证(参考),融资净买入额(亿元),北向净买额(亿元),ADR')
    const line = csv.split('\n').find((l) => l.startsWith('2026-02-28')) ?? ''
    expect(line).toContain('2026-02-28,3010,40.2,,1.25')
    expect(line).not.toContain('null')
  })
})
