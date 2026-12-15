import { describe, it, expect, vi, beforeEach } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Backtest } from './Backtest'
import type { Backtest as BacktestData } from '@/api/schemas/read'

// 隔离真实 API：只替换 getBacktest；图表组件在 jsdom 不可用，mock 为 null。
// T-1325：页面底部新增历史记录面板，它走 getBacktestRuns——此处给空记录，
// 让本文件继续只聚焦回测三态（历史面板的行为由 BacktestRunHistory.test.tsx 覆盖）。
vi.mock('@/api/read', () => ({
  getBacktest: vi.fn(),
  getDailyPickerBacktest: vi.fn(),
  getBacktestRuns: vi.fn(() => Promise.resolve({ runs: [] })),
}))
vi.mock('@/shared/charts/EChart', () => ({
  EChart: () => null,
}))

import { getBacktest, getDailyPickerBacktest } from '@/api/read'
const mocked = vi.mocked(getBacktest)
const mockedPicker = vi.mocked(getDailyPickerBacktest)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const okData: BacktestData = {
  ticker: '600519',
  strategy: 'multi_factor',
  start: '2024-01-01',
  end: '2024-12-31',
  initial_capital: 100000,
  final_value: 106000,
  total_return_pct: 6.0,
  annualized_return_pct: 6.2,
  max_drawdown_pct: -3.5,
  sharpe_ratio: 1.84,
  win_rate_pct: 58.33,
  profit_factor: 2.15,
  avg_trade_return_pct: 2.41,
  trade_count: 12,
  exposure_pct: 73.5,
  start_date: '2024-01-02',
  end_date: '2024-12-31',
  equity_curve: [
    { date: '2024-01-02', cumulative_return: 0.15, total_asset: 100150, drawdown: 0 },
    { date: '2024-01-03', cumulative_return: 0.31, total_asset: 100310, drawdown: 0 },
    { date: '2024-12-31', cumulative_return: 6.0, total_asset: 106000, drawdown: -3.5 },
  ],
  trades: [
    { entry_date: '2024-01-02', exit_date: '2024-01-08', entry_price: 1685, exit_price: 1712.5, profit_pct: 1.63, exit_reason: '止盈', bars_held: 4 },
    { entry_date: '2024-01-10', exit_date: '2024-01-15', entry_price: 1702, exit_price: 1668.4, profit_pct: -1.98, exit_reason: '止损', bars_held: 3 },
  ],
  date: '2024-12-31',
  note: '单标的独立回测；取数为空时诚实返回 insufficient_data',
}

beforeEach(() => {
  mocked.mockReset()
  mockedPicker.mockReset()
})


/** 折叠卡默认收起：按 region 名展开后再断言表格行（大表折叠后的正确测试范式）。 */
async function expandCard(name: RegExp | string) {
  const region = await screen.findByRole('region', { name })
  fireEvent.click(within(region).getByRole('button', { name: /展开/ }))
}

describe('Backtest 三态 + 字段渲染', () => {
  it('每日选股批量回测：点击后渲染汇总/推荐/收益记录（dual_trend 可选）', async () => {
    mocked.mockResolvedValue(okData)
    mockedPicker.mockResolvedValue({
      available: true,
      reason: null,
      params: { strategy: 'dual_trend' },
      summary: {
        total_days: 2, avg_daily_return_pct: 1.25, total_return_pct: 2.5,
        win_day_pct: 100, total_picks: 2, win_pick_pct: 100,
      },
      latest_picks: [{ date: '2026-03-02', code: '600519', name: '贵州茅台', score: 90, buy_price: 1500, rsi2: 30, rsi14: 60 }],
      prev_picks: [{ date: '2026-03-01', code: '600000', name: '浦发银行', score: 80, buy_price: 10, rsi2: 20, rsi14: 50 }],
      returns: [
        { date: '2026-03-01', cumulative_return_pct: 1, avg_return_pct: 1 },
        { date: '2026-03-02', cumulative_return_pct: 2.5, avg_return_pct: 1.5 },
      ],
      picks: [{ date: '2026-03-02', code: '600519', name: '贵州茅台', score: 90, buy_price: 1500, sell_price: 1510, hold_return_pct: 0.67, rsi2: 30, rsi14: 60 }],
      date: '2026-03-02',
      note: '演示：历史模拟',
    })
    renderWithClient(<Backtest />)
    fireEvent.click(await screen.findByText('🚀 开始选股回测'))
    expect(await screen.findByText('个股胜率')).toBeTruthy()
    expect(screen.getAllByText('100.00%').length).toBeGreaterThan(0)
    expect(screen.getAllByText('贵州茅台').length).toBeGreaterThan(0)
    // React Query 会以 (variables, context) 两个参数调用 mutationFn，只看首个变量参数
    expect(mockedPicker.mock.calls[0][0]).toEqual(
      expect.objectContaining({ strategy: 'multi_factor' }),
    )
  })

  it('loading 显示加载中占位', () => {
    mocked.mockImplementation(() => new Promise<never>(() => {}))
    renderWithClient(<Backtest />)
    expect(screen.getByText('加载中…')).toBeTruthy()
  })

  it('error 显示错误态（诚实不谎报为数据）', async () => {
    mocked.mockImplementation(() =>
      Promise.reject(new Error('数据不足（insufficient_data）')),
    )
    renderWithClient(<Backtest />)
    await expect(screen.findByText(/数据不足/)).resolves.toBeTruthy()
  })

  it('ok 渲染摘要指标、资金曲线与交易明细', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<Backtest />)
    expect(await screen.findByText('累计收益')).toBeTruthy()
    expect(screen.getByText('年化收益')).toBeTruthy()
    expect(screen.getByText('夏普比率')).toBeTruthy()
    expect(screen.getByText('资金曲线（累计收益 + 回撤）')).toBeTruthy()
    // 大表折叠：title 与 summary 分两处；摘要含真实笔数+累计收益，明细展开后可见着色数值
    expect(screen.getByText('逐笔交易明细')).toBeTruthy()
    expect(screen.getByText(/2 笔 · 累计收益/)).toBeTruthy()
    await expandCard('逐笔交易明细')
    expect(screen.getByText('+1.63%')).toBeTruthy()
    expect(screen.getByText('-1.98%')).toBeTruthy()
  })

  it('empty（equity_curve 为空）显示暂无回测数据', async () => {
    mocked.mockResolvedValue({ ...okData, equity_curve: [] })
    renderWithClient(<Backtest />)
    expect(await screen.findByText('暂无回测数据')).toBeTruthy()
  })

  it('profit_factor 为 null 时显示「全胜/无交易」副文而非补 0', async () => {
    mocked.mockResolvedValue({ ...okData, profit_factor: null })
    renderWithClient(<Backtest />)
    expect(await screen.findByText('盈亏比')).toBeTruthy()
    expect(screen.getByText('（全胜/无交易）')).toBeTruthy()
  })
})

/**
 * T-1336：?ticker=&start=&end=&strategy= 深链。
 * 回测是「填表 → 运行」页，URL 只跟已运行的那次参数走：入边要直接跑该组合，
 * 表单改动但没点运行则不得改地址栏。
 */
describe('Backtest · 参数深链（T-1336）', () => {
  it('带参打开即按该组合发起回测，表单同步为深链值', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(
      <Backtest
        search={{
          ticker: '000001',
          start: '2023-01-01',
          end: '2023-06-30',
          strategy: 'dual_trend',
        }}
      />,
    )
    await screen.findByText('累计收益')
    expect(mocked.mock.calls[0][0]).toEqual({
      ticker: '000001',
      start: '2023-01-01',
      end: '2023-06-30',
      strategy: 'dual_trend',
    })
    // 页面顶部「起始日期」与每日选股面板同名，取第一个（回测参数卡）。
    expect((screen.getAllByLabelText(/起始日期/)[0] as HTMLInputElement).value).toBe('2023-01-01')
    expect((screen.getByLabelText('策略') as HTMLSelectElement).value).toBe('dual_trend')
  })

  it('只改表单不运行不回写；点「运行回测」才把当前参数写回 URL', async () => {
    mocked.mockResolvedValue(okData)
    const onChange = vi.fn()
    renderWithClient(<Backtest onSearchChange={onChange} />)
    await screen.findByText('累计收益')

    fireEvent.change(screen.getByLabelText('策略'), { target: { value: 'ma_cross' } })
    expect(onChange).not.toHaveBeenCalled()

    fireEvent.click(screen.getByText('运行回测'))
    expect(onChange).toHaveBeenCalledWith({
      ticker: '600519',
      start: '2024-01-01',
      end: '2024-12-31',
      strategy: 'ma_cross',
    })
  })
})
