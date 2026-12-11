import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { DragonTiger } from './DragonTiger'
import type { DragonTiger as DragonTigerData } from '@/api/schemas/read'
import { CHART } from '@/shared/charts/palette'

const { chartOptions } = vi.hoisted(() => ({ chartOptions: [] as unknown[] }))

vi.mock('@/api/read', () => ({
  getDragonTiger: vi.fn(),
}))
vi.mock('@/shared/charts/EChart', () => ({
  EChart: ({ option }: { option?: unknown }) => {
    chartOptions.push(option)
    return null
  },
}))

import { getDragonTiger } from '@/api/read'
const mocked = vi.mocked(getDragonTiger)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const okData: DragonTigerData = {
  date: '20261109',
  count: 3,
  net_col: '净买额',
  net_sum_yi: 2.1,
  buy_top: [
    { code: '600519', name: '贵州茅台', net_yi: 2.5 },
    { code: '300750', name: '宁德时代', net_yi: 0.8 },
  ],
  sell_top: [{ code: '000001', name: '平安银行', net_yi: -1.2 }],
  detail: [
    { 代码: '600519', 名称: '贵州茅台', 净买额: 2.5e8 },
    { 代码: '000001', 名称: '平安银行', 净买额: -1.2e8 },
    { 代码: '300750', 名称: '宁德时代', 净买额: 0.8e8 },
  ],
  unavailable: [],
  note: '龙虎榜来自东财',
}

beforeEach(() => {
  mocked.mockReset()
  chartOptions.length = 0
})


/** 折叠卡默认收起：按 region 名展开后再断言表格行（大表折叠后的正确测试范式）。 */
async function expandCard(name: RegExp | string) {
  const region = await screen.findByRole('region', { name })
  fireEvent.click(within(region).getByRole('button', { name: /展开/ }))
}

describe('DragonTiger 三态 + 排名渲染 + 诚实降级', () => {
  it('loading 显示加载中占位', () => {
    mocked.mockImplementation(() => new Promise<never>(() => {}))
    renderWithClient(<DragonTiger />)
    expect(screen.getByText('加载中…')).toBeTruthy()
  })

  it('error 显示错误态', async () => {
    mocked.mockImplementation(() => Promise.reject(new Error('龙虎榜取数失败')))
    renderWithClient(<DragonTiger />)
    await expect(screen.findByText(/龙虎榜取数失败/)).resolves.toBeTruthy()
  })

  it('ok 渲染 KPI + 净买入/净卖出排名 + 原始明细', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<DragonTiger />)
    // KPI
    expect(await screen.findByText('上榜家数')).toBeTruthy()
    expect(screen.getByText('3')).toBeTruthy()
    expect(screen.getByText('2.10 亿')).toBeTruthy()
    expect(screen.getByText('净买额合计')).toBeTruthy()
    expect(screen.getByText('识别到的净买列')).toBeTruthy()
    // 排名表
    // 大表折叠：RankTable title 与 summary 拆分，展开后才渲染真实行
    expect(screen.getByText('🔥 净买入 Top')).toBeTruthy()
    expect(screen.getByText('🧊 净卖出 Top')).toBeTruthy()
    expect(screen.getByText(/原始明细/)).toBeTruthy()
    await expandCard('🔥 净买入 Top')
    await expandCard('🧊 净卖出 Top')
    expect(screen.getAllByText('贵州茅台').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('平安银行').length).toBeGreaterThanOrEqual(1)
    // 正常态不应出现「取不到」清单
    expect(screen.queryByText(/以下情况本次发生/)).toBeNull()
  })

  it('原始明细 73 行 → 每页 30 行并显示分页条（不再靠 420px 内部滚动）', async () => {
    const detail = Array.from({ length: 73 }, (_, i) => ({
      代码: String(600000 + i),
      名称: `个股${i}`,
      净买额: 1e7 + i,
    }))
    mocked.mockResolvedValue({ ...okData, detail })
    renderWithClient(<DragonTiger />)
    expect(await screen.findByText(/原始明细/)).toBeTruthy()
    await expandCard(/原始明细/)
    expect(screen.getByText('共 73 条 · 第 1/3 页')).toBeTruthy()
  })

  it('净买列识别不到 → 排名降级、明细仍保留、unavailable 标注', async () => {
    mocked.mockResolvedValue({
      date: '20261109',
      count: null,
      net_col: null,
      net_sum_yi: null,
      buy_top: null,
      sell_top: null,
      detail: [{ 代码: '600519', 名称: '贵州茅台', 净买额: 2.5e8 }],
      unavailable: ['net_col_missing'],
      note: '龙虎榜来自东财',
    })
    renderWithClient(<DragonTiger />)
    expect(await screen.findByText(/净买入 Top/)).toBeTruthy()
    // 排名降级提示（两张排名表都降级，故用 getAllByText）
    expect(screen.getAllByText(/净买列识别不到或本页无数据，已降级为不显示排名/).length).toBeGreaterThanOrEqual(2)
    // 明细仍保留
    expect(screen.getByText('原始明细（前 1 行）')).toBeTruthy()
    // unavailable 标注
    expect(screen.getByText(/以下情况本次发生（已诚实标注）：net_col_missing/)).toBeTruthy()
  })

  it('fetch 失败 → 整体空态（诚实降级）', async () => {
    mocked.mockResolvedValue({
      date: null,
      count: null,
      net_col: null,
      net_sum_yi: null,
      buy_top: null,
      sell_top: null,
      detail: null,
      unavailable: ['lhb_fetch_failed'],
      note: '龙虎榜来自东财',
    })
    renderWithClient(<DragonTiger />)
    expect(await screen.findByText('龙虎榜暂不可用')).toBeTruthy()
  })

  it('分歧图：net_yi=null 的席位柱值为 null（不渲染），有值席位柱值与正负色正确', async () => {
    mocked.mockResolvedValue({
      ...okData,
      buy_top: [
        { code: '600519', name: '贵州茅台', net_yi: 2.5 },
        { code: '300750', name: '宁德时代', net_yi: null },
      ],
      sell_top: [{ code: '000001', name: '平安银行', net_yi: -1.2 }],
    })
    renderWithClient(<DragonTiger />)
    expect(await screen.findByText('上榜家数')).toBeTruthy()
    expect(chartOptions.length).toBeGreaterThan(0)
    const option = chartOptions[chartOptions.length - 1] as {
      yAxis: { data: string[] }
      series: [{ data: { value: number | null; itemStyle: { color: string } }[] }]
    }
    expect(option.yAxis.data).toEqual(['贵州茅台', '宁德时代', '平安银行'])
    const data = option.series[0].data
    // 缺失净买额 → null（ECharts 对 null 不画柱），绝不补 0 画 0 亿柱
    expect(data[1].value).toBeNull()
    // 有值席位：柱值正确、正负色正确
    expect(data[0]).toEqual({ value: 2.5, itemStyle: { color: CHART.up } })
    expect(data[2]).toEqual({ value: 1.2, itemStyle: { color: CHART.down } })
  })
})
