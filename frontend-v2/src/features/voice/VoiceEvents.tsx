import { useRef, useState } from 'react'
import type { VoiceCard, VoiceTranscribe } from '@/api/schemas/read'
import {
  useClearVoiceEvents,
  useSaveVoiceToDb,
  useTranscribeVoiceEvent,
  useVoiceEvents,
} from '@/lib/queries/voice'
import { Card } from '@/shared/ui/Card'
import { QueryState } from '@/shared/ui/States'

/**
 * 87 语音事件（v1 → v2 迁移，2026-12-06）。
 *
 * 上传音频 → ASR 转写 → 确定性规则标注（事件性质 / 时间敏感度 / 情绪倾向）→ 落盘。
 * 红线：未配置 key / 端点不支持 audio / 转写失败 → 如实降级，绝不编造转写与结论、不落盘。
 * v1 的浏览器内录音由 v2 的文件上传（移动端可调用录音）承接；ASR 依赖支持 whisper 的端点。
 */

export function VoiceEvents() {
  const history = useVoiceEvents(20)
  const transcribe = useTranscribeVoiceEvent()
  const clear = useClearVoiceEvents()
  const saveDb = useSaveVoiceToDb()

  const inputRef = useRef<HTMLInputElement | null>(null)
  const [result, setResult] = useState<VoiceTranscribe | null>(null)
  const [ticker, setTicker] = useState('')
  const [confirmClear, setConfirmClear] = useState(false)

  const pickFile = (file: File | undefined) => {
    if (!file) return
    setResult(null)
    transcribe.mutate(file, { onSuccess: (data) => setResult(data) })
    if (inputRef.current) inputRef.current.value = ''
  }

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">语音事件</h2>
        <span className="text-label text-sf-ink-3">
          数据源 /voice-events（按登录用户隔离存档）
        </span>
      </div>
      <p className="text-label text-sf-ink-3">
        说一段市场事件（如「XX 公司中标大合同」「某行业突发停产」），自动转写并标注
        「硬逻辑 / 题材炒作 / 时间敏感度 / 情绪倾向」。需配置支持 whisper 的端点；
        否则按具体原因如实降级，绝不编造转写文本或事件结论。
      </p>

      <Card title="上传 / 录制音频">
        <input
          ref={inputRef}
          type="file"
          aria-label="上传或录制音频文件"
          accept="audio/*"
          capture
          onChange={(e) => pickFile(e.target.files?.[0])}
          className="text-body text-sf-ink-2"
        />
        <p className="mt-2 text-label text-sf-ink-3">
          支持上传音频文件；手机端点击后可直接录音。转写失败不会写入历史存档。
        </p>
        {transcribe.isPending && (
          <div role="status" className="mt-2 text-body text-sf-ink-3">转写中…</div>
        )}
        {transcribe.error && (
          <div role="alert" className="mt-2 text-body text-sf-warn">
            转写请求失败：{transcribe.error.message}
          </div>
        )}
        {result && <TranscribeResult data={result} />}
      </Card>

      {result?.ok && result.entry && (
        <Card title="存入事件追踪主表">
          <p className="text-label text-sf-ink-3">
            标题取转写文本（&gt;50 字截断）；事件类型由情绪倾向映射（无法判定强度时用「小」档，不冒充大档）。
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <input
              value={ticker}
              onChange={(e) => setTicker(e.target.value)}
              placeholder="关联股票代码（可空，如 601088）"
              className="w-64 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
            <button
              type="button"
              disabled={saveDb.isPending || (!!ticker && !/^\d{6}$/.test(ticker))}
              onClick={() =>
                saveDb.mutate(
                  { ...result.entry!, ticker: ticker.trim() },
                  { onSuccess: () => setTicker('') },
                )
              }
              className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50"
            >
              {saveDb.isPending ? '写入中…' : '写入主表'}
            </button>
          </div>
          {!!ticker && !/^\d{6}$/.test(ticker) && (
            <div className="mt-1 text-label text-sf-warn">股票代码须为 6 位数字，或留空。</div>
          )}
          {saveDb.error && (
            <div role="alert" className="mt-2 text-body text-sf-warn">
              写入失败：{saveDb.error.message}
            </div>
          )}
          {saveDb.data && (
            <div className={`mt-2 text-body ${saveDb.data.ok ? 'text-sf-ink-2' : 'text-sf-warn'}`}>
              {saveDb.data.message}
            </div>
          )}
        </Card>
      )}

      <Card title="历史语音事件（新的在前）">
        <QueryState
          isLoading={history.isLoading}
          isError={history.isError}
          error={history.error}
          isEmpty={!!history.data && history.data.items.length === 0}
          emptyLabel="暂无语音事件存档"
          emptyHint="上传并成功转写后会按登录用户存档，跨会话可复核"
          onRetry={() => history.refetch()}
          retrying={history.isRefetching}
        >
          {history.data && history.data.items.length > 0 ? (
            <div className="flow">
              {history.data.items.map((h, i) => (
                <div key={`${h.ts ?? ''}-${i}`} className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2">
                  <div className="text-label text-sf-ink-3">{h.ts || '—'}</div>
                  <div className="text-body text-sf-ink">{h.text}</div>
                  {(h.event || h.urgency || h.sentiment) && (
                    <div className="mt-1 flex flex-wrap gap-2 text-label text-sf-ink-3">
                      {h.event && <span className="rounded-tile bg-sf-surface px-2 py-0.5">事件：{h.event}</span>}
                      {h.urgency && <span className="rounded-tile bg-sf-surface px-2 py-0.5">时效：{h.urgency}</span>}
                      {h.sentiment && <span className="rounded-tile bg-sf-surface px-2 py-0.5">情绪：{h.sentiment}</span>}
                    </div>
                  )}
                </div>
              ))}
              {confirmClear ? (
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => clear.mutate(undefined, { onSettled: () => setConfirmClear(false) })}
                    disabled={clear.isPending}
                    className="rounded-tile border border-sf-warn px-3 py-1.5 text-body text-sf-warn disabled:opacity-50"
                  >
                    {clear.isPending ? '清空中…' : '确认清空全部'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmClear(false)}
                    className="rounded-tile border border-sf-line px-3 py-1.5 text-body text-sf-ink-2 hover:border-sf-accent"
                  >
                    取消
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setConfirmClear(true)}
                  className="rounded-tile border border-sf-line px-3 py-1.5 text-body text-sf-ink-2 hover:border-sf-warn"
                >
                  清空历史语音事件
                </button>
              )}
              {clear.error && (
                <div role="alert" className="text-body text-sf-warn">清空失败：{clear.error.message}</div>
              )}
              {clear.data && (
                <div className="text-body text-sf-ink-2">已清除 {clear.data.cleared} 条。</div>
              )}
            </div>
          ) : null}
        </QueryState>
      </Card>

      <div className="text-label text-sf-ink-3">
        口径与来源：转写依赖 STARFIELD_LLM_API_KEY 且 base_url 支持 whisper；
        事件性质/时间敏感度/情绪倾向均为确定性词表规则，非模型洞见。转写失败不落盘、不编造。非投资建议。
      </div>
    </div>
  )
}

function TranscribeResult({ data }: { data: VoiceTranscribe }) {
  if (!data.ok) {
    return (
      <div role="alert" className="mt-3 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2 text-body text-sf-warn">
        {data.message}（转写文本与事件结论均不编造）
      </div>
    )
  }
  const card: VoiceCard | null | undefined = data.card
  return (
    <div className="mt-3 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2">
      <div className="text-label text-sf-ink-3">转写：</div>
      <div className="text-body text-sf-ink">{data.text}</div>
      {card && <CardTags card={card} />}
      <div className="mt-2 text-label text-sf-ink-3">
        {data.saved ? '💾 已存档（当前用户专属，跨会话可复核）' : '⚠️ 本机存档失败，本次标注仅当前会话可见'}
      </div>
    </div>
  )
}

function CardTags({ card }: { card: VoiceCard }) {
  const hard = card.factors.hard_logic
  const urgency = card.urgency
  const sentiment = card.sentiment
  const tags: Array<{ label: string; value: string }> = []
  if (hard?.status === 'ok' && hard.hard_logic) {
    tags.push({ label: '事件性质', value: hard.hard_logic })
  } else if (hard?.reason) {
    tags.push({ label: '事件性质', value: hard.reason })
  }
  if (urgency.level !== 'neutral') tags.push({ label: '时间敏感度', value: urgency.label })
  if (sentiment.lean !== 'neutral') tags.push({ label: '情绪倾向', value: sentiment.label })

  return (
    <div className="mt-2 flex flex-wrap gap-2">
      {tags.length === 0 ? (
        <span className="text-label text-sf-ink-3">（无明确因子命中，转写文本已保留）</span>
      ) : (
        tags.map((t) => (
          <span key={t.label} className="rounded-tile border border-sf-line px-2 py-0.5 text-label text-sf-ink-2">
            {t.label}：{t.value}
          </span>
        ))
      )}
      {hard?.evidence && hard.evidence.length > 0 && (
        <span className="text-label text-sf-ink-3">命中证据：{hard.evidence.join('、')}</span>
      )}
    </div>
  )
}
