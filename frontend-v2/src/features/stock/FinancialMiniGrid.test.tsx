import { describe, expect, it } from 'vitest'
import { buildFinancialMiniOption } from './FinancialMiniGrid'

/**
 * 八指标总览（小倍数迷你图）纯函数测试（node 环境，不渲染 EChart）。
 * 设计红线：各指标独立 y 轴（量纲不同，禁止归一化混轴）；缺失期不画不补 0；
 * 迷你图不带 dataZoom（格子太小放不下 slider）；无同比线（对比看形状不看数值）。
 */

const rows = [
  { 报告期: '2025-09-30', 每股收益: 48.42, 销售毛利率: 91.5 },
  { 报告期: '2025-06-30', 每股收益: 36.15, 销售毛利率: 91.8 },
  { 报告期: '2025-03-31', 每股收益: null, 销售毛利率: null },
]

describe('buildFinancialMiniOption · 迷你图 option 构造', () => {
  it('bar 序列：缺失期整期剔除不补 0，x 轴报告期正序', () => {
    const opt = buildFinancialMiniOption(rows, '每股收益') as {
      xAxis: { data: string[] }
      series: Array<{ type: string; name: string; data: Array<number | null> }>
    }
    const bar = opt.series.find((s) => s.type === 'bar')
    expect(bar?.name).toBe('每股收益')
    expect(opt.xAxis.data).toEqual(['2025-06-30', '2025-09-30'])
    expect(bar?.data).toEqual([36.15, 48.42])
  })

  it('迷你图不带 dataZoom（与主趋势图的区别），不带同比副轴', () => {
    const opt = buildFinancialMiniOption(rows, '销售毛利率') as {
      dataZoom?: unknown
      yAxis: Array<Record<string, unknown>>
      series: Array<{ type: string }>
    }
    expect(opt.dataZoom).toBeUndefined()
    expect(opt.yAxis.length).toBe(1)
    expect(opt.series.filter((s) => s.type === 'line').length).toBe(0)
  })

  it('迷你图 y 轴不带轴名（单位标题由网格卡片提供，避免重复挤占空间）', () => {
    const opt = buildFinancialMiniOption(rows, '每股收益') as {
      yAxis: Array<{ name?: string }>
    }
    expect(opt.yAxis[0].name).toBeUndefined()
  })

  it('全程无有效数值 → bar data 为空数组（组件层负责渲染空态，不画空图）', () => {
    const noData = [{ 报告期: '2025-09-30', 每股收益: null }]
    const opt = buildFinancialMiniOption(noData, '每股收益') as {
      series: Array<{ type: string; data: unknown[] }>
    }
    const bar = opt.series.find((s) => s.type === 'bar')
    expect(bar?.data).toEqual([])
  })
})
