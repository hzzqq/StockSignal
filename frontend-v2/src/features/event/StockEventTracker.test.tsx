import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { EChartsOption } from 'echarts'
import { StockEventTracker, EVENT_LEVEL_COLORS, EVENT_LEVEL_COLORS_LIGHT, levelColor } from './StockEventTracker'

/** 捕获 EChart 收到的 option，用于证明无日期事件确实被时间轴排除。 */
const chartState = vi.hoisted(() => ({ latestOption: null as EChartsOption | null }))

vi.mock('@/api/read', () => ({
  getStockEvents: vi.fn(),
  getEventFactorSignal: vi.fn(),
}))
vi.mock('@/api/stockSearch', () => ({ getStockSearch: vi.fn() }))
vi.mock('@/shared/charts/EChart', () => ({
  EChart: (props: { option: EChartsOption; ariaLabel?: string }) => {
    chartState.latestOption = props.option
    return <div role="img" aria-label={props.ariaLabel} data-testid="mock-echart" />
  },
}))

import { getStockEvents, getEventFactorSignal } from '@/api/read'
import { getStockSearch } from '@/api/stockSearch'

const mockedEvents = vi.mocked(getStockEvents)
const mockedFactor = vi.mocked(getEventFactorSignal)
const mockedSearch = vi.mocked(getStockSearch)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

/** 用原生 6 位代码回车选中（StockSearchInput 的 allowRawCode 路径），不臆造名称。 */
function pickCode(code = '600519') {
  const input = screen.getByRole('combobox')
  fireEvent.change(input, { target: { value: code } })
  fireEvent.keyDown(input, { key: 'Enter' })
}

const okData = {
  code: '600519',
  name: '贵州茅台',
  date: '2026-11-23',
  available: true,
  events: [
    {
      date: '2026-11-20',
      title: '茅台提价公告',
      source: '上交所公告',
      url: 'https://example.com/maotai-up',
      sentiment: '正面',
      level: '大利好',
      score: 0.62,
      is_major: true,
    },
    {
      date: '2026-11-18',
      title: '渠道需求下滑担忧',
      source: '财联社',
      url: 'http://example.com/maotai-down',
      sentiment: '负面',
      level: '小利空',
      score: -0.22,
      is_major: false,
    },
  ],
  distribution: { 正面: 1, 负面: 1, 中性: 0 },
  count: 2,
  note: '事件来自公开渠道，仅供参考，不构成投资建议。',
}

const factorUnavailable = {
  available: false,
  symbol: '600519',
  reason: '演示：五源无信号',
}

beforeEach(() => {
  mockedEvents.mockReset()
  mockedFactor.mockReset()
  mockedSearch.mockReset()
  mockedSearch.mockResolvedValue([])
  // 默认因子走诚实降级态，避免既有事件用例被假评分干扰。
  mockedFactor.mockResolvedValue(factorUnavailable as never)
  chartState.latestOption = null
})

describe('StockEventTracker · 个股事件时间轴诚实渲染', () => {
  it('真数据：标题、五档徽章、时间轴容器、分布数字与 note 原文', async () => {
    mockedEvents.mockResolvedValue(okData)
    renderWithClient(<StockEventTracker />)
    pickCode()

    expect(await screen.findByText('茅台提价公告')).toBeTruthy()
    expect(screen.getByText('渠道需求下滑担忧')).toBeTruthy()
    expect(screen.getByText('大利好')).toBeTruthy()
    expect(screen.getByText('小利空')).toBeTruthy()
    // is_major 醒目样式：额外「重大」标记
    expect(screen.getByText('·重大')).toBeTruthy()

    // 时间轴容器存在（EChart 被替换为可断言的容器）
    expect(screen.getByTestId('stock-event-timeline')).toBeTruthy()
    expect(screen.getByRole('img', { name: /时间轴/ })).toBeTruthy()

    // 分布是真实计数：1 / 1 / 0（0 为真实计数，不是缺失补零）
    expect(within(screen.getByTestId('dist-正面')).getByText('1')).toBeTruthy()
    expect(within(screen.getByTestId('dist-负面')).getByText('1')).toBeTruthy()
    expect(within(screen.getByTestId('dist-中性')).getByText('0')).toBeTruthy()

    expect(screen.getByText('0.62')).toBeTruthy()
    expect(screen.getByText('-0.22')).toBeTruthy()
    expect(screen.getByText(okData.note)).toBeTruthy()
    expect(mockedEvents).toHaveBeenCalledWith('600519', 50)

    const links = screen.getAllByRole('link')
    expect(links).toHaveLength(2)
    expect(links[0].getAttribute('href')).toBe('https://example.com/maotai-up')
  })

  it('空态：available=false 且 events=[] 时如实显示，不渲染假事件', async () => {
    mockedEvents.mockResolvedValue({
      ...okData,
      available: false,
      events: [],
      distribution: { 正面: 0, 负面: 0, 中性: 0 },
      count: 0,
    })
    renderWithClient(<StockEventTracker />)
    pickCode()

    // 因子区块与事件区块各有一次「未做任何填充」提示（新增 I3 区块）
    expect((await screen.findAllByText(/未做任何填充/)).length).toBeGreaterThanOrEqual(1)
    expect(screen.queryByText('茅台提价公告')).toBeNull()
    expect(screen.queryByTestId('stock-event-timeline')).toBeNull()
    expect(screen.queryByText('情感分布')).toBeNull()
  })

  it('缺失字段：显示 —、无 NaN/undefined 泄漏，无日期事件不进时间轴', async () => {
    mockedEvents.mockResolvedValue({
      ...okData,
      events: [
        {
          date: '2026-11-20',
          title: '有日期但缺评分与链接',
          source: null,
          url: null,
          sentiment: '中性',
          level: '小利好',
          score: null,
          is_major: false,
        },
        {
          date: null,
          title: '无日期事件',
          source: null,
          url: 'javascript:alert(1)',
          sentiment: '中性',
          level: '大利空',
          score: null,
          is_major: false,
        },
      ],
      distribution: undefined,
      count: 2,
    })
    renderWithClient(<StockEventTracker />)
    pickCode()

    expect(await screen.findByText('有日期但缺评分与链接')).toBeTruthy()
    expect(screen.getByText('无日期事件')).toBeTruthy()

    // date / source / score / 三维分布缺失一律 '—'
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(4)
    expect(document.body.textContent).not.toMatch(/NaN|undefined/)

    // 时间轴只纳入 1 条（有日期那条），并如实说明跳过数
    expect(screen.getByText(/1 条无日期事件未纳入时间轴/)).toBeTruthy()
    const series = (
      chartState.latestOption as unknown as { series?: Array<{ data?: unknown[] }> }
    )?.series
    expect(series?.[0]?.data).toHaveLength(1)

    // 伪协议 URL 不渲染成链接；distribution 整体缺失不得补 0
    expect(screen.queryByRole('link', { name: '无日期事件' })).toBeNull()
    expect(within(screen.getByTestId('dist-正面')).getByText('—')).toBeTruthy()
  })
})

describe('StockEventTracker · I1 事件五档色真理源', () => {
  it('五档色逐字锚定 Python DIR_COLOR，不借交易屏涨跌色 CHART.up/down', () => {
    expect(EVENT_LEVEL_COLORS['大利好']).toBe('#b91c1c')
    expect(EVENT_LEVEL_COLORS['小利好']).toBe('#dc2626')
    expect(EVENT_LEVEL_COLORS['中性']).toBe('#94a3b8')
    expect(EVENT_LEVEL_COLORS['小利空']).toBe('#16a34a')
    expect(EVENT_LEVEL_COLORS['大利空']).toBe('#15803d')
    // 「大」档比「小」档深一档：两者不可同色
    expect(EVENT_LEVEL_COLORS['大利好']).not.toBe(EVENT_LEVEL_COLORS['小利好'])
    expect(EVENT_LEVEL_COLORS['大利空']).not.toBe(EVENT_LEVEL_COLORS['小利空'])
    // 未知档位一律中性灰，不臆造
    expect(levelColor('未定义档位')).toBe('#94a3b8')
  })

  it('light 主题：中性灰提亮一档，红/绿保持同色相语义', () => {
    expect(EVENT_LEVEL_COLORS_LIGHT['大利好']).toBe('#b91c1c')
    expect(EVENT_LEVEL_COLORS_LIGHT['小利空']).toBe('#16a34a')
    // 中性档在亮色下加深，保证小字号对比度
    expect(EVENT_LEVEL_COLORS_LIGHT['中性']).not.toBe(EVENT_LEVEL_COLORS['中性'])
    expect(levelColor('大利好', 'light')).toBe('#b91c1c')
  })

  it('情感分布色用事件档位语义色：正面暖红/负面冷绿/中性灰，不借 CHART.up/down', async () => {
    mockedEvents.mockResolvedValue(okData)
    renderWithClient(<StockEventTracker />)
    pickCode()

    // jsdom 把内联 style 的 hex 归一化为 rgb()，统一抽三元组断言。
    const triplet = (id: string): string => {
      const el = screen.getByTestId(id).querySelector('div.tabular-nums')
      const m = el?.getAttribute('style')?.match(/rgb\(([^)]+)\)/)
      return m ? m[1].replace(/\s+/g, '') : ''
    }
    await screen.findByTestId('dist-正面')
    expect(triplet('dist-正面')).toBe('220,38,38') // 利好 #dc2626 暖红，非 CHART.up #ff4d4f
    expect(triplet('dist-负面')).toBe('22,163,74') // 利空 #16a34a 冷绿，非 CHART.down #00d486
    expect(triplet('dist-中性')).toBe('148,163,184') // 中性 #94a3b8 灰（dark 主题）
  })
})

describe('StockEventTracker · I3 事件因子五源区块', () => {
  it('available=true：真实字段与 note 原样展示，缺失显示 —', async () => {
    mockedEvents.mockResolvedValue(okData)
    mockedFactor.mockResolvedValue({
      available: true,
      symbol: '600519',
      score: 72.5,
      signal: '看多',
      rank: 0.92,
      date: '2026-10-16',
      source: 'P1-ev-top_long',
      reason: null,
      note: '演示数据（MSW），非真实事件因子',
    } as never)
    renderWithClient(<StockEventTracker />)
    pickCode()

    // await 真正的数据文本（Card 标题同步渲染，不能作为到达标志）；
    // 字段与标签在同一 span 内被拆成多节点，用 textContent 包含断言。
    const factorCard = await screen.findByRole('region', { name: '事件因子（五源融合）' })
    await vi.waitFor(() => {
      expect(factorCard.textContent).toContain('72.50')
      expect(factorCard.textContent).toContain('看多')
    })
    expect(factorCard.textContent).toContain('2026-10-16')
    expect(factorCard.textContent).toContain('P1-ev-top_long')
    expect(factorCard.textContent).toContain('演示数据（MSW），非真实事件因子')
    expect(mockedFactor).toHaveBeenCalledWith('600519')
  })

  it('available=false：只显示 reason，无伪评分', async () => {
    mockedEvents.mockResolvedValue(okData)
    mockedFactor.mockResolvedValue(factorUnavailable as never)
    renderWithClient(<StockEventTracker />)
    pickCode()

    expect(await screen.findByText(/演示：五源无信号/)).toBeTruthy()
    expect(screen.queryByText('72.5')).toBeNull()
  })

  it('未选中标的：不发任何事件因子请求', () => {
    renderWithClient(<StockEventTracker />)
    expect(mockedFactor).not.toHaveBeenCalled()
    expect(mockedEvents).not.toHaveBeenCalled()
  })
})

/**
 * T-1334 · 深链：?code= 打开即还原到那只票的事件时间轴；首帧不回写（URL 已是该代码）。
 */
describe('个股事件追踪 · 深链（T-1334）', () => {
  it('?code=600519 打开即按该代码取数，不需要先手动选股', async () => {
    const onSearchChange = vi.fn()
    renderWithClient(
      <StockEventTracker search={{ code: '600519' }} onSearchChange={onSearchChange} />,
    )
    // 首帧不回写（打开时 URL 已经是这个代码）
    expect(onSearchChange).not.toHaveBeenCalled()
    // 真的按深链代码取数（不是空跑一个壳）
    await waitFor(() =>
      expect(mockedEvents.mock.calls.some((c) => c[0] === '600519')).toBe(true),
    )
  })
})
