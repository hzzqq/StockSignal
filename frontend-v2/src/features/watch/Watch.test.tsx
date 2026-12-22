import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Watch } from './Watch'
import type { Watch as WatchData } from '@/api/schemas/read'

vi.mock('@/api/read', () => ({
  getWatch: vi.fn(),
}))

vi.mock('@/api/stock', () => ({
  getSixDim: vi.fn(),
}))

import { getWatch } from '@/api/read'
import { getSixDim } from '@/api/stock'
const mocked = vi.mocked(getWatch)
const mSix = vi.mocked(getSixDim)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const okData: WatchData = {
  watchlist: [
    { code: '600519', name: '贵州茅台', note: '核心持仓', quote: { price: 1500.0, prev_close: 1480.0, change_amt: 20.0, change_pct: 1.35, amplitude: 2.36, volume: 12000, amount: 1.8e9, date: '2026-12-04' }, fund: { source: 'akshare', main_net: 5.0, main_net_pct: 4.2, big_net: 3.0, super_net: 2.0, latest_date: '2026-11-10' } },
    { code: '000001', name: '平安银行', note: '', quote: { price: 12.3, prev_close: 12.6, change_amt: -0.3, change_pct: -2.38, amplitude: 1.9, volume: 8.5e7, amount: 1.05e9, date: '2026-12-04' }, fund: { source: 'estimate', main_net: -2.0, main_net_pct: -3.5, big_net: null, super_net: null, latest_date: '2026-11-10' } },
    { code: '300750', name: '宁德时代', note: '观察', quote: { price: null, prev_close: null, change_amt: null, change_pct: null, amplitude: null, volume: null, amount: null, date: null }, fund: { source: 'akshare', main_net: 8.4, main_net_pct: 2.1, big_net: 5.0, super_net: 3.4, latest_date: '2026-11-10' } },
  ],
  sector_items: [
    { name: '半导体', chg_pct: 3.52, net: 18.6, leader: '中微公司', leader_chg_pct: 6.21 },
    { name: '白酒', chg_pct: -1.24, net: -5.3, leader: '贵州茅台', leader_chg_pct: -0.52 },
    { name: '银行', chg_pct: 0.81, net: 12.4, leader: '招商银行', leader_chg_pct: 1.12 },
  ],
  alerts: [
    { code: '600519', name: '贵州茅台', level: '强', reason: '主力净流入占比 +4.20%（强）' },
    { code: '000001', name: '平安银行', level: '弱', reason: '主力净流出占比 -3.50%（弱）' },
    { code: '300750', name: '宁德时代', level: '中性', reason: '主力净流入占比 +2.10%（中性）' },
  ],
  summary: { watch_count: 3, with_fund: 3, with_quote: 2, strong_count: 1, weak_count: 1, sector_available: true },
  src_labels: { watchlist_fund: '个股主力资金流(akshare/估算)', watchlist_quote: '个股实时行情(新浪)', sector: '行业资金流(akshare)' },
  unavailable: [],
  note: '本页为 V2 只读盯盘聚合。',
}

beforeEach(() => {
  mocked.mockReset()
  mSix.mockReset()
})

describe('Watch 三态 + KPI + 三块内容 + 空态', () => {
  it('loading 显示加载中占位', () => {
    mocked.mockImplementation(() => new Promise<never>(() => {}))
    renderWithClient(<Watch />)
    expect(screen.getByText('加载中…')).toBeTruthy()
  })

  it('error 显示错误态', async () => {
    mocked.mockImplementation(() => Promise.reject(new Error('智能盯盘取数失败')))
    renderWithClient(<Watch />)
    await expect(screen.findByText(/智能盯盘取数失败/)).resolves.toBeTruthy()
  })

  it('ok 渲染 KPI + 自选股表 + 板块异动 + 预警', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<Watch />)
    expect(await screen.findByText('盯盘数量')).toBeTruthy()
    // 盯盘数量 = 3（另 有资金流=3 也命中，用 getAllByText）
    expect(screen.getAllByText('3').length).toBeGreaterThan(0)
    // 自选股表：代码与名称（代码同时出现在表与预警行，用 getAllByText）
    expect(screen.getAllByText('600519').length).toBeGreaterThan(0)
    expect(screen.getAllByText('贵州茅台').length).toBeGreaterThan(0)
    // 资金流金额（亿元，红涨绿跌，+5.00 亿）
    expect(screen.getAllByText('+5.00 亿').length).toBeGreaterThan(0)
    // 预警徽标（强 / 弱 / 中性）：表内联 + 预警卡各出现一次，用计数断言
    expect(screen.getAllByText('强').length).toBeGreaterThan(0)
    expect(screen.getAllByText('弱').length).toBeGreaterThan(0)
    expect(screen.getAllByText('中性').length).toBeGreaterThan(0)
    // 板块异动两块标题
    expect(screen.getByText('💰 主力净流入 TOP8')).toBeTruthy()
    expect(screen.getByText('📈 涨跌幅 TOP8')).toBeTruthy()
    expect(screen.getAllByText('半导体').length).toBeGreaterThan(0)
  })

  it('实时涨跌榜：渲染现价/涨跌幅/数据日，缺失行情不补 0', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<Watch />)
    expect(await screen.findByText('📈 自选股涨跌榜（实时快照）')).toBeTruthy()
    expect(screen.getByText('有行情')).toBeTruthy()
    expect(screen.getAllByText('1500.00').length).toBeGreaterThan(0)
    expect(screen.getAllByText('+1.35%').length).toBeGreaterThan(0)
    expect(screen.getAllByText('-2.38%').length).toBeGreaterThan(0)
    expect(screen.getAllByText('2026-12-04').length).toBe(2) // 两条有效行情
    // 缺失行（宁德时代）不出现伪造的 0.00 价格
    expect(screen.queryByText('0.00')).toBeNull()
  })

  it('批量体检：点击后复用 six-dim 并渲染综合分/缺失维', async () => {
    mocked.mockResolvedValue(okData)
    mSix.mockImplementation(async (code: string) => ({
      code,
      name: code === '600519' ? '贵州茅台' : null,
      dims: { technical: 70, capital: 60, value: 50, growth: 40, fundamental: 30, cycle: 20 },
      overall: code === '600519' ? 60.4 : 55,
      coverage: code === '600519' ? 6 : 5,
      missing: code === '600519' ? [] : ['cycle'],
      date: '2026-12-04',
      raw: {
        pe: null, pb: null, roe: null, profit_yoy: null,
        state: null, turnover: null, vol_ratio: null, pos60: null,
      },
      note: null,
    }))
    renderWithClient(<Watch />)
    await screen.findByText('📈 自选股涨跌榜（实时快照）')
    fireEvent.click(screen.getByText('🩺 开始批量体检'))
    expect(await screen.findByText('60.40')).toBeTruthy()
    expect(screen.getByText('6/6')).toBeTruthy()
    expect(screen.getAllByText('周期').length).toBeGreaterThan(0)
    expect(mSix).toHaveBeenCalledTimes(3)
  })

  it('盯盘页带自动刷新冠档（T-1331）：默认关闭并如实说明是快照', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<Watch />)
    await screen.findByText('盯盘数量')
    const group = screen.getByRole('group', { name: '自动刷新设置' })
    expect(group).toBeTruthy()
    expect(screen.getByText(/当前为进入页面时的快照，不会自己更新/)).toBeTruthy()
    expect(screen.getByRole('button', { name: '60 秒' })).toBeTruthy()
  })

  it('批量体检结果可导出 CSV（T-1329）：按钮出现且点击走 Blob 下载', async () => {
    mocked.mockResolvedValue(okData)
    mSix.mockImplementation(async (code: string) => ({
      code,
      name: code === '600519' ? '贵州茅台' : null,
      dims: { technical: 70, capital: 60, value: 50, growth: 40, fundamental: 30, cycle: 20 },
      overall: 60.4,
      coverage: 6,
      missing: [],
      date: '2026-12-04',
      raw: {
        pe: null, pb: null, roe: null, profit_yoy: null,
        state: null, turnover: null, vol_ratio: null, pos60: null,
      },
      note: null,
    }))
    const createUrl = vi.fn(() => 'blob:mock')
    URL.createObjectURL = createUrl
    URL.revokeObjectURL = vi.fn()
    renderWithClient(<Watch />)
    await screen.findByText('📈 自选股涨跌榜（实时快照）')
    // 未点体检 → 无导出按钮（没有结果就不给空文件）
    expect(screen.queryByRole('button', { name: '导出体检结果CSV' })).toBeNull()
    fireEvent.click(screen.getByText('🩺 开始批量体检'))
    const btn = await screen.findByRole('button', { name: '导出体检结果CSV' })
    fireEvent.click(btn)
    expect(createUrl).toHaveBeenCalledTimes(1)
    expect(screen.getByText('已导出 批量体检_六维评分.csv（3 条）')).toBeTruthy()
  })

  it('全部行情缺失 → 涨跌榜如实提示，不渲染空表', async () => {
    mocked.mockResolvedValue({
      ...okData,
      watchlist: okData.watchlist?.map((w) => ({ ...w, quote: undefined })),
      summary: { ...okData.summary, with_quote: 0 },
    })
    renderWithClient(<Watch />)
    expect(await screen.findByText(/本次未取到自选股实时行情/)).toBeTruthy()
  })

  it('无自选股但板块有数据 → 个股卡提示 + 板块仍展示', async () => {
    mocked.mockResolvedValue({
      ...okData,
      watchlist: [],
      alerts: [],
      summary: { watch_count: 0, with_fund: 0, strong_count: 0, weak_count: 0, sector_available: true },
    })
    renderWithClient(<Watch />)
    expect(await screen.findByText(/当前账号暂无自选股。可在页面底部「自选股/)).toBeTruthy()
    // 板块仍在
    expect(screen.getByText('💰 主力净流入 TOP8')).toBeTruthy()
    expect(screen.getAllByText('半导体').length).toBeGreaterThan(0)
  })

  it('两者皆空 → 整体空态（诚实降级）', async () => {
    mocked.mockResolvedValue({
      watchlist: [],
      sector_items: [],
      alerts: [],
      summary: { watch_count: 0, with_fund: 0, strong_count: 0, weak_count: 0, sector_available: false },
      src_labels: { watchlist_fund: null, sector: null },
      unavailable: ['sector_flow_unavailable'],
      note: '诚实降级',
    })
    renderWithClient(<Watch />)
    expect(await screen.findByText('暂无盯盘数据')).toBeTruthy()
  })
})

/**
 * T-1337：?flow=&alert= 深链 + v1 14 页两项筛选的 v2 补齐。
 * 方向筛选按主力净流入符号判定；「中性」不算预警（未触发阈值）。
 */
describe('Watch · 筛选深链（T-1337）', () => {
  it('?flow=in 打开只留净流入的两只，并如实给出筛选计数', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<Watch search={{ flow: 'in' }} />)
    expect(await screen.findByText('筛选后 2 / 共 3 只')).toBeTruthy()
    expect(screen.getAllByText('+5.00 亿').length).toBeGreaterThan(0)
    expect(screen.getAllByText('+8.40 亿').length).toBeGreaterThan(0)
    // 净流出的平安银行被筛掉（表格行消失）
    expect(screen.queryByText('-2.00 亿')).toBeNull()
  })

  it('点「仅净流出」回写 URL，表格随之只剩净流出的一只', async () => {
    mocked.mockResolvedValue(okData)
    const onChange = vi.fn()
    renderWithClient(<Watch onSearchChange={onChange} />)
    await screen.findByText('全部')
    fireEvent.click(screen.getByText('仅净流出'))
    expect(onChange).toHaveBeenCalledWith({ flow: 'out' })
    expect(await screen.findByText('筛选后 1 / 共 3 只')).toBeTruthy()
  })

  it('?alert=1 只留强/弱预警两只；取消后回写空 search（不留空壳）', async () => {
    mocked.mockResolvedValue(okData)
    const onChange = vi.fn()
    renderWithClient(<Watch search={{ alert: true }} onSearchChange={onChange} />)
    expect(await screen.findByText('筛选后 2 / 共 3 只')).toBeTruthy()
    // 中性档的宁德时代不算预警，被筛掉
    expect(screen.queryByText('+8.40 亿')).toBeNull()

    fireEvent.click(screen.getByText('只看预警（强/弱）'))
    expect(onChange).toHaveBeenCalledWith({})
    expect(await screen.findByText('筛选后 3 / 共 3 只')).toBeTruthy()
  })

  it('缺失资金流的行不参与方向筛选，但如实告知数量（不当成 0）', async () => {
    mocked.mockResolvedValue({
      ...okData,
      watchlist: [
        ...(okData.watchlist ?? []),
        { code: '601398', name: '工商银行', note: '', fund: { source: 'estimate', main_net: null, main_net_pct: null, big_net: null, super_net: null, latest_date: null } },
      ],
    })
    renderWithClient(<Watch search={{ flow: 'out' }} />)
    // 缺失资金流的行在方向筛选下不参与，并被如实告知
    expect(await screen.findByText(/另有 1 只未取到主力资金流，不参与方向筛选/)).toBeTruthy()
    expect(screen.getByText('筛选后 1 / 共 4 只')).toBeTruthy()
  })
})
