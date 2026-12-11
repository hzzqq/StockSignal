import type { TechnicalScore } from '@/api/schemas/stock'
import { useTechnicalScore } from '@/lib/queries'
import { QueryState } from '@/shared/ui/States'
import { ScoreBar } from '@/shared/ui/ScoreBar'
import { Stat } from '@/shared/ui/Stat'
import { fmtNum } from '@/lib/format'
import { CHIP } from './shared'

/**
 * 技术面评分（GET /api/v2/read/technical-score）：
 * ScoreBar×5（趋势/动量/量能/技术综合 + 多周期综合）+ short/mid/long 三个 Stat。
 * technical=null（三维全失败/无有效K线）→ 诚实显示 note 降级说明，绝不补 0/50；
 * patterns 空数组 → 「无形态信号」；overall 缺维按底层算法当中性 50 参与（后端语义）。
 */
export function TechnicalScoreSection({ code }: { code: string }) {
  const q = useTechnicalScore(code)
  return (
    <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
      <h3 className="text-body font-semibold text-sf-ink mb-2">技术面评分</h3>
      <QueryState isLoading={q.isLoading} isError={q.isError} error={q.error} isEmpty={false}>
        {q.data ? <TechScoreBody d={q.data} /> : null}
      </QueryState>
    </section>
  )
}

function TechScoreBody({ d }: { d: TechnicalScore }) {
  // 整块降级：technical=null → note 里已注明「technical=null，不补值」，原文展示。
  if (d.technical === null) {
    return <p role="status" className="text-body text-sf-ink-2">{d.note}</p>
  }
  const t = d.technical
  const p = d.periods
  return (
    <div className="flow">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <ScoreBar label="趋势" value={t.trend} />
        <ScoreBar label="动量" value={t.momentum} />
        <ScoreBar label="量能" value={t.volume} />
        <ScoreBar label="技术综合" value={t.overall} />
        {/* periods 整块 null → 多周期综合按缺失「—」 */}
        <ScoreBar label="多周期综合" value={p === null ? null : p.composite} />
      </div>
      <div className="grid grid-cols-3 gap-3">
        <Stat label="短期" value={p === null || p.short === null ? '—' : fmtNum(p.short)} />
        <Stat label="中期" value={p === null || p.mid === null ? '—' : fmtNum(p.mid)} />
        <Stat label="长期" value={p === null || p.long === null ? '—' : fmtNum(p.long)} />
      </div>
      {t.patterns.length === 0 ? (
        <p className="text-label text-sf-ink-3">无形态信号</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {t.patterns.map((pat, i) => (
            // 后端可能同时给出同名形态（如两条不同周期的「看跌吞没」），
            // 用名字当 key 会触发 React 重复 key 警告（2026-12-11 Firefox 实测命中）。
            <span key={`${pat}-${i}`} className={CHIP}>{pat}</span>
          ))}
        </div>
      )}
      {d.date === null ? (
        <p role="status" className="text-label text-sf-warn">暂无权威数据日</p>
      ) : (
        <p className="text-label text-sf-ink-3">{`权威数据日：${d.date}`}</p>
      )}
      <p className="text-label text-sf-ink-3">{d.note}</p>
    </div>
  )
}
