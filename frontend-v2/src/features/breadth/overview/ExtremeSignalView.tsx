import type { MarketTemperature } from '@/api/schemas/read'
import { fmtNum } from '@/lib/format'

/** 极端区信号（sentiment_edge）：触发=红色告警卡 + hits 表；未触发=statement；不可得=reason。 */
export function ExtremeSignalView({ s }: { s: MarketTemperature['extreme_signal'] }) {
  if (!s.available) {
    return <div className="text-body text-sf-ink-3">{s.reason ?? '极端区信号不可得'}</div>
  }
  const hit = s.hits?.[0]

  return (
    <div>
      {s.triggered ? (
        <div
          role="alert"
          className="rounded-tile border border-sf-danger bg-sf-danger-soft px-3 py-2 text-body text-sf-danger"
        >
          {s.statement}
        </div>
      ) : (
        <div className="text-body text-sf-ink-2">{s.statement}</div>
      )}

      {s.triggered && s.hits && s.hits.length > 0 && (
        <table className="w-full text-body text-sf-ink mt-3">
          <caption className="sr-only">极端区触发指标明细</caption>
          <thead>
            <tr className="text-label text-sf-ink-3 border-b border-sf-line">
              <th className="text-left py-1.5 pr-3">指标</th>
              <th className="text-right py-1.5 pr-3">当前值</th>
              <th className="text-right py-1.5 pr-3">阈值</th>
              <th className="text-right py-1.5 pr-3">后市上涨概率</th>
              <th className="text-right py-1.5">z 值</th>
            </tr>
          </thead>
          <tbody>
            {s.hits.map((h) => (
              <tr key={h.key} className="border-b border-sf-line/60 hover:bg-sf-surface-2">
                <td className="py-1.5 pr-3">{h.name}</td>
                <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(h.value)}</td>
                <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(h.threshold)}</td>
                {/* prob 是 0-1 分数（statement 里为百分数口径），此处统一转百分比显示；缺失显「—」。 */}
                <td className="py-1.5 pr-3 text-right tabular-nums">
                  {h.prob == null || !Number.isFinite(h.prob) ? '—' : `${(h.prob * 100).toFixed(1)}%`}
                </td>
                <td className="py-1.5 text-right tabular-nums">{fmtNum(h.z)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {s.triggered && hit && (
        <div className="text-label text-sf-ink-3 mt-2">
          样本 {fmtNum(hit.n)} 天 · 边际 {fmtNum(s.edge_pp)} pp
        </div>
      )}

      <p className="text-label text-sf-ink-3 mt-2">统计概率，非确定性预测</p>
    </div>
  )
}
