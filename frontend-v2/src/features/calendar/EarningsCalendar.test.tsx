import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { EarningsCalendar as EarningsCalendarData } from '@/api/schemas/read'
import { latestAnnualReportLabel } from '@/lib/reportPeriods'
import { EARNINGS_MARKETS } from '@/lib/deeplink'
import { EarningsCalendar, buildCalendarCsv } from './EarningsCalendar'

vi.mock('@/api/read', () => ({
  getEarningsCalendar: vi.fn(),
}))
import { getEarningsCalendar } from '@/api/read'
const mocked = vi.mocked(getEarningsCalendar)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const okData: EarningsCalendarData = {
  market: '沪深京',
  period: '2025年报',
  rows: [
    { 股票代码: '600000', 股票简称: '浦发银行', 报告期: '2025年报', 披露状态: '已披露' },
  ],
  date: null,
  unavailable: false,
  note: '',
}

beforeEach(() => {
  mocked.mockReset()
})

describe('EarningsCalendar 四态 + 诚实降级', () => {
  it('loading 显示披露日历加载占位', () => {
    mocked.mockImplementation(() => new Promise<never>(() => {}))
    renderWithClient(<EarningsCalendar />)
    expect(screen.getByText('加载披露日历…')).toBeTruthy()
  })

  it('error 显示错误态', async () => {
    mocked.mockRejectedValue(new Error('披露日历加载失败'))
    renderWithClient(<EarningsCalendar />)
    await expect(screen.findByText('披露日历加载失败')).resolves.toBeTruthy()
  })

  it('ok 默认折叠（不渲染表）+ summary 精确；展开后渲染披露日历表（候选列缺失由 pick 函数显「—」）', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<EarningsCalendar />)
    // 标题常驻（CollapsibleCard 标题）；改用数据态标题作为加载完成信号
    expect(await screen.findByText(/沪深京 · 2025年报/)).toBeTruthy()
    // 折叠态：表格不渲染；summary 精确（单行无披露时间列 → 最近披露日如实「—」）
    expect(screen.queryByRole('table')).toBeNull()
    expect(screen.getByText('1 条 · 最近披露日 —')).toBeTruthy()
    // 展开后才渲染表格，行内容断言保持真实性
    fireEvent.click(screen.getByRole('button', { name: '展开 ▾' }))
    expect(await screen.findByRole('table')).toBeTruthy()
    expect(screen.getByText('浦发银行')).toBeTruthy()
    expect(screen.getByText('600000')).toBeTruthy()
  })

  it('unavailable → 诚实空态「财报披露日历暂时取不到」+ reason', async () => {
    mocked.mockResolvedValue({
      market: '沪深京',
      period: '2025年报',
      rows: [],
      date: null,
      unavailable: true,
      note: '数据源限流',
    } as EarningsCalendarData)
    renderWithClient(<EarningsCalendar />)
    await expect(screen.findByText('财报披露日历暂时取不到')).resolves.toBeTruthy()
    expect(screen.getByText(/数据源限流/)).toBeTruthy()
  })

  it('空 rows → 诚实空态「该市场/报告期暂无披露日历数据」', async () => {
    mocked.mockResolvedValue({
      market: '沪深京',
      period: '2025年报',
      rows: [],
      date: null,
      unavailable: false,
      note: '',
    } as EarningsCalendarData)
    renderWithClient(<EarningsCalendar />)
    await expect(screen.findByText('该市场/报告期暂无披露日历数据')).resolves.toBeTruthy()
  })

  it('代码单元格提供原生按钮入口：键盘可达财报弹窗（aria-label 与「展开 ▾」区分）', async () => {    mocked.mockResolvedValue(okData)
    renderWithClient(<EarningsCalendar />)
    await screen.findByText(/沪深京 · 2025年报/)
    fireEvent.click(screen.getByRole('button', { name: '展开 ▾' }))
    expect(await screen.findByRole('table')).toBeTruthy()
    // 原生 button 入口：可被 Tab 聚焦、读屏按名称识别
    const detailBtn = screen.getByLabelText(/查看.*财报详情/)
    expect(detailBtn.tagName).toBe('BUTTON')
    expect(detailBtn.getAttribute('aria-label')).toBe('查看 浦发银行 财报详情')
    fireEvent.click(detailBtn)
    // 弹窗打开：dialog 可见文案
    expect(await screen.findByRole('dialog')).toBeTruthy()
    expect(screen.getByText(/· 财报详情/)).toBeTruthy()
  })

  it('默认报告期 = 当前年报披露窗口（不写死年份）+ 下拉首项同源', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<EarningsCalendar />)
    await screen.findByText(/沪深京 · 2025年报/)
    // 缺陷回归（T-1328）：此前默认写死 '2025年报'，跨年后页面默认就是旧一年度
    expect(mocked).toHaveBeenCalledWith('沪深京', latestAnnualReportLabel())
    const select = screen.getByLabelText('报告期') as HTMLSelectElement
    expect(select.value).toBe(latestAnnualReportLabel())
  })

  it('导出披露日历 CSV：列与表格一致，缺失「—」留空（不写占位符、不补 0）', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<EarningsCalendar />)
    await screen.findByText(/沪深京 · 2025年报/)
    fireEvent.click(screen.getByRole('button', { name: '展开 ▾' }))
    expect(await screen.findByRole('button', { name: '导出披露日历 CSV' })).toBeTruthy()

    const csv = buildCalendarCsv(okData.rows, okData.period)
    expect(csv.split('\n')[0]).toBe('\uFEFF代码,名称,报告期,披露时间,状态')
    // 该行无披露时间（夹具缺失）→ 空单元格；有值列原样
    expect(csv).toContain('600000,浦发银行,2025年报,,已披露')
    expect(csv).not.toContain('—')
  })
})

/**
 * T-1340：页面级 ?market=&period= 在 T-1333 已接，这里补弹窗层——
 * 行点击打开的个股财报详情与三表 tab 原本只活在本机状态，分享不出去。
 */
describe('财报日历 · 弹窗深链（T-1340）', () => {
  it('?code=600519 打开即渲染该股财报弹窗', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<EarningsCalendar search={{ code: '600519' }} />)
    const dialog = await screen.findByRole('dialog')
    expect(dialog.getAttribute('aria-label')).toMatch(/600519/)
  })

  it('点代码打开弹窗回写 code；关闭时把 code 从地址栏撤掉', async () => {
    mocked.mockResolvedValue(okData)
    const onChange = vi.fn()
    renderWithClient(<EarningsCalendar onSearchChange={onChange} />)
    fireEvent.click(await screen.findByRole('button', { name: '展开 ▾' }))
    fireEvent.click(await screen.findByLabelText('查看 浦发银行 财报详情'))
    expect(onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ code: '600000', market: '沪深京' }),
    )

    fireEvent.click(screen.getByRole('button', { name: '关闭财报弹窗' }))
    const closed = onChange.mock.calls.at(-1)?.[0] as Record<string, unknown>
    expect(closed.code).toBeUndefined()
    expect(closed.market).toBe('沪深京')
  })

  it('?report=balance 入边落在资产负债表；切回利润表时 report 键消失', async () => {
    mocked.mockResolvedValue(okData)
    const onChange = vi.fn()
    renderWithClient(
      <EarningsCalendar
        search={{ market: '沪市', period: '2022年报', code: '600519', report: 'balance' }}
        onSearchChange={onChange}
      />,
    )
    const balance = await screen.findByTestId('fin-tab-balance')
    expect(balance.getAttribute('aria-checked')).toBe('true')

    fireEvent.click(screen.getByTestId('fin-tab-income'))
    expect(onChange).toHaveBeenLastCalledWith({
      market: '沪市',
      period: '2022年报',
      code: '600519',
    })
  })
})

/**
 * T-1333 · 深链：?market=&period= 打开即还原；改选后回写 URL（v1 靠 session_state，会话丢了就没了）。
 */
describe('16 财报日历 · 深链（T-1333）', () => {
  it('深链报告期不在最近 4 期时也进下拉（否则下拉空白，用户以为参数丢了）', async () => {
    mocked.mockResolvedValue({ ...okData, market: '沪市', period: '2022年报' })
    renderWithClient(<EarningsCalendar search={{ market: '沪市', period: '2022年报' }} />)
    expect(await screen.findByText(/沪市 · 2022年报/)).toBeTruthy()
    // 请求按深链参数发出，而不是默认市场/默认期
    expect(mocked).toHaveBeenCalledWith('沪市', '2022年报')
    const select = screen.getByLabelText('报告期') as HTMLSelectElement
    expect(select.value).toBe('2022年报')
    expect(Array.from(select.options).some((o) => o.value === '2022年报')).toBe(true)
  })

  it('市场下拉与 URL 白名单同源（不出现「链接放行但下拉没这个选项」）', async () => {
    // T-1357：此前 deeplink 白名单 4 个市场、本组件另写 3 个，?market=北交所 能进链接、
    // 后端又静默回落沪深京 —— 下拉空白且看的其实是另一个市场。现在选项直接派生自白名单。
    mocked.mockResolvedValue(okData)
    renderWithClient(<EarningsCalendar />)
    await screen.findByText(/沪深京 · 2025年报/)
    const select = screen.getByLabelText('市场') as HTMLSelectElement
    expect(Array.from(select.options).map((o) => o.value)).toEqual([...EARNINGS_MARKETS])
    expect(select.options.length).toBe(EARNINGS_MARKETS.length)
  })

  it('切市场 → 回写 {market, period} 保留当前报告期', async () => {
    const onSearchChange = vi.fn()
    mocked.mockResolvedValue(okData)
    renderWithClient(<EarningsCalendar search={{ market: '沪深京', period: '2025年报' }} onSearchChange={onSearchChange} />)
    await screen.findByText(/沪深京 · 2025年报/)
    fireEvent.change(screen.getByLabelText('市场'), { target: { value: '深市' } })
    expect(onSearchChange).toHaveBeenCalledWith({ market: '深市', period: '2025年报' })
  })

  it('切报告期 → 回写 {market, period} 保留当前市场', async () => {
    const onSearchChange = vi.fn()
    mocked.mockResolvedValue({ ...okData, market: '沪市' })
    renderWithClient(<EarningsCalendar search={{ market: '沪市', period: '2025年报' }} onSearchChange={onSearchChange} />)
    await screen.findByText(/沪市 · 2025年报/)
    fireEvent.change(screen.getByLabelText('报告期'), { target: { value: '2024年报' } })
    expect(onSearchChange).toHaveBeenCalledWith({ market: '沪市', period: '2024年报' })
  })
})
