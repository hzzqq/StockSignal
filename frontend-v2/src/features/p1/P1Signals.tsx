import { useState } from 'react'
import type { ReactNode } from 'react'
import type { P1Signal, P1TopItem } from '@/api/schemas/read'
import { useP1Signals } from '@/lib/queries'
import { fmtStamp } from '@/lib/format'
import { QueryState } from '@/shared/ui/States'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { FreshnessBadge } from '@/shared/ui/FreshnessBadge'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { freshnessLevelFromAge } from '@/lib/freshness'

/**
 * 信号文件名 → 中文标题：signal_<模型>_h<窗口>[.json] → 「信号模型 X · 预测窗口 N 天」。
 * 解析不出（非该命名模式）时原样返回——诚实红线：不编造模型语义。
 */
export function signalFileTitle(name: string): string {
  const m = /^signal_(.+)_h(\d+)(?:\.json)?$/i.exec(name)
  return m ? `信号模型 ${m[1]} · 预测窗口 ${m[2]} 天` : name
}

function signalMeta(name: string, sig: P1Signal): { model?: string; horizon?: number } {
  const m = /^signal_(.+)_h(\d+)(?:\.json)?$/i.exec(name)
  const model = typeof sig.model === 'string' && sig.model.trim() ? sig.model : m?.[1]
  let horizon: number | undefined
  if (typeof sig.horizon === 'number' && Number.isFinite(sig.horizon)) {
    horizon = sig.horizon
  } else if (typeof sig.horizon === 'string' && /^\d+$/.test(sig.horizon)) {
    horizon = Number(sig.horizon)
  } else if (m) {
    horizon = Number(m[2])
  }
  return { model, horizon }
}

/** 权威数据日 → 滞后自然日（只用于新鲜度标签，不做任何决策计算）。 */
function ageDaysFromDate(v?: string | null): number | undefined {
  if (!v) return undefined
  const d = new Date(v)
  if (Number.isNaN(d.getTime())) return undefined
  // 用毫秒差而非 new Date() 空参构造：诚实守卫禁止「机器当前日期冒充数据日」，
  // 这里只算滞后天数，不把 today 当数据日展示。
  return Math.max(0, Math.floor((Date.now() - d.getTime()) / 86400000))
}

function GuideCard({ step, title, children }: {
  step: string
  title: string
  children: ReactNode
}) {
  return (
    <div className="rounded-card border border-sf-line bg-sf-surface p-4">
      <div className="text-label font-semibold text-sf-accent">{step}</div>
      <h3 className="mt-1 text-title font-semibold text-sf-ink">{title}</h3>
      <p className="mt-1.5 text-body leading-relaxed text-sf-ink-2">{children}</p>
    </div>
  )
}

function BeginnerGuide() {
  return (
    <div className="grid gap-3 md:grid-cols-3" data-testid="p1-beginner-guide">
      <GuideCard step="第 1 步" title="先看数据日期">
        上方状态卡会显示信号日期。滞后 15 天以上时，本页只当参考，别重仓。
      </GuideCard>
      <GuideCard step="第 2 步" title="再看双榜">
        看多榜是候选观察池，不是买入清单；看空榜尽量避开，别因为跌得多就抄底。
        得分是相对强弱，不是预期涨幅。
      </GuideCard>
      <GuideCard step="第 3 步" title="最后去复核">
        挑 3–5 只你认识的股票，去「个股研究」看基本面、估值、风险，再分散买入并设止损。
      </GuideCard>
    </div>
  )
}

function P1Table({ title, rows }: { title: string; rows?: P1TopItem[] }) {
  return (
    <div>
      <div className="text-xs text-sf-ink-2 mb-1">{title}</div>
      {rows && rows.length > 0 ? (
        <table className="w-full text-body">
          {/* 读屏需要能报出「这是什么表」：同名卡片每张都有多空两表（2026-12-11 语义巡检命中 14 张） */}
          <caption className="sr-only">{`${title}：代码、名称、预测得分、全市场分位`}</caption>
          <thead>
            <tr className="text-label text-sf-ink-3 text-left">
              <th className="py-1">代码</th>
              <th className="py-1">名称</th>
              <th className="py-1">预测得分</th>
              <th className="py-1">全市场分位</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const up = r.pred != null ? r.pred >= 0 : undefined
              return (
                <tr key={`${r.symbol}-${i}`} className="border-t border-sf-line hover:bg-sf-surface-2">
                  <td>{r.symbol}</td>
                  <td>{r.name ?? '—'}</td>
                  <td
                    className="tabular-nums font-medium"
                    style={up == null ? undefined : {
                      color: up ? 'var(--ss-up-ink)' : 'var(--ss-down-ink)',
                    }}
                  >
                    {r.pred != null ? r.pred.toFixed(4) : '—'}
                  </td>
                  <td className="tabular-nums">{r.rank != null ? r.rank.toFixed(3) : '—'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      ) : (
        <div className="text-xs text-sf-ink-3">无</div>
      )}
    </div>
  )
}

function SignalBody({ name, sig }: { name: string; sig: P1Signal }) {
  const { model, horizon } = signalMeta(name, sig)
  const age = ageDaysFromDate(sig.latest_date)
  const level = freshnessLevelFromAge(age)
  const long0 = sig.top_long?.[0]
  const short0 = sig.top_short?.[0]
  const longLabel = long0 ? `${long0.name || long0.symbol}${long0.name ? `（${long0.symbol}）` : ''}` : '暂无'
  const shortLabel = short0 ? `${short0.name || short0.symbol}${short0.name ? `（${short0.symbol}）` : ''}` : '暂无'
  const longCount = sig.top_long ? sig.top_long.length : '—'
  const shortCount = sig.top_short ? sig.top_short.length : '—'
  // 融合信号（S11）用前瞻 y_excess 标签，latest_date 设计性滞后于四路；
  // 不加说明会被误读成「抓取失败/停更」（2026-12-11 排查确认）。
  const isFusion = (model ?? '').toLowerCase() === 'fusion'

  return (
    <div className="space-y-4">
      <div className="text-xs text-sf-ink-3">
        数据日 {fmtStamp(sig.latest_date)} · 生成时间 {fmtStamp(sig.generated_at)}
      </div>

      {isFusion && (
        <div
          data-testid="fusion-lag-note"
          className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2 text-xs text-sf-ink-2"
        >
          {`融合信号用前瞻 ${horizon ?? 10} 日超额收益标签训练，数据日设计上比四路模型滞后约 ${horizon ?? 10} 个交易日；`
            + '这是标签构造决定的正常滞后，不是抓取失败或停更。'}
        </div>
      )}

      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Stat
          label="数据日期"
          value={sig.latest_date ? fmtStamp(sig.latest_date) : '未标注'}
          sub={<FreshnessBadge level={level} />}
        />
        <Stat label="信号模型" value={model ?? '未标注'} />
        <Stat
          label="预测窗口"
          value={horizon != null ? `${horizon} 个交易日` : '未标注'}
          sub={horizon === 20 ? '约 1 个月' : undefined}
        />
        <Stat
          label="看多/看空"
          value={`${longCount}/${shortCount} 只`}
        />
      </div>

      <div className="rounded-tile border border-sf-line bg-sf-surface-2 px-3.5 py-3">
        <div className="text-label text-sf-ink-3">一句话结论</div>
        <p className="mt-1 text-body text-sf-ink">
          模型今天最看好 <span className="font-semibold">{longLabel}</span>；最不看好{' '}
          <span className="font-semibold">{shortLabel}</span>。
        </p>
        <p className="mt-1 text-label text-sf-ink-3">
          得分是相对强弱，不是预期涨幅；先挑 3–5 只去个股研究复核，再考虑分散买入。
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <P1Table title="多头 TOP" rows={sig.top_long} />
        <P1Table title="空头 TOP" rows={sig.top_short} />
      </div>

      <p className="text-label text-sf-ink-3">
        预测得分 = 模型给的相对强弱（不是预期涨跌幅）；全市场分位 = 在样本池中的位置
        （看多越接近 1.000、看空越接近 0.000 越靠前）。
      </p>
    </div>
  )
}

/** 55 P1 量化信号：列出 data/p1_signals/ 下各 signal_*.json 的多头/空头 TOP。 */
export function P1Signals() {
  const q = useP1Signals()
  const entries = q.data ? Object.entries(q.data) : []
  const [beginner, setBeginner] = useState(true)

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">P1 量化信号</h2>
        <label className="flex items-center gap-2 text-label text-sf-ink-2">
          <input
            type="checkbox"
            checked={beginner}
            onChange={(e) => setBeginner(e.target.checked)}
            className="h-4 w-4"
            aria-label="新手模式"
          />
          新手模式
        </label>
      </div>

      {beginner && <BeginnerGuide />}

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
              <SignalBody name={name} sig={sig} />
            </Card>
          ))}
        </div>
      </QueryState>

      {beginner && (
        <CollapsibleCard title="📚 术语小抄（看不懂的词点这里）">
          <dl className="grid gap-2 text-body text-sf-ink-2">
            <div><dt className="inline font-semibold text-sf-ink">超额收益：</dt><dd className="inline">相对大盘多涨或少跌的那部分，模型预测的就是它。</dd></div>
            <div><dt className="inline font-semibold text-sf-ink">预测窗口 h20：</dt><dd className="inline">往后看 20 个交易日（约 1 个月）。</dd></div>
            <div><dt className="inline font-semibold text-sf-ink">市场中性多空：</dt><dd className="inline">同时做多最强、做空最弱，赚相对收益；散户一般只取多头。</dd></div>
            <div><dt className="inline font-semibold text-sf-ink">全市场分位：</dt><dd className="inline">在样本池里排前/后百分之几。</dd></div>
            <div><dt className="inline font-semibold text-sf-ink">Jaccard 重叠度：</dt><dd className="inline">两个模型看多榜的重合比例，越高越像。</dd></div>
            <div><dt className="inline font-semibold text-sf-ink">rank-IC：</dt><dd className="inline">信号排名与真实收益排名的相关性，越高越有效。</dd></div>
          </dl>
        </CollapsibleCard>
      )}
    </div>
  )
}
