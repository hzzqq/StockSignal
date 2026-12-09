import { useMemo } from 'react'
import type { EChartsOption } from 'echarts'
import type { MarketDriversHistory, MarketDriversSeries } from '@/api/schemas/read'
import { useMarketDriversHistory } from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'
import { fmtNum } from '@/lib/format'

/**
 * 15 市场驱动力 · 180 天原始归一化面板（2026-12-05 真迁移）。
 *
 * 数据源：GET /api/v2/read/market-drivers（复用 modules.market_drivers.get_market_drivers，
 * 与 50 页 /market-sentiment 同源）；与旧版「近 40 点 spark 派生」不同，本页拿到
 * **完整 days 序列 + 上证(参考)收盘线**，按 v1 口径「各序列首个有效值=100」归一化叠加。
 *
 * 诚实红线：
 *  - 序列值为 null（后端 NaN/缺数）→ 折线断点，绝不补 0；
 *  - 缺维度/缺指标显式「—」或空态；上证参考线缺失则如实不画；
 *  - SWR 旧值 / SQLite 缓存降级原样提示，不把旧值伪装成当日实时。
 */

const DAYS = 180
const SERIES_COLORS = [
  CHART.s1, CHART.s2, CHART.s3, CHART.s4, CHART.s5, CHART.s6, CHART.s7, CHART.s8,
] as const

/** 归一化：首个有效非零值=100；null 保留（断线），全无有效值则全 null（不补 0）。 */
export function normalizeSeries(values: Array<number | null>): Array<number | null> {
  const base = values.find((v) => typeof v === 'number' && Number.isFinite(v) && v !== 0)
  if (typeof base !== 'number') return values.map(() => null)
  return values.map((v) =>
    typeof v === 'number' && Number.isFinite(v) ? (v / base) * 100 : null,
  )
}

function pearson(rows: Array<[number, number]>): number | null {
  const n = rows.length
  if (n < 3) return null
  let sx = 0
  let sy = 0
  for (const [x, y] of rows) {
    sx += x
    sy += y
  }
  const mx = sx / n
  const my = sy / n
  let num = 0
  let dx = 0
  let dy = 0
  for (const [x, y] of rows) {
    const a = x - mx
    const b = y - my
    num += a * b
    dx += a * a
    dy += b * b
  }
  if (dx <= 0 || dy <= 0) return null
  const r = num / Math.sqrt(dx * dy)
  return Number.isFinite(r) ? Math.max(-1, Math.min(1, r)) : null
}

/** 日收益率序列（v1 相关热力口径）：首点 null，前值为 0/缺失则 null，不补 0。 */
export function returnsOf(values: Array<number | null>): Array<number | null> {
  return values.map((v, i) => {
    if (i === 0) return null
    const prev = values[i - 1]
    if (
      typeof prev === 'number' && Number.isFinite(prev) && prev !== 0 &&
      typeof v === 'number' && Number.isFinite(v)
    ) {
      return (v - prev) / prev
    }
    return null
  })
}

/** 相关矩阵：按日收益率逐对 Pearson（v1 `plot_correlation_heatmap` 同口径）；
 *  样本不足/常量序列为 null（热力留空，不补 0）。 */
export function deriveCorrelation(series: MarketDriversSeries[]) {
  const names = series.map((s) => s.name)
  const returns = series.map((s) => returnsOf(s.values))
  const data: Array<[number, number, number | null]> = []
  for (let i = 0; i < series.length; i += 1) {
    for (let j = 0; j < series.length; j += 1) {
      if (i === j) {
        data.push([j, i, 1])
        continue
      }
      const a = returns[i]
      const b = returns[j]
      const n = Math.min(a.length, b.length)
      const rows: Array<[number, number]> = []
      for (let k = 0; k < n; k += 1) {
        const x = a[k]
        const y = b[k]
        if (
          typeof x === 'number' && Number.isFinite(x) &&
          typeof y === 'number' && Number.isFinite(y)
        ) {
          rows.push([x, y])
        }
      }
      data.push([j, i, pearson(rows)])
    }
  }
  return { names, data }
}

function csvCell(v: string): string {
  return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v
}

function cellValue(v: number | null | undefined): string {
  return typeof v === 'number' && Number.isFinite(v) ? String(v) : ''
}

/** CSV：日期 + 上证(参考) + 各指标原始值；缺失留空单元格，不补 0。 */
export function buildHistoryCsv(data: MarketDriversHistory): string {
  const header = ['日期']
  if (data.ref) header.push(data.ref.name)
  for (const s of data.series) header.push(s.unit ? `${s.name}(${s.unit})` : s.name)
  const rows: string[][] = [header]
  for (let i = 0; i < data.dates.length; i += 1) {
    const row = [data.dates[i]]
    if (data.ref) row.push(cellValue(data.ref.values[i]))
    for (const s of data.series) row.push(cellValue(s.values[i]))
    rows.push(row)
  }
  return `\uFEFF${rows.map((r) => r.map(csvCell).join(',')).join('\n')}`
}

function shortName(name: string): string {
  return name.length > 6 ? `${name.slice(0, 6)}…` : name
}

export function MarketDrivers() {
  const q = useMarketDriversHistory(DAYS)
  const data = q.data

  const downloadCsv = () => {
    if (!data) return
    const blob = new Blob([buildHistoryCsv(data)], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `市场驱动力_${data.days}天_${data.data_as_of ?? 'unknown'}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">市场驱动力 · 180 天原始面板</h2>
        <span className="text-label text-sf-ink-3">
          数据源 /market-drivers（与 /market-sentiment 同源，完整序列 + 上证参考线）
        </span>
        <a
          href="/market-sentiment"
          className="ml-auto text-label text-sf-accent hover:text-sf-ink underline underline-offset-4"
        >
          市场情绪温度计 →
        </a>
      </div>

      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={!!data && (!data.available || data.series.length === 0)}
        emptyLabel="暂无市场驱动力数据"
        emptyHint={data?.reason ?? '端点未返回可用指标，未做任何填充'}
        onRetry={() => q.refetch()}
        retrying={q.isRefetching}
      >
        {data ? <MarketDriversBody data={data} onDownload={downloadCsv} /> : null}
      </QueryState>
    </div>
  )
}

function MarketDriversBody({
  data,
  onDownload,
}: {
  data: MarketDriversHistory
  onDownload: () => void
}) {
  const dims = useMemo(() => {
    const grouped = new Map<string, MarketDriversSeries[]>()
    for (const dim of data.dims) grouped.set(dim, [])
    for (const s of data.series) {
      if (!grouped.has(s.dim)) grouped.set(s.dim, [])
      grouped.get(s.dim)!.push(s)
    }
    return Array.from(grouped.entries())
  }, [data.dims, data.series])

  const corr = useMemo(() => deriveCorrelation(data.series), [data.series])
  const stale = data.swr_stale === true || data.cache_fallback === true
  const staleNote =
    data.swr_note ??
    (data.cache_fallback
      ? '网络取数不可用，当前展示最近一次 SQLite 缓存数据（非当日实时）。'
      : null)

  return (
    <div className="flow">
      {stale && staleNote && (
        <div role="status" className="rounded-tile border border-sf-warn bg-sf-surface-2 px-3 py-2 text-label text-sf-warn">
          {staleNote}
        </div>
      )}

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="可用指标" value={fmtNum(data.series.length)} sub={`共 ${data.dims.length} 维`} />
        <Stat label="交易日数" value={fmtNum(data.dates.length)} sub={`请求 ${data.days} 天`} />
        <Stat label="数据截至" value={data.data_as_of ?? '—'} sub="权威数据日" />
        <Stat
          label="综合温度"
          value={fmtNum(data.temperature)}
          sub={data.level?.label ?? '样本不足'}
        />
      </div>

      <Card title="口径说明（真实序列，非 40 点派生）">
        <p className="text-body text-sf-ink-2">
          本页直接使用 <code>/api/v2/read/market-drivers</code> 返回的完整{' '}
          {data.days} 天原始序列，按 v1 口径把每个指标归一化到
          <strong style={{ color: 'var(--color-brand-ink)' }}>起点=100</strong> 后叠加；上证指数作为参考线（虚线）。
          缺失值为断线，不补 0。
        </p>
        <p className="text-label text-sf-ink-3 mt-2">
          归一化、相关热力与 CSV 均为本页由原始序列计算的派生视图；温度计为风险/健康语义，与价格涨跌红绿无关。
        </p>
      </Card>

      {dims.map(([dim, items]) => (
        <Card key={dim} title={`${dim}维度 · 归一化叠加（${data.days} 天）`}>
          {items.length === 0 ? (
            <div className="text-body text-sf-ink-3">—｜该维度暂无可用指标</div>
          ) : (
            <NormalizedPanel dates={data.dates} items={items} refSeries={data.ref} dim={dim} />
          )}
        </Card>
      ))}

      <Card title="指标日收益率相关热力（Pearson）">
        {data.series.length < 2 ? (
          <div className="text-body text-sf-ink-3">—｜可用指标不足 2 项，无法计算相关性</div>
        ) : (
          <>
            <EChart
              option={corrOption(corr)}
              height={Math.max(280, corr.names.length * 22)}
              ariaLabel={`指标日收益率相关性热力图，共${corr.names.length}个可用指标，逐对计算皮尔逊系数`}
            />
            <p className="text-label text-sf-ink-3 mt-1">
              派生：按日收益率逐对计算 Pearson 系数（v1 同口径）；样本不足或常量序列留空，不补 0。
            </p>
          </>
        )}
      </Card>

      <Card title="CSV 导出（原始值）">
        <button
          type="button"
          onClick={onDownload}
          className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink hover:border-sf-accent"
        >
          导出原始序列 CSV（{data.days} 天）
        </button>
        <p className="text-label text-sf-ink-3 mt-2">
          导出为日期 + 上证(参考) + 各指标原始值；缺失值留空单元格，绝不补 0。文件名取真实数据日 {data.data_as_of ?? '—'}。
        </p>
      </Card>

      {data.unavailable.length > 0 && (
        <Card title="不可用指标（诚实降级）">
          <div className="flex flex-wrap gap-2 text-label text-sf-ink-2">
            {data.unavailable.map((u, i) => (
              <span key={`${u.dim}-${u.key}-${i}`} className="rounded-tile bg-sf-surface-2 px-2 py-1">
                {u.dim}/{u.key}：{u.reason}
              </span>
            ))}
          </div>
        </Card>
      )}

      <div className="text-label text-sf-ink-3">{data.note}</div>
    </div>
  )
}

function corrOption(corr: ReturnType<typeof deriveCorrelation>): EChartsOption {
  // 相关性用中性发散色（负=弱文灰蓝 / 零=表面 / 正=强调紫），不借用涨跌红绿语义。
  return {
    backgroundColor: 'transparent',
    tooltip: { position: 'top' },
    grid: { left: 88, right: 24, top: 16, bottom: 92 },
    xAxis: {
      type: 'category',
      data: corr.names.map(shortName),
      axisLabel: { color: CHART.ink2, rotate: 45, hideOverlap: true, fontSize: 10 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'category',
      data: corr.names.map(shortName),
      axisLabel: { color: CHART.ink2, fontSize: 10 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    visualMap: {
      min: -1,
      max: 1,
      calculable: true,
      orient: 'horizontal',
      left: 'center',
      bottom: 0,
      inRange: { color: [CHART.ink3, CHART.surface2, CHART.accent] },
      textStyle: { color: CHART.ink2 },
    },
    series: [
      {
        type: 'heatmap',
        data: corr.data,
        label: { show: false },
        emphasis: { itemStyle: { borderColor: CHART.ink2, borderWidth: 1 } },
      },
    ],
  }
}

function NormalizedPanel({
  dates,
  items,
  refSeries,
  dim,
}: {
  dates: string[]
  items: MarketDriversSeries[]
  refSeries: MarketDriversHistory['ref']
  dim: string
}) {
  const normalized = items.map((s) => ({ name: s.name, values: normalizeSeries(s.values) }))
  const refNorm = refSeries
    ? { name: refSeries.name, values: normalizeSeries(refSeries.values) }
    : null

  const series: Array<Record<string, unknown>> = normalized.map((s, i) => ({
    name: s.name,
    type: 'line',
    smooth: true,
    showSymbol: false,
    data: s.values,
    lineStyle: { width: 1.4, color: SERIES_COLORS[i % SERIES_COLORS.length] },
    itemStyle: { color: SERIES_COLORS[i % SERIES_COLORS.length] },
  }))
  if (refNorm) {
    series.push({
      name: refNorm.name,
      type: 'line',
      smooth: true,
      showSymbol: false,
      data: refNorm.values,
      lineStyle: { width: 2.2, type: 'dashed', color: CHART.ink2 },
      itemStyle: { color: CHART.ink2 },
    })
  }

  const option: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: {
      data: [...normalized.map((s) => s.name), ...(refNorm ? [refNorm.name] : [])],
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

  const allEmpty = normalized.every((s) => s.values.every((v) => v === null))
  if (allEmpty) {
    return <div className="text-body text-sf-ink-3">—｜该维度无可用序列（全为空值，未补 0）</div>
  }

  return (
    <div>
      <EChart
        option={option}
        height={Math.max(220, normalized.length * 24)}
        ariaLabel={`${dim}维度 ${dataCountText(normalized.length, refNorm !== null)} 归一化折线图，起点=100，含上证参考线`}
      />
      <div className="text-label text-sf-ink-3 mt-1">
        派生：每个指标按首个有效值=100 归一化；上证参考线为虚线；缺失值断线不补 0。
      </div>
    </div>
  )
}

function dataCountText(n: number, withRef: boolean): string {
  return withRef ? `${n} 个指标 + 上证参考` : `${n} 个指标`
}
