import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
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
})
