import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getAdvisorNotes,
  putAdvisorNote,
  deleteAdvisorNote,
  backfillAdvisorNotes,
  getAdvisorNotesBacktest,
} from '@/api/advisorNotes'
import { Button } from '@/shared/ui/Button'
import { Card } from '@/shared/ui/Card'
import { QueryState, ErrorState } from '@/shared/ui/States'

/**
 * B1 批次 · 投研笔记写面板（shepherd 情绪笔记，A4-T1 端点化后的前端接线）。
 *
 * 数据源：GET /api/v2/read/advisor-notes（后端读 data/shepherd_notes.json，
 * 缺失/损坏诚实返回空 dict）。写操作统一走 apiMutate（Bearer + 401 刷新 + 信封解包）。
 *
 * ⚠️ 诚实红线（与后端 advisor_note_routes.py 同口径，绝不伪造成功）：
 *  - PUT 失败时后端 HTTP 仍为 200 但 saved=False，面板如实显示失败文案，
 *    绝不显示「已保存」；
 *  - DELETE 幂等：笔记不存在时 deleted=False，如实提示「笔记不存在」；
 *  - backfill 真源缺失时 available=False + reason，面板原样展示后端 reason，
 *    backfilled=null 绝不补 0；
 *  - backtest 失败时 available=False + reason，绝不伪造命中率。
 *  - 注意：信封 message 在 client 解包后不可得（apiMutate 只返回 data），
 *    saved=False 的失败文案按后端契约口径如实描述，不编造具体异常细节。
 */

const NOTES_KEY = ['read', 'advisor-notes'] as const

const INPUT_CLS = 'w-full rounded-tile border border-sf-line px-2 py-1 text-xs'
const INDICATORS_PLACEHOLDER = '{"up_count": 3000, "temperature": 55}'

/** 解析可选 JSON 文本：空串→undefined（未填）；非法/非对象→null（调用方如实报错）。 */
function parseJsonOptional(text: string): Record<string, unknown> | null | undefined {
  const t = text.trim()
  if (!t) return undefined
  try {
    const v: unknown = JSON.parse(t)
    if (v !== null && typeof v === 'object' && !Array.isArray(v)) {
      return v as Record<string, unknown>
    }
    return null
  } catch {
    return null
  }
}

/** 保存/编辑笔记（PUT）。saved=False 时如实显示失败文案，绝不洗成成功。 */
function AdvisorNoteSaveForm() {
  const qc = useQueryClient()
  // 诚实红线：日期默认留空，由用户显式选择——不用当天日期冒充数据日
  const [date, setDate] = useState('')
  const [userNote, setUserNote] = useState('')
  const [indicatorsJson, setIndicatorsJson] = useState(INDICATORS_PLACEHOLDER)
  const [forecastJson, setForecastJson] = useState('')
  const [clientError, setClientError] = useState<string | null>(null)
  const [result, setResult] = useState<string | null>(null)

  const mut = useMutation({
    mutationFn: putAdvisorNote,
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: [...NOTES_KEY] })
      if (data.saved) {
        setResult(`✅ 已保存 ${data.date} 的笔记`)
        setClientError(null)
      } else {
        // 后端诚实降级：saved=False（HTTP 200），如实显示失败，绝不编造成功
        setResult(null)
        setClientError(
          `❌ 保存失败（${data.date}）：后端返回 saved=False，笔记未写入 data/shepherd_notes.json`,
        )
      }
    },
    onError: (e: unknown) => {
      setResult(null)
      setClientError(e instanceof Error ? `❌ 保存失败：${e.message}` : '❌ 保存失败')
    },
  })

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setResult(null)
    const indicators = parseJsonOptional(indicatorsJson)
    if (!indicators || Object.keys(indicators).length === 0) {
      setClientError('indicators 须为非空 JSON 对象，例如 ' + INDICATORS_PLACEHOLDER)
      return
    }
    if (!date) {
      setClientError('请先显式选择笔记日期（不用当天日期冒充数据日）')
      return
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) {
      setClientError('date 须为 YYYY-MM-DD 格式的合法日期')
      return
    }
    const forecast = parseJsonOptional(forecastJson)
    if (forecast === null) {
      setClientError('forecast 须为合法 JSON 对象（或留空）')
      return
    }
    setClientError(null)
    mut.mutate({
      date,
      indicators,
      forecast,
      user_note: userNote || undefined,
    })
  }

  return (
    <Card title="保存 / 编辑笔记" right={<span className="text-label text-sf-ink-3">PUT /v2/read/advisor-notes</span>}>
      <form className="flow" onSubmit={onSubmit}>
        <div className="grid md:grid-cols-2 gap-3">
          <label className="flow gap-1">
            <span className="text-label text-sf-ink-3">笔记日期</span>
            <input
              aria-label="笔记日期"
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className={INPUT_CLS}
            />
          </label>
          <label className="flow gap-1">
            <span className="text-label text-sf-ink-3">手记（选填）</span>
            <input
              aria-label="手记"
              value={userNote}
              onChange={(e) => setUserNote(e.target.value)}
              placeholder="当日盘面心得（user_note）"
              className={INPUT_CLS}
            />
          </label>
        </div>
        <label className="flow gap-1">
          <span className="text-label text-sf-ink-3">当日指标（JSON 对象，必填非空）</span>
          <textarea
            aria-label="当日指标 JSON"
            value={indicatorsJson}
            onChange={(e) => setIndicatorsJson(e.target.value)}
            rows={3}
            className={INPUT_CLS}
          />
        </label>
        <label className="flow gap-1">
          <span className="text-label text-sf-ink-3">次日预判 forecast（JSON 对象，选填）</span>
          <textarea
            aria-label="次日预判 JSON"
            value={forecastJson}
            onChange={(e) => setForecastJson(e.target.value)}
            rows={2}
            placeholder='{"bias": "偏多", "confidence": 0.6}'
            className={INPUT_CLS}
          />
        </label>
        <Button type="submit" variant="primary" size="sm" disabled={mut.isPending} className="w-fit">
          {mut.isPending ? '保存中…' : '保存笔记'}
        </Button>
      </form>
      {result ? (
        <p role="status" className="text-xs text-sf-ink-2 mt-2">{result}</p>
      ) : null}
      {clientError ? <ErrorState message={clientError} /> : null}
    </Card>
  )
}

/** 按行删除笔记（DELETE 幂等）。deleted=False 表示笔记不存在，如实提示。 */
function DeleteNoteButton({ date }: { date: string }) {
  const qc = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const mut = useMutation({
    mutationFn: deleteAdvisorNote,
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: [...NOTES_KEY] })
      setError(null)
      if (data.deleted) {
        setNotice(null)
      } else {
        // 幂等契约：笔记不存在也是 deleted=False，如实提示，不算失败
        setNotice(`笔记不存在（${data.date}），无需删除`)
      }
    },
    onError: (e: unknown) => {
      setNotice(null)
      setError(e instanceof Error ? e.message : '删除失败')
    },
  })
  return (
    <span className="inline-flex flex-col items-end">
      <Button
        type="button"
        variant="danger"
        size="sm"
        aria-label={`删除 ${date} 笔记`}
        disabled={mut.isPending}
        onClick={() => mut.mutate(date)}
      >
        {mut.isPending ? '删除中' : '删除'}
      </Button>
      {notice ? <span role="status" className="text-label text-sf-ink-3">{notice}</span> : null}
      {error ? <span role="alert" className="text-label text-sf-danger">{error}</span> : null}
    </span>
  )
}

/** 手动触发回填（POST backfill）。available=False 时原样展示后端 reason。 */
function BackfillSection() {
  const qc = useQueryClient()
  const [daysText, setDaysText] = useState('')
  const [result, setResult] = useState<string | null>(null)
  const mut = useMutation({
    mutationFn: () => {
      const days = Number.parseInt(daysText, 10)
      return backfillAdvisorNotes(Number.isFinite(days) && days > 0 ? days : undefined)
    },
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: [...NOTES_KEY] })
      if (data.available) {
        // 诚实红线：backfilled=null 时不渲染数字（洗成 0 条是撒谎），如实说无法确认
        if (typeof data.backfilled === 'number') {
          setResult(`✅ 回填完成，更新 ${data.backfilled} 条笔记`)
        } else {
          setResult('✅ 回填完成，但后端未返回回填条数，无法确认更新条数')
        }
      } else {
        // 真源不可用：原样展示后端 reason，绝不补 0 或伪造回填数
        setResult(`⚠️ 回填未执行（available=False）：${data.reason ?? '真源不可用'}`)
      }
    },
    onError: (e: unknown) => {
      setResult(e instanceof Error ? `⚠️ 回填失败：${e.message}` : '⚠️ 回填失败')
    },
  })
  return (
    <Card title="回填次日实际走势" right={<span className="text-label text-sf-ink-3">POST /v2/read/advisor-notes/backfill</span>}>
      <p className="text-xs text-sf-ink-3">
        后端从真源 data/shepherd_history.csv 回填每条笔记的「次日实际走势」（主口径 zt_prev_ret）。
        days 留空 = 全量。
      </p>
      <div className="flex items-end gap-2 flex-wrap">
        <label className="flow gap-1">
          <span className="text-label text-sf-ink-3">最近 N 天（选填）</span>
          <input
            aria-label="回填天数"
            type="number"
            min="1"
            value={daysText}
            onChange={(e) => setDaysText(e.target.value)}
            placeholder="全量"
            className={`${INPUT_CLS} w-32`}
          />
        </label>
        <Button type="button" variant="primary" size="sm" disabled={mut.isPending} onClick={() => mut.mutate()}>
          {mut.isPending ? '回填中…' : '执行回填'}
        </Button>
      </div>
      {result ? <p role="status" className="text-xs mt-2 text-sf-ink-2">{result}</p> : null}
    </Card>
  )
}

/** 回测查看（GET backtest，days 可调）。available=False 时原样展示后端 reason。 */
function BacktestSection() {
  // 诚实红线：空输入保持空串态，不 Number()||0 强洗成 0
  const [days, setDays] = useState<number | ''>(60)
  // pendingDays=0 表示尚未运行；点击「运行回测」写入目标天数后 enabled 才放行。
  // 不用 enabled:false + refetch：改 key 时 enabled:false 不会自动取数。
  const [pendingDays, setPendingDays] = useState(0)
  const q = useQuery({
    queryKey: ['read', 'advisor-notes-backtest', pendingDays],
    queryFn: () => getAdvisorNotesBacktest(pendingDays),
    enabled: pendingDays >= 1,
    staleTime: 0,
  })
  const data = q.data
  const acc = data?.analysis?.accuracy
  const daysInvalid = typeof days !== 'number' || days < 1 || days > 365

  return (
    <Card title="历史情绪回测" right={<span className="text-label text-sf-ink-3">GET /v2/read/advisor-notes/backtest</span>}>
      <div className="flex items-end gap-2 flex-wrap">
        <label className="flow gap-1">
          <span className="text-label text-sf-ink-3">回测天数（1~365）</span>
          <input
            aria-label="回测窗口天数"
            type="number"
            min="1"
            max="365"
            value={days}
            onChange={(e) => setDays(e.target.value === '' ? '' : Number(e.target.value))}
            className={`${INPUT_CLS} w-32`}
          />
        </label>
        <Button
          type="button"
          variant="primary"
          size="sm"
          disabled={daysInvalid || q.isFetching}
          onClick={() => {
            if (typeof days === 'number') setPendingDays(days)
          }}
        >
          {q.isFetching ? '回测中…' : '运行回测'}
        </Button>
      </div>
      {q.isError ? (
        <ErrorState
          message={q.error instanceof Error ? `回测失败：${q.error.message}` : '回测失败'}
          onRetry={() => void q.refetch()}
          retrying={q.isFetching}
        />
      ) : null}
      {data ? (
        data.available ? (
          <div className="flow mt-2">
            <p className="text-xs text-sf-ink-2">{data.summary}</p>
            {/* 诚实红线：统计缺失时如实展示「统计不可用」，绝不显示 0 样本/0 命中 */}
            {acc ? (
              <div className="text-xs text-sf-ink-3">
                样本 {acc.total} 个交易日
                {typeof acc.valid === 'number' ? `，其中 ${acc.valid} 日可判定次日走势` : ''}
                ，方向命中 {acc.hit} 次
                {typeof acc.rate === 'number' ? `（准确率 ${acc.rate}%）` : ''}
                。
              </div>
            ) : (
              <div className="text-xs text-sf-ink-3">
                统计不可用（后端未返回命中率统计）
                {data.reason ? `：${data.reason}` : ''}
              </div>
            )}
          </div>
        ) : (
          // 回测不可用：原样展示后端 reason，绝不伪造命中率
          <p role="alert" className="text-xs mt-2 text-sf-warn">
            ⚠️ 回测不可用：{data.reason ?? '后端未返回原因'}
          </p>
        )
      ) : null}
    </Card>
  )
}

/** 投研笔记面板：笔记列表 + 保存 + 删除 + 回填 + 回测。 */
export function AdvisorNotesPanel() {
  const q = useQuery({
    queryKey: [...NOTES_KEY],
    queryFn: getAdvisorNotes,
    staleTime: 0,
  })
  const data = q.data
  const notes = data?.notes ?? {}
  const dates = Object.keys(notes).sort((a, b) => (a < b ? 1 : -1))

  return (
    <div className="space-y-4" data-testid="advisor-notes-panel">
      <AdvisorNoteSaveForm />

      <Card
        title={
          typeof data?.count === 'number'
            ? `已有笔记（${data.count} 条）`
            : '已有笔记（条数未知）'
        }
        right={<span className="text-label text-sf-ink-3">data/shepherd_notes.json</span>}
      >
        <QueryState
          isLoading={q.isLoading}
          isError={q.isError}
          error={q.error}
          isEmpty={!!data && dates.length === 0}
          onRetry={() => void q.refetch()}
          retrying={q.isRefetching}
          loadingLabel="笔记加载中…"
          emptyLabel="暂无笔记"
          emptyHint="尚未保存任何情绪笔记（后端诚实降级：文件缺失/损坏返回空）"
        >
          <ul className="flow">
            {dates.map((d) => {
              const rec = notes[d] ?? {}
              const note = typeof rec.user_note === 'string' ? rec.user_note : ''
              const indicators = rec.indicators
              const indicatorKeys =
                indicators && typeof indicators === 'object' && !Array.isArray(indicators)
                  ? Object.keys(indicators as Record<string, unknown>).length
                  : 0
              const hasActual = 'actual_next' in rec
              return (
                <li key={d} className="flex items-start justify-between gap-2 border-b border-sf-line/60 pb-2">
                  <div className="flow gap-0.5 min-w-0">
                    <div className="text-body text-sf-ink">{d}</div>
                    {note ? <div className="text-xs text-sf-ink-2">{note}</div> : null}
                    <div className="text-label text-sf-ink-3">
                      指标 {indicatorKeys} 项
                      {'forecast' in rec ? ' · 含次日预判' : ''}
                      {hasActual ? ' · 已回填次日实际' : ' · 未回填次日实际'}
                    </div>
                  </div>
                  <DeleteNoteButton date={d} />
                </li>
              )
            })}
          </ul>
        </QueryState>
      </Card>

      <BackfillSection />
      <BacktestSection />
    </div>
  )
}
