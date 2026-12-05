import { useMemo, useState } from 'react'
import type { CompositeResult } from '../scoreTask'

/**
 * 20/24 深度分析 · 新闻情绪明细（2026-12-05 补）。
 *
 * 数据源：analysis 异步任务 result 的 news_rows[{date,title,sentiment,score}] 与
 * pos_pct/neg_pct（`modules.analysis_engine._sentiment_counts`，最多 12 条）。
 * 情绪为词典/SnowNLP 启发式结果，仅供参考、未经因果验证，页面如实标注。
 *
 * 诚实红线：pos_pct/neg_pct 缺失 → 不画分布条（不把缺失当 0）；新闻为空 → 显式空态。
 * 中性占比 = 100 - 正面 - 负面，仅在两端都有值时展示（与 v1 同口径）。
 */
const PAGE = 10

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

function sentimentColor(label: string | null | undefined): string {
  if (label === '正面') return 'var(--color-doc-up)'
  if (label === '负面') return 'var(--color-doc-down)'
  return 'var(--color-sf-ink-3)'
}

const SENTIMENT_STYLE: Record<string, { color: string; borderColor: string }> = {
  正面: { color: 'var(--color-doc-up)', borderColor: 'var(--color-doc-up)' },
  负面: { color: 'var(--color-doc-down)', borderColor: 'var(--color-doc-down)' },
  中性: { color: 'var(--color-sf-ink-3)', borderColor: 'var(--color-sf-line)' },
}

export function NewsSentiment({ result }: { result: CompositeResult }) {
  const rows = result.news_rows ?? []
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(PAGE)

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return rows
    return rows.filter((r) => String(r.title ?? '').toLowerCase().includes(q))
  }, [rows, query])
  const shown = filtered.slice(0, limit)

  const pos = num(result.pos_pct)
  const neg = num(result.neg_pct)
  const neu = pos !== null && neg !== null ? Math.max(0, 100 - pos - neg) : null
  const verdict = result.verdict || '持有'

  const negTitles = rows
    .filter((r) => r.sentiment === '负面')
    .slice(0, 2)
    .map((r) => String(r.title ?? '—'))
  const posTitles = rows
    .filter((r) => r.sentiment === '正面')
    .slice(0, 2)
    .map((r) => String(r.title ?? '—'))
  const stop = num(result.stop_price)
  const target = num(result.target_price)

  return (
    <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-body font-semibold text-sf-ink">📰 情报面 · 新闻情绪明细</h4>
        <span className="text-label text-sf-ink-3">{`近 ${rows.length} 条`}</span>
      </div>

      {pos === null || neg === null || neu === null ? (
        <p role="status" className="text-label text-sf-ink-3">
          新闻情绪占比未返回，不绘制分布条（不把缺失当 0）。
        </p>
      ) : (
        <div>
          <div className="mb-1 flex flex-wrap items-center gap-3 text-label">
            <span style={{ color: 'var(--color-doc-up)' }}>{`正面 ${pos.toFixed(0)}%`}</span>
            <span className="text-sf-ink-3">{`中性 ${neu.toFixed(0)}%`}</span>
            <span style={{ color: 'var(--color-doc-down)' }}>{`负面 ${neg.toFixed(0)}%`}</span>
          </div>
          <div className="flex h-2 overflow-hidden rounded-full bg-sf-line">
            <div style={{ width: `${pos}%`, background: 'var(--color-doc-up)' }} />
            <div style={{ width: `${neu}%`, background: 'var(--color-sf-ink-3)' }} />
            <div style={{ width: `${neg}%`, background: 'var(--color-doc-down)' }} />
          </div>
        </div>
      )}

      {rows.length === 0 ? (
        <div role="status" className="mt-3 text-body text-sf-ink-2">
          暂无新闻数据（网络不可用或该标的无公开新闻），未做任何填充。
        </div>
      ) : (
        <div className="mt-3">
          <label className="flex flex-wrap items-center gap-2 text-label text-sf-ink-3">
            搜索相关新闻
            <input
              type="text"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                setLimit(PAGE)
              }}
              placeholder="输入关键词筛选标题（仅前端过滤）"
              className="rounded-tile border border-sf-line bg-sf-surface px-2 py-1 text-label text-sf-ink"
            />
          </label>
          <div className="mt-1 text-label text-sf-ink-3">
            {`共 ${rows.length} 条${query.trim() ? `，筛选命中 ${filtered.length} 条` : ''}，当前显示前 ${shown.length} 条`}
          </div>

          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-body border-collapse">
              <caption className="sr-only">个股相关新闻标题与启发式情绪标签</caption>
              <thead>
                <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                  <th scope="col" className="text-left py-2 pr-3 font-normal">新闻标题</th>
                  <th scope="col" className="text-left py-2 pr-3 font-normal">情绪</th>
                </tr>
              </thead>
              <tbody className="text-sf-ink-2">
                {shown.map((r, i) => {
                  const label = r.sentiment ?? '中性'
                  return (
                    <tr key={`${r.title ?? 'news'}-${i}`} className="border-b border-sf-line last:border-0">
                      <td className="py-1.5 pr-3">{r.title ?? '—'}</td>
                      <td className="py-1.5 pr-3">
                        <span
                          className="rounded-full border px-2 py-0.5 text-label"
                          style={SENTIMENT_STYLE[label] ?? { color: sentimentColor(label), borderColor: 'var(--color-sf-line)' }}
                        >
                          {label}
                        </span>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          {shown.length < filtered.length && (
            <button
              type="button"
              onClick={() => setLimit((n) => n + PAGE)}
              className="mt-2 rounded-tile border border-sf-line bg-sf-surface px-3 py-1 text-label text-sf-ink-2 hover:border-sf-accent hover:text-sf-accent"
            >
              显示更多 ▼
            </button>
          )}
        </div>
      )}

      {((neg !== null && neg >= 30) || verdict === '看空') && (
        <div role="alert" className="mt-3 rounded-tile border border-sf-danger bg-sf-surface px-3 py-2 text-label text-sf-ink-2">
          <b style={{ color: 'var(--color-doc-down)' }}>风险警报</b>
          {`：检测到偏空信号：${negTitles.length > 0 ? negTitles.join('；') : `综合研判偏空（${verdict}）`}。建议严格控制仓位${stop === null ? '' : `并关注止损价 ¥${stop.toFixed(2)}`}。`}
        </div>
      )}
      {((pos !== null && pos >= 40) || verdict === '看多') && (
        <div className="mt-2 rounded-tile border border-sf-ok bg-sf-surface px-3 py-2 text-label text-sf-ink-2">
          <b style={{ color: 'var(--color-doc-up)' }}>积极催化</b>
          {`：检测到正面信号：${posTitles.length > 0 ? posTitles.join('；') : `综合研判偏多（${verdict}）`}。${target === null ? '' : `可关注突破压力 ¥${target.toFixed(2)} 后的趋势机会。`}`}
        </div>
      )}

      <p className="mt-2 text-label text-sf-ink-3">
        情绪标签由词典 / SnowNLP 启发式判定，仅供参考、未经因果验证；新闻取数失败时如实空态，不补造条目。
      </p>
    </section>
  )
}
