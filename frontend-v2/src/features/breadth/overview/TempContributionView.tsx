import type { MarketTemperature } from '@/api/schemas/read'
import type { EChartsOption } from 'echarts'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'
import { fmtNum } from '@/lib/format'
import { heatColor, v1BandOf } from './shared'

/** 牧羊人指标热度贡献分解：水平条形图 x=heat(0–100)，y=`${name} ${round(value)}${unit}`，条色按五档。 */
export function TempContributionView({ t }: { t: MarketTemperature['temperature'] }) {
  if (!t.available) {
    return <div className="text-body text-sf-ink-3">{t.reason ?? '牧羊人指标热度贡献不可得'}</div>
  }
  const rows = t.contributions ?? []
  const band = v1BandOf(t.temp ?? null)

  const option: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'item' },
    grid: { left: 150, right: 32, top: 8, bottom: 24 },
    xAxis: {
      type: 'value',
      max: 100,
      axisLabel: { color: CHART.ink2 },
      splitLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: rows.map((c) =>
        // 缺失值诚实带「—」，不把无数据渲染成 0。
        `${c.name} ${c.value == null ? '—' : Math.round(c.value)}${c.unit}`,
      ),
      axisLabel: { color: CHART.ink2 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    series: [
      {
        type: 'bar',
        barWidth: '55%',
        data: rows.map((c) => ({
          value: c.heat ?? null,
          itemStyle: { color: heatColor(c.heat) },
        })),
        label: { show: true, position: 'right', color: CHART.ink2 },
      },
    ],
  }

  return (
    <div>
      <div className="text-body text-sf-ink-2 mb-2">
        合成温度 <span className="tabular-nums font-semibold">{fmtNum(t.temp ?? null)}</span>
        {' → 档位 '}
        <span className="font-semibold">{band?.label ?? '—'}</span>
        <span className="text-label text-sf-ink-3">（{band?.range ?? '温度不可得，不派生档位'}）</span>
      </div>
      {rows.length === 0 ? (
        <div className="text-body text-sf-ink-3">{t.reason ?? '无可用指标贡献'}</div>
      ) : (
        <EChart
          option={option}
          height={Math.max(120, rows.length * 30)}
          ariaLabel="牧羊人指标热度贡献水平条形图，条色按热度五档"
        />
      )}
      {t.indicators_unavailable && t.indicators_unavailable.length > 0 && (
        <div className="text-label text-sf-ink-3 mt-1">
          不可得指标（诚实带出）：
          {t.indicators_unavailable?.map(([key, why]) => `${key}（${why}）`).join('、')}
        </div>
      )}
    </div>
  )
}
