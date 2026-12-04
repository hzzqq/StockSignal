import type { LadderDay } from '@/api/schemas/read'
import type { EChartsOption } from 'echarts'
import { Stat } from '@/shared/ui/Stat'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'
import { fmtNum } from '@/lib/format'

export function LadderDetailView({ history }: { history: LadderDay[] }) {
  const latest = history[history.length - 1]
  const dist = latest?.distribution ?? {}

  // 板位降序（高板在上），家数作为横向条形；高板用红、低板用绿，直观看梯队强弱。
  const boards = Object.keys(dist)
    .map((k) => Number(k))
    .filter((n) => Number.isFinite(n))
    .sort((a, b) => b - a)
  // 无板位时取 0 仅作为配色阈值，不是渲染出来的家数；绝不当作真实数据展示。
  const maxBoard = boards.length ? boards[0] : 0

  const option: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'item' },
    grid: { left: 40, right: 16, top: 10, bottom: 24 },
    xAxis: {
      type: 'value',
      axisLabel: { color: CHART.ink2 },
      splitLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'category',
      data: boards.map((b) => `${b} 板`),
      axisLabel: { color: CHART.ink2 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    series: [
      {
        type: 'bar',
        data: boards.map((b) => ({
          value: dist[String(b)] ?? null,
          itemStyle: {
            color:
              maxBoard > 0
                ? b >= Math.ceil(maxBoard * 0.6)
                  ? CHART.up
                  : CHART.down
                : CHART.line,
          },
        })),
        label: { show: true, position: 'right', color: CHART.ink2 },
      },
    ],
  }

  return (
    <div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-3">
        <Stat label="最新数据日" value={latest?.date ?? '—'} />
        <Stat label="最高板" value={fmtNum(latest?.max_boards)} />
        <Stat label="连板总数" value={fmtNum(latest?.total_connect)} />
        <Stat label="历史样本" value={fmtNum(history.length)} sub="交易日" />
      </div>
      <EChart option={option} height={Math.max(160, boards.length * 26)} ariaLabel="最新交易日连板板位分布条形图，按连板数从高到低" />
      <div className="text-xs text-sf-ink-3 mt-1">
        数据来自 data/shepherd_ladder_history.json（逐日连板分布；红色=高板位）
      </div>
    </div>
  )
}
