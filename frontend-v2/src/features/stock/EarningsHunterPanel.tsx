import { useState } from 'react'
import {
  EARNINGS_PERIODS,
  EARNINGS_SIGNAL_ORDER,
  earningsPeriodLabel,
  type EarningsHunter,
  type EarningsPeriod,
  type EarningsSignal,
} from '@/api/schemas/earningsHunter'
import { useEarningsHunter } from '@/lib/queries/earnings'
import {
  HUNTER_DEFAULT_SIGNALS,
  HUNTER_SIGNALS_ALL,
  serializeFinancialHunterSearch,
  type FinancialHunterRouteSearch,
} from '@/lib/deeplink'
import { Card } from '@/shared/ui/Card'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { QueryState } from '@/shared/ui/States'
import { Select } from '@/shared/ui/Field'
import { fmtNum } from '@/lib/format'

/**
 * 77 财报猎手 · 业绩预告信号扫描面板（parity D，跨股筛选能力真承接）。
 *
 * 诚实红线：
 *  - available=false 时按 reason 原文透出（未到披露期 / 接口异常），不伪造预告行；
 *  - 信号级别是启发式文本映射（预增/扭亏→利好 等），不是预测；预增≠必涨，预告也可能被修正；
 *  - NaN 已由后端转 null，UI 显示「—」，绝不补 0。
 */
const SIGNAL_HINT: Record<EarningsSignal, string> = {
  利好: '预增 / 扭亏',
  偏多: '略增 / 续盈',
  中性: '持平 / 不明',
  偏空: '略减 / 续亏',
  利空: '预减 / 首亏',
}

const LABEL_CLS = 'block text-label text-sf-ink-3'
const INPUT_CLS =
  'mt-1 rounded-tile border border-sf-line bg-sf-surface px-2.5 py-1.5 text-body text-sf-ink outline-none focus:border-sf-accent'

export interface EarningsHunterPanelProps {
  /** 来自 validateSearch 的扫描参数（T-1350）；纯组件测试可不传。 */
  search?: FinancialHunterRouteSearch
  /** 点「扫描业绩预告」后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: FinancialHunterRouteSearch) => void
}

/** 深链 signals → 勾选集合：缺省=默认两档；all=空集（不按信号过滤）；其余按白名单顺序保留。 */
function initialSignals(raw?: string): EarningsSignal[] {
  if (raw === undefined) return [...HUNTER_DEFAULT_SIGNALS]
  if (raw === HUNTER_SIGNALS_ALL) return []
  const kept = new Set(raw.split(','))
  return EARNINGS_SIGNAL_ORDER.filter((s) => kept.has(s))
}

export function EarningsHunterPanel({ search, onSearchChange }: EarningsHunterPanelProps = {}) {
  // T-1321：默认期跟随「最近已披露报告期」，不再写死（写死会随时间越来越旧）。
  // 深链带 period 时以 URL 为准：分享的那次扫描就是这一期，不随日期漂移。
  const [period, setPeriod] = useState<EarningsPeriod>(search?.period ?? EARNINGS_PERIODS[0])
  const [minPct, setMinPct] = useState(search?.min_pct != null ? String(search.min_pct) : '0')
  const [signals, setSignals] = useState<EarningsSignal[]>(() => initialSignals(search?.signals))
  // scanned=1 表示「分享的那次扫描已经跑过」→ 打开即复现同一份结果；否则保持原行为不自动扫。
  const [enabled, setEnabled] = useState(search?.scanned === true)

  const parsedMinPct = Number(minPct)
  const minPctValid = minPct.trim() !== '' && Number.isFinite(parsedMinPct)
  const q = useEarningsHunter(
    { period, min_pct: minPctValid ? parsedMinPct : undefined, signals },
    enabled,
  )
  // 深链期可能已不在「最近 5 期」里（旧链接）：并进下拉，避免下拉空白让人以为参数丢了。
  const periodOptions = EARNINGS_PERIODS.includes(period)
    ? EARNINGS_PERIODS
    : [period, ...EARNINGS_PERIODS]

  /** 记录「这次扫描」：报告期必写（默认期随日期漂移，不写就复现不了原结果），
   *  幅度/信号只在偏离默认时写；扫描区不覆盖 code/report（从当前 URL 沿用）。 */
  const recordScan = () =>
    onSearchChange?.(
      serializeFinancialHunterSearch({
        ...search,
        period,
        min_pct: minPctValid ? parsedMinPct : undefined,
        signals: signals.length === 0 ? HUNTER_SIGNALS_ALL : signals.join(','),
        scanned: true,
      }),
    )

  return (
    <Card title="业绩预告信号扫描（跨股）">
      <div className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-3">
          <Select
            label="预告报告期"
            aria-label="业绩预告报告期"
            value={period}
            onChange={(e) => {
              setPeriod(e.target.value as EarningsPeriod)
              setEnabled(false)
            }}
          >
            {periodOptions.map((p) => (
              <option key={p} value={p}>
                {earningsPeriodLabel(p)}（{p}）
              </option>
            ))}
          </Select>
          <label className={LABEL_CLS}>
            最小业绩变动幅度（%，-200~200）
            <input
              aria-label="最小业绩变动幅度"
              type="number"
              min={-200}
              max={200}
              step={10}
              value={minPct}
              onChange={(e) => {
                // 与报告期/信号级别同语义：条件变更即失效旧结果，必须重新点扫描。
                // 不失效的话 queryKey 随输入逐字变化自动 fetch——用户敲 "-" 的中间态
                // 会以 min_pct=undefined（无下限过滤）发请求并把结果表闪换成未过滤数据。
                setEnabled(false)
                setMinPct(e.target.value)
              }}
              className={INPUT_CLS}
            />
          </label>
          <fieldset className={LABEL_CLS}>
            <legend>只看信号级别</legend>
            <div className="mt-1 flex flex-wrap gap-2">
              {EARNINGS_SIGNAL_ORDER.map((s) => (
                <label
                  key={s}
                  className="flex items-center gap-1 text-label text-sf-ink-2"
                  title={SIGNAL_HINT[s]}
                >
                  <input
                    type="checkbox"
                    aria-label={`信号级别 ${s}`}
                    checked={signals.includes(s)}
                    onChange={(e) => {
                      setEnabled(false)
                      setSignals((cur) =>
                        e.target.checked ? [...cur, s] : cur.filter((x) => x !== s),
                      )
                    }}
                  />
                  {s}
                </label>
              ))}
            </div>
          </fieldset>
        </div>

        {minPct.trim() !== '' && !minPctValid && (
          <p className="text-label text-sf-danger">变动幅度须为数字，未发起扫描</p>
        )}

        <button
          type="button"
          disabled={!minPctValid}
          onClick={() => {
            if (enabled) {
              // 已启用（条件未变再点 = 强制刷新）：refetch 用当前渲染闭包的 key，正确。
              q.refetch()
            } else {
              // 首次/条件变更后：false→true 自动 fetch，key 来自最新状态，
              // 避免在同一同步块 refetch 旧闭包 key（切期后首扫会以旧 period 发冗余请求）。
              setEnabled(true)
            }
            recordScan()
          }}
          className="rounded-tile border border-sf-line px-3 py-1.5 text-label text-sf-ink-2 hover:text-sf-accent disabled:opacity-50"
        >
          扫描业绩预告
        </button>

        {enabled && (
          <QueryState
            isLoading={q.isFetching && !q.data}
            isError={q.isError}
            error={q.error}
            isEmpty={!!q.data && !q.data.available}
            emptyLabel={q.data?.available === false ? '本期无可用预告数据' : undefined}
            emptyHint={q.data?.reason ?? undefined}
          >
            {q.data?.available && (
              <EarningsHunterBody
                key={`${period}-${minPct}-${signals.join(',')}`}
                data={q.data}
              />
            )}
          </QueryState>
        )}
      </div>
    </Card>
  )
}

function EarningsHunterBody({ data }: { data: EarningsHunter }) {
  const cols = data.rows.length > 0 ? Object.keys(data.rows[0]) : []
  return (
    <div className="space-y-3">
      <p className="text-label text-sf-ink-3">
        共 {data.n_scanned ?? '—'} 条预告，筛选命中 {data.n_total ?? '—'} 条
        {data.n_total != null && data.rows.length < data.n_total ? `（仅展示前 ${data.rows.length} 条）` : ''}。
        信号级别是启发式文本映射，不是预测；预增≠必涨，预告也可能被修正。
      </p>
      <div className="flex flex-wrap gap-2">
        {EARNINGS_SIGNAL_ORDER.map((s) => (
          <span
            key={s}
            className="rounded-tile border border-sf-line px-2 py-0.5 text-label text-sf-ink-2"
          >
            {s}：{data.signal_counts[s] != null ? data.signal_counts[s] : '—'}
          </span>
        ))}
      </div>
      {data.rows.length === 0 ? (
        <p className="text-xs text-sf-ink-3">筛选条件下无命中预告（不放宽条件重试请自行调整）。</p>
      ) : (
        /* 扫描结果默认折叠为一行摘要（命中数 + 各信号计数，全部真实统计自 signal_counts）；
           扫描统计与空态提示留在折叠卡外，不被藏匿。 */
        <CollapsibleCard
          title="扫描结果明细"
          summary={`命中 ${data.n_total ?? '—'} 条 · ${EARNINGS_SIGNAL_ORDER.map(
            (s) => `${s} ${data.signal_counts[s] != null ? data.signal_counts[s] : '—'}`,
          ).join(' · ')}`}
          defaultOpen={false}
        >
          <div className="overflow-x-auto">
            <table className="w-full text-body border-collapse">
              <caption className="sr-only">业绩预告扫描结果，列名来自东财原始响应</caption>
              <thead>
                <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                  {cols.map((c) => (
                    <th key={c} scope="col" className="text-left py-2 pr-3 font-normal">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="text-sf-ink-2">
                {data.rows.map((r, i) => (
                  <tr key={i} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                    {cols.map((c) => (
                      <td key={c} className="py-1.5 pr-3 tabular-nums">
                        {fmtNum(r[c])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CollapsibleCard>
      )}
    </div>
  )
}
