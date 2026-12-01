import { describe, expect, it } from 'vitest'
import { buildFinancialTrendOption, metricUnit } from './FinancialTrendChart'

/**
 * 历史业绩趋势图纯函数测试（node 环境，不渲染 EChart）。
 * 背景：趋势卡指标从 3 个扩到 8 个（后端 income 合并表 numeric_cols 全集），
 * 且修复「净资产收益率(亿元)」单位错误——亿元只适用于金额类，比率类是 %、每股类是元。
 */

const rows = [
  { 报告期: '2025-09-30', 净资产收益率: 24.6, 净资产收益率_同比: 1.2, 每股收益: 48.42, 每股收益_同比: 15.2, 扣非净利润: 607.9, 扣非净利润_同比: 15.0 },
  { 报告期: '2025-06-30', 净资产收益率: 18.2, 净资产收益率_同比: null, 每股收益: null, 每股收益_同比: null, 扣非净利润: 453.5, 扣非净利润_同比: 8.7 },
  { 报告期: '2025-03-31', 净资产收益率: null, 净资产收益率_同比: null, 每股收益: null, 每股收益_同比: null, 扣非净利润: null, 扣非净利润_同比: null },
]

describe('metricUnit · 指标单位映射', () => {
  it('金额类（亿元）/ 比率类（%）/ 每股类（元）/ 未知指标（空）', () => {
    expect(metricUnit('营业总收入')).toBe('亿元')
    expect(metricUnit('归母净利润')).toBe('亿元')
    expect(metricUnit('扣非净利润')).toBe('亿元')
    expect(metricUnit('净资产收益率')).toBe('%')
    expect(metricUnit('销售净利率')).toBe('%')
    expect(metricUnit('销售毛利率')).toBe('%')
    expect(metricUnit('每股收益')).toBe('元')
    expect(metricUnit('每股经营现金流')).toBe('元')
    expect(metricUnit('未知指标')).toBe('')
  })
})

describe('buildFinancialTrendOption · 单位与新指标', () => {
  it('比率类指标 y 轴名不再写死「(亿元)」，ROE 用 (%)', () => {
    const opt = buildFinancialTrendOption(rows, '净资产收益率') as {
      yAxis: Array<{ name?: string }>
    }
    expect(opt.yAxis[0].name).toBe('净资产收益率(%)')
  })

  it('金额类指标仍为 (亿元)；未知指标只显指标名不带括号', () => {
    const y1 = buildFinancialTrendOption(rows, '营业总收入') as {
      yAxis: Array<{ name?: string }>
    }
    expect(y1.yAxis[0].name).toBe('营业总收入(亿元)')
    const y2 = buildFinancialTrendOption(rows, '未知指标') as {
      yAxis: Array<{ name?: string }>
    }
    expect(y2.yAxis[0].name).toBe('未知指标')
  })

  it('每股收益：缺失期整期剔除不补零，柱序列只保留真实值', () => {
    const opt = buildFinancialTrendOption(rows, '每股收益') as {
      xAxis: { data: string[] }
      series: Array<{ name: string; type: string; data: Array<number | null> }>
    }
    const bar = opt.series.find((s) => s.type === 'bar')
    expect(bar).toBeTruthy()
    // 2025-06-30 与 2025-03-31 每股收益为 null → 整期剔除
    expect(opt.xAxis.data).toEqual(['2025-09-30'])
    expect(bar?.data).toEqual([48.42])
  })

  it('有同比数值时仍输出副轴与同比线（新指标同样适用）', () => {
    const opt = buildFinancialTrendOption(rows, '扣非净利润') as {
      yAxis: Array<Record<string, unknown>>
      series: Array<{ name: string }>
    }
    expect(opt.yAxis.length).toBe(2)
    expect(opt.yAxis[1].name).toBe('同比%')
    expect(opt.series.filter((s) => s.name === '同比%').length).toBe(2)
  })
})
