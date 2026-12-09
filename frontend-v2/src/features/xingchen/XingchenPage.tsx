import { useEffect, useRef, useState } from 'react'
import { useXingchen } from './useXingchen'
import { ConversationSidebar } from './ConversationSidebar'
import { ChatPanel } from './ChatPanel'
import { RetestButton } from '@/shared/ui/RetestButton'

/** 星辰 AI 页面容器：左侧会话侧栏 + 右侧对话面板。 */
export function XingchenPage() {
  const {
    bootstrap, active, style, mode, model, isRunning, booting,
    setStyle, setMode, submitQuestion, cancelCurrent, clearSession,
  } = useXingchen()
  const booted = useRef(false)
  // 清空确认态绑定具体会话 id：切换会话即自然失效，无需 effect 里 setState。
  const [confirmingClearId, setConfirmingClearId] = useState<string | null>(null)
  const [clearError, setClearError] = useState<{ id: string; msg: string } | null>(null)

  useEffect(() => {
    if (!booted.current) {
      booted.current = true
      void bootstrap()
    }
  }, [bootstrap])

  const messages = active?.messages ?? []

  const confirmingClear = !!active && confirmingClearId === active.id

  async function doClear() {
    if (!active?.id) return
    const id = active.id
    try {
      await clearSession(id)
      setClearError(null)
    } catch (e) {
      setClearError({ id, msg: e instanceof Error ? e.message : '清空失败，请重试' })
    } finally {
      setConfirmingClearId(null)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="mb-2 flex flex-wrap items-center gap-3">
        {booting && (
          <span role="status" className="text-label text-sf-ink-3">
            正在载入历史会话…
          </span>
        )}
        <RetestButton
          label="重新载入会话"
          loading={booting}
          onRetest={() => { void bootstrap() }}
          hint="重取会话列表；不改写历史消息"
        />
        {active && messages.length > 0 && (
          confirmingClear ? (
            <span className="flex items-center gap-2 text-label text-sf-ink-2">
              确认清空当前对话？
              <button
                type="button"
                aria-label="确认清空当前对话"
                onClick={() => { void doClear() }}
                className="rounded-md border border-sf-warn px-2 py-1 text-sf-warn hover:bg-sf-warn/10"
              >
                确认清空
              </button>
              <button
                type="button"
                onClick={() => setConfirmingClearId(null)}
                className="rounded-md border border-sf-line px-2 py-1 text-sf-ink-2 hover:border-sf-accent"
              >
                取消
              </button>
            </span>
          ) : (
            <button
              type="button"
              aria-label="清空当前对话"
              onClick={() => { if (active?.id) setConfirmingClearId(active.id) }}
              className="rounded-md border border-sf-line px-2 py-1 text-label text-sf-ink-2 hover:border-sf-warn hover:text-sf-warn"
            >
              🗑️ 清空当前对话
            </button>
          )
        )}
        {clearError && clearError.id === active?.id && (
          <span role="alert" className="text-label text-sf-danger">{clearError.msg}</span>
        )}
      </div>
      {/* 窄屏纵向堆叠：会话列表在上（限高可滚动），聊天区占满剩余高度；
          桌面端恢复「左列表 + 右聊天」两栏。此前窄屏仍按 w-64 固定左栏，
          聊天区只剩几十像素，空态引导被挤成竖排且右侧被裁切。 */}
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <div className="max-h-[38vh] w-full shrink-0 overflow-y-auto border-b border-sf-line bg-sf-surface md:max-h-none md:w-64 md:overflow-visible md:border-b-0 md:border-r">
          <ConversationSidebar />
        </div>
        <div className="min-h-0 min-w-0 flex-1">
          <ChatPanel
            messages={messages}
            model={model}
            style={style}
            mode={mode}
            isRunning={isRunning}
            onStyleChange={setStyle}
            onModeChange={setMode}
            onSend={submitQuestion}
            onStop={cancelCurrent}
            onPickChip={(c) => submitQuestion(c)}
            onPickParam={(p) => submitQuestion(p)}
          />
        </div>
      </div>
    </div>
  )
}
