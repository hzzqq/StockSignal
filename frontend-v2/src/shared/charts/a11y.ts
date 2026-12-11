import type { EChartsOption } from 'echarts'

/**
 * 图表数据替代（读屏）：把 ECharts option 里的「类目轴 + 数值序列」还原成一张等价数据表。
 *
 * 为什么要有：canvas 里的逐点数值读屏完全不可达，只给一句 aria-label 只能说清「这是什么图」，
 * 说不了「各点是多少」。这里按 option 的真实数据生成表格，随 EChart 一起以 sr-only 输出，
 * 读屏用户可用表格导航逐格读；视觉用户看不到，不影响版式。
 *
 * 守边界（不硬凑）：
 *  - 只处理 cartesian 的 line / bar / scatter（类目轴 xAxis.type==='category' 且有 data）；
 *  - 饼图、treemap、graph、sankey、radar、heatmap 等不是「类目×数值」结构，返回 null，
 *    由调用方保留原来的文字替代；
 *  - 缺失值原样写「—」，不补 0、不插值；
 *  - 点数过多只列最近 N 点，并在 caption 里写明「仅列最近 N 点」，不假装是全量。
 */

/** 表格最多列多少点（图表本身是趋势概览，30 点够读趋势；再多读屏体验反而更差）。 */
export const MAX_TABLE_POINTS = 30

export interface ChartTable {
  /** 列头：第一列是类目（时间/名称），其余是系列名。 */
  head: string[]
  /** 行：第一格是类目，其余是该点各系列的值（缺失为「—」）。 */
  rows: string[][]
  /** 原始点数（未截断前）。 */
  totalPoints: number
  /** 是否只截取了最近 MAX_TABLE_POINTS 点。 */
  truncated: boolean
}

interface SeriesLike {
  type?: string
  name?: string
  data?: unknown[]
}

interface AxisLike {
  type?: string
  data?: unknown[]
}

const SUPPORTED_TYPES = new Set(['line', 'bar', 'scatter'])

function asArray<T>(v: T | T[] | undefined): T[] {
  if (v === undefined || v === null) return []
  return Array.isArray(v) ? v : [v]
}

/** 单元格值 → 文本：数字保留最多 6 位小数，null/undefined/非法 → 「—」。 */
function cellText(v: unknown): string {
  if (typeof v === 'number') {
    if (!Number.isFinite(v)) return '—'
    return String(Math.round(v * 1e6) / 1e6)
  }
  if (typeof v === 'string') return v
  if (v && typeof v === 'object' && 'value' in v) {
    return cellText((v as { value?: unknown }).value)
  }
  return '—'
}

export function buildChartTable(option: EChartsOption): ChartTable | null {
  const allSeries = asArray(option.series as SeriesLike | SeriesLike[] | undefined)
  const series = allSeries.filter((s) => s && SUPPORTED_TYPES.has(String(s.type ?? '')))
  if (series.length === 0) return null

  const xAxis = asArray(option.xAxis as AxisLike | AxisLike[] | undefined)[0]
  const categories = Array.isArray(xAxis?.data) ? xAxis.data : []
  if (categories.length === 0) return null

  const totalPoints = categories.length
  const start = Math.max(0, totalPoints - MAX_TABLE_POINTS)
  const head = [
    '类目',
    ...series.map((s, i) =>
      typeof s.name === 'string' && s.name.trim() ? s.name : `系列 ${i + 1}`),
  ]
  const rows = categories.slice(start).map((c, offset) => {
    const idx = start + offset
    return [
      cellText(c),
      ...series.map((s) => cellText(Array.isArray(s.data) ? s.data[idx] : undefined)),
    ]
  })
  return { head, rows, totalPoints, truncated: start > 0 }
}
