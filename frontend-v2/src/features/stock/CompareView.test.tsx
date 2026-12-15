import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { CompareView, chunkCodes, fieldLabel, compareStockColors, buildCompareFieldBarOption } from './CompareView'
import { getCompareOne } from '@/api/stock'
import type { EChartsOption } from 'echarts'

vi.mock('@/api/stock', () => ({
  getCompareOne: vi.fn(),
}))
vi.mock('@/shared/charts/EChart', () => ({
  EChart: () => null,
}))

const mocked = vi.mocked(getCompareOne)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

beforeEach(() => {
  mocked.mockReset()
})

describe('chunkCodes 分批（≤4 并发依据）', () => {
  it('按 size 切片', () => {
    expect(chunkCodes([1, 2, 3, 4, 5, 6, 7, 8], 4)).toEqual([
      [1, 2, 3, 4],
      [5, 6, 7, 8],
    ])
    expect(chunkCodes([1, 2, 3], 4)).toEqual([[1, 2, 3]])
    expect(chunkCodes([], 4)).toEqual([])
  })
})

describe('CompareView 逐股 4 态降级 + 字段数', () => {
  it('ok / error / empty / loading 分别渲染，字段并集正确', async () => {
    mocked.mockImplementation((code: string) => {
      if (code === '000002') return Promise.reject(new Error('fail'))
      if (code === '000003') return Promise.resolve({ code: '000003' })
      if (code === '000009') return new Promise<never>(() => {}) // 永不 resolve → loading
      return Promise.resolve({ code, price: 1523.5, change_pct: 1.24, revenue_yoy: 5.1 })
    })

    renderWithClient(<CompareView search={{ codes: ['600519', '000002', '000003', '000009'] }} />)

    // ok：字段头渲染（主对比表 + 等价数据表 + 分面图标题各一次）；已映射字段显示中文标签
    expect(await screen.findAllByText('price')).toHaveLength(3)  // 未映射字段原样回落
    expect(screen.getAllByText('涨跌幅(%)').length).toBeGreaterThan(0)  // change_pct 中文化
    expect(screen.getAllByText('revenue_yoy').length).toBeGreaterThan(0)  // 未映射字段原样回落

    // error：获取失败（不谎报为数据；错误列每个字段格均回退为「获取失败」）
    expect((await screen.findAllByText('获取失败')).length).toBe(3)

    // empty：000003 无指标字段 → '—'
    expect((await screen.findAllByText('—')).length).toBeGreaterThanOrEqual(3)

    // loading：000009 在途 → Skeleton 的 sr-only「加载中」（role=status）
    expect((await screen.findAllByText('加载中')).length).toBeGreaterThanOrEqual(3)
  })

  it('全部无指标字段时显示「暂无对比数据」', async () => {
    mocked.mockImplementation((code: string) =>
      code === '000002' ? Promise.reject(new Error('fail')) : Promise.resolve({ code }),
    )
    renderWithClient(<CompareView search={{ codes: ['000002', '000003'] }} />)
    expect(await screen.findByText('暂无对比数据')).toBeTruthy()
  })
})

describe('CompareView · 中文字段标签 / 股票名称列头 / 多色对比图', () => {
  /** 后端 _W4C_COMPARE_FIELDS 的 31 字段清单（read_routes.py:2491，防新字段漏映射的回归锁）。 */
  const BACKEND_31_FIELDS = [
    'current_price', 'prev_close', 'change_pct', 'entry_price', 'target_price',
    'stop_price', 'atr14', 'support', 'resistance', 'lo52', 'hi52',
    'ma5v', 'ma10v', 'ma20v', 'trapped', 'vol_now', 'vol_avg', 'vol_chg',
    'q_open', 'q_high', 'q_low', 'q_prev', 'tech_score', 'news_score',
    'macro_score', 'vol_score', 'sector_score', 'composite', 'pos_pct',
    'neg_pct', 'pos52',
  ]

  it('后端 31 个 compare-one 字段全部有中文标签（不得漏映射落英文）', () => {
    const missing = BACKEND_31_FIELDS.filter((f) => fieldLabel(f) === f)
    expect(missing).toEqual([])
    for (const f of BACKEND_31_FIELDS) {
      expect(/[\u4e00-\u9fff]/.test(fieldLabel(f))).toBe(true)
    }
    // 未映射字段回落原样（诚实透出，不臆造）
    expect(fieldLabel('some_new_field')).toBe('some_new_field')
  })

  it('列头与已选列表用股票名称（缺失回落代码）', async () => {
    mocked.mockImplementation((code: string) =>
      Promise.resolve({
        code,
        name: code === '600519' ? '贵州茅台' : null,
        price: 100,
      }),
    )
    renderWithClient(<CompareView search={{ codes: ['600519', '000002'] }} />)

    await screen.findAllByText(/贵州茅台/)
    // 已选 chip 显示名称（含代码便于对回输入框）
    expect(screen.getByTestId('chip-600519').textContent).toContain('贵州茅台')
    expect(screen.getByTestId('chip-600519').textContent).toContain('600519')
    // name 为 null 的股票回落显示代码
    expect(screen.getByTestId('chip-000002').textContent).toContain('000002')
    // 列头同样显示名称（主表 + 等价数据表 + chip 至少 3 处）
    expect(screen.getAllByText(/贵州茅台/).length).toBeGreaterThanOrEqual(3)
  }, 10000)

  it('多股对比图按字段分面：每字段独立 option（x=股票名称、柱按股票固定取色互不相同、缺失不画）', () => {
    const rows = {
      '600519': { code: '600519', name: '贵州茅台', current_price: 1, prev_close: 2, change_pct: null },
      '000001': { code: '000001', current_price: 4, prev_close: 5, change_pct: 6 },
    }
    const perCode = [
      { code: '600519', isLoading: false, isError: false, error: null },
      { code: '000001', isLoading: false, isError: false, error: null },
    ]
    // 每只股票的固定颜色按其索引在 s1..s8 循环，跨分面一致（同股同色）
    const stockColors = compareStockColors(['600519', '000001'])
    expect(new Set(stockColors).size).toBe(2)

    const opt = buildCompareFieldBarOption(rows, perCode, 'current_price') as EChartsOption & {
      xAxis: { data: string[] }
      series: Array<{ name: string; type: string; data: Array<{ value: number; itemStyle: { color: string } } | null> }>
    }
    // x 轴 = 股票名称（缺失回落代码）
    expect(opt.xAxis.data).toEqual(['贵州茅台', '000001'])
    // 单柱系列、系列名中文
    expect(opt.series.length).toBe(1)
    expect(opt.series[0].name).toBe('现价')
    expect(opt.series[0].type).toBe('bar')
    // 柱按股票取色、互不相同；缺失值（change_pct null）诚实不画（data 项为 null）
    const optChange = buildCompareFieldBarOption(rows, perCode, 'change_pct') as EChartsOption & {
      series: Array<{ data: Array<unknown> }>
    }
    expect(optChange.series[0].data[0]).toBeNull()
    expect(optChange.series[0].data[1]).not.toBeNull()
    const d = opt.series[0].data as Array<{ value: number; itemStyle: { color: string } }>
    expect(d[0].value).toBe(1)
    expect(d[1].value).toBe(4)
    expect(new Set(d.map((x) => x.itemStyle.color)).size).toBe(2)
    expect(stockColors).toContain(d[0].itemStyle.color)
    expect(stockColors).toContain(d[1].itemStyle.color)
  })

  it('分面字段筛选：默认全部；切「有差异」只显示跨股数值有差异的字段', async () => {
    mocked.mockImplementation((code: string) =>
      Promise.resolve(
        code === '600519'
          ? { code, name: '贵州茅台', price: 100, revenue_yoy: 5.1, change_pct: 1.2 }
          : { code, name: '平安银行', price: 200, revenue_yoy: 5.1, change_pct: -0.8 },
      ),
    )
    renderWithClient(<CompareView search={{ codes: ['600519', '000001'] }} />)
    await screen.findAllByText(/贵州茅台/)

    // 默认「全部」：三个数值字段分面都在
    expect(screen.getByTestId('facet-title-price')).toBeTruthy()
    expect(screen.getByTestId('facet-title-revenue_yoy')).toBeTruthy()
    expect(screen.getByTestId('facet-title-change_pct')).toBeTruthy()
    expect(screen.getByTestId('facet-filter-status').textContent).toBe('显示 3/3 个字段')

    // 切「有差异」：revenue_yoy 两股完全相同 → 诚实筛掉
    fireEvent.click(screen.getByTestId('facet-diff'))
    await waitFor(
      () => {
        expect(screen.queryByTestId('facet-title-revenue_yoy')).toBeNull()
      },
      { timeout: 5000 },
    )
    expect(screen.getByTestId('facet-title-price')).toBeTruthy()
    expect(screen.getByTestId('facet-title-change_pct')).toBeTruthy()
    expect(screen.getByTestId('facet-filter-status').textContent).toBe('显示 2/3 个字段')
    expect(screen.getByTestId('facet-diff').getAttribute('aria-checked')).toBe('true')
  }, 10000)

  it('分面字段筛选：仅 1 只股票时「有差异」无图可显，诚实提示不空转', async () => {
    mocked.mockImplementation((code: string) => Promise.resolve({ code, price: 100 }))
    renderWithClient(<CompareView search={{ codes: ['600519'] }} />)
    await screen.findAllByText(/600519/)
    // ⚠️ 单股时 chip 文本就是代码回落，findAllByText 在数据加载前即命中；
    // 等 CompareChart 渲染出筛选 chips 再点击（加载中 rows 为 null 不出图）。
    fireEvent.click(await screen.findByTestId('facet-diff'))
    expect(
      await screen.findByText('各股数值完全相同（或仅 1 只股票），没有「有差异」的字段可显示'),
    ).toBeTruthy()
  }, 10000)
})

/**
 * T-1333 · 深链回写：改代码列表后 URL 要跟着走，否则分享出去还是旧对比。
 * 首帧不回写（避免把默认值硬塞进地址栏）；非法码不写，只写合法 6 位码。
 */
describe('多股对比 · 深链回写（T-1333）', () => {
  it('首帧不回调（不把默认值写进地址栏）', () => {
    const onSearchChange = vi.fn()
    mocked.mockResolvedValue({} as never)
    renderWithClient(<CompareView search={{ codes: ['600519', '000001'] }} onSearchChange={onSearchChange} />)
    expect(onSearchChange).not.toHaveBeenCalled()
  })

  it('新增合法代码 → 回写去重后的 codes 与 period', async () => {
    const onSearchChange = vi.fn()
    mocked.mockResolvedValue({} as never)
    renderWithClient(<CompareView search={{ codes: ['600519'], period: 'weekly' }} onSearchChange={onSearchChange} />)
    fireEvent.change(screen.getByLabelText('股票代码（逗号分隔）'), {
      target: { value: '600519, 000001, abc' },
    })
    await waitFor(() =>
      expect(onSearchChange).toHaveBeenLastCalledWith({ codes: '600519,000001', period: 'weekly' }),
    )
    // 非 6 位码不得写进地址栏
    expect(JSON.stringify(onSearchChange.mock.calls)).not.toContain('abc')
  })
})
