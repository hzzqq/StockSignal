import { useMemo } from 'react'
import type { EChartsOption } from 'echarts'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'
import { EmptyStateModern } from '@/shared/ui/EmptyStateModern'
import { metricUnit, type FinancialRow, hasFinite } from './FinancialTrendChart'

/**
 * 八指标总览对比（小倍数迷你图网格，基本面分析页 /stock/fundamentals）。
 *
 * 设计决策（team-lead 拍板）：各指标量纲不同（亿元 / % / 元），**禁止归一化混轴**——
 * 归一化会把「毛利率 0.3pct 变化」与「营收 +15%」拉到同一视觉尺度，属误导性对比。
 * 采用小倍数（small multiples）：每个指标独立 y 轴、同一报告期 x 轴对齐，
 * 横向对比的是**趋势形状**而非绝对值；每格标题自带真实单位。
 *
 * 诚实红线：缺失期整期剔除不补 0；某指标 rows 中全无有效数值 → 该格渲染
 * 「无有效数值」空态而非空图；迷你图不带 dataZoom（格子放不下 slider）、
 * 不带同比线（对比看形状，同比看主趋势图）。
 */

export function buildFinancialMiniOption(
  rows: FinancialRow[],
  metric: string,
): EChartsOption {
  const sorted = [...rows].sort((a, b) =>
    String(a['报告期'] ?? '').localeCompare(String(b['报告期'] ?? '')),
  )
  // 缺失期整期剔除：不画柱，不补 0。
  const kept = sorted.filter(
    (r) => typeof r[metric] === 'number' && Number.isFinite(r[metric]),
  )
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 8, top: 12, bottom: 24 },
    xAxis: {
      type: 'category',
      data: kept.map((r) => String(r['报告期'] ?? '')),
      axisLabel: { color: CHART.ink3, hideOverlap: true, fontSize: 10 },
      axisLine: { lineStyle: { color: CHART.line } },
      axisTick: { show: false },
    },
    yAxis: [
      {
        type: 'value',
        scale: true,
        axisLabel: { color: CHART.ink3, fontSize: 10 },
        splitLine: { lineStyle: { color: CHART.line } },
      },
    ],
    series: [
      {
        name: metric,
        type: 'bar',
        data: kept.map((r) => r[metric] as number),
        barMaxWidth: 14,
        itemStyle: { color: CHART.accent, opacity: 0.55 },
      },
    ],
  } as EChartsOption
}

function MiniCell({ rows, metric }: { rows: FinancialRow[]; metric: string }) {
  const unit = metricUnit(metric)
  const label = unit ? `${metric}(${unit})` : metric
  const option = useMemo(() => buildFinancialMiniOption(rows, metric), [rows, metric])
  return (
    <div className="rounded-tile border border-sf-line bg-sf-surface p-2.5">
      <p data-testid={`mini-title-${metric}`} className="mb-1 text-label text-sf-ink-2">
        {label}
      </p>
      {hasFinite(rows, metric) ? (
        <EChart
          option={option}
          height={140}
          className="w-full"
          ariaLabel={`${label}迷你趋势柱状图，缺失期不绘制`}
        />
      ) : (
        <div className="py-8">
          <EmptyStateModern
            title="无有效数值"
            description="该指标在当前财报 rows 中全缺失，不补零、不画空图"
          />
        </div>
      )}
    </div>
  )
}

export interface FinancialMiniGridProps {
  /** /financials rows（后端倒序原样传入，组件内部正序化）。 */
  rows: FinancialRow[]
  /** 参与对比的指标（中文列名），通常传 FundamentalsView 的 TREND_METRICS 全集。 */
  metrics: readonly string[]
}

/** 八指标小倍数总览：2×4 响应式网格（窄屏 2 列，lg 4 列）。 */
export function FinancialMiniGrid({ rows, metrics }: FinancialMiniGridProps) {
  return (
    <div data-testid="financial-mini-grid" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {metrics.map((m) => (
        <MiniCell key={m} rows={rows} metric={m} />
      ))}
    </div>
  )
}
