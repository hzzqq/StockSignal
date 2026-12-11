import { ScoreBar } from '@/shared/ui/ScoreBar'
import { LeadText } from '@/shared/ui/EmphasisText'
import { submitAnalysisTask, useCompositeTask } from '../scoreTask'
import { FiveDimPanel } from './FiveDimRadar'
import { BattlePlan } from './BattlePlan'
import { DataPerspective } from './DataPerspective'
import { NewsSentiment } from './NewsSentiment'
import { FactorLists } from './FactorLists'
import { SectorAnalysis } from './SectorAnalysis'

// ───────── 五维综合（analysis 异步任务，scoreTask.ts 模块级轮询）─────────

/** 评分环配色（评分语义，非价格涨跌语义，用状态令牌色）：≥70 红 / ≤40 绿 / 中间琥珀。 */
function verdictColor(composite: number): string {
  if (composite >= 70) return 'var(--color-sf-danger)'
  if (composite <= 40) return 'var(--color-sf-ok)'
  return 'var(--color-sf-warn)'
}

/** verdict 文案：后端给了就用原文；缺 verdict 时按同一阈值派生展示语义（≥70 看多 / ≤40 看空 / 观望）。 */
function verdictText(r: { verdict: string | null | undefined; composite: number }): string {
  if (r.verdict) return r.verdict
  if (r.composite >= 70) return '看多'
  if (r.composite <= 40) return '看空'
  return '观望'
}

/** SVG 评分环（v1 _score_ring_html 概念迁移）：圆环按分值比例填充，中心数字。 */
function ScoreRing({ score, color }: { score: number; color: string }) {
  const pct = Math.min(100, Math.max(0, score))
  const r = 54
  const c = 2 * Math.PI * r
  const dash = (c * pct) / 100
  return (
    <svg
      width="140"
      height="140"
      viewBox="0 0 140 140"
      role="img"
      aria-label={`五维综合评分：${pct}`}
    >
      <circle cx="70" cy="70" r={r} fill="none" stroke="var(--color-sf-line)" strokeWidth="12" />
      <circle
        cx="70"
        cy="70"
        r={r}
        fill="none"
        stroke={color}
        strokeWidth="12"
        strokeLinecap="round"
        strokeDasharray={`${dash.toFixed(1)} ${c.toFixed(1)}`}
        transform="rotate(-90 70 70)"
      />
      <text x="70" y="80" textAnchor="middle" fontSize="34" fontWeight="700" fill={color}>
        {pct}
      </text>
    </svg>
  )
}

/**
 * 五维综合评分块：默认 idle 只显示按钮（不自动发起）；提交/轮询态显示阶段与用时；
 * 完成 → 评分环 + verdict 徽标 + 5 条子分 ScoreBar；失败/超时诚实中文提示，不造假分。
 * 任务态存于模块级 store（scoreTask.ts）：切页不打断轮询，同会话切回来结果还在。
 */
export function CompositeSection({
  code,
  title = '五维综合评分',
  ctaLabel = '生成五维综合评分（异步约 10-30 秒）',
  intro = '提交后由后台 analysis 引擎异步计算（技术/新闻/宏观/量能/板块五维合成），本页不自动发起。',
}: {
  code: string
  title?: string
  ctaLabel?: string
  intro?: string
}) {
  const st = useCompositeTask(code)

  if (st.phase === 'idle') {
    return (
      <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
        <h3 className="text-body font-semibold text-sf-ink mb-2">{title}</h3>
        <button
          type="button"
          onClick={() => submitAnalysisTask(code)}
          className="rounded-tile border border-sf-line bg-sf-surface px-4 py-2 text-body text-sf-ink hover:border-sf-accent hover:text-sf-accent"
        >
          {ctaLabel}
        </button>
        <p className="text-label text-sf-ink-3 mt-2">{intro}</p>
      </section>
    )
  }

  if (st.phase === 'submitting' || st.phase === 'polling') {
    return (
      <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
        <h3 className="text-body font-semibold text-sf-ink mb-2">{title}</h3>
        <div role="status" className="text-body text-sf-ink-2">
          {st.phase === 'submitting' ? '任务提交中…' : '后台计算中…'}
          {st.stage !== null && <span>{`（${st.stage}）`}</span>}
          {st.elapsedS !== null && (
            <span className="text-label text-sf-ink-3">{` 已用时 ${st.elapsedS}s`}</span>
          )}
        </div>
      </section>
    )
  }

  if (st.phase === 'error') {
    return (
      <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
        <h3 className="text-body font-semibold text-sf-ink mb-2">{title}</h3>
        <div role="alert" className="text-body text-sf-warn">
          {`${title}失败：${st.error ?? '未知错误'}`}
        </div>
        <button
          type="button"
          onClick={() => submitAnalysisTask(code)}
          className="mt-2 rounded-tile border border-sf-line bg-sf-surface px-4 py-2 text-body text-sf-ink hover:border-sf-accent hover:text-sf-accent"
        >
          重试
        </button>
      </section>
    )
  }

  // done：综合分缺失 → 诚实告知，不画 0 分环
  const r = st.result
  const composite = r && typeof r.composite === 'number' ? r.composite : null
  if (r === null || composite === null) {
    return (
      <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
        <h3 className="text-body font-semibold text-sf-ink mb-2">{title}</h3>
        <div role="status" className="text-body text-sf-ink-2">
          {`任务完成但后端未返回综合评分（composite 缺失），`}
          <LeadText>如实展示，不伪造分数</LeadText>
          {`。`}
        </div>
      </section>
    )
  }
  const color = verdictColor(composite)
  return (
    <>
      <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
        <h3 className="text-body font-semibold text-sf-ink mb-2">{title}</h3>
        <div className="flex flex-wrap items-center gap-4">
          <ScoreRing score={composite} color={color} />
          <span
            className="rounded-full border px-3 py-1 text-body font-semibold"
            style={{ color, borderColor: color }}
          >
            {verdictText({ verdict: r.verdict, composite })}
          </span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3">
          <ScoreBar label="技术分" value={r.tech_score ?? null} color={color} />
          <ScoreBar label="新闻情绪分" value={r.news_score ?? null} color={color} />
          <ScoreBar label="宏观分" value={r.macro_score ?? null} color={color} />
          <ScoreBar label="量能分" value={r.vol_score ?? null} color={color} />
          <ScoreBar label="板块分" value={r.sector_score ?? null} color={color} />
        </div>
        {/* 五维加权雷达 + 权重表（2026-12-05 补，口径同 v1 信号归因） */}
        <div className="mt-4 border-t border-sf-line pt-3">
          <FiveDimPanel result={r} />
        </div>
      </section>
      {/* 数据透视 / 新闻情绪明细 / 板块分析（2026-12-05 补），顺序对齐 v1 深度分析仪表盘 */}
      <DataPerspective result={r} />
      <NewsSentiment result={r} />
      <FactorLists result={r} />
      <SectorAnalysis result={r} />
      {/* 作战计划：价格刻度 + A/B 方案 + 风控清单 + 风险铁律 */}
      <BattlePlan result={r} />
    </>
  )
}
