import { describe, expect, it } from 'vitest'
import { formatCostCell } from './costCell'

/**
 * 成本口径格式化守卫（T-1325）。
 *
 * 与后端 `modules/backtest_runs.format_cost_cell` 同语义；重点是「缺失不补默认值」——
 * 旧 run 记录没有费率字段，补成现行默认会让用户以为当时就是这么算的。
 */
describe('formatCostCell', () => {
  it('三档齐全 → 百分比文本（与费率单源一致）', () => {
    expect(
      formatCostCell({ commission: 0.00025, slippage_pct: 0.001, stamp_tax_pct: 0.0005 }),
    ).toBe('佣金 0.025% · 滑点 0.100% · 印花税(卖出) 0.050%')
  })

  it('旧记录（无成本字段）→ 未记录，绝不补默认值', () => {
    expect(formatCostCell({ ticker: '600519', strategy: 'multi_factor' })).toBe('未记录（旧版本）')
    expect(formatCostCell(undefined)).toBe('未记录（旧版本）')
    expect(formatCostCell({})).toBe('未记录（旧版本）')
    expect(formatCostCell({ ticker: '600519' })).not.toContain('%')
  })

  it('真实 0 费率保留，缺失项单独标 —', () => {
    const cell = formatCostCell({ commission: 0 })
    expect(cell).toContain('佣金 0.000%')
    expect(cell).toContain('滑点 —')
    expect(cell).toContain('印花税(卖出) —')
  })

  it('脏值不猜（不把字符串变成 0，也不渲染 NaN）', () => {
    const cell = formatCostCell({ commission: '0.001', slippage_pct: Number.NaN })
    expect(cell).not.toContain('NaN')
    expect(cell).toContain('佣金 —')
    expect(cell).toContain('滑点 —')
  })
})
