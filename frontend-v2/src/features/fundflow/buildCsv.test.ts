import { describe, expect, it } from 'vitest'
import { buildIndustryCsv, buildMarginCsv, buildMarketCsv } from './buildCsv'

/**
 * 35 资金流向导出（T-1329）：列序与页面表头一致、数值原样、缺失留空。
 * 反向守卫：展示层的「—」不得混进 CSV，缺失也不能变 0。
 */
describe('buildIndustryCsv', () => {
  it('列序与页面表头一致，数值原样（单位见表头）', () => {
    const csv = buildIndustryCsv([
      { industry: '半导体', chg_pct: 2.5, inflow: 500, outflow: 400, net: 100, leader: '中芯国际', leader_chg_pct: 5.1 },
    ])
    expect(csv.split('\n')[0]).toBe('\uFEFF行业,涨跌幅%,流入(亿),流出(亿),净额(亿),领涨股,领涨股涨跌幅%')
    expect(csv).toContain('半导体,2.5,500,400,100,中芯国际,5.1')
  })

  it('缺失字段留空：不写「—」、不补 0', () => {
    const csv = buildIndustryCsv([{ industry: '银行', net: null, leader: null }])
    expect(csv).toContain('银行,,,,,,')
    expect(csv).not.toContain('—')
  })

  it('空数组 → 空串（调用方据此不出按钮）', () => {
    expect(buildIndustryCsv([])).toBe('')
  })

  it('NaN / Infinity 视为无值留空（不写成 NaN / Infinity 脏值）', () => {
    const csv = buildIndustryCsv([{ industry: '煤炭', net: Number.NaN, inflow: Number.POSITIVE_INFINITY }])
    expect(csv).toContain('煤炭,,,,,,')
    expect(csv).not.toContain('NaN')
    expect(csv).not.toContain('Infinity')
  })

  it('行业名带逗号按 RFC4180 转义，导出后列不错位', () => {
    const csv = buildIndustryCsv([{ industry: '银行,保险', net: 1 }])
    expect(csv).toContain('"银行,保险",,,,1,,')
  })
})

describe('buildMarketCsv', () => {
  it('六列对齐页面表头，负值原样保留', () => {
    const csv = buildMarketCsv([
      { date: '2026-11-07', index_chg_pct: -0.3, main_net: -80, super_net: -40, big_net: -40, mid_net: 30 },
    ])
    expect(csv.split('\n')[0]).toBe('\uFEFF日期,上证涨跌幅%,主力净流入(亿),超大单(亿),大单(亿),中单(亿)')
    expect(csv).toContain('2026-11-07,-0.3,-80,-40,-40,30')
  })

  it('中间缺值留空但仍占位（不丢列）', () => {
    const csv = buildMarketCsv([{ date: '2026-11-08', main_net: 12.5 }])
    expect(csv.split('\n')[1]).toBe('2026-11-08,,12.5,,,')
  })
})

describe('buildMarginCsv', () => {
  it('七列对齐表头（沪/深/合计 的买入与余额）', () => {
    const csv = buildMarginCsv([
      { date: '2026-11-06', sh_rzmr_yi: 300, sz_rzmr_yi: 200, total_rzmr_yi: 500, sh_rzye_yi: 7000, sz_rzye_yi: 6000, total_rzye_yi: 13000 },
    ])
    expect(csv.split('\n')[0]).toBe(
      '\uFEFF日期,沪融资买入(亿),深融资买入(亿),合计买入(亿),沪融资余额(亿),深融资余额(亿),合计余额(亿)',
    )
    expect(csv).toContain('2026-11-06,300,200,500,7000,6000,13000')
  })

  it('全缺（离线降级）不留 0 行', () => {
    const csv = buildMarginCsv([{ date: '2026-11-09' }])
    expect(csv.split('\n')[1]).toBe('2026-11-09,,,,,,')
  })
})
