import { useState } from 'react'
import { useDecisionQa } from '@/lib/queries/smartScreener'
import { Markdown } from '@/features/xingchen/Markdown'
import { Card } from '@/shared/ui/Card'
import { Loading } from '@/shared/ui/States'
import {
  serializeDecisionQaSearch,
  type DecisionQaRouteSearch,
} from '@/lib/deeplink'

/**
 * 99 决策问答（v1 → v2 迁移，2026-12-06）。
 *
 * 本地决策问答引擎（modules.decision_qa）确定性意图路由 → 归档数据取数 → 带溯源回答。
 * 红线：只引用归档数据，无数据如实 unavailable 不实时臆算；意图不明给引导不编造；
 * 纯本地模板，不依赖 LLM。
 */

const QUICK = [
  '今天仓位多少？',
  '为什么是这个仓位？',
  '市场温度/情绪周期怎么样？',
  '今日推荐有哪些？',
  '近期复盘怎么看？',
  '有什么要注意的风险？',
]

export interface DecisionQaProps {
  /** 来自 validateSearch 的 {q?}；全 optional，纯组件测试可直接传字面量。 */
  search?: DecisionQaRouteSearch
  /** 提问后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: DecisionQaRouteSearch) => void
}

export function DecisionQa({ search, onSearchChange }: DecisionQaProps = {}) {
  // 深链 ?q= 同时作为输入框与「已提问」初值：打开链接即按该问题出答案（本地引擎、无外部成本）。
  // 草稿不写 URL，故两者初值同源但后续各自演进。
  const initial = search?.q ?? ''
  const [input, setInput] = useState(initial)
  const [question, setQuestion] = useState(initial)
  const [history, setHistory] = useState<string[]>(() => (initial ? [initial] : []))
  const q = useDecisionQa(question)
  const fromLink = search?.q !== undefined

  const ask = (text: string) => {
    const v = text.trim()
    if (!v) return
    setInput(v)
    setQuestion(v)
    setHistory((h) => (h[h.length - 1] === v ? h : [...h, v].slice(-5)))
    onSearchChange?.(serializeDecisionQaSearch(v))
  }

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">决策问答</h1>
        <span className="text-label text-sf-ink-3">
          数据源 /decision-qa（本地引擎 · 只引用归档数据）
        </span>
      </div>
      <p className="text-label text-sf-ink-3">
        本页不调用外部大模型：回答由本地决策问答引擎从当日快照、荐股与归档数据直接生成，
        每条回答附数据溯源。想问开放式研究问题请用「星辰 AI」。
      </p>

      {fromLink && (
        <div className="rounded-tile bg-sf-surface-2 px-3 py-2 text-label text-sf-ink-3">
          已从分享链接恢复该问题。回答按当日快照与归档数据实时生成——换一天再打开，
          是同一个问题、可能不同的答案（链接不冻结结论）。
        </div>
      )}

      <Card title="提问">
        <div className="flex flex-wrap items-center gap-2">
          <input
            value={input}
            aria-label="决策问答提问"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') ask(input)
            }}
            placeholder="例：今天仓位多少？为什么？"
            className="min-w-0 flex-1 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
          />
          <button
            type="button"
            onClick={() => ask(input)}
            disabled={!input.trim()}
            className="rounded-tile border border-sf-accent bg-sf-surface-2 px-4 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50"
          >
            提问
          </button>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {QUICK.map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => ask(item)}
              className="rounded-tile border border-sf-line px-3 py-1 text-label text-sf-ink-2 hover:border-sf-accent"
            >
              {item}
            </button>
          ))}
        </div>
        {history.length > 0 && (
          <div className="mt-2 text-label text-sf-ink-3">
            最近问过：{[...history].reverse().slice(0, 3).join(' / ')}
          </div>
        )}
      </Card>

      {question && (
        <Card title="决策回答">
          <div className="mb-2 text-body text-sf-ink">
            <span className="text-sf-ink-3">问：</span>{question}
          </div>
          {q.isLoading ? (
            <Loading label="本地引擎检索归档数据…" />
          ) : q.isError ? (
            <div role="alert" className="text-body text-sf-warn">
              问答失败：{q.error instanceof Error ? q.error.message : '未知错误'}
            </div>
          ) : q.data ? (
            q.data.status === 'ok' ? (
              <>
                <Markdown content={q.data.answer ?? ''} />
                {q.data.sources && q.data.sources.length > 0 && (
                  <div className="mt-2 text-label text-sf-ink-3">
                    溯源：{q.data.sources.join('　|　')}
                  </div>
                )}
                {q.data.intent === 'fallback' && (
                  <div className="mt-2 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2 text-label text-sf-ink-2">
                    想问开放式问题（个股研究/事件影响/宏观）？去「星辰 AI」，那边支持多步工具调用与 [S#] 引用溯源。
                  </div>
                )}
              </>
            ) : (
              <>
                <div role="alert" className="text-body text-sf-warn">
                  {q.data.reason ?? '该问题暂不可答'}
                </div>
                <div className="mt-1 text-label text-sf-ink-3">
                  决策问答只引用已归档数据，无数据不臆算——生成当日快照后即可作答。
                </div>
              </>
            )
          ) : null}
        </Card>
      )}

      <div className="text-label text-sf-ink-3">
        口径与来源：回答由本地决策问答引擎（modules.decision_qa）确定性意图路由生成，
        只引用已归档数据（当日快照 / 荐股 / 归档链），每条回答附数据溯源；
        无数据如实 unavailable、不实时臆算，意图不明给引导不编造；纯本地模板、不依赖 LLM。
        建议 ≠ 交易，非实时行情，非投资建议。
      </div>
    </div>
  )
}
