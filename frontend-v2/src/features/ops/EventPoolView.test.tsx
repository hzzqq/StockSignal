import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { EventPoolView } from './EventPoolView'
import type { EventPool } from '@/api/schemas/read'

vi.mock('@/api/read', () => ({
  getEventPool: vi.fn(),
  getEventCompare: vi.fn(),
  getEventLongList: vi.fn(),
  getAnnouncements: vi.fn(),
}))
vi.mock('@/shared/charts/EChart', () => ({ EChart: () => null }))
import { getEventPool, getEventCompare, getEventLongList, getAnnouncements } from '@/api/read'
import type { Announcements } from '@/api/schemas/read'
const mocked = vi.mocked(getEventPool)
const mockedCompare = vi.mocked(getEventCompare)
const mockedLong = vi.mocked(getEventLongList)
const mockedAnnc = vi.mocked(getAnnouncements)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const okData = {
  date: '2026-03-01',
  model: 'v40',
  source: 'P1',
  count: 2,
  note: '统计意义上的超额收益概率排序，非买卖指令',
  pool: [
    { rank: 1, symbol: '600000', score: 88.5, raw_rank: 1, raw_pred: 0.1234, signal: '多头', source: 'P1' },
    { rank: 2, symbol: '600519', score: 72, raw_rank: 2, raw_pred: 0.0987, signal: '多头', source: 'P1' },
  ],
} as unknown as EventPool

beforeEach(() => {
  mocked.mockReset().mockResolvedValue(okData)
  mockedCompare.mockReset().mockResolvedValue({
    available: true,
    reason: null,
    compare: {
      n: 3, bull: 2, bear: 1, bull_pct: 66.67,
      bull_score_avg: 80.25, bear_score_avg: 40, red_ratio: 60,
      alignment: '同向·动量共振（广度扩张 + 看多信号占优）',
      alignment_kind: 'momentum',
      pool_date: '2026-03-01', breadth_date: '2026-03-01',
      pool_available: true, breadth_available: true,
      pool_note: '', breadth_note: '', pool_stale: false, pool_live: true,
    },
    rows: [
      { rank: 1, symbol: '600000', signal: '看多', score: 88.5, source: 'P1', market_red_ratio: 60 },
      { rank: 2, symbol: '600519', signal: '看空', score: 72, source: 'P1', market_red_ratio: 60 },
    ],
    trend: { available: true, dates: ['2026-03-01'], red_ratio: [60], note: '' },
    note: '演示：仅做截面对照',
  })
  // 新看多榜区块默认走空榜，避免干扰既有事件池用例；本批次末尾单独测非空榜。
  mockedLong.mockReset().mockResolvedValue({ items: [], count: 0, note: '演示：空榜' })
  mockedAnnc.mockReset().mockResolvedValue(anncOk)
})

const anncOk: Announcements = {
  available: true,
  reason: null,
  date: '2026-02-20',
  symbol: '重大事项',
  total: 2,
  by_type: { 重大事项: 1, 财务报告: 1 },
  rows: [
    { code: '600519', name: '贵州茅台', title: '年度报告', type: '财务报告', date: '2026-02-20', url: 'https://example.com/a' },
    { code: '300750', name: '宁德时代', title: '重大合同', type: '重大事项', date: '2026-02-20', url: '' },
  ],
  shown: 2,
  types: ['全部', '重大事项', '财务报告', '融资公告', '风险提示', '资产重组', '信息变更', '持股变动'],
  note: '公告为东方财富原始披露流，类型分布是真实统计，非预测信号。',
}

describe('EventPoolView · 事件因子池 · 免责口径 + 不补零', () => {
  it('信号×广度对照 → 结论/统计/明细如实渲染', async () => {
    renderWithClient(<EventPoolView />)
    expect(await screen.findByText('🧭 信号 × 广度对照')).toBeTruthy()
    expect(await screen.findByText(/同向·动量共振/)).toBeTruthy()
    expect(screen.getByText(/看多占比 66.67%/)).toBeTruthy()
    expect(screen.getAllByText(/当日红盘率/).length).toBeGreaterThan(0)
    // 对照表里看空信号也被带出（不因看多占优就过滤）
    expect(screen.getAllByText('600519').length).toBeGreaterThan(0)
    expect(screen.getByText('看空')).toBeTruthy()
  })

  it('loading → 加载中…', () => {
    mocked.mockReturnValue(new Promise<EventPool>(() => {}))
    renderWithClient(<EventPoolView />)
    // 新增 I3 看多榜区块后同屏有两处加载态，两者都应是加载中
    expect(screen.getAllByText('加载中…').length).toBeGreaterThanOrEqual(1)
  })

  it('error → 原样带出错误', async () => {
    mocked.mockRejectedValue(new Error('事件池加载失败'))
    renderWithClient(<EventPoolView />)
    await expect(screen.findByText('事件池加载失败')).resolves.toBeTruthy()
  })

  it('空池 → 诚实空态「事件池为空」+ 未填充 hint', async () => {
    mocked.mockResolvedValue({ date: '2026-03-01', pool: [] } as EventPool)
    renderWithClient(<EventPoolView />)
    await expect(screen.findByText('事件池为空')).resolves.toBeTruthy()
    expect(screen.getByText('数据文件缺失或池内无标的，未做任何填充')).toBeTruthy()
  })

  it('ok → 口径免责原文原样带出 + 数据日/模型/来源 + 明细', async () => {
    renderWithClient(<EventPoolView />)
    expect(await screen.findByText('统计意义上的超额收益概率排序，非买卖指令')).toBeTruthy()
    expect(screen.getByText('2026-03-01')).toBeTruthy()
    expect(screen.getByText('v40')).toBeTruthy()
    expect(screen.getAllByText('600000').length).toBeGreaterThan(0)
    expect(screen.getAllByText('88.50').length).toBeGreaterThan(0) // fmtNum 浮点保留两位
    expect(screen.getByText('0.12')).toBeTruthy()
    expect(screen.getByText(/不构成投资建议/)).toBeTruthy()
    expect(screen.getByText(/不代表预期收益率/)).toBeTruthy()
  })

  it('逐条字段缺失 → 一律「—」，绝不补 0 或伪造信号', async () => {
    mocked.mockResolvedValue({
      date: '2026-03-01',
      pool: [
        { rank: 1, symbol: '999999', score: null, raw_rank: null, raw_pred: null, signal: null, source: null },
      ],
    } as unknown as EventPool)
    renderWithClient(<EventPoolView />)
    expect(await screen.findByText('999999')).toBeTruthy()
    const row = screen.getByText('999999').closest('tr')
    expect(row?.textContent).not.toContain('0.00')
    expect(row?.textContent).toContain('—')
    // note 缺失也不编造
    expect(screen.getByText('原始文件未提供口径说明')).toBeTruthy()
  })

  it('count 缺失 → 用实际明细行数（诚实派生值），不补 0 不臆造', async () => {
    mocked.mockResolvedValue({
      date: '2026-03-01',
      count: null,
      pool: okData.pool,
    } as unknown as EventPool)
    renderWithClient(<EventPoolView />)
    expect(await screen.findByText('池内标的')).toBeTruthy()
    expect(screen.getByText('池内标的').parentElement?.textContent).toContain('2')
  })
})

describe('EventPoolView · I3 事件驱动看多榜', () => {
  it('空榜 → 诚实显示「无信号」，不补 0', async () => {
    mockedLong.mockResolvedValue({ items: [], count: 0, note: '演示：空榜' })
    renderWithClient(<EventPoolView />)
    expect(await screen.findByText('无信号')).toBeTruthy()
    expect(screen.getByText('P1 榜单暂不可用（未做任何填充）')).toBeTruthy()
    expect(mockedLong).toHaveBeenCalledWith(20)
  })

  it('非空榜 → 展示真实字段与 note 原文，缺失不补 0', async () => {
    mockedLong.mockResolvedValue({
      items: [
        { symbol: '600519', score: 92, raw_rank: 0.92, signal: '看多', source: 'P1-ev-top_long' },
        { symbol: '000001', score: null, raw_rank: null, signal: '看多', source: 'P1-ev-top_long' },
      ],
      count: 2,
      note: '演示数据（MSW），非真实事件驱动看多榜',
    })
    renderWithClient(<EventPoolView />)
    // await 数据到达（Card 标题同步渲染）；表格单元格与 note 均为多节点文本，用 textContent 包含断言
    const longCard = await screen.findByRole('region', { name: '事件驱动看多榜（P1 EV top_long）' })
    await vi.waitFor(() => {
      expect(longCard.textContent).toContain('92')
      expect(longCard.textContent).toContain('演示数据（MSW），非真实事件驱动看多榜')
    })
    // 第二条缺失评分 → 该行显示 —，绝不显示 0.00
    const row = screen.getByText('000001').closest('tr')
    expect(row?.textContent).toContain('—')
    expect(row?.textContent).not.toContain('0.00')
  })

  it('error → 看多榜错误态可重试，不伪装成空榜', async () => {
    mockedLong.mockRejectedValue(new Error('榜单加载失败'))
    renderWithClient(<EventPoolView />)
    expect(await screen.findByText('榜单加载失败')).toBeTruthy()
  })
})


describe('EventPoolView · 60 公告速览', () => {
  it('ok → 类型 KPI + 总数 + 明细表；仅 http(s) 网址渲染为链接', async () => {
    renderWithClient(<EventPoolView />)
    expect(await screen.findByText('📰 公告速览（东方财富公告大全）')).toBeTruthy()
    expect(await screen.findByText(/共 2 条公告（2026-02-20 · 重大事项）/)).toBeTruthy()
    expect(screen.getByText('贵州茅台')).toBeTruthy()
    expect(screen.getByText('年度报告')).toBeTruthy()
    // 第二行 url='' → 显示「—」，不伪造链接
    expect(screen.getAllByRole('link', { name: '查看' }).length).toBe(1)
    expect(screen.getByText(/公告为东方财富原始披露流/)).toBeTruthy()
  })

  it('空结果 → 诚实空态（空是真数据，非错误）', async () => {
    mockedAnnc.mockResolvedValue({ ...anncOk, total: 0, by_type: {}, rows: [], shown: 0 })
    renderWithClient(<EventPoolView />)
    expect(await screen.findByText('该日期/类型下无公告')).toBeTruthy()
    expect(screen.getByText(/该日期\/报告类型下没有数据/)).toBeTruthy()
  })

  it('公告源失败 → role=alert 真实原因，不编造公告', async () => {
    mockedAnnc.mockResolvedValue({
      ...anncOk,
      available: false,
      reason: '公告源不可用（TimeoutError），不编造数据',
      total: 0,
      by_type: {},
      rows: [],
      shown: 0,
    })
    renderWithClient(<EventPoolView />)
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('公告源不可用（TimeoutError）')
    expect(alert.textContent).toContain('不编造数据')
    expect(screen.queryByText('贵州茅台')).toBeNull()
  })

  it('切换报告类型 → 以新 type 重新请求', async () => {
    renderWithClient(<EventPoolView />)
    await screen.findByText('📰 公告速览（东方财富公告大全）')
    fireEvent.change(screen.getByLabelText('报告类型'), { target: { value: '财务报告' } })
    await vi.waitFor(() => {
      const last = mockedAnnc.mock.calls[mockedAnnc.mock.calls.length - 1][0]
      expect(last).toEqual(expect.objectContaining({ type: '财务报告', limit: 50 }))
    })
  })
})

/**
 * T-1345：公告速览的日期与报告类型原本只在本机 useState——
 * 分享「12-01 的财务报告」给别人，对方落地是「服务器当天 + 重大事项」。
 */
describe('EventPoolView · 公告速览深链（T-1345）', () => {
  it('?ann_date=&ann_type= 打开即按该日/该类型查询，控件同步', async () => {
    mockedAnnc.mockResolvedValue(anncOk)
    renderWithClient(
      <EventPoolView search={{ ann_date: '2026-12-01', ann_type: '财务报告' }} />,
    )
    await screen.findByText('📰 公告速览（东方财富公告大全）')
    expect(mockedAnnc.mock.calls[0][0]).toEqual(
      expect.objectContaining({ date: '2026-12-01', type: '财务报告', limit: 50 }),
    )
    expect(screen.getByLabelText(/公告日期/).getAttribute('value')).toBe('2026-12-01')
    expect((screen.getByLabelText('报告类型') as HTMLSelectElement).value).toBe('财务报告')
  })

  it('改日期/改类型都回写 URL，且只写变化的那个键', async () => {
    mockedAnnc.mockResolvedValue(anncOk)
    const onChange = vi.fn()
    renderWithClient(<EventPoolView onSearchChange={onChange} />)
    await screen.findByText('📰 公告速览（东方财富公告大全）')

    fireEvent.change(screen.getByLabelText(/公告日期/), { target: { value: '2026-12-01' } })
    expect(onChange).toHaveBeenLastCalledWith({ ann_date: '2026-12-01' })

    fireEvent.change(screen.getByLabelText('报告类型'), { target: { value: '风险提示' } })
    // 日期已在组件状态里，一并序列化；类型是真实类型 → 写键
    expect(onChange).toHaveBeenLastCalledWith({
      ann_date: '2026-12-01',
      ann_type: '风险提示',
    })

    // 切回默认类型（重大事项）→ 类型键消失，日期保留
    fireEvent.change(screen.getByLabelText('报告类型'), { target: { value: '重大事项' } })
    expect(onChange).toHaveBeenLastCalledWith({ ann_date: '2026-12-01' })
  })

  it('无参数时默认「服务器当天 + 重大事项」，不写 URL', async () => {
    mockedAnnc.mockResolvedValue(anncOk)
    renderWithClient(<EventPoolView />)
    await screen.findByText('📰 公告速览（东方财富公告大全）')
    expect(mockedAnnc.mock.calls[0][0]).toEqual(
      expect.objectContaining({ date: undefined, type: '重大事项', limit: 50 }),
    )
    expect((screen.getByLabelText(/公告日期/) as HTMLInputElement).value).toBe('')
  })
})
