import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { CompareView, chunkCodes, fieldLabel, buildCompareChartOption } from './CompareView'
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

    // ok：字段头渲染（主对比表 + 等价数据表各一次）；已映射字段显示中文标签
    expect(await screen.findAllByText('price')).toHaveLength(2)  // 未映射字段原样回落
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

  it('多股对比图多色区分：系列按 s1..s8 循环取色且互不相同，图例/系列名用中文标签', () => {
    const rows = {
      '600519': { code: '600519', current_price: 1, prev_close: 2, change_pct: 3 },
      '000001': { code: '000001', current_price: 4, prev_close: 5, change_pct: 6 },
    }
    const perCode = [
      { code: '600519', isLoading: false, isError: false, error: null },
      { code: '000001', isLoading: false, isError: false, error: null },
    ]
    const option = buildCompareChartOption(rows, perCode, [
      'current_price', 'prev_close', 'change_pct',
    ]) as EChartsOption & { color: string[]; series: Array<{ name: string; itemStyle: { color: string }; lineStyle: { color: string } }> }
    const series = option.series as Array<{ name: string; itemStyle: { color: string }; lineStyle: { color: string } }>
    expect(series.length).toBe(3)
    // 系列名用中文标签
    expect(series[0].name).toBe('现价')
    expect(series[1].name).toBe('昨收(K线)')
    expect(series[2].name).toBe('涨跌幅(%)')
    // 多色：三个系列颜色互不相同
    const colors = series.map((s) => s.itemStyle.color)
    expect(new Set(colors).size).toBe(3)
    // 线色与点色一致
    const lineColors = series.map((s) => s.lineStyle.color)
    expect(lineColors).toEqual(colors)
    // option.color 调色板与系列色同源（图例标记同色）
    expect(option.color).toContain(colors[0])
    expect(new Set(option.color).size).toBeGreaterThanOrEqual(8)
  })
})
