import { useMemo, useState } from 'react'
import type { EChartsOption } from 'echarts'
import type { MarketStrength as MarketStrengthData, MarketStrengthSeries } from '@/api/schemas/read'
import { useMarketStrength } from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'
import { fmtNum } from '@/lib/format'

/**
 * 13 市场强弱一览（v1 → v2 迁移，2026-12-06）。
 *
 * 数据源：GET /api/v2/read/market-strength（modules.market_strength.build_strength_df）。
 * 与 v1 同口径：三大指数 + 融资余额 + 北向累计净买额 + 大盘主力累计净流入，
 * 先各自归一化到区间首值=100 再叠加；信号灯按综合偏离 ±2 分档。
 *
 * 诚实红线：
 *  - 缺失值为 null → 折线断点/表格「—」，绝不补 0；
 *  - 序列全空 → 空态并透出后端 reason；
 *  - 信号灯语义与价格色一致（A 股红涨绿跌）：强=红、弱=绿、震荡=琥珀。
 */

const DAYS = 180
const WINDOWS = [30, 60, 90, 180] as const
const SERIES_COLORS = [
  CHART.s1, CHART.s2, CHART.s3, CHART.s4, CHART.s5, CHART.s6, CHART.s7, CHART.s8,
] as const

export type StrengthSignalLevel = 'strong' | 'weak' | 'range'

export interface StrengthSignalDetail {
  key: string
  name: string
  norm: number
  dev: number
}

export interface StrengthSignal {
  level: StrengthSignalLevel
  label: string
  avgDev: number
  details: StrengthSignalDetail[]
}

/** 取末尾 n 个元素（不足则原样返回）。 */
export function sliceWindow<T>(arr: T[], n: number): T[] {
  return n >= arr.length ? arr : arr.slice(arr.length - n)
}

/** 归一化：首个有效非零值=100；null 保留（断线），全无有效值则全 null（不补 0）。 */
export function normalizeWindow(values: Array<number | null>): Array<number | null> {
  const base = values.find(
    (v) => typeof v === 'number' && Number.isFinite(v) && v !== 0,
  )
  if (typeof base !== 'number') return values.map(() => null)
  return values.map((v) =>
    typeof v === 'number' && Number.isFinite(v) ? (v / base) * 100 : null,
  )
}

/** 每序列首/末有效值归一化偏离；综合偏离 = 各序列偏离均值。样本不足返回 null。 */
export function computeSignal(items: MarketStrengthSeries[]): StrengthSignal | null {
  const details: StrengthSignalDetail[] = []
  const devs: number[] = []
  for (const item of items) {
    const vals = item.values.filter(
      (v): v is number => typeof v === 'number' && Number.isFinite(v),
    )
    if (vals.length < 2) continue
    const first = vals[0]
    const last = vals[vals.length - 1]
    if (!first) continue
    const norm = (last / first) * 100
    const dev = norm - 100
    devs.push(dev)
    details.push({ key: item.key, name: item.name, norm, dev })
  }
  if (devs.length === 0) return null
  const avgDev = devs.reduce((a, b) => a + b, 0) / devs.length
  if (avgDev > 2) return { level: 'strong', label: '强势', avgDev, details }
  if (avgDev < -2) return { level: 'weak', label: '弱势', avgDev, details }
  return { level: 'range', label: '震荡', avgDev, details }
}

/** 当前综合偏离在区间内的历史百分位（0-100）；样本不足返回 null（不补 50）。 */
export function computePercentile(items: MarketStrengthSeries[]): number | null {
  const usable = items
    .map((item) => {
      const base = item.values.find(
        (v) => typeof v === 'number' && Number.isFinite(v) && v !== 0,
      )
      if (typeof base !== 'number') return null
      return item.values.map((v) =>
        typeof v === 'number' && Number.isFinite(v) ? (v / base) * 100 - 100 : null,
      )
    })
    .filter((arr): arr is Array<number | null> => arr !== null)
  if (usable.length < 2) return null

  const composite: number[] = []
  const len = Math.max(...usable.map((a) => a.length))
  for (let i = 0; i < len; i += 1) {
    const row = usable
      .map((arr) => arr[i])
      .filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
    if (row.length > 0) composite.push(row.reduce((a, b) => a + b, 0) / row.length)
  }
  if (composite.length === 0) return null
  const cur = composite[composite.length - 1]
  const below = composite.filter((v) => v < cur).length
  return Math.round((below / composite.length) * 1000) / 10
}

export function levelColor(level: StrengthSignalLevel): string {
  if (level === 'strong') return 'var(--ss-up-ink)'
  if (level === 'weak') return 'var(--ss-down-ink)'
  return 'var(--color-sf-warn)'
}

function csvCell(v: string): string {
  return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v
}

function cellValue(v: number | null | undefined): string {
  return typeof v === 'number' && Number.isFinite(v) ? String(v) : ''
}

/** CSV：日期 + 所选序列原始值；缺失留空单元格，不补 0。 */
export function buildStrengthCsv(
  dates: string[],
  items: MarketStrengthSeries[],
): string {
  const header = ['日期', ...items.map((s) => (s.unit ? `${s.name}(${s.unit})` : s.name))]
  const rows: string[][] = [header]
  for (let i = 0; i < dates.length; i += 1) {
    rows.push([dates[i], ...items.map((s) => cellValue(s.values[i]))])
  }
  return `\uFEFF${rows.map((r) => r.map(csvCell).join(',')).join('\n')}`
}

export function MarketStrength() {
  const q = useMarketStrength(DAYS)
  const data = q.data

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">市场强弱一览 · 归一化多线</h2>
        <span className="text-label text-sf-ink-3">
          数据源 /market-strength（与《市场驱动力》互为简化/详细视图）
        </span>
        <a
          href="/market-sentiment"
          className="ml-auto text-label text-sf-accent hover:text-sf-ink underline underline-offset-4"
        >
          看《市场驱动力》五维拆解 →
        </a>
      </div>

      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={!!data && (!data.available || data.series.length === 0)}
        emptyLabel="暂无市场强弱数据"
        emptyHint={data?.reason ?? '端点未返回可用指数/资金流序列，未做任何填充'}
        onRetry={() => q.refetch()}
        retrying={q.isRefetching}
      >
        {data ? <MarketStrengthBody data={data} /> : null}
      </QueryState>
    </div>
  )
}

function MarketStrengthBody({ data }: { data: MarketStrengthData }) {
  const [windowSize, setWindowSize] = useState<(typeof WINDOWS)[number]>(180)
  const [selected, setSelected] = useState<string[]>(() => data.series.map((s) => s.key))

  const dates = useMemo(() => sliceWindow(data.dates, windowSize), [data.dates, windowSize])
  const items = useMemo(
    () =>
      data.series
        .filter((s) => selected.includes(s.key))
        .map((s) => ({ ...s, values: sliceWindow(s.values, windowSize) })),
    [data.series, selected, windowSize],
  )

  const signal = useMemo(() => computeSignal(items), [items])
  const pct = useMemo(() => computePercentile(items), [items])

  const toggle = (key: string) => {
    setSelected((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    )
  }

  const downloadCsv = () => {
    if (!items.length) return
    const blob = new Blob([buildStrengthCsv(dates, items)], {
      type: 'text/csv;charset=utf-8',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `市场强弱一览_${items.length}序列_${data.data_as_of ?? 'unknown'}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="flow">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="数据截至" value={data.data_as_of ?? '—'} sub="权威数据日" />
        <Stat label="可用序列" value={fmtNum(items.length)} sub={`共 ${data.series.length} 条可选`} />
        <Stat label="区间交易日" value={fmtNum(dates.length)} sub={`窗口 ${windowSize} 天`} />
        <Stat
          label="历史分位"
          value={pct === null ? '—' : `${pct}%`}
          sub={pct === null ? '样本不足' : '当前综合偏离在区间内的位置'}
          color={signal ? levelColor(signal.level) : undefined}
        />
      </div>

      <Card title="综合信号灯">
        {signal ? (
          <div className="flex flex-col gap-3 md:flex-row md:items-center">
            <div
              className="rounded-tile border px-4 py-3"
              style={{ borderColor: levelColor(signal.level) }}
            >
              <div className="text-label text-sf-ink-3">市场强弱</div>
              <div
                className="text-2xl font-semibold tabular-nums"
                style={{ color: levelColor(signal.level) }}
              >
                {signal.label}
              </div>
              <div className="text-label text-sf-ink-3 mt-1 tabular-nums">
                综合偏离 {signal.avgDev >= 0 ? '+' : ''}
                {signal.avgDev.toFixed(1)}
              </div>
              <div className="text-label text-sf-ink-3 mt-1">
                历史分位 <strong>{pct === null ? '—' : `${pct}%`}</strong>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              {signal.details.map((d) => (
                <span
                  key={d.key}
                  className="rounded-tile border border-sf-line bg-sf-surface-2 px-2.5 py-1 text-label text-sf-ink-2 tabular-nums"
                >
                  {d.name}：
                  <strong style={{ color: d.dev >= 0 ? 'var(--ss-up-ink)' : 'var(--ss-down-ink)' }}>
                    {d.norm.toFixed(1)}
                  </strong>
                  {d.dev >= 0 ? ' ▲' : ' ▼'}
                </span>
              ))}
            </div>
          </div>
        ) : (
          <div className="text-body text-sf-ink-3">
            —｜当前所选序列或区间样本不足，无法计算综合强弱信号。
          </div>
        )}
        <p className="text-label text-sf-ink-3 mt-3">
          数值=区间归一化（起点 100）。&gt;100 走强（红）/ &lt;100 走弱（绿）；信号灯语义与价格色一致：
          强=红、弱=绿、震荡=琥珀。历史分位越高代表是区间内较强的时候。
        </p>
      </Card>

      <Card title="视图控制">
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <span className="text-label text-sf-ink-3">区间</span>
          {WINDOWS.map((w) => (
            <button
              key={w}
              type="button"
              onClick={() => setWindowSize(w)}
              className={`rounded-tile border px-3 py-1 text-label ${
                windowSize === w
                  ? 'border-sf-accent text-sf-ink'
                  : 'border-sf-line text-sf-ink-2 hover:border-sf-accent'
              }`}
            >
              近 {w} 天
            </button>
          ))}
          <span className="ml-3 text-label text-sf-ink-3">序列</span>
          {data.series.map((s) => (
            <button
              key={s.key}
              type="button"
              onClick={() => toggle(s.key)}
              aria-pressed={selected.includes(s.key)}
              className={`rounded-tile border px-3 py-1 text-label ${
                selected.includes(s.key)
                  ? 'border-sf-accent text-sf-ink'
                  : 'border-sf-line text-sf-ink-3 hover:border-sf-accent'
              }`}
            >
              {s.name}
            </button>
          ))}
          <button
            type="button"
            onClick={() => setSelected(data.series.map((s) => s.key))}
            className="rounded-tile border border-sf-line px-3 py-1 text-label text-sf-ink-2 hover:border-sf-accent"
          >
            全选
          </button>
        </div>
        {items.length === 0 ? (
          <div className="text-body text-sf-ink-3">—｜请至少选择一条序列。</div>
        ) : (
          <StrengthChart dates={dates} items={items} />
        )}
      </Card>

      <Card title="数据表（随区间 / 序列联动，原始值）">
        <div className="overflow-auto max-h-80 rounded-tile border border-sf-line">
          <table className="w-full text-label">
            <thead className="bg-sf-surface-2 text-sf-ink-3">
              <tr>
                <th className="px-2 py-1.5 text-left font-normal">日期</th>
                {items.map((s) => (
                  <th key={s.key} className="px-2 py-1.5 text-right font-normal whitespace-nowrap">
                    {s.name}
                    {s.unit ? `(${s.unit})` : ''}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="text-sf-ink-2 tabular-nums">
              {[...dates].reverse().map((d, ri) => {
                const i = dates.length - 1 - ri
                return (
                  <tr key={d} className="border-t border-sf-line">
                    <td className="px-2 py-1">{d}</td>
                    {items.map((s) => (
                      <td key={s.key} className="px-2 py-1 text-right">
                        {cellValue(s.values[i]) || '—'}
                      </td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <button
          type="button"
          onClick={downloadCsv}
          disabled={items.length === 0}
          className="mt-3 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50"
        >
          导出原始值 CSV（{dates.length} 天）
        </button>
        <p className="text-label text-sf-ink-3 mt-2">
          导出为日期 + 所选序列原始值；缺失值留空单元格，绝不补 0。
        </p>
      </Card>

      <div className="text-label text-sf-ink-3">{data.note}</div>
    </div>
  )
}

function StrengthChart({
  dates,
  items,
}: {
  dates: string[]
  items: MarketStrengthSeries[]
}) {
  const series: Array<Record<string, unknown>> = items.map((s, i) => {
    const color = SERIES_COLORS[i % SERIES_COLORS.length]
    return {
      name: s.name,
      type: 'line',
      smooth: true,
      showSymbol: false,
      data: normalizeWindow(s.values),
      lineStyle: { width: 1.5, color },
      itemStyle: { color },
    }
  })

  const option: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: {
      data: items.map((s) => s.name),
      textStyle: { color: CHART.ink2 },
      top: 0,
      type: 'scroll',
    },
    grid: { left: 52, right: 16, top: 32, bottom: 44 },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { color: CHART.ink2, hideOverlap: true, fontSize: 10 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'value',
      name: '起点=100',
      nameTextStyle: { color: CHART.ink3 },
      axisLabel: { color: CHART.ink2 },
      splitLine: { lineStyle: { color: CHART.line } },
    },
    series: series as EChartsOption['series'],
  }

  return (
    <div>
      <EChart
        option={option}
        height={Math.max(260, items.length * 18)}
        ariaLabel={`市场强弱归一化多线图，共${items.length}条序列，按区间首个有效值=100归一化，缺失值断线不补0`}
      />
      <p className="text-label text-sf-ink-3 mt-1">
        派生：每条序列按区间首个有效值=100 归一化；缺失值断线不补 0。
      </p>
    </div>
  )
}
