import type { EChartsOption } from 'echarts'
import { Link } from '@tanstack/react-router'
import type { SixDim, DimKey } from '@/api/schemas/stock'
import { DIM_KEYS } from '@/api/schemas/stock'
import { useSixDim } from '@/lib/queries'
import { QueryState } from '@/shared/ui/States'
import { ScoreBar } from '@/shared/ui/ScoreBar'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'

/** 六维中文标签（顺序与 DIM_KEYS 一致；与 SixDimView 同源副本，避免跨文件耦合）。 */
const SIX_DIM_LABELS: Record<DimKey, string> = {
  technical: '技术',
  capital: '资金',
  value: '价值',
  growth: '成长',
  fundamental: '基本面',
  cycle: '周期',
}

/** 六维雷达 option（自 SixDimView 复制的本地渲染；缺失维以 null 不绘制，不补 0）。 */
function sixDimRadarOption(d: SixDim): EChartsOption {
  const radarValues: (number | null)[] = DIM_KEYS.map((k) =>
    typeof d.dims[k] === 'number' ? d.dims[k] : null,
  )
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'item' },
    radar: {
      indicator: DIM_KEYS.map((k) => ({ name: SIX_DIM_LABELS[k], max: 100 })),
      axisName: { color: CHART.ink2 },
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
            value: radarValues,
            name: '六维评分',
            itemStyle: { color: CHART.accent },
            lineStyle: { color: CHART.accent, width: 1.5 },
            areaStyle: { color: CHART.accent, opacity: 0.15 },
          },
        ],
      },
    ],
  }
}

/**
 * 六维评分嵌入（复用 useSixDim）：雷达 option 本地渲染 + 6 条 ScoreBar；
 * coverage<6 显式告知「仅 X/6 维有效」；链接到 /stock/six-dim 完整页。
 */
export function SixDimSection({ code }: { code: string }) {
  const q = useSixDim(code)
  return (
    <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
      <div className="flex items-center justify-between gap-3 mb-2">
        <h3 className="text-body font-semibold text-sf-ink">六维评分</h3>
        <Link
          to="/stock/six-dim"
          className="text-label text-sf-accent hover:text-sf-ink underline underline-offset-4"
        >
          六维评分完整页 →
        </Link>
      </div>
      <QueryState isLoading={q.isLoading} isError={q.isError} error={q.error} isEmpty={false}>
        {q.data ? <SixDimMiniBody d={q.data} /> : null}
      </QueryState>
    </section>
  )
}

function SixDimMiniBody({ d }: { d: SixDim }) {
  return (
    <div className="flow">
      {d.coverage < 6 && (
        <div role="status" className="text-body text-sf-ink-2">
          {`仅 ${d.coverage}/6 维有效，缺失维未取到数据`}
        </div>
      )}
      <EChart
        option={sixDimRadarOption(d)}
        height={260}
        ariaLabel="个股六维评分雷达图（缩略）：缺失维度不绘制数据点"
      />
      <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
        {DIM_KEYS.map((k) => (
          <ScoreBar key={k} label={SIX_DIM_LABELS[k]} value={d.dims[k]} />
        ))}
      </div>
    </div>
  )
}
