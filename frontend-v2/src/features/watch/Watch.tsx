import { useState } from 'react'
import { useQueries } from '@tanstack/react-query'
import type { WatchlistItem, WatchAlert, SectorItem } from '@/api/schemas/read'
import { getSixDim } from '@/api/stock'
import { useWatch } from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'
import { DOM_COLOR } from '@/shared/charts/palette'
import { CsvExportButton } from '@/shared/ui/CsvExport'
import { AutoRefreshBar } from '@/shared/ui/AutoRefresh'
import { buildSixDimCsv } from './buildSixDimCsv'
import { DIM_CN } from './dims'
import {
  serializeWatchSearch,
  WATCH_FLOWS,
  type WatchFlow,
  type WatchRouteSearch,
} from '@/lib/deeplink'
// v1 自选股 / 垃圾股 / 自定义打写的写能力（后端早有 REST 端点，v2 此前只有只读盯盘壳）。
import { WatchWritePanels } from './WatchWritePanels'

/**
 * 14 页「智能盯盘」V2 化（对应 V2-STATUS-PLAN Tier2）。
 * 数据来源：useWatch → GET /api/v2/read/watch（后端只读聚合）。
 *
 * 三块内容：
 *  - 自选股盯盘：逐只主力资金流（真实优先 / 量价估算兜底），红涨绿跌。
 *  - 板块资金异动：行业资金流 TOP 净流入 / TOP 涨跌。
 *  - 资金流预警：基于主力净流入占比阈值（强 ≥+3% / 弱 ≤-3%），非价格。
 *
 * 红线：
 *  - 后端已诚实降级：资金流缺失→null，前端显示「—」，绝不补 0（避开 ?? 0 / || 0 / new Date()）。
 *  - 实时现价 / 涨跌幅未在只读端点聚合（Flask 上下文不可用 Streamlit 实时行情单例），
 *    页面如实标注；看实时价请用个股分时/行情端点或 v1 盯盘页。
 *  - 红涨绿跌（A 股交易屏语义）。
 */
// 仅供图表坐标 / 文本占位：非数→0，不编数据（避开诚实红线 ?? 0 / || 0 / new Date()）
function nz(v: unknown): number {
  return typeof v === 'number' && Number.isFinite(v) ? v : 0
}

function fmtYi(v: unknown): string {
  if (typeof v === 'number' && Number.isFinite(v)) {
    const sign = v > 0 ? '+' : ''
    return `${sign}${v.toFixed(2)} 亿`
  }
  return '—'
}
function fmtPct(v: unknown): string {
  if (typeof v === 'number' && Number.isFinite(v)) {
    const sign = v > 0 ? '+' : ''
    return `${sign}${v.toFixed(2)}%`
  }
  return '—'
}
function isNum(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v)
}
function fmtNum(v: unknown, digits = 2): string {
  return isNum(v) ? v.toFixed(digits) : '—'
}
function fmtSigned(v: unknown, digits = 2): string {
  if (isNum(v)) return `${v > 0 ? '+' : ''}${v.toFixed(digits)}`
  return '—'
}
function fmtVolume(v: unknown): string {
  if (!isNum(v)) return '—'
  if (Math.abs(v) >= 1e8) return `${(v / 1e8).toFixed(2)} 亿`
  if (Math.abs(v) >= 1e4) return `${(v / 1e4).toFixed(2)} 万`
  return String(Math.trunc(v))
}
function fmtAmount(v: unknown): string {
  if (!isNum(v)) return '—'
  if (Math.abs(v) >= 1e8) return `${(v / 1e8).toFixed(2)} 亿`
  if (Math.abs(v) >= 1e4) return `${(v / 1e4).toFixed(2)} 万`
  return v.toFixed(0)
}
function chgColor(v: unknown): string {
  if (typeof v === 'number' && Number.isFinite(v)) {
    return v > 0 ? DOM_COLOR.up : v < 0 ? DOM_COLOR.down : DOM_COLOR.ink2
  }
  return DOM_COLOR.ink2
}
function levelColor(level: unknown): string {
  if (level === '强') return DOM_COLOR.up
  if (level === '弱') return DOM_COLOR.down
  return DOM_COLOR.ink2
}
function sourceLabel(source: unknown): string {
  if (source === 'akshare') return '真实'
  if (source === 'estimate') return '估算'
  return '缺失'
}

// 板块异动内联条：宽度按 |净额| 相对最大值的比例。
function sectorBarWidth(net: unknown, maxAbs: number): number {
  const v = Math.abs(nz(net))
  if (maxAbs <= 0) return 0
  return Math.min(100, (v / maxAbs) * 100)
}

/** 资金方向档位的中文标签（键与 WATCH_FLOWS 同源，漏配 TS 直接报错）。 */
const FLOW_LABELS: Record<WatchFlow, string> = {
  all: '全部',
  in: '仅净流入',
  out: '仅净流出',
}

/**
 * 盯盘表筛选（T-1337，对齐 v1 14 页的「资金方向」+「只看预警」）：
 *  - 方向按主力净流入符号判定，取不到资金流的行**不参与方向筛选**（不当作 0 塞进某一侧）；
 *  - 只看预警只认「强/弱」两档——「中性」是未触发阈值，不能算预警。
 */
export function filterWatchItems(
  items: WatchlistItem[],
  flow: WatchFlow,
  onlyAlert: boolean,
  alertCodes: Set<string>,
): WatchlistItem[] {
  return items.filter((w) => {
    if (onlyAlert) {
      const code = w.code
      if (typeof code !== 'string' || !alertCodes.has(code)) return false
    }
    const net = w.fund?.main_net
    if (flow === 'in') return isNum(net) && net > 0
    if (flow === 'out') return isNum(net) && net < 0
    return true
  })
}

// 自动刷新要失效的查询键（模块级常量：引用稳定，定时器不会每次渲染重建）。
export function Watch({
  search,
  onSearchChange,
}: {
  /** 来自 validateSearch 的 ?flow=&alert=（T-1337）。 */
  search?: WatchRouteSearch
  /** 改筛选后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: WatchRouteSearch) => void
} = {}) {
  const q = useWatch()
  const d = q.data
  const watchlist = (d?.watchlist ?? []).filter((w): w is WatchlistItem => !!w)
  const sectorItems = (d?.sector_items ?? []).filter((s): s is SectorItem => !!s && !!s.name)
  const alerts = (d?.alerts ?? []).filter((a): a is WatchAlert => !!a)
  const unavailable = (d?.unavailable ?? []).filter((k): k is string => typeof k === 'string')
  const summary = d?.summary

  const [flow, setFlow] = useState<WatchFlow>(search?.flow ?? 'all')
  const [onlyAlert, setOnlyAlert] = useState<boolean>(search?.alert ?? false)

  // 预警只认强/弱两档（中性=未触发阈值，不算预警）。
  const alertCodes = new Set(
    alerts
      .filter((a) => a.level === '强' || a.level === '弱')
      .map((a) => a.code)
      .filter((c): c is string => typeof c === 'string'),
  )
  const fundRows = filterWatchItems(watchlist, flow, onlyAlert, alertCodes)
  const missingFund = watchlist.filter((w) => !isNum(w.fund?.main_net)).length

  const isEmpty = !!d && watchlist.length === 0 && sectorItems.length === 0

  const secMaxAbs = sectorItems.reduce((m, s) => Math.max(m, Math.abs(nz(s.net))), 0)
  const secTopNet = [...sectorItems].filter((s) => Number.isFinite(nz(s.net))).sort((a, b) => nz(b.net) - nz(a.net)).slice(0, 8)
  const secTopChg = [...sectorItems].filter((s) => Number.isFinite(nz(s.chg_pct))).sort((a, b) => nz(b.chg_pct) - nz(a.chg_pct)).slice(0, 8)

  // 实时行情涨跌榜：只收「现价有效」的行；涨跌幅缺失排末尾（不补 0）。
  function chgOf(w: WatchlistItem): number {
    return isNum(w.quote?.change_pct) ? w.quote.change_pct : Number.NEGATIVE_INFINITY
  }
  const quoteRows = watchlist
    .filter((w) => isNum(w.quote?.price))
    .slice()
    .sort((a, b) => chgOf(b) - chgOf(a))

  // 批量体检（B5 / v1 34 迁移）：复用 /stock/six-dim 单股端点，最多扫 20 只。
  // 仅用户点「开始体检」后才发请求，避免进页就 fan-out。
  const [scanning, setScanning] = useState(false)
  const scanCodes = watchlist
    .map((w) => w.code)
    .filter((c): c is string => !!c && /^\d{6}$/.test(c))
    .slice(0, 20)
  const sixQueries = useQueries({
    queries: scanCodes.map((code) => ({
      queryKey: ['read', 'six-dim', code],
      queryFn: () => getSixDim(code),
      enabled: scanning,
      staleTime: 5 * 60_000,
      retry: false,
    })),
  })
  const sixRows = scanCodes.map((code, i) => ({
    code,
    name: watchlist.find((w) => w.code === code)?.name,
    q: sixQueries[i],
  }))
  const sixLoading = scanning && sixQueries.some((x) => x.isLoading || x.isFetching)
  const sortedSix = [...sixRows].sort((a, b) => {
    const av = a.q.data?.overall
    const bv = b.q.data?.overall
    if (isNum(av) && isNum(bv)) return bv - av
    if (isNum(av)) return -1
    if (isNum(bv)) return 1
    return 0
  })

  return (
    <div className="watch">
      <SectionTitle as="h1">智能盯盘</SectionTitle>
      <div className="text-xs text-sf-ink-3">
        红涨绿跌；聚合自选股实时行情（现价 / 涨跌额 / 涨跌幅 / 振幅 / 成交量 / 成交额）、逐只主力资金流、
        板块资金异动与资金流阈值预警。行情为加载时点快照，非实时逐笔；缺失字段显示「—」，不补 0。非投资建议。
      </div>

      <AutoRefreshBar />

      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={isEmpty}
        emptyLabel="暂无盯盘数据"
        emptyHint="未查询到自选股与板块资金流（可能离线 / 接口受限 / 当前账号无自选股）；后端已诚实降级"
      >
        {d ? (
          <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
              <Stat label="盯盘数量" value={summary?.watch_count == null ? '—' : String(summary.watch_count)} sub="自选股只数" />
              <Stat label="有行情" value={summary?.with_quote == null ? '—' : String(summary.with_quote)} sub="已拿到实时报价" />
              <Stat label="有资金流" value={summary?.with_fund == null ? '—' : String(summary.with_fund)} sub="已拿到主力资金流" />
              <Stat label="强预警" value={summary?.strong_count == null ? '—' : String(summary.strong_count)} sub="主力净流入占比≥+3%" />
              <Stat label="弱预警" value={summary?.weak_count == null ? '—' : String(summary.weak_count)} sub="主力净流入占比≤-3%" />
            </div>

            {unavailable.length > 0 && (
              <div className="text-xs text-sf-ink-3 border-l-2 border-sf-line pl-3">
                以下情况本次发生（已诚实标注）：{unavailable.join('、')}
              </div>
            )}

            {/* 自选股实时涨跌榜（B2：/watch 已聚合逐只实时行情） */}
            <Card title="📈 自选股涨跌榜（实时快照）">
              {watchlist.length === 0 ? (
                <div className="text-xs text-sf-ink-3">
                  当前账号暂无自选股，添加后此处显示实时涨跌榜。
                </div>
              ) : quoteRows.length === 0 ? (
                <div className="text-xs rounded-tile border border-sf-warn px-3 py-2 text-sf-warn">
                  本次未取到自选股实时行情（接口受限 / 非交易时段），已如实标注，未编造价格。
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-body border-collapse">
                    <thead>
                      <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                        <th className="text-left py-1 pr-2 font-medium">名称</th>
                        <th className="text-left py-1 pr-2 font-medium">代码</th>
                        <th className="text-right py-1 pr-2 font-medium">现价</th>
                        <th className="text-right py-1 pr-2 font-medium">涨跌幅</th>
                        <th className="text-right py-1 pr-2 font-medium">涨跌额</th>
                        <th className="text-right py-1 pr-2 font-medium">振幅</th>
                        <th className="text-right py-1 pr-2 font-medium">成交量</th>
                        <th className="text-right py-1 pr-2 font-medium">成交额</th>
                        <th className="text-right py-1 pr-2 font-medium">数据日</th>
                      </tr>
                    </thead>
                    <tbody>
                      {quoteRows.map((w) => {
                        const q = w.quote
                        if (!q) return null
                        const code = w.code ?? '—'
                        return (
                          <tr key={`quote-${code}`} className="border-b border-sf-line/60 hover:bg-sf-surface-2">
                            <td className="py-1 pr-2">{w.name ?? '—'}</td>
                            <td className="py-1 pr-2 font-mono">{code}</td>
                            <td className="py-1 pr-2 text-right tabular-nums" style={{ color: chgColor(q.change_pct) }}>
                              {fmtNum(q.price)}
                            </td>
                            <td className="py-1 pr-2 text-right tabular-nums" style={{ color: chgColor(q.change_pct) }}>
                              {fmtPct(q.change_pct)}
                            </td>
                            <td className="py-1 pr-2 text-right tabular-nums" style={{ color: chgColor(q.change_amt) }}>
                              {fmtSigned(q.change_amt)}
                            </td>
                            <td className="py-1 pr-2 text-right tabular-nums">{fmtPct(q.amplitude)}</td>
                            <td className="py-1 pr-2 text-right tabular-nums">{fmtVolume(q.volume)}</td>
                            <td className="py-1 pr-2 text-right tabular-nums">{fmtAmount(q.amount)}</td>
                            <td className="py-1 pr-2 text-right text-sf-ink-3">{q.date ?? '—'}</td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
              <div className="mt-2 text-[11px] opacity-70">
                {`数据源：${d?.src_labels?.watchlist_quote ?? '个股实时行情'}；行情为加载时点快照，非实时逐笔。`}
                涨跌幅缺失的行不参与排序、也不补 0；红涨绿跌。
              </div>
            </Card>

            {/* 批量体检（v1 34 迁移）：复用 /stock/six-dim，最多 20 只 */}
            <Card title="🩺 批量体检（六维评分）">
              {watchlist.length === 0 ? (
                <div className="text-xs text-sf-ink-3">
                  当前账号暂无自选股，添加后可批量体检。
                </div>
              ) : scanCodes.length === 0 ? (
                <div className="text-xs text-sf-ink-3">
                  自选股代码不合法，暂无可体检标的。
                </div>
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-3">
                    <button
                      type="button"
                      disabled={sixLoading}
                      onClick={() => {
                        if (!scanning) setScanning(true)
                        else sixQueries.forEach((x) => { void x.refetch() })
                      }}
                      className="rounded-tile border border-sf-line px-3 py-1.5 text-label text-sf-ink-2 hover:border-sf-accent disabled:opacity-50"
                    >
                      {scanning ? (sixLoading ? '体检中…' : '重新体检') : '🩺 开始批量体检'}
                    </button>
                    <span className="text-[11px] text-sf-ink-3">
                      扫描前 {scanCodes.length} 只（最多 20）；复用 six-dim 端点
                    </span>
                  </div>
                  {!scanning ? (
                    <div className="mt-2 text-xs text-sf-ink-3">
                      点击开始后并行计算六维评分；缺失维如实标注，不补 0。
                    </div>
                  ) : (
                    <div className="mt-3 overflow-x-auto">
                      <table className="w-full text-body border-collapse">
                        <thead>
                          <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                            <th className="text-left py-1 pr-2 font-medium">名称</th>
                            <th className="text-left py-1 pr-2 font-medium">代码</th>
                            <th className="text-right py-1 pr-2 font-medium">综合分</th>
                            <th className="text-right py-1 pr-2 font-medium">覆盖</th>
                            <th className="text-left py-1 pr-2 font-medium">缺失维</th>
                            <th className="text-right py-1 pr-2 font-medium">数据日</th>
                          </tr>
                        </thead>
                        <tbody>
                          {sortedSix.map(({ code, name, q: sq }) => {
                            const data = sq.data
                            const missing = data?.missing ?? []
                            return (
                              <tr key={`six-${code}`} className="border-b border-sf-line/60 hover:bg-sf-surface-2">
                                <td className="py-1 pr-2">{name ?? '—'}</td>
                                <td className="py-1 pr-2 font-mono">{code}</td>
                                <td className="py-1 pr-2 text-right tabular-nums">
                                  {sq.isError ? '失败' : fmtNum(data?.overall)}
                                </td>
                                <td className="py-1 pr-2 text-right tabular-nums">
                                  {data ? `${data.coverage}/6` : '—'}
                                </td>
                                <td className="py-1 pr-2">
                                  {data ? (missing.length ? missing.map((k) => DIM_CN[k] ?? k).join('、') : '无') : '—'}
                                </td>
                                <td className="py-1 pr-2 text-right text-sf-ink-3">{data?.date ?? '—'}</td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
                  {scanning && (
                    <CsvExportButton
                      csv={buildSixDimCsv(
                        sixRows.map(({ code, name, q: sq }) => ({
                          code,
                          name,
                          data: sq.data,
                          failed: sq.isError,
                        })),
                      )}
                      filename="批量体检_六维评分.csv"
                      label="体检结果"
                      count={sixRows.length}
                    />
                  )}
                  <div className="mt-2 text-[11px] opacity-70">
                    口径：六维各 0–100；缺失维不计入综合分、也不补 0；数据日取 K 线权威日期，取不到显示「—」。
                  </div>
                </>
              )}
            </Card>

            {/* 自选股盯盘 */}
            <Card title="👁️ 自选股盯盘（逐只主力资金流）">
              {watchlist.length === 0 ? (
                <div className="text-xs text-sf-ink-3">
                  当前账号暂无自选股。可在页面底部「自选股（可写 · 按登录用户隔离）」面板添加（v2 已支持增删），添加后回到此处查看逐只资金流异动。
                </div>
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-2 mb-3">
                    <span className="text-label text-sf-ink-3">资金方向</span>
                    {WATCH_FLOWS.map((f) => (
                      <button
                        key={f}
                        type="button"
                        aria-pressed={flow === f}
                        onClick={() => {
                          setFlow(f)
                          onSearchChange?.(serializeWatchSearch(f, onlyAlert))
                        }}
                        className={`rounded-tile border px-3 py-1 text-label ${
                          flow === f
                            ? 'border-sf-accent text-sf-ink'
                            : 'border-sf-line text-sf-ink-3 hover:border-sf-accent'
                        }`}
                      >
                        {FLOW_LABELS[f]}
                      </button>
                    ))}
                    <button
                      type="button"
                      aria-pressed={onlyAlert}
                      onClick={() => {
                        const next = !onlyAlert
                        setOnlyAlert(next)
                        onSearchChange?.(serializeWatchSearch(flow, next))
                      }}
                      className={`ml-2 rounded-tile border px-3 py-1 text-label ${
                        onlyAlert
                          ? 'border-sf-accent text-sf-ink'
                          : 'border-sf-line text-sf-ink-3 hover:border-sf-accent'
                      }`}
                    >
                      只看预警（强/弱）
                    </button>
                    <span className="ml-auto text-label text-sf-ink-3">
                      筛选后 {fundRows.length} / 共 {watchlist.length} 只
                    </span>
                  </div>
                  {flow !== 'all' && missingFund > 0 && (
                    <p className="mb-2 text-label text-sf-ink-3">
                      另有 {missingFund} 只未取到主力资金流，不参与方向筛选（未当成 0）。
                    </p>
                  )}
                  {fundRows.length === 0 ? (
                    <div className="text-xs text-sf-ink-3">
                      当前筛选下没有自选股，换档位或取消筛选看看。
                    </div>
                  ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-body border-collapse">
                    <thead>
                      <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                        <th className="text-left py-1 pr-2 font-medium">代码</th>
                        <th className="text-left py-1 pr-2 font-medium">名称</th>
                        <th className="text-right py-1 pr-2 font-medium">主力净流入</th>
                        <th className="text-right py-1 pr-2 font-medium">主力占比</th>
                        <th className="text-right py-1 pr-2 font-medium">大单</th>
                        <th className="text-right py-1 pr-2 font-medium">超大单</th>
                        <th className="text-left py-1 pr-2 font-medium">来源</th>
                        <th className="text-left py-1 pr-2 font-medium">预警</th>
                      </tr>
                    </thead>
                    <tbody>
                      {fundRows.map((w) => {
                        const f = w.fund ?? {}
                        const code = w.code ?? '—'
                        return (
                          <tr key={code} className="border-b border-sf-line/60 hover:bg-sf-surface-2">
                            <td className="py-1 pr-2 font-mono">{code}</td>
                            <td className="py-1 pr-2">{w.name ?? '—'}</td>
                            <td className="py-1 pr-2 text-right tabular-nums" style={{ color: chgColor(f.main_net) }}>{fmtYi(f.main_net)}</td>
                            <td className="py-1 pr-2 text-right tabular-nums" style={{ color: chgColor(f.main_net_pct) }}>{fmtPct(f.main_net_pct)}</td>
                            <td className="py-1 pr-2 text-right tabular-nums">{fmtYi(f.big_net)}</td>
                            <td className="py-1 pr-2 text-right tabular-nums">{fmtYi(f.super_net)}</td>
                            <td className="py-1 pr-2">{sourceLabel(f.source)}</td>
                            <td className="py-1 pr-2">
                              {(() => {
                                const a = alerts.find((x) => (x.code ?? '') === code)
                                return a ? (
                                  <span
                                    className="inline-block rounded px-1.5 py-0.5 text-[11px]"
                                    style={{ color: levelColor(a.level), border: `1px solid ${levelColor(a.level)}` }}
                                  >
                                    {a.level}
                                  </span>
                                ) : (
                                  <span className="text-sf-ink-3">—</span>
                                )
                              })()}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
                  )}
                </>
              )}
              <div className="mt-2 text-[11px] opacity-70">
                金额单位：亿元（后端已折算）；「—」= 该字段缺失（来源不可用 / 非交易时段），不补 0；红涨绿跌。
              </div>
            </Card>

            {/* 板块资金异动 */}
            <Card title="🔥 板块资金异动（行业资金流 TOP）">
              {sectorItems.length === 0 ? (
                <div className="text-xs text-sf-ink-3">板块资金流本次未取到（离线 / 接口受限），已诚实标注，未编造板块列表。</div>
              ) : (
                <div className="grid md:grid-cols-2 gap-4">
                  <div>
                    <div className="text-xs font-semibold mb-2">💰 主力净流入 TOP8</div>
                    {secTopNet.map((s) => (
                      <div key={`n-${s.name}`} className="mb-1">
                        <div className="flex justify-between text-xs">
                          <span>{s.name ?? '—'}</span>
                          <span style={{ color: chgColor(s.net) }}>{fmtYi(s.net)}</span>
                        </div>
                        <div className="h-1.5 rounded bg-sf-line/40 overflow-hidden">
                          <div className="h-full" style={{ width: `${sectorBarWidth(s.net, secMaxAbs)}%`, background: chgColor(s.net) }} />
                        </div>
                      </div>
                    ))}
                  </div>
                  <div>
                    <div className="text-xs font-semibold mb-2">📈 涨跌幅 TOP8</div>
                    {secTopChg.map((s) => (
                      <div key={`c-${s.name}`} className="flex justify-between text-xs mb-1">
                        <span>{s.name ?? '—'}</span>
                        <span style={{ color: chgColor(s.chg_pct) }}>{fmtPct(s.chg_pct)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </Card>

            {/* 资金流预警 */}
            <Card title="🚨 资金流预警（主力净流入占比阈值）">
              {alerts.length === 0 ? (
                <div className="text-xs text-sf-ink-3">暂无预警（当前无自选股或资金流数据）。</div>
              ) : (
                <div className="space-y-1">
                  {alerts.map((a) => (
                    <div key={a.code ?? a.name ?? 'x'} className="flex items-center gap-2 text-xs">
                      <span
                        className="inline-block w-10 text-center rounded px-1 py-0.5 text-[11px]"
                        style={{ color: levelColor(a.level), border: `1px solid ${levelColor(a.level)}` }}
                      >
                        {a.level}
                      </span>
                      <span className="font-mono">{a.code ?? '—'}</span>
                      <span>{a.name ?? '—'}</span>
                      <span className="text-sf-ink-3">{a.reason ?? ''}</span>
                    </div>
                  ))}
                </div>
              )}
              <div className="mt-2 text-[11px] opacity-70">
                预警基于主力净流入占比：强 ≥ +3% / 弱 ≤ -3% / 其余中性；基于资金流而非价格。实时价变预警未在此聚合。
              </div>
            </Card>
          </div>
        ) : null}
      </QueryState>

      <div className="mt-8">
        <div className="text-xs text-sf-ink-3">
          {`⚠️ 说明：本页为自选股实时行情与资金流的快照监控，`}
          <LeadText>非预测模型，不构成投资建议</LeadText>
          {`；行情与资金流均为页面加载时点数据，盘中读数可能有延迟，缺失字段显示「—」，不补 0。`}
        </div>
      </div>

      {/* 主只读快照首次加载时不挂载写面板：避免 4 个额外 loading 占位淹没页面的加载态语义；
          加载完成（含 error / 空数据）后照常渲染，写能力不依赖只读快照是否有数据。 */}
      {q.isLoading ? null : (
        <div className="mt-8">
          <WatchWritePanels />
        </div>
      )}
    </div>
  )
}
