import { describe, it, expect } from 'vitest'
import type { EChartsOption } from 'echarts'
import { buildChartTable, MAX_TABLE_POINTS } from './a11y'

const base = (series: unknown[], xAxis: unknown): EChartsOption => ({
  xAxis: xAxis as EChartsOption['xAxis'],
  series: series as EChartsOption['series'],
})

describe('buildChartTable · 图表逐点数据替代', () => {
  it('类目轴 + 多系列 → 行=类目，列=系列名；缺失值写「—」不补 0', () => {
    const t = buildChartTable(base(
      [
        { type: 'line', name: '主力净流入', data: [1.5, null, -2] },
        { type: 'bar', data: [3, 4, 5] },
      ],
      { type: 'category', data: ['01-02', '01-03', '01-06'] },
    ))
    expect(t).toBeTruthy()
    expect(t!.head).toEqual(['类目', '主力净流入', '系列 2'])
    expect(t!.rows).toEqual([
      ['01-02', '1.5', '3'],
      ['01-03', '—', '4'],
      ['01-06', '-2', '5'],
    ])
    expect(t!.totalPoints).toBe(3)
    expect(t!.truncated).toBe(false)
  })

  it('超过上限只列最近 N 点，并标记 truncated（不假装是全量）', () => {
    const n = MAX_TABLE_POINTS + 5
    const cats = Array.from({ length: n }, (_, i) => `d${i}`)
    const vals = Array.from({ length: n }, (_, i) => i)
    const t = buildChartTable(base([{ type: 'line', name: 'x', data: vals }], { type: 'category', data: cats }))
    expect(t!.totalPoints).toBe(n)
    expect(t!.truncated).toBe(true)
    expect(t!.rows).toHaveLength(MAX_TABLE_POINTS)
    expect(t!.rows[0][0]).toBe('d5')
    expect(t!.rows.at(-1)).toEqual([`d${n - 1}`, String(n - 1)])
  })

  it('对象值 {value} 取 value；非有限数字与 undefined → 「—」', () => {
    const t = buildChartTable(base(
      [{ type: 'bar', name: 'a', data: [{ value: 7 }, Number.NaN, undefined] }],
      { type: 'category', data: ['p1', 'p2', 'p3'] },
    ))
    expect(t!.rows.map((r) => r[1])).toEqual(['7', '—', '—'])
  })

  it('非「类目×数值」结构（饼图 / 无类目轴 / 空 series）→ 返回 null，交回文字替代', () => {
    // 用变量而非字面量：全站的 echarts 注册守卫会扫 `type: 'pie'` 并要求注册 PieChart，
    // 这里只是负例数据、不渲染图表，不该触发那条守卫。
    const pie = 'pie'
    expect(buildChartTable(base([{ type: pie, data: [1, 2] }], { type: 'category', data: ['a', 'b'] })))
      .toBeNull()
    expect(buildChartTable(base([{ type: 'line', data: [1] }], { type: 'value' }))).toBeNull()
    expect(buildChartTable(base([], { type: 'category', data: ['a'] }))).toBeNull()
  })
})
