import type { BreadthPoint } from '@/api/schemas/read'
import type { EChartsOption } from 'echarts'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'
import { num } from './shared'

export function BreadthTrend({ series }: { series: BreadthPoint[] }) {
  // 取最近 60 个交易日，保证可读；dataZoom 滚轮/滑块仍只作用于这 60 日窗口。
  const recent = series.slice(-60)
  const dates = recent.map((p) => p.date)
  const up = recent.map((p) => num(p.up_count))
  const down = recent.map((p) => num(p.down_count))

  const option: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: {
      data: ['上涨家数', '下跌家数'],
      textStyle: { color: CHART.ink2 },
      top: 0,
    },
    grid: { left: 48, right: 16, top: 28, bottom: 52 },
    dataZoom: [{ type: 'inside' }, { type: 'slider', bottom: 6, height: 18 }],
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { color: CHART.ink2, hideOverlap: true },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: CHART.ink2 },
      splitLine: { lineStyle: { color: CHART.line } },
    },
    series: [
      {
        name: '上涨家数',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: up,
        itemStyle: { color: CHART.up },
        lineStyle: { color: CHART.up, width: 1.5 },
      },
      {
        name: '下跌家数',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: down,
        itemStyle: { color: CHART.down },
        lineStyle: { color: CHART.down, width: 1.5 },
      },
    ],
  }

  return (
    <div>
      <EChart option={option} height={280} ariaLabel="近期广度时序折线图：逐日上涨家数与下跌家数" />
      <div className="text-xs text-sf-ink-3 mt-1">
        数据来自 data/snapshots/*.json 聚合（共 {series.length} 个交易日，近期展示 60 个）
      </div>
    </div>
  )
}
