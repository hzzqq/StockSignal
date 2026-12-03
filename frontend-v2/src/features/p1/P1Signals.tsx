import type { P1TopItem } from '@/api/schemas/read'
import { useP1Signals } from '@/lib/queries'
import { QueryState } from '@/shared/ui/States'
import { Card } from '@/shared/ui/Card'

/**
 * 信号文件名 → 中文标题：signal_<模型>_h<窗口>[.json] → 「信号模型 X · 预测窗口 N 天」。
 * 解析不出（非该命名模式）时原样返回——诚实红线：不编造模型语义。
 */
export function signalFileTitle(name: string): string {
  const m = /^signal_(.+)_h(\d+)(?:\.json)?$/i.exec(name)
  return m ? `信号模型 ${m[1]} · 预测窗口 ${m[2]} 天` : name
}

/** 时间戳展示格式化：ISO 的 T 换成空格便于阅读；缺失显「—」，不改值本身。 */
export function fmtStamp(v?: string | null): string {
  if (!v) return '—'
  return String(v).replace('T', ' ')
}

function P1Table({ title, rows }: { title: string; rows?: P1TopItem[] }) {
  return (
    <div>
      <div className="text-xs text-sf-ink-2 mb-1">{title}</div>
      {rows && rows.length > 0 ? (
        <table className="w-full text-body">
          <thead>
            <tr className="text-label text-sf-ink-3 text-left">
              <th className="py-1">代码</th>
              <th className="py-1">名称</th>
              <th className="py-1">预测</th>
              <th className="py-1">排名</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={`${r.symbol}-${i}`} className="border-t border-sf-line hover:bg-sf-surface-2">
                <td>{r.symbol}</td>
                <td>{r.name ?? '—'}</td>
                <td>{r.pred != null ? r.pred.toFixed(4) : '—'}</td>
                <td>{r.rank != null ? r.rank.toFixed(3) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="text-xs text-sf-ink-3">无</div>
      )}
    </div>
  )
}

/** 55 P1 量化信号：列出 data/p1_signals/ 下各 signal_*.json 的多头/空头 TOP。 */
export function P1Signals() {
  const q = useP1Signals()
  const entries = q.data ? Object.entries(q.data) : []

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold">P1 量化信号</h2>
      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={entries.length === 0}
        emptyLabel="暂无 P1 信号文件"
        emptyHint="暂未生成本地量化信号文件（data/p1_signals/ 目录为空或未同步）"
        onRetry={() => q.refetch()}
        retrying={q.isRefetching}
      >
        <div className="space-y-4">
          {entries.map(([name, sig]) => (
            <Card key={name} title={signalFileTitle(name)}>
              <div className="text-xs text-sf-ink-3 mb-2">
                数据日 {fmtStamp(sig.latest_date)} · 生成时间 {fmtStamp(sig.generated_at)}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <P1Table title="多头 TOP" rows={sig.top_long} />
                <P1Table title="空头 TOP" rows={sig.top_short} />
              </div>
            </Card>
          ))}
        </div>
      </QueryState>
    </div>
  )
}
