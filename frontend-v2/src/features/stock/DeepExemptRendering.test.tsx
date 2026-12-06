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
  const th = screen.getByText(key)
  const row = th.closest('tr')
  if (!row) throw new Error(`field row ${key} not found`)
  return row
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
