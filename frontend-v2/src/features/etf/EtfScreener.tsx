import { useMemo, useState } from 'react'
import type { EChartsOption } from 'echarts'
import type { EtfScreener as EtfScreenerData, EtfScreenerRow } from '@/api/schemas/read'
import { useEtfScreener } from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'
import { fmtNum } from '@/lib/format'

/**
 * 33 ETF 筛选器（v1 → v2 迁移，2026-12-06）。
 *
 * 数据源：GET /api/v2/read/etf-screener（后端复用 akshare.fund_etf_spot_em）。
 * 与 v1 的差异（诚实红线）：v1 网络失败会降级到内置 SAMPLE 合成行情；
 * v2 **绝不合成**——取不到即 available=false + reason 原文透出。
 *
 * 筛选/排序均在前端对同一份实时快照做（v1 同口径）；缺失字段显「—」不补 0。
 */

type SortKey = 'amount_yi' | 'change_pct' | 'price' | 'turnover_rate'

const SORT_OPTIONS: Array<{ key: SortKey; label: string }> = [
  { key: 'amount_yi', label: '成交额' },
  { key: 'change_pct', label: '涨跌幅' },
  { key: 'price', label: '最新价' },
  { key: 'turnover_rate', label: '换手率' },
]

export interface EtfFilter {
  keyword: string
  minChg: number
  maxChg: number
  minAmount: number
  sortKey: SortKey
  asc: boolean
}

export const DEFAULT_FILTER: EtfFilter = {
  keyword: '',
  minChg: -10,
  maxChg: 10,
  minAmount: 0,
  sortKey: 'amount_yi',
  asc: false,
}

function num(v: number | null | undefined): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

/** 关键字（名称/代码）+ 涨跌幅区间 + 最小成交额过滤，再按 sortKey 排序。 */
export function filterEtfs(rows: EtfScreenerRow[], f: EtfFilter): EtfScreenerRow[] {
  const kw = f.keyword.trim().toLowerCase()
  const out = rows.filter((r) => {
    if (kw && !r.name.toLowerCase().includes(kw) && !r.code.toLowerCase().includes(kw)) {
      return false
    }
    // 与 v1 同口径：涨跌幅缺失（NaN）无法满足区间条件，直接排除，不当作 0。
    const chg = num(r.change_pct)
    if (chg === null || chg < f.minChg || chg > f.maxChg) return false
    const amt = num(r.amount_yi)
    if (f.minAmount > 0 && (amt === null || amt < f.minAmount)) return false
    return true
  })
  const dir = f.asc ? 1 : -1
  return [...out].sort((a, b) => {
    const av = num(a[f.sortKey])
    const bv = num(b[f.sortKey])
    // 缺失值永远排在最后（升/降序都不把「—」顶到前面）
    if (av === null && bv === null) return 0
    if (av === null) return 1
    if (bv === null) return -1
    return (av - bv) * dir
  })
}

function csvCell(v: string): string {
  return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v
}

function cell(v: number | null): string {
  return v === null ? '' : String(v)
}

/** CSV：代码/名称/最新价/涨跌幅/成交额(亿)/换手率；缺失留空，不补 0。 */
export function buildEtfCsv(rows: EtfScreenerRow[]): string {
  const header = ['代码', '名称', '最新价', '涨跌幅(%)', '成交额(亿元)', '换手率(%)']
  const body = rows.map((r) =>
    [r.code, csvCell(r.name), cell(num(r.price)), cell(num(r.change_pct)),
      cell(num(r.amount_yi)), cell(num(r.turnover_rate))].join(','),
  )
  return `\uFEFF${[header.join(','), ...body].join('\n')}`
}

function changeColor(v: number | null): string | undefined {
  if (v === null || v === 0) return undefined
  return v > 0 ? 'var(--ss-up-ink)' : 'var(--ss-down-ink)'
}

export function EtfScreener() {
  const q = useEtfScreener()
  const data = q.data

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">ETF / 基金筛选器</h1>
        <span className="text-label text-sf-ink-3">
          数据源 /etf-screener（akshare 实时行情快照）
        </span>
      </div>
      <p className="text-label text-sf-ink-3">
        ⚠️ 筛选器仅为信息聚合，不构成任何投资建议。
      </p>

      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={!!data && (!data.available || data.rows.length === 0)}
        emptyLabel="暂无 ETF 行情"
        emptyHint={data?.reason ?? '实时行情不可用；v2 不使用任何合成/示例数据'}
        onRetry={() => q.refetch()}
        retrying={q.isRefetching}
      >
        {data ? <EtfScreenerBody data={data} /> : null}
      </QueryState>
    </div>
  )
}

function EtfScreenerBody({ data }: { data: EtfScreenerData }) {
  const [filter, setFilter] = useState<EtfFilter>(DEFAULT_FILTER)
  const rows = useMemo(() => filterEtfs(data.rows, filter), [data.rows, filter])

  // 缺失值不参与统计（不把 null 当 0）
  let up = 0
  let down = 0
  let amountSum = 0
  for (const r of rows) {
    const chg = num(r.change_pct)
    if (chg !== null && chg > 0) up += 1
    else if (chg !== null && chg < 0) down += 1
    const amt = num(r.amount_yi)
    if (amt !== null) amountSum += amt
  }

  const downloadCsv = () => {
    const blob = new Blob([buildEtfCsv(rows)], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `ETF筛选_${data.fetched_at ?? 'snapshot'}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="flow">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="行情总数" value={fmtNum(data.count)} sub={data.source ?? '—'} />
        <Stat label="筛选结果" value={fmtNum(rows.length)} sub={`上涨 ${up} / 下跌 ${down}`} />
        <Stat label="成交额合计" value={`${fmtNum(amountSum)} 亿`} sub="当前筛选结果" />
        <Stat label="抓取时间" value={data.fetched_at ?? '—'} sub="实时快照" />
      </div>

      <Card title="筛选条件">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <label className="text-label text-sf-ink-3">
            关键字 / 代码
            <input
              value={filter.keyword}
              onChange={(e) => setFilter({ ...filter, keyword: e.target.value })}
              placeholder="如 沪深300 / 510300"
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
            />
          </label>
          <label className="text-label text-sf-ink-3">
            涨跌幅下限(%)
            <input
              type="number"
              value={filter.minChg}
              step={0.5}
              onChange={(e) => setFilter({ ...filter, minChg: Number(e.target.value) })}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
          </label>
          <label className="text-label text-sf-ink-3">
            涨跌幅上限(%)
            <input
              type="number"
              value={filter.maxChg}
              step={0.5}
              onChange={(e) => setFilter({ ...filter, maxChg: Number(e.target.value) })}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
          </label>
          <label className="text-label text-sf-ink-3">
            最小成交额(亿)
            <input
              type="number"
              value={filter.minAmount}
              step={10}
              min={0}
              onChange={(e) => setFilter({ ...filter, minAmount: Number(e.target.value) })}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
          </label>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-label text-sf-ink-3">排序</span>
          {SORT_OPTIONS.map((o) => (
            <button
              key={o.key}
              type="button"
              onClick={() => setFilter({ ...filter, sortKey: o.key })}
              className={`rounded-tile border px-3 py-1 text-label ${
                filter.sortKey === o.key
                  ? 'border-sf-accent text-sf-ink'
                  : 'border-sf-line text-sf-ink-2 hover:border-sf-accent'
              }`}
            >
              {o.label}
            </button>
          ))}
          <label className="flex items-center gap-1 text-label text-sf-ink-2">
            <input
              type="checkbox"
              checked={filter.asc}
              onChange={(e) => setFilter({ ...filter, asc: e.target.checked })}
            />
            升序
          </label>
          <button
            type="button"
            onClick={() => setFilter(DEFAULT_FILTER)}
            className="ml-auto rounded-tile border border-sf-line px-3 py-1 text-label text-sf-ink-2 hover:border-sf-accent"
          >
            清空筛选
          </button>
        </div>
      </Card>

      <Card title={`筛选结果（${rows.length} 只）`}>
        <div className="overflow-auto max-h-96 rounded-tile border border-sf-line">
          <table className="w-full text-label">
            <thead className="bg-sf-surface-2 text-sf-ink-3">
              <tr>
                <th className="px-2 py-1.5 text-left font-normal">代码</th>
                <th className="px-2 py-1.5 text-left font-normal">名称</th>
                <th className="px-2 py-1.5 text-right font-normal">最新价</th>
                <th className="px-2 py-1.5 text-right font-normal">涨跌幅</th>
                <th className="px-2 py-1.5 text-right font-normal">成交额(亿)</th>
                <th className="px-2 py-1.5 text-right font-normal">换手率</th>
              </tr>
            </thead>
            <tbody className="text-sf-ink-2 tabular-nums">
              {rows.map((r) => {
                const chg = num(r.change_pct)
                return (
                  <tr key={r.code} className="border-t border-sf-line">
                    <td className="px-2 py-1">{r.code}</td>
                    <td className="px-2 py-1">{r.name || '—'}</td>
                    <td className="px-2 py-1 text-right">{cell(num(r.price)) || '—'}</td>
                    <td className="px-2 py-1 text-right" style={{ color: changeColor(chg) }}>
                      {chg === null ? '—' : `${chg > 0 ? '+' : ''}${chg.toFixed(2)}%`}
                    </td>
                    <td className="px-2 py-1 text-right">{cell(num(r.amount_yi)) || '—'}</td>
                    <td className="px-2 py-1 text-right">{cell(num(r.turnover_rate)) || '—'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        {rows.length === 0 && (
          <div className="py-4 text-body text-sf-ink-3">没有符合条件的标的，放宽筛选条件试试。</div>
        )}
        <button
          type="button"
          onClick={downloadCsv}
          disabled={rows.length === 0}
          className="mt-3 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50"
        >
          导出 CSV（{rows.length} 只）
        </button>
      </Card>

      {rows.length > 0 && (
        <Card title="涨跌幅走势（按成交额 Top 15）">
          <ChangeBar
            rows={[...rows]
              .sort((a, b) => {
                const av = num(a.amount_yi)
                const bv = num(b.amount_yi)
                if (av === null && bv === null) return 0
                if (av === null) return 1
                if (bv === null) return -1
                return bv - av
              })
              .slice(0, 15)}
          />
        </Card>
      )}

      <div className="text-label text-sf-ink-3">{data.note}</div>
    </div>
  )
}

function ChangeBar({ rows }: { rows: EtfScreenerRow[] }) {
  const option: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    grid: { left: 52, right: 16, top: 16, bottom: 48 },
    xAxis: {
      type: 'category',
      data: rows.map((r) => r.name || r.code),
      axisLabel: { color: CHART.ink2, rotate: 30, hideOverlap: true, fontSize: 10 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'value',
      name: '涨跌幅 %',
      nameTextStyle: { color: CHART.ink3 },
      axisLabel: { color: CHART.ink2 },
      splitLine: { lineStyle: { color: CHART.line } },
    },
    series: [
      {
        type: 'bar',
        data: rows.map((r) => {
          const v = num(r.change_pct)
          return {
            value: v,
            itemStyle: { color: v !== null && v < 0 ? CHART.down : CHART.up },
          }
        }),
      },
    ],
  }
  return (
    <EChart
      option={option}
      height={300}
      ariaLabel={`ETF 涨跌幅柱状图，按成交额取前${rows.length}只，上涨红、下跌绿`}
    />
  )
}
