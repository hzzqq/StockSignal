import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MarketSentimentTabbed } from './MarketSentimentTabbed'

vi.mock('@/api/read', () => ({
  getMarketSentiment: vi.fn(),
  getMarketDriversHistory: vi.fn(),
}))
// 驱动力 tab 会渲染 ECharts：jsdom 里真实加载 echarts 会在 teardown 后 resolve 出
// unhandled rejection（Cannot read properties of undefined (reading 'config')）。
vi.mock('@/shared/charts/EChart', () => ({
  EChart: () => null,
}))
import { getMarketDriversHistory, getMarketSentiment } from '@/api/read'
const mocked = vi.mocked(getMarketSentiment)
const mockedDrivers = vi.mocked(getMarketDriversHistory)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const okData = {
  available: true,
  reason: null,
  data_as_of: '2026-03-01',
  temperature: 57.3,
  level: { label: '中性', emoji: '⚖️', color: '#2b8aef' },
  dims: {
    资金: [
      { key: 'margin_net', name: '融资净买入额', unit: '亿元', value: 46.8, spark: [40.2, 58.5, 44.8], heat: 60.1, available: true },
    ],
  },
  unavailable: [],
  note: '综合市场温度由可用指标…',
}

const driversOk = {
  available: true,
  reason: null,
  days: 180,
  dates: ['2026-02-27', '2026-02-28', '2026-03-01'],
  series: [
    { key: 'adr', name: 'ADR', dim: '情绪', unit: '', values: [1.1, 1.25, 1.2] },
  ],
  ref: { key: 'ref', name: '上证(参考)', values: [3000, 3010, 3020] },
  dims: ['情绪'],
  unavailable: [],
  data_as_of: '2026-03-01',
  temperature: 45.5,
  level: { label: '中性', emoji: '⚖️', color: '#2b8aef' },
  swr_stale: null,
  swr_age_s: null,
  swr_note: null,
  cache_fallback: false,
  note: '180 天原始序列测试夹具',
}

beforeEach(() => {
  sessionStorage.clear()
  mocked.mockReset()
  mockedDrivers.mockReset()
  mockedDrivers.mockResolvedValue(driversOk)
})

describe('MarketSentimentTabbed · 双 tab 合并（2026-11-22 侧栏减臃肿）', () => {
  it('默认显示「情绪温度计」tab，渲染温度数据', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<MarketSentimentTabbed />)
    expect(screen.getByRole('tab', { name: '情绪温度计' }).getAttribute('aria-selected')).toBe('true')
    expect(await screen.findByText('综合市场温度')).toBeTruthy()
    expect(screen.getByText('57.3')).toBeTruthy()
  })

  it('切换到「市场驱动力」tab 后渲染五维视图，切换态写 sessionStorage', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<MarketSentimentTabbed />)
    fireEvent.click(screen.getByRole('tab', { name: '市场驱动力' }))
    expect(screen.getByRole('tab', { name: '市场驱动力' }).getAttribute('aria-selected')).toBe('true')
    expect(sessionStorage.getItem('ss_market_tab')).toBe('drivers')
    // 两个视图复用同一端点：切换 tab 后数据仍在（不下架数据）
    expect(mocked).toHaveBeenCalled()
  })

  it('会话内记忆：刷新（重挂载）后仍在上次选中的 tab', () => {
    sessionStorage.setItem('ss_market_tab', 'drivers')
    mocked.mockResolvedValue(okData)
    renderWithClient(<MarketSentimentTabbed />)
    expect(screen.getByRole('tab', { name: '市场驱动力' }).getAttribute('aria-selected')).toBe('true')
  })
})

/**
 * T-1338：15 市场驱动力并入本页 tab 后，选中态只存 sessionStorage（换机器/发链接都丢）。
 * 这里把 tab 也写进 URL：?tab=drivers 打开即落在驱动力，切回默认 tab 时地址栏不留键。
 */
describe('MarketSentimentTabbed · tab 深链（T-1338）', () => {
  it('?tab=drivers 打开即落在市场驱动力，不依赖会话记忆', async () => {
    renderWithClient(<MarketSentimentTabbed search={{ tab: 'drivers' }} />)
    expect(screen.getByRole('tab', { name: '市场驱动力' }).getAttribute('aria-selected')).toBe('true')
    expect(sessionStorage.getItem('ss_market_tab')).toBeNull()
    // 驱动力视图确实渲染了（不是只改了个高亮）
    expect(await screen.findByText(/市场驱动力 · 180 天原始面板/)).toBeTruthy()
  })

  it('切 tab 回写 URL；切回默认 tab 时写空 search（地址栏回到干净）', async () => {
    mocked.mockResolvedValue(okData)
    const onChange = vi.fn()
    renderWithClient(<MarketSentimentTabbed onSearchChange={onChange} />)
    fireEvent.click(screen.getByRole('tab', { name: '市场驱动力' }))
    expect(onChange).toHaveBeenLastCalledWith({ tab: 'drivers' })
    expect(onChange).toHaveBeenCalledTimes(1)
    expect(sessionStorage.getItem('ss_market_tab')).toBe('drivers')

    fireEvent.click(screen.getByRole('tab', { name: '情绪温度计' }))
    expect(onChange).toHaveBeenLastCalledWith({})
    expect(onChange).toHaveBeenCalledTimes(2)
  })

  it('带 ?days=250 切到驱动力：回溯天数不丢，切回来还在', () => {
    mocked.mockResolvedValue(okData)
    const onChange = vi.fn()
    renderWithClient(
      <MarketSentimentTabbed search={{ days: 250 }} onSearchChange={onChange} />,
    )
    fireEvent.click(screen.getByRole('tab', { name: '市场驱动力' }))
    expect(onChange).toHaveBeenCalledWith({ days: 250, tab: 'drivers' })
  })
})
