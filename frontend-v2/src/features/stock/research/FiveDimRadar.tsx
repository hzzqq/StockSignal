import type { EChartsOption } from 'echarts'
import type { CompositeResult } from '../scoreTask'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'
import { fmtNum } from '@/lib/format'

/**
 * 20/24 深度分析 · 五维加权雷达（2026-12-05 补）。
 *
 * 口径与 v1 `modules/stock_research.py` 的信号归因一致：
 * 技术指标 25% / 新闻情绪 22% / 资金量能 18% / 市场环境 15% / 板块强度 20%。
 * 雷达绘制的是**各维原始得分**（0–100），权重只用于综合分与表格标注；
 * 综合分以后端 composite 为准，前端不自行加权求和（避免与后端口径漂移）。
 *
 * 诚实红线：任一维得分缺失（null/undefined）即不绘制雷达（ECharts radar 会把
 * null 当 0 画，等于造假），只展示「X/5 维有效」与表格「—」。
 */
export const FIVE_DIM_WEIGHTS = [
  { key: 'tech_score', label: '技术指标', weight: 25, hint: '多周期（短/中/长）趋势 · 动量强弱' },
  { key: 'news_score', label: '新闻情绪', weight: 22, hint: '事件催化强度 · 正面占比' },
  { key: 'vol_score', label: '资金量能', weight: 18, hint: '量价配合 · 换手健康度' },
  { key: 'macro_score', label: '市场环境', weight: 15, hint: '宏观 PMI · 大盘强弱' },
  { key: 'sector_score', label: '板块强度', weight: 20, hint: '个股相对所属板块的强弱' },
] as const

export type FiveDimKey = (typeof FIVE_DIM_WEIGHTS)[number]['key']

/** 取五维得分：只认有限数字，缺失一律 null（不补 0）。 */
export function fiveDimScores(r: CompositeResult): Array<number | null> {
  return FIVE_DIM_WEIGHTS.map((d) => {
    const v = r[d.key]
    return typeof v === 'number' && Number.isFinite(v) ? v : null
  })
}

/** 五维缺几维（用于诚实提示）。 */
export function fiveDimMissing(r: CompositeResult): number {
  return fiveDimScores(r).filter((v) => v === null).length
}

/** 雷达 option：五维齐全才返回；缺一维返回 null（不画 0 分雷达）。 */
export function buildFiveDimRadarOption(r: CompositeResult): EChartsOption | null {
  const scores = fiveDimScores(r)
  if (scores.some((v) => v === null)) return null
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'item' },
    radar: {
      indicator: FIVE_DIM_WEIGHTS.map((d) => ({ name: `${d.label} ${d.weight}%`, max: 100 })),
      axisName: { color: CHART.ink2, fontSize: 11 },
      axisLine: { lineStyle: { color: CHART.line } },
      splitLine: { lineStyle: { color: CHART.line } },
      splitArea: { show: false },
    },
    series: [
      {
        type: 'radar',
        symbolSize: 5,
        data: [
          {
            value: scores,
            name: '五维信号强度',
            itemStyle: { color: CHART.accent },
            lineStyle: { color: CHART.accent, width: 2 },
            areaStyle: { color: CHART.accent, opacity: 0.18 },
          },
        ],
      },
    ],
  }
}

/** 维度研判要点（新闻情绪带真实正面占比；板块带真实排名，缺失不臆造）。 */
function hintOf(key: FiveDimKey, r: CompositeResult, base: string): string {
  if (key === 'news_score') {
    const pos = r.pos_pct
    return typeof pos === 'number' && Number.isFinite(pos)
      ? `${base} ${pos.toFixed(0)}%`
      : base
  }
  if (key === 'sector_score') {
    const rank = r.sector_analysis?.rank
    const total = r.sector_analysis?.total
    if (typeof rank === 'number' && Number.isFinite(rank)) {
      const suffix =
        typeof total === 'number' && Number.isFinite(total) ? `${rank}/${total} 强` : `${rank} 强`
      return `${base} · 排名 ${suffix}`
    }
    return base
  }
  return base
}

export function FiveDimPanel({ result }: { result: CompositeResult }) {
  const scores = fiveDimScores(result)
  const missing = fiveDimMissing(result)
  const option = buildFiveDimRadarOption(result)

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h5 className="text-body font-semibold text-sf-ink">信号归因 · 五维加权雷达</h5>
        <span className="text-label text-sf-ink-3">
          {`技术 25% / 新闻 22% / 量能 18% / 宏观 15% / 板块 20%`}
        </span>
      </div>

      {option === null ? (
        <p role="status" className="text-label text-sf-ink-3">
          {`五维数据不全（${5 - missing}/5 维有效），不绘制雷达图（缺失维不补 0）`}
        </p>
      ) : (
        <EChart
          option={option}
          height={320}
          ariaLabel="五维加权信号雷达图：技术指标、新闻情绪、资金量能、市场环境、板块强度，满分 100"
        />
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-body border-collapse">
          <caption className="sr-only">五维权重、得分与研判要点；综合分以后端 composite 为准</caption>
          <thead>
            <tr className="text-label text-sf-ink-3 border-b border-sf-line">
              <th scope="col" className="text-left py-2 pr-3 font-normal">维度（权重）</th>
              <th scope="col" className="text-right py-2 pr-3 font-normal tabular-nums">得分</th>
              <th scope="col" className="text-left py-2 pr-3 font-normal">研判要点</th>
            </tr>
          </thead>
          <tbody className="text-sf-ink-2">
            {FIVE_DIM_WEIGHTS.map((d, i) => (
              <tr key={d.key} className="border-b border-sf-line last:border-0">
                <th scope="row" className="text-left py-1.5 pr-3 font-normal text-sf-ink-3">
                  {`${d.label} ${d.weight}%`}
                </th>
                <td className="py-1.5 pr-3 text-right tabular-nums">
                  {scores[i] === null ? '—' : fmtNum(scores[i])}
                </td>
                <td className="py-1.5 pr-3">{hintOf(d.key, result, d.hint)}</td>
              </tr>
            ))}
            <tr>
              <th scope="row" className="text-left py-1.5 pr-3 font-normal text-sf-ink">综合评分</th>
              <td className="py-1.5 pr-3 text-right tabular-nums text-sf-ink">
                {typeof result.composite === 'number' && Number.isFinite(result.composite)
                  ? fmtNum(result.composite)
                  : '—'}
              </td>
              <td className="py-1.5 pr-3">五维加权汇总（以后端为准，前端不重算）</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  )
}
