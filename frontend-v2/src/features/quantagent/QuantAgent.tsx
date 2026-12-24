import { useMemo, useState } from 'react'
import type { QuantAgentFlow, QuantAgentTask } from '@/api/schemas/read'
import { useQuantAgentFlow } from '@/lib/queries'
import {
  useCancelQuantTask,
  useQuantTask,
  useSubmitQuantResearch,
} from '@/lib/queries/quantagent'
import {
  QUANT_DEFAULT_TICKER,
  serializeQuantAgentSearch,
  type QuantAgentRouteSearch,
  type QuantEngine,
} from '@/lib/deeplink'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'

/**
 * 25 QuantAgent 多智能体投研（v1 → v2 迁移，2026-12-06）。
 *
 * 走既有后台任务通道：POST /api/tasks（type=quant_research）→ GET /api/tasks/<id> 轮询。
 * 阶段元信息来自 GET /read/quantagent-flow（modules.quantagent.progress 单一真理源）。
 *
 * 诚实红线：
 *  - 任务失败/取消/未知状态如实展示，不伪造进度或报告；
 *  - 报告字段缺失显「—」，不补 0；模型输出标注「推演性质，非投资建议」；
 *  - 无 LLM Key 时后端自动走规则引擎（v1 同款），页面不假设一定有大模型。
 */

type Rec = Record<string, unknown>

function rec(v: unknown): Rec | null {
  return v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Rec) : null
}

function text(v: unknown, fallback = '—'): string {
  return typeof v === 'string' && v.trim() ? v : fallback
}

function numText(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? String(v) : '—'
}

export function verdictColor(v: string): string {
  if (v === '看多') return 'var(--ss-up-ink)'
  if (v === '看空') return 'var(--ss-down-ink)'
  return 'var(--color-sf-warn)'
}

/** 单个 Agent 的相对状态：done / running / waiting。 */
export function agentState(
  agentIndex: number,
  currentStage: string,
  stages: string[],
  status: string,
): 'done' | 'running' | 'waiting' {
  if (status === 'success') return 'done'
  if (status !== 'running') return 'waiting'
  if (!currentStage) return 'waiting'
  const cur = stages.indexOf(currentStage)
  if (cur < 0) {
    // 辩论阶段：主流程已走完，chief 视为进行中
    if (currentStage.startsWith('debate_')) {
      return agentIndex === stages.length - 1 ? 'running' : 'done'
    }
    return 'waiting'
  }
  if (agentIndex < cur) return 'done'
  if (agentIndex === cur) return 'running'
  return 'waiting'
}

export function QuantAgent({
  search,
  onSearchChange,
}: {
  /** 来自 validateSearch 的 {task?, ticker?, engine?, browser?, rag?, human?}（T-1352）。 */
  search?: QuantAgentRouteSearch
  /** 发起成功后回写任务 id + 本次参数（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: QuantAgentRouteSearch) => void
} = {}) {
  const flowQ = useQuantAgentFlow()
  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">QuantAgent · 多智能体投研</h1>
        <span className="text-label text-sf-ink-3">
          数据源 /quantagent-flow + 后台任务通道（quant_research）
        </span>
      </div>
      <p className="text-label text-sf-ink-3">
        由数据 / 基本面 / 技术面 / 舆情 / 风控 / FinRAG / 首席决策多智能体协作产出报告；
        无 LLM Key 时后端自动走规则引擎。模型输出为推演性质，不构成投资建议。
      </p>
      <QueryState
        isLoading={flowQ.isLoading}
        isError={flowQ.isError}
        error={flowQ.error}
        onRetry={() => flowQ.refetch()}
        retrying={flowQ.isRefetching}
      >
        {flowQ.data ? (
          <QuantAgentBody flow={flowQ.data} search={search} onSearchChange={onSearchChange} />
        ) : null}
      </QueryState>
    </div>
  )
}

function QuantAgentBody({
  flow,
  search,
  onSearchChange,
}: {
  flow: QuantAgentFlow
  search?: QuantAgentRouteSearch
  onSearchChange?: (s: QuantAgentRouteSearch) => void
}) {
  // 深链回填：代码与发起参数决定「重新发起」的默认配置；task 决定画面显示进度还是报告
  // （此前刷新页面 taskId 归零，跑完的报告直接消失）。
  const [ticker, setTicker] = useState(search?.ticker ?? QUANT_DEFAULT_TICKER)
  const [engine, setEngine] = useState<QuantEngine>(search?.engine ?? 'auto')
  const [useBrowser, setUseBrowser] = useState(search?.browser ?? true)
  const [useRag, setUseRag] = useState(search?.rag ?? true)
  const [forceHuman, setForceHuman] = useState(search?.human ?? false)
  const [taskId, setTaskId] = useState<string | null>(search?.task ?? null)
  // 深链带的是非默认高级参数时自动展开，否则用户看不到被恢复的设置。
  const [showAdvanced, setShowAdvanced] = useState(
    search?.engine !== undefined ||
      search?.browser === false ||
      search?.rag === false ||
      search?.human === true,
  )

  const submit = useSubmitQuantResearch()
  const cancel = useCancelQuantTask()
  const taskQ = useQuantTask(taskId)
  const task = taskQ.data

  const validTicker = /^\d{6}$/.test(ticker.trim())
  const running = task?.status === 'pending' || task?.status === 'running'

  const start = () => {
    submit.mutate(
      {
        ticker: ticker.trim(),
        engine,
        use_browser: useBrowser,
        use_rag: useRag,
        force_human_review: forceHuman,
        human_approval_enabled: forceHuman,
      },
      {
        onSuccess: (id) => {
          setTaskId(id)
          // 发起成功才写 URL：任务 id + 本次实际生效的参数（刷新/换设备回到同一份视图）。
          onSearchChange?.(
            serializeQuantAgentSearch({
              task: id,
              ticker: ticker.trim(),
              engine,
              browser: useBrowser,
              rag: useRag,
              human: forceHuman,
            }),
          )
        },
      },
    )
  }

  return (
    <div className="flow">
      <Card title="发起投研">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
          <label className="text-label text-sf-ink-3">
            股票代码
            <input
              value={ticker}
              onChange={(e) => setTicker(e.target.value)}
              placeholder="如 600519"
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
          </label>
          <button
            type="button"
            onClick={start}
            disabled={!validTicker || submit.isPending || running}
            className="rounded-tile border border-sf-accent bg-sf-surface-2 px-4 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50"
          >
            {submit.isPending ? '提交中…' : running ? '投研进行中…' : '发起多智能体投研'}
          </button>
          <button
            type="button"
            onClick={() => setShowAdvanced((v) => !v)}
            className="rounded-tile border border-sf-line px-3 py-1.5 text-label text-sf-ink-2 hover:border-sf-accent"
          >
            {showAdvanced ? '收起高级选项' : '高级选项'}
          </button>
        </div>
        {!validTicker && (
          <div className="mt-2 text-label text-sf-warn">请输入 6 位数字 A股代码后再发起。</div>
        )}
        {showAdvanced && (
          <div className="mt-3 flex flex-wrap items-center gap-4 text-label text-sf-ink-2">
            <label className="flex items-center gap-1">
              编排引擎
              <select
                value={engine}
                onChange={(e) => setEngine(e.target.value as typeof engine)}
                className="rounded-tile border border-sf-line bg-sf-surface-2 px-2 py-1 text-label text-sf-ink"
              >
                <option value="auto">auto</option>
                <option value="crewai">crewai</option>
                <option value="langgraph">langgraph</option>
                <option value="simple">simple</option>
              </select>
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={useBrowser} onChange={(e) => setUseBrowser(e.target.checked)} />
              FinBrowser 采集
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={useRag} onChange={(e) => setUseRag(e.target.checked)} />
              FinRAG 记忆
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={forceHuman} onChange={(e) => setForceHuman(e.target.checked)} />
              强制人工复核（后台自动批准）
            </label>
          </div>
        )}
        {submit.error && (
          <div role="alert" className="mt-2 text-body text-sf-warn">
            提交失败：{submit.error.message}
          </div>
        )}
        {taskId && (
          <div className="mt-3 flex items-center gap-3 text-label text-sf-ink-3">
            <span>任务 {taskId}</span>
            {running && (
              <button
                type="button"
                onClick={() => cancel.mutate(taskId)}
                disabled={cancel.isPending}
                className="rounded-tile border border-sf-warn px-2.5 py-1 text-label text-sf-warn disabled:opacity-50"
              >
                {cancel.isPending ? '停止中…' : '停止等待'}
              </button>
            )}
          </div>
        )}
      </Card>

      {taskQ.isError && (
        <div role="alert" className="my-2 rounded-tile border border-sf-line bg-sf-surface px-4 py-3 text-body text-sf-ink-2">
          任务状态获取失败：{taskQ.error instanceof Error ? taskQ.error.message : '未知错误'}
        </div>
      )}

      {running && task ? <LiveProgress flow={flow} task={task} /> : null}

      {task?.status === 'error' && (
        <div role="alert" className="my-2 rounded-tile border border-sf-line bg-sf-surface px-4 py-3 text-body text-sf-warn">
          投研失败：{task.error || '后端未返回原因'}
        </div>
      )}

      {task?.status === 'success' && <Report result={task.result} />}
    </div>
  )
}

function LiveProgress({ flow, task }: { flow: QuantAgentFlow; task: QuantAgentTask }) {
  const progress = typeof task.progress === 'number' ? Math.max(0, Math.min(100, task.progress)) : 0
  const stage = task.stage ?? ''
  const stageName =
    flow.agents.find((a) => a.key === stage)?.name
    ?? flow.debate.find((d) => d.key === stage)?.name
    ?? (stage || '排队中')
  const stages = flow.agents.map((a) => a.key)
  const logs = (task.logs ?? []).slice(-40)

  return (
    <Card title={`多智能体协作中 · ${progress}%`}>
      <div className="h-2 w-full overflow-hidden rounded-tile bg-sf-surface-2">
        <div className="h-full bg-sf-accent transition-all" style={{ width: `${progress}%` }} />
      </div>
      <div className="mt-2 text-label text-sf-ink-3">当前：{stageName}</div>
      <div className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-2">
        {flow.agents.map((a, i) => {
          const st = agentState(i, stage, stages, task.status)
          const color =
            st === 'done' ? 'var(--color-sf-ok)'
              : st === 'running' ? 'var(--color-sf-warn)'
                : 'var(--color-sf-ink-3)'
          const badge = st === 'done' ? '✅ 完成' : st === 'running' ? '🔄 进行中' : '⏳ 等待'
          return (
            <div
              key={a.key}
              className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2"
            >
              <div className="flex items-center gap-2 text-body text-sf-ink">
                <span aria-hidden="true">{a.icon}</span>
                <span>{a.name}</span>
                <span className="ml-auto text-label" style={{ color }}>{badge}</span>
              </div>
            </div>
          )
        })}
      </div>
      <details className="mt-3">
        <summary className="cursor-pointer text-label text-sf-ink-2">
          实时协作日志（{logs.length} 条）
        </summary>
        <div className="mt-2 max-h-64 overflow-auto rounded-tile border border-sf-line bg-sf-surface p-2 font-mono text-label text-sf-ink-2">
          {logs.length === 0 ? (
            <div>等待首个 Agent 启动…</div>
          ) : (
            logs.map((l, i) => (
              <div key={`${l.ts}-${i}`} className="border-b border-sf-line py-1 last:border-0">
                <span className="text-sf-accent">[{l.stage}]</span> {l.message}
              </div>
            ))
          )}
        </div>
      </details>
    </Card>
  )
}

function Report({ result }: { result: unknown }) {
  const root = rec(result)
  const chief = rec(root?.chief_report) ?? {}
  const verdict = text(chief.verdict, '—')
  const color = verdictColor(verdict)
  const debate = Array.isArray(root?.debate) ? root!.debate as unknown[] : []
  const trace = Array.isArray(root?.trace) ? root!.trace as unknown[] : []
  const errors = Array.isArray(root?.errors) ? root!.errors as unknown[] : []
  const rag = root?.rag_context

  const reports = useMemo(
    () => [
      { title: '📈 技术面', body: text(rec(root?.technical_report)?.text, '') },
      { title: '🏢 基本面', body: text(rec(root?.fundamental_report)?.text, '') },
      { title: '💬 舆情', body: text(rec(root?.sentiment_report)?.text, '') },
      { title: '🛡️ 风控', body: text(rec(root?.risk_report)?.text, '') },
    ],
    [root],
  )

  return (
    <div className="flow">
      <Card title="最终结论">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-2xl font-semibold" style={{ color }}>
            {verdict}
          </span>
          <Stat label="综合评分" value={numText(chief.composite)} sub="/100" />
          <Stat label="目标价" value={chief.target_price != null ? `¥${numText(chief.target_price)}` : '—'} sub="后端未给出时为 —" />
          <Stat label="止损" value={chief.stop_price != null ? `¥${numText(chief.stop_price)}` : '—'} sub="后端未给出时为 —" />
        </div>
        <p className="mt-3 text-body text-sf-ink-2">{text(chief.rationale, '—')}</p>
        <p className="mt-2 text-label text-sf-ink-3">
          环境：{[
            root?.used_real_data ? '真实数据' : '合成数据(离线)',
            root?.used_llm ? 'LLM' : '规则引擎',
            root?.used_browser ? 'FinBrowser' : null,
            root?.used_rag ? 'FinRAG' : null,
            root?.used_crewai ? 'CrewAI 辩论' : null,
            root?.approval ? '已人工复核' : null,
          ].filter(Boolean).join(' / ')}
        </p>
      </Card>

      {debate.length > 0 && (
        <Card title="多首席辩论全程">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {debate.map((d, i) => {
              const item = rec(d) ?? {}
              const lean = text(item.lean, '')
              return (
                <div key={i} className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2">
                  <div className="flex items-center gap-2 text-body text-sf-ink">
                    <span aria-hidden="true">{text(item.icon, '')}</span>
                    <span>{text(item.name, '首席')}</span>
                    {lean && <span className="ml-auto text-label" style={{ color: verdictColor(lean) }}>[{lean}]</span>}
                  </div>
                  <p className="mt-1 text-label text-sf-ink-2">{text(item.text, '—')}</p>
                </div>
              )
            })}
          </div>
        </Card>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {reports.map((r) => (
          <Card key={r.title} title={r.title}>
            <p className="whitespace-pre-wrap text-body text-sf-ink-2">{r.body || '—'}</p>
          </Card>
        ))}
      </div>

      {typeof rag === 'string' && rag.trim() && (
        <Card title="FinRAG 复盘记忆 / 相关研报">
          <pre className="whitespace-pre-wrap text-label text-sf-ink-2">{rag}</pre>
        </Card>
      )}

      {trace.length > 0 && (
        <Card title="多智能体执行轨迹">
          <ul className="space-y-1 text-label text-sf-ink-2">
            {trace.map((t, i) => {
              const item = rec(t) ?? {}
              return (
                <li key={i}>
                  <strong>{text(item.node, '节点')}</strong>：{text(item.log, '—')}
                </li>
              )
            })}
          </ul>
        </Card>
      )}

      {errors.length > 0 && (
        <Card title="运行提示">
          <ul className="space-y-1 text-label text-sf-warn">
            {errors.map((e, i) => <li key={i}>{text(e, '—')}</li>)}
          </ul>
        </Card>
      )}
    </div>
  )
}
