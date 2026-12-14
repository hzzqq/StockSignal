import { useBacktestRuns } from '@/lib/queries'
import { Button } from '@/shared/ui/Button'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { QueryState } from '@/shared/ui/States'
import { formatCostCell } from './costCell'

/**
 * 回测历史运行记录（v1 30 页的「run ID 持久化」能力，v2 此前缺失）。
 *
 * T-1324 让 v2 的 /read/backtest 也写注册表，但页面读不到 → 用户跑完回测
 * 找不到自己那次。这里补上：与运维页共用同一份记录，只展示与本页相关的列。
 *
 * 诚实红线：
 *  - 旧记录没有成本字段 → 显示「未记录（旧版本）」，不补当前默认值；
 *  - 负收益如实保留并着色（A 股红涨绿跌），不取绝对值；
 *  - 缺失指标显示「—」，绝不显示 0。
 */
const STRATEGY_LABELS: Record<string, string> = {
  multi_factor: '多因子',
  ma_cross: '均线交叉',
  event_driven: '事件驱动',
  dual_trend: '双趋势共振',
}

function str(v: unknown): string | undefined {
  return typeof v === 'string' && v !== '' ? v : undefined
}

function fmtPct(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? `${v.toFixed(2)}%` : '—'
}

function pnlColor(v: unknown): string {
  if (typeof v !== 'number' || !Number.isFinite(v)) return 'var(--color-sf-ink-2)'
  return v > 0 ? 'var(--ss-up-ink)' : v < 0 ? 'var(--ss-down-ink)' : 'var(--color-sf-ink-2)'
}

export function BacktestRunHistory() {
  const q = useBacktestRuns()
  const rows = q.data?.runs ?? []
  // 默认折叠：历史是回测的补充信息，不该把主结果区挤下去；折叠态也避免页面出现第二张表。
  const summary = rows.length
    ? `共 ${rows.length} 次 · 最近 ${rows[0]?.created_at ?? '—'}`
    : '还没有记录'

  return (
    <CollapsibleCard title="历史运行记录" summary={summary} defaultOpen={false}>
      <QueryState
        isLoading={q.isFetching && !q.data}
        isError={q.isError}
        error={q.error}
        isEmpty={!!q.data && rows.length === 0}
        emptyLabel="还没有历史运行记录"
        emptyHint="跑一次上面的回测，这里会留下时间、标的、策略和成本口径；刷新页面或切到别的页面都不会丢。"
        onRetry={() => q.refetch()}
        retrying={q.isFetching}
        loadingLabel="正在读取运行记录…"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-body border-collapse">
            <caption className="sr-only">
              回测历史运行记录，含运行时间、标的、策略、状态、成本口径、总收益与最大回撤
            </caption>
            <thead>
              <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                <th scope="col" className="text-left py-2 pr-3 font-normal">运行时间</th>
                <th scope="col" className="text-left py-2 pr-3 font-normal">标的</th>
                <th scope="col" className="text-left py-2 pr-3 font-normal">策略</th>
                <th scope="col" className="text-left py-2 pr-3 font-normal">状态</th>
                <th scope="col" className="text-left py-2 pr-3 font-normal">成本口径</th>
                <th scope="col" className="text-right py-2 pr-3 font-normal">总收益</th>
                <th scope="col" className="text-right py-2 font-normal">最大回撤</th>
              </tr>
            </thead>
            <tbody className="text-sf-ink-2">
              {rows.map((r) => {
                const p = r.params ?? {}
                const s = r.summary
                const ticker = str(s?.ticker) ?? str(p['ticker'])
                const strategy = str(s?.strategy) ?? str(p['strategy'])
                return (
                  <tr key={r.run_id} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                    <td className="py-1.5 pr-3 tabular-nums" title={r.run_id}>
                      {r.created_at ?? '—'}
                    </td>
                    <td className="py-1.5 pr-3 tabular-nums">{ticker ?? '—'}</td>
                    <td className="py-1.5 pr-3">
                      {strategy ? (STRATEGY_LABELS[strategy] ?? strategy) : '—'}
                    </td>
                    <td className="py-1.5 pr-3">{r.status ?? '—'}</td>
                    <td className="py-1.5 pr-3 text-label text-sf-ink-3">{formatCostCell(p)}</td>
                    <td
                      className="py-1.5 pr-3 text-right tabular-nums"
                      style={{ color: pnlColor(s?.total_return_pct) }}
                    >
                      {fmtPct(s?.total_return_pct)}
                    </td>
                    <td className="py-1.5 text-right tabular-nums" style={{ color: pnlColor(s?.max_drawdown_pct) }}>
                      {fmtPct(s?.max_drawdown_pct)}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <div className="mt-2 flex items-start gap-3">
          <p className="text-label text-sf-ink-3">
            成本口径 = 本次实际扣减的佣金 / 滑点 / 印花税（印花税仅卖出）。标「未记录（旧版本）」的是
            费率落盘之前的记录，不能与现行口径直接横向比较——同样标的与区间下，收益差异很可能来自费率，
            不是策略变好或变坏。负收益如实保留。
          </p>
          <Button
            variant="secondary"
            size="sm"
            className="ml-auto shrink-0"
            onClick={() => q.refetch()}
            disabled={q.isFetching}
          >
            {q.isFetching ? '刷新中…' : '刷新记录'}
          </Button>
        </div>
      </QueryState>
    </CollapsibleCard>
  )
}
