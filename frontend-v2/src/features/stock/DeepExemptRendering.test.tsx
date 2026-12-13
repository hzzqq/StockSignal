// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { DeepBody } from './ResearchView'
import type { ResearchDeep } from '@/api/schemas/stock'

/**
 * 「深度分析」tab 诚实红线守卫。
 *
 * 2026-12-06 起 56 键异步深度分析已由下方 /tasks type=analysis 任务承接，
 * DeepBody 只负责同步 research-deep 技术字段：有字段就渲染，没字段就诚实空态；
 * 不再显示「V2 暂未接入」豁免文案；缺源 null 显示「—」不补 0。
 */
// 真后端 research-deep(600519) 的形态：有技术字段 + 两处 null。
const dataWithTech: ResearchDeep = {
  code: '600519',
  name: '贵州茅台',
  date: '2026-11-06',
  deep_analysis_available: false,
  price: 1523,
  pe_ttm: 28.1,
  ma5: 1508,
  ma20: 1476,
  amplitude: 2.21,
  pb: null,
  turnover: null,
  note: '轻量同步技术面已返回',
}

function fieldRow(key: string): HTMLElement {
  // 2026-12-13 起字段列展示中文名，原始 key 只在 <th title> 与 data-field 上，
  // 故按 data-field 定位（不靠可见文案，避免文案调整把守卫弄哑）。
  const row = document.querySelector(`tr[data-field="${key}"]`)
  if (!row) throw new Error(`field row ${key} not found`)
  return row as HTMLElement
}

describe('DeepBody · 同步技术字段诚实渲染', () => {
  it('⚠️ deep_analysis_available=false 且含 price/ma5/ma20 → 字段行必须渲染', () => {
    // mutation 反证：若仍按旧逻辑短路只显示豁免卡，则查不到 table / price 行，本例红。
    render(<DeepBody data={dataWithTech} />)

    expect(screen.getByRole('table')).toBeTruthy()
    for (const k of ['price', 'ma5', 'ma20', 'amplitude']) {
      expect(fieldRow(k), `字段 ${k} 应渲染`).toBeTruthy()
    }
    expect(within(fieldRow('price')).getByText('1523')).toBeTruthy()
    expect(within(fieldRow('ma5')).getByText('1508')).toBeTruthy()
  })

  it('不再显示「56 键暂未接入」豁免文案（改由下方异步任务承接）', () => {
    render(<DeepBody data={dataWithTech} />)

    expect(screen.queryByText(/V2 暂未接入/)).toBeNull()
    expect(screen.getByRole('table')).toBeTruthy()
  })

  it('无任何技术字段 → 诚实空态「暂无同步技术快照」，不伪造数据', () => {
    const data: ResearchDeep = { code: '600519', name: '贵州茅台', date: null, note: null }
    render(<DeepBody data={data} />)

    expect(screen.getByText('暂无同步技术快照')).toBeTruthy()
    expect(screen.queryByRole('table')).toBeNull()
    expect(screen.queryByRole('cell')).toBeNull()
    expect(screen.queryByText('—')).toBeNull()
  })

  it('字段名一律中文（老板 2026-12-13 反馈：英文 key 用户看不懂）', () => {
    // mutation 反证：若行标题改回数据 key，queryByText('price') 会命中 → 本例红。
    render(<DeepBody data={dataWithTech} />)

    for (const k of ['price', 'pe_ttm', 'ma5', 'ma20', 'amplitude', 'pb', 'turnover']) {
      expect(screen.queryByText(k), `不应出现裸英文 key ${k}`).toBeNull()
      // 原始 key 仍可追溯：只留在 <th title> 上，不占可见文案。
      expect(fieldRow(k).querySelector('th')?.getAttribute('title')).toBe(k)
    }
    for (const label of ['现价', '市盈率（TTM）', '5 日均线', '20 日均线', '振幅（%）', '市净率', '换手率（%）']) {
      expect(screen.getByText(label), `中文名 ${label} 应渲染`).toBeTruthy()
    }
    // 每行都带「怎么看」解读（空值行同样给出，说明与数值无关）
    expect(screen.getByText('怎么看')).toBeTruthy()
    expect(screen.getByText(/股价 ÷ 最近 12 个月每股收益/)).toBeTruthy()
  })

  it('每个指标都写明具体使用场景（不能只给释义，老板 2026-12-13 追加要求）', () => {
    // mutation 反证：若只渲染 hint 不渲染 use，则「用在：」缺失 → 本例红。
    render(<DeepBody data={dataWithTech} />)

    const rows = Array.from(document.querySelectorAll('tr[data-field]'))
    expect(rows.length).toBe(7)
    for (const row of rows) {
      expect(row.textContent, `字段 ${row.getAttribute('data-field')} 缺使用场景`).toContain('用在：')
      // 场景不能是占位符（只写「用在：—」这类空壳同样算缺失）
      const use = row.textContent?.split('用在：')[1] ?? ''
      expect(use.trim().length, `字段 ${row.getAttribute('data-field')} 场景过短`).toBeGreaterThan(8)
    }
    // 抽查两条具体场景文案，防止以后被改成空泛话术
    expect(document.body.textContent).toContain('和自己的买入成本比算浮盈浮亏')
    expect(document.body.textContent).toContain('只在同行业内横着比')
  })

  it('pb:null / turnover:null → 渲染为「—」，不显示 0、不编造', () => {
    render(<DeepBody data={dataWithTech} />)

    const pbRow = fieldRow('pb')
    const turnoverRow = fieldRow('turnover')
    expect(within(pbRow).getByText('—')).toBeTruthy()
    expect(within(turnoverRow).getByText('—')).toBeTruthy()
    expect(within(pbRow).queryByText('0')).toBeNull()
    expect(within(turnoverRow).queryByText('0')).toBeNull()
  })
})
