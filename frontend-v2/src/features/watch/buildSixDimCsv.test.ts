import { describe, expect, it } from 'vitest'
import { buildSixDimCsv } from './buildSixDimCsv'
import type { SixDim } from '@/api/schemas/stock'

/**
 * 34 体检扫描导出（T-1329）：三态（成功 / 取数失败 / 未完成）+ 缺失维中文名。
 * 反向守卫：失败与未完成行的综合分必须留空，不能写 0 冒充「分数为 0」。
 */
function six(over: Partial<SixDim> = {}): SixDim {
  return {
    code: '600519',
    name: '贵州茅台',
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
    ...over,
  }
}

describe('buildSixDimCsv', () => {
  it('列序固定；成功行带综合分 / 覆盖 / 数据日 / 缺失维「无」', () => {
    const csv = buildSixDimCsv([{ code: '600519', name: '贵州茅台', data: six(), failed: false }])
    expect(csv.split('\n')[0]).toBe('\uFEFF名称,代码,综合分,覆盖,缺失维,数据日,状态')
    expect(csv.split('\n')[1]).toBe('贵州茅台,600519,60.4,6/6,无,2026-12-04,成功')
  })

  it('缺失维用中文名（与表格同源），多个用顿号连接', () => {
    const csv = buildSixDimCsv([
      { code: '000001', name: '平安银行', data: six({ code: '000001', missing: ['cycle', 'value'] }), failed: false },
    ])
    expect(csv).toContain('周期、价值')
  })

  it('取数失败 → 状态「取数失败」，综合分留空（不写 0）', () => {
    const csv = buildSixDimCsv([{ code: '300750', name: '宁德时代', failed: true }])
    expect(csv.split('\n')[1]).toBe('宁德时代,300750,,,,,取数失败')
  })

  it('数据未回来 → 状态「未完成」，其余列留空', () => {
    const csv = buildSixDimCsv([{ code: '300750', name: null, failed: false }])
    expect(csv.split('\n')[1]).toBe(',300750,,,,,未完成')
  })

  it('数据在但综合分 / 数据日为 null → 留空（不写 0、不用当前日期兜底）', () => {
    const csv = buildSixDimCsv([
      { code: '600000', name: '浦发银行', data: six({ code: '600000', overall: null, date: null }), failed: false },
    ])
    expect(csv.split('\n')[1]).toBe('浦发银行,600000,,6/6,无,,成功')
  })

  it('空数组 → 空串（不导出只有表头的文件）', () => {
    expect(buildSixDimCsv([])).toBe('')
  })
})
