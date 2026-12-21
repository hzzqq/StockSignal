import { useMemo, useState } from 'react'
import type { ScreenerRunResult } from '@/api/schemas/read'
import {
  useRunSmartScreener,
  useSectorList,
} from '@/lib/queries/smartScreener'
import {
  SMART_SCREENER_ADV_DEFAULTS,
  SMART_SCREENER_DEFAULT_STRATEGIES,
  SMART_SCREENER_LIMIT_DEFAULT,
  SMART_SCREENER_STRATEGIES,
  SMART_SCREENER_TOP_N_DEFAULT,
  parseSmartScreenerAdv,
  serializeSmartScreenerSearch,
  type SmartScreenerMode,
  type SmartScreenerRouteSearch,
  type SmartScreenerSource,
  type SmartScreenerStrategy,
} from '@/lib/deeplink'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'

/**
 * 32 智能选股（v1 → v2 迁移，2026-12-06）。
 *
 * 移植 12 种策略（ROE/MACD/高股息/低估值/成长/长期低位/放量/趋势/形态/
 * 布林带下轨/筹码集中/现金流质量），支持单策略与 AND/OR/SCORE 组合。
 * 股票池三选一：我的自选 / 指定板块 / 全市场前 N。
 * 结果渲染前由后端统一过二道闸；高危标的进 gated.kicked，不进入结果。
 */

const STRATEGY_META: Record<
  SmartScreenerStrategy,
  { label: string; desc: string; tech: boolean }
> = {
  roe: { label: 'ROE盈利能力', desc: '净资产收益率≥阈值且 ROA 健康、毛利率高、负债率低', tech: false },
  macd: { label: 'MACD底背离', desc: '周线下跌 + MACD 底背离 + 放量反转', tech: true },
  dividend: { label: '高股息', desc: '高股息率 + 连续分红 + ROE 支撑', tech: false },
  valuation: { label: '低估值', desc: '低 PE/PB/PEG + 行业折价 + 高 ROE', tech: false },
  growth: { label: '费雪成长股', desc: '营收/利润高增 + 高毛利 + 连续环比增长', tech: false },
  low_position: { label: '长期低位', desc: '价格历史低位 + RSI 超卖', tech: true },
  volume_surge: { label: '近期放量', desc: '异常放量 + RSI 不高 + 底部反弹', tech: true },
  trend: { label: '趋势分析', desc: '均线多头 + 线性趋势强 + ADX 高', tech: true },
  pattern: { label: 'K线形态', desc: '金叉/吞没/早晨之星/双底/头肩底等', tech: true },
  bollinger: { label: '布林带下轨', desc: '触及布林带下轨 + RSI 超卖', tech: true },
  shareholder_concentration: { label: '筹码集中', desc: '股东户数连续减少 + ROE 支撑', tech: false },
  cashflow_quality: { label: '现金流质量', desc: '经营现金流持续高于净利润', tech: false },
}

/** 顺序与白名单同源（deeplink 的 SMART_SCREENER_STRATEGIES）：
 *  后端新增策略而这里没补 → tsc 直接红，深链白名单不会静默漏掉一个策略。 */
const STRATEGIES = SMART_SCREENER_STRATEGIES.map((key) => ({ key, ...STRATEGY_META[key] }))

type Source = SmartScreenerSource

function cell(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (Array.isArray(v)) return v.map((x) => String(x)).join('、')
  if (typeof v === 'number') return Number.isFinite(v) ? String(Math.round(v * 100) / 100) : '—'
  if (typeof v === 'object') return '—'
  return String(v)
}

export interface SmartScreenerProps {
  /** 来自 validateSearch 的运行配置（T-1348）；全 optional，纯组件测试可直接传字面量。 */
  search?: SmartScreenerRouteSearch
  /** 点「开始选股」后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: SmartScreenerRouteSearch) => void
}

/** 深链 → 表单初值。resolve 阶段已丢掉非法值，这里只补默认。
 *  策略顺序按白名单重排，保证同一集合在 URL 里只有一种写法。 */
function initialSelected(search?: SmartScreenerRouteSearch): string[] {
  if (!search?.st) return [...SMART_SCREENER_DEFAULT_STRATEGIES]
  const kept = new Set(search.st.split(','))
  const out = SMART_SCREENER_STRATEGIES.filter((k) => kept.has(k))
  return out.length > 0 ? [...out] : [...SMART_SCREENER_DEFAULT_STRATEGIES]
}

export function SmartScreener({ search, onSearchChange }: SmartScreenerProps = {}) {
  // 深链只回填表单、**不自动复跑**：全市场 + 基本面策略一次可跑几分钟，
  // 打开分享链接就扫全市场会把用户机器和后端一起拖住，由用户自己点按钮。
  const [source, setSource] = useState<Source>(search?.src ?? 'watchlist')
  const [sector, setSector] = useState(search?.sector ?? '')
  const [limit, setLimit] = useState(search?.limit ?? SMART_SCREENER_LIMIT_DEFAULT)
  const [selected, setSelected] = useState<string[]>(() => initialSelected(search))
  const [mode, setMode] = useState<SmartScreenerMode>(search?.mode ?? 'and')
  const [topN, setTopN] = useState(search?.top ?? SMART_SCREENER_TOP_N_DEFAULT)
  const [workers, setWorkers] = useState(4)
  // 阈值也是「那次运行」的一部分：深链给的偏离默认值要如实回填，否则同一链接跑出不同结果。
  const [adv, setAdv] = useState<Record<string, number>>(() => ({
    ...SMART_SCREENER_ADV_DEFAULTS,
    ...parseSmartScreenerAdv(search?.adv),
  }))
  const fromLink = search !== undefined && Object.keys(search).length > 0

  const sectors = useSectorList(source === 'sector')
  const run = useRunSmartScreener()

  const hasFund = selected.some((k) => !STRATEGIES.find((s) => s.key === k)?.tech)
  const toggle = (key: string) =>
    setSelected((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]))

  const params = useMemo(() => {
    const out: Record<string, number> = {}
    for (const key of selected) {
      for (const [pk, pv] of Object.entries(adv)) {
        if (pk.startsWith(`${key}.`)) out[pk] = pv
      }
    }
    return out
  }, [selected, adv])

  const submit = () => {
    const body = {
      source,
      strategies: selected,
      mode,
      top_n: topN,
      workers,
      ...(source === 'sector' ? { sector: sector.trim() } : {}),
      ...(source === 'market' ? { limit } : {}),
      params,
    }
    run.mutate(body)
    // 只把「已运行」的配置写进地址栏（草稿改动不触发导航，与 30 回测同口径）。
    onSearchChange?.(
      serializeSmartScreenerSearch({ source, sector, limit, strategies: selected, mode, topN, adv }),
    )
  }

  const disabled =
    selected.length === 0 || (source === 'sector' && !sector.trim())

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">智能选股 · 策略库</h1>
        <span className="text-label text-sf-ink-3">
          数据源 /screener-run（12 策略 · AND/OR/SCORE · 二道闸排雷）
        </span>
      </div>
      <p className="text-label text-sf-ink-3">
        结果仅供参考，非投资建议。技术面策略可全市场扫描；含基本面策略时建议用自选/板块小池。
      </p>

      {fromLink && (
        <div className="rounded-tile bg-sf-surface-2 px-3 py-2 text-label text-sf-ink-3">
          已从分享链接恢复上次运行的配置（来源池 / 策略 / 组合方式 / 取前 N / 阈值）。
          本页不自动复跑：全市场 + 基本面策略一次可能跑几分钟，确认配置后点「开始选股」。
        </div>
      )}

      <Card title="股票池来源">
        <div className="flex flex-wrap items-center gap-3 text-label text-sf-ink-2">
          {([
            ['watchlist', '我的自选股'],
            ['sector', '指定板块'],
            ['market', '全市场前 N 只'],
          ] as Array<[Source, string]>).map(([k, label]) => (
            <label key={k} className="flex items-center gap-1">
              <input type="radio" name="source" checked={source === k} onChange={() => setSource(k)} />
              {label}
            </label>
          ))}
        </div>
        {source === 'sector' && (
          <div className="mt-3">
            {sectors.data?.available ? (
              <select
                value={sector}
                onChange={(e) => setSector(e.target.value)}
                className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
              >
                <option value="">选择板块</option>
                {sectors.data.names.map((n) => (
                  <option key={n} value={n}>{n}</option>
                ))}
              </select>
            ) : (
              <>
                <input
                  value={sector}
                  onChange={(e) => setSector(e.target.value)}
                  placeholder="板块名（板块列表不可用时可手输）"
                  className="w-64 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
                />
                {sectors.data?.reason && (
                  <div className="mt-1 text-label text-sf-ink-3">{sectors.data.reason}</div>
                )}
              </>
            )}
          </div>
        )}
        {source === 'market' && (
          <label className="mt-3 flex items-center gap-2 text-label text-sf-ink-2">
            扫描前 N 只
            <input
              type="number"
              min={20}
              max={1500}
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
              className="w-32 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
            <span className="text-sf-ink-3">本地库顺序，非市值排序</span>
          </label>
        )}
      </Card>

      <Card title="选股策略">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
          {STRATEGIES.map((s) => (
            <label key={s.key} className="flex items-center gap-2 text-body text-sf-ink-2" title={s.desc}>
              <input
                type="checkbox"
                checked={selected.includes(s.key)}
                onChange={() => toggle(s.key)}
              />
              {s.label}
              <span className="text-label text-sf-ink-3">{s.tech ? '技术' : '基本面'}</span>
            </label>
          ))}
        </div>
        {hasFund && source === 'market' && (
          <div className="mt-2 text-label text-sf-warn">
            含基本面策略 + 全市场扫描可能耗时数分钟，建议改用自选/板块小池。
          </div>
        )}
      </Card>

      <Card title="组合与参数">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <label className="text-label text-sf-ink-3">
            多策略组合
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as typeof mode)}
              disabled={selected.length < 2}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
            >
              <option value="and">AND（交集）</option>
              <option value="or">OR（并集）</option>
              <option value="score">SCORE（综合评分）</option>
            </select>
          </label>
          <label className="text-label text-sf-ink-3">
            最终保留前 N 只（0=不限）
            <input
              type="number"
              min={0}
              max={500}
              value={topN}
              onChange={(e) => setTopN(Number(e.target.value))}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
          </label>
          <label className="text-label text-sf-ink-3">
            并发线程数
            <input
              type="number"
              min={1}
              max={8}
              value={workers}
              onChange={(e) => setWorkers(Number(e.target.value))}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
          </label>
        </div>
        <details className="mt-3">
          <summary className="cursor-pointer text-label text-sf-ink-2">高级阈值（可选）</summary>
          <div className="mt-2 grid grid-cols-1 md:grid-cols-3 gap-3">
            {[
              ['roe.roe_threshold', 'ROE 下限(%)', 'roe'],
              ['dividend.min_dv_ratio', '股息率下限(%)', 'dividend'],
              ['valuation.max_pe', 'PE 上限', 'valuation'],
              ['valuation.max_pb', 'PB 上限', 'valuation'],
              ['growth.min_revenue_growth', '营收增速下限(%)', 'growth'],
              ['growth.min_profit_growth', '利润增速下限(%)', 'growth'],
              ['low_position.low_position_pct', '底部分位上限(%)', 'low_position'],
              ['volume_surge.volume_surge_ratio', '放量倍数下限', 'volume_surge'],
              ['trend.adx_min', 'ADX 下限', 'trend'],
            ].map(([key, label, strategy]) =>
              selected.includes(strategy) ? (
                <label key={key} className="text-label text-sf-ink-3">
                  {label}
                  <input
                    type="number"
                    value={adv[key]}
                    onChange={(e) => setAdv({ ...adv, [key]: Number(e.target.value) })}
                    className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
                  />
                </label>
              ) : null,
            )}
          </div>
        </details>
        <div className="mt-3 flex items-center gap-3">
          <button
            type="button"
            onClick={submit}
            disabled={disabled || run.isPending}
            className="rounded-tile border border-sf-accent bg-sf-surface-2 px-4 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50"
          >
            {run.isPending ? '选股中…（含基本面策略可能较慢）' : '开始选股'}
          </button>
          {selected.length === 0 && <span className="text-label text-sf-warn">请至少勾选 1 个策略。</span>}
        </div>
        {run.error && (
          <div role="alert" className="mt-2 text-body text-sf-warn">运行失败：{run.error.message}</div>
        )}
      </Card>

      {run.data && <ScreenerResult data={run.data} />}
    </div>
  )
}

function ScreenerResult({ data }: { data: ScreenerRunResult }) {
  const [csvUrl, setCsvUrl] = useState<string | null>(null)
  const meta = (data.metadata ?? {}) as Record<string, unknown>
  const labels = (meta.strategy_labels ?? {}) as Record<string, string>

  const columns = useMemo(() => {
    const first = data.results[0]
    if (!first) return [] as string[]
    if (!Array.isArray(first.strategies_hit)) {
      return Object.keys(first).filter((k) => !['strategy', 'scores'].includes(k))
    }
    const cols = ['code', 'name', 'industry', 'strategies_hit', 'score']
    const scores = (first.scores as Record<string, unknown>) ?? {}
    for (const k of Object.keys(scores)) cols.push(`score:${k}`)
    return cols
  }, [data.results])

  const header = (col: string) => {
    if (col === 'code') return '代码'
    if (col === 'name') return '名称'
    if (col === 'industry') return '行业'
    if (col === 'strategies_hit') return '命中策略'
    if (col === 'score') return '综合评分'
    if (col.startsWith('score:')) return labels[col.slice(6)] ?? col.slice(6)
    return col
  }

  const value = (row: Record<string, unknown>, col: string): string => {
    if (col === 'strategies_hit') {
      const hits = row.strategies_hit
      if (Array.isArray(hits)) return hits.map((k) => labels[String(k)] ?? String(k)).join('、')
      return cell(hits)
    }
    if (col.startsWith('score:')) {
      const scores = (row.scores as Record<string, unknown>) ?? {}
      return cell(scores[col.slice(6)])
    }
    return cell(row[col])
  }

  const downloadCsv = () => {
    const lines = [columns.map(header).join(',')]
    for (const row of data.results) {
      lines.push(columns.map((c) => {
        const v = value(row, c)
        return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v
      }).join(','))
    }
    const blob = new Blob([`\uFEFF${lines.join('\n')}`], { type: 'text/csv;charset=utf-8' })
    if (csvUrl) URL.revokeObjectURL(csvUrl)
    const url = URL.createObjectURL(blob)
    setCsvUrl(url)
    const a = document.createElement('a')
    a.href = url
    a.download = '智能选股_result.csv'
    document.body.appendChild(a)
    a.click()
    a.remove()
  }

  const gated = data.gated as Record<string, unknown> | null
  const kicked = Array.isArray(gated?.kicked) ? (gated!.kicked as Array<Record<string, unknown>>) : []

  if (!data.success) {
    return (
      <div role="alert" className="rounded-tile border border-sf-line bg-sf-surface px-4 py-3 text-body text-sf-warn">
        {data.message || '选股失败'}
      </div>
    )
  }

  if (data.count === 0) {
    const per = (meta.per_strategy_counts ?? {}) as Record<string, number>
    const detail = Object.entries(per).map(([k, v]) => `${labels[k] ?? k} 命中 ${v} 只`).join('；')
    return (
      <Card title="选股结果">
        <div className="text-body text-sf-ink-2">未命中任何标的。{detail}</div>
        <div className="mt-1 text-label text-sf-ink-3">可放宽阈值、减少策略数量，或检查网络/股票池。</div>
      </Card>
    )
  }

  return (
    <div className="flow">
      <Card title={`选股结果（${data.count} 只）`}>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-3">
          <Stat label="命中数" value={data.count} />
          <Stat label="扫描池" value={cell(meta.total_stocks)} />
          <Stat label="耗时" value={meta.execution_time != null ? `${cell(meta.execution_time)}s` : '—'} />
          <Stat label="二道闸拦截" value={kicked.length} />
        </div>
        <div className="overflow-auto max-h-96 rounded-tile border border-sf-line">
          <table className="w-full text-label">
            <thead className="bg-sf-surface-2 text-sf-ink-3">
              <tr>
                {columns.map((c) => (
                  <th key={c} className="whitespace-nowrap px-2 py-1.5 text-left font-normal">{header(c)}</th>
                ))}
              </tr>
            </thead>
            <tbody className="text-sf-ink-2 tabular-nums">
              {data.results.map((row, i) => (
                <tr key={`${cell(row.code)}-${i}`} className="border-t border-sf-line">
                  {columns.map((c) => (
                    <td key={c} className="whitespace-nowrap px-2 py-1">{value(row, c)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <button
          type="button"
          onClick={downloadCsv}
          className="mt-3 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink hover:border-sf-accent"
        >
          导出结果 CSV
        </button>
      </Card>

      {kicked.length > 0 && (
        <Card title={`二道闸已拦截 ${kicked.length} 只高危标的（不进入结果）`}>
          <ul className="space-y-1 text-label text-sf-ink-2">
            {kicked.map((k, i) => (
              <li key={i}>
                {cell(k.name)}（{cell(k.code)}）：{cell(k.reasons)}
              </li>
            ))}
          </ul>
        </Card>
      )}
      <div className="text-label text-sf-ink-3">{data.message}</div>
    </div>
  )
}
