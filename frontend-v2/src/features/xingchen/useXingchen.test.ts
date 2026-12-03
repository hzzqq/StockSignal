import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

vi.mock('@/api/chat', () => ({
  submitAiConsult: vi.fn(),
  submitAiResearch: vi.fn(),
  getAiConsultTask: vi.fn(),
  cancelAiConsult: vi.fn(),
  listConversations: vi.fn(),
  createConversation: vi.fn(),
  getConversationMessages: vi.fn(),
  saveConversationMessages: vi.fn(),
  deleteConversation: vi.fn(),
  exportConversationJson: vi.fn(),
  exportConversationMarkdown: vi.fn(),
  getChatHistory: vi.fn(),
}))

import {
  submitAiConsult,
  submitAiResearch,
  getAiConsultTask,
  cancelAiConsult,
  listConversations,
  createConversation,
  getConversationMessages,
  saveConversationMessages,
  deleteConversation,
  exportConversationMarkdown,
  getChatHistory,
} from '@/api/chat'
import { useXingchenStore, resetXingchen, buildRecentHistory } from './useXingchen'

const mockedSubmit = vi.mocked(submitAiConsult)
const mockedResearchSubmit = vi.mocked(submitAiResearch)
const mockedPoll = vi.mocked(getAiConsultTask)
const mockedCancel = vi.mocked(cancelAiConsult)

/** 造 N 轮真实 user/assistant 历史（content 即「历史i」）。 */
function seedHistory(n: number) {
  const messages = Array.from({ length: n }, (_, i) => ({
    id: `h-${i}`,
    kind: (i % 2 === 0 ? 'user' : 'assistant') as 'user' | 'assistant',
    role: i % 2 === 0 ? 'user' : 'assistant',
    content: `历史${i}`,
    status: 'done' as const,
    ts: i,
  }))
  useXingchenStore.setState({
    sessions: {
      's-h': { id: 's-h', messages, createdAt: 1, updatedAt: 2 },
    },
    order: ['s-h'],
    activeId: 's-h',
  })
  return messages
}

const RUNNING = {
  task_id: 't1',
  task_type: 'ai_consult',
  status: 'running',
  progress: 0.5,
  stage: 'analyzing',
  logs: [{ stage: 'analyzing', message: '演示进度', ts: 1 }],
  result: null,
}
const SUCCESS = {
  ...RUNNING,
  status: 'success',
  progress: 1,
  stage: 'done',
  result: { answer: '结论：看好', independent: true },
}

describe('useXingchen 提交+轮询', () => {
  beforeEach(() => {
    resetXingchen()
    mockedSubmit.mockReset()
    mockedResearchSubmit.mockReset()
    mockedPoll.mockReset()
    mockedCancel.mockReset()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('提交 → 轮询到 success → 回填 assistant 消息', async () => {
    mockedSubmit.mockResolvedValue('t1')
    mockedPoll.mockResolvedValueOnce(RUNNING as never).mockResolvedValueOnce(SUCCESS as never)

    vi.useFakeTimers()
    const p = useXingchenStore.getState().submitQuestion('茅台 600519 怎么样？')
    await vi.advanceTimersByTimeAsync(1500)
    await vi.advanceTimersByTimeAsync(1500)
    await p

    expect(mockedPoll).toHaveBeenCalledTimes(2)
    const st = useXingchenStore.getState()
    const sid = st.activeId
    const msgs = st.sessions[sid].messages
    expect(msgs).toHaveLength(2)
    expect(msgs[0].kind).toBe('user')
    expect(msgs[1].kind).toBe('assistant')
    expect(msgs[1].status).toBe('done')
    expect(msgs[1].content).toBe('结论：看好')
    expect(msgs[1].chips?.length).toBeGreaterThan(0)
  })

  it('缺分析标的 → 不提交后端，生成缺参追问', async () => {
    const p = useXingchenStore.getState().submitQuestion('你好')
    await p
    expect(mockedSubmit).not.toHaveBeenCalled()
    expect(mockedPoll).not.toHaveBeenCalled()
    const st = useXingchenStore.getState()
    const msgs = st.sessions[st.activeId].messages
    expect(msgs).toHaveLength(2)
    expect(msgs[1].kind).toBe('param-prompt')
  })

  it('取消 → 调 cancelAiConsult 并将流式消息置为 error', async () => {
    mockedSubmit.mockResolvedValue('t1')
    mockedPoll.mockResolvedValue(RUNNING as never)

    vi.useFakeTimers()
    const p = useXingchenStore.getState().submitQuestion('茅台 600519')
    // 推进微任务，使 runningTaskId 被设置（submitAiConsult resolve + set）
    await vi.advanceTimersByTimeAsync(0)
    await useXingchenStore.getState().cancelCurrent()

    expect(mockedCancel).toHaveBeenCalledWith('t1')
    const st = useXingchenStore.getState()
    const msgs = st.sessions[st.activeId].messages
    const a = msgs.find((m) => m.kind === 'assistant')
    expect(a?.status).toBe('error')
    expect(a?.errors?.[0]).toBe('已停止等待')

    // 取消后轮询必须停手：推进多轮间隔也不再取任务，循环自然结束
    await vi.advanceTimersByTimeAsync(5000)
    await p
    expect(mockedPoll).not.toHaveBeenCalled()
  })

  it('取消后迟到的 success 不覆盖「已停止等待」', async () => {
    mockedSubmit.mockResolvedValue('t1')
    // 若循环未中止，这一轮会拿到 success 并把消息改回 done
    mockedPoll.mockResolvedValue(SUCCESS as never)

    vi.useFakeTimers()
    const p = useXingchenStore.getState().submitQuestion('茅台 600519')
    await vi.advanceTimersByTimeAsync(0)
    await useXingchenStore.getState().cancelCurrent()
    await vi.advanceTimersByTimeAsync(5000)
    await p

    expect(mockedPoll).not.toHaveBeenCalled()
    const st = useXingchenStore.getState()
    expect(st.runningTaskId).toBeNull()
    const a = st.sessions[st.activeId].messages.find((m) => m.kind === 'assistant')!
    expect(a.status).toBe('error')
    expect(a.errors?.[0]).toBe('已停止等待')
    expect(a.content).toBe('')
  })

  // 多轮承接回归：此前 submitAiConsult / submitAiResearch 均不带 history，
  // 后端 ai_answer 读不到 context['history']，追问永远断片。
  it('buildRecentHistory：过滤 tool/空内容、只取尾部 8 条', () => {
    const messages = [
      { id: 't', kind: 'tool', role: 'tool', content: '不应进历史', status: 'done' },
      ...Array.from({ length: 9 }, (_, i) => ({
        id: `u-${i}`, kind: 'user', role: 'user', content: `Q${i}`, status: 'done',
      })),
      { id: 'e', kind: 'assistant', role: 'assistant', content: '  ', status: 'done' },
    ]
    const history = buildRecentHistory(messages as never)
    expect(history).toHaveLength(8)
    expect(history[0].content).toBe('Q1')
    expect(history.every((h) => h.role === 'user')).toBe(true)
  })

  it('quick 模式：带上最近 8 轮历史，且不含本轮问题', async () => {
    seedHistory(10)
    mockedSubmit.mockResolvedValue('t1')
    mockedPoll.mockResolvedValueOnce(SUCCESS as never)

    vi.useFakeTimers()
    const p = useXingchenStore.getState().submitQuestion('本轮问题')
    await vi.advanceTimersByTimeAsync(1500)
    await p

    expect(mockedSubmit).toHaveBeenCalledTimes(1)
    const cfg = mockedSubmit.mock.calls[0][0]
    const history = (cfg.context as { history?: { role: string; content: string }[] } | undefined)?.history
    expect(history).toHaveLength(8)
    expect(history?.[0]).toEqual({ role: 'user', content: '历史2' })
    expect(history?.[7]).toEqual({ role: 'assistant', content: '历史9' })
    expect(history?.some((h) => h.content === '本轮问题')).toBe(false)
  })

  it('research 模式：history 同样切片到 ≤8 并走顶层 history 字段', async () => {
    seedHistory(9)
    mockedResearchSubmit.mockResolvedValue('t2')
    mockedPoll.mockResolvedValueOnce(SUCCESS as never)
    useXingchenStore.getState().setMode('research')

    vi.useFakeTimers()
    const p = useXingchenStore.getState().submitQuestion('本轮研究')
    await vi.advanceTimersByTimeAsync(1500)
    await p

    expect(mockedResearchSubmit).toHaveBeenCalledTimes(1)
    const cfg = mockedResearchSubmit.mock.calls[0][0]
    expect(cfg.history).toHaveLength(8)
    expect(cfg.history?.[0].content).toBe('历史1')
    expect(cfg.history?.[7].content).toBe('历史8')
    expect(mockedSubmit).not.toHaveBeenCalled()
  })

  it('首轮无历史 → 不下发 context / history，payload 形状不变', async () => {
    mockedSubmit.mockResolvedValue('t1')
    mockedPoll.mockResolvedValueOnce(SUCCESS as never)

    vi.useFakeTimers()
    const p = useXingchenStore.getState().submitQuestion('茅台 600519 怎么样？')
    await vi.advanceTimersByTimeAsync(1500)
    await p

    const cfg = mockedSubmit.mock.calls[0][0]
    expect(cfg.context).toBeUndefined()
  })

  it('提交成功 → 写入 analysisMeta（标的/风格/维度）+ fresh 标记', async () => {
    mockedSubmit.mockResolvedValue('t1')
    mockedPoll.mockResolvedValueOnce(RUNNING as never).mockResolvedValueOnce(SUCCESS as never)

    vi.useFakeTimers()
    const p = useXingchenStore.getState().submitQuestion('茅台 600519 怎么样？')
    await vi.advanceTimersByTimeAsync(1500)
    await vi.advanceTimersByTimeAsync(1500)
    await p

    const st = useXingchenStore.getState()
    const a = st.sessions[st.activeId].messages.find((m) => m.kind === 'assistant')!
    // fresh：交给组件层做流式揭示
    expect(a.fresh).toBe(true)
    // 全面化外壳元数据
    expect(a.analysisMeta?.topic).toBe('600519')
    expect(a.analysisMeta?.styleLabel).toBe('快速研判') // 默认 style=quick
    expect(a.analysisMeta?.dimensions).toHaveLength(6) // analyze 维度框架
    expect(a.analysisMeta?.dimensions[0].label).toBe('基本面')
  })
})

describe('useXingchen 多会话持久化', () => {
  beforeEach(() => {
    resetXingchen()
    vi.mocked(listConversations).mockReset()
    vi.mocked(getConversationMessages).mockReset()
    vi.mocked(createConversation).mockReset()
    vi.mocked(deleteConversation).mockReset()
    vi.mocked(deleteConversation).mockResolvedValue(undefined)
    vi.mocked(exportConversationMarkdown).mockReset()
    vi.mocked(getChatHistory).mockReset()
  })

  it('bootstrap：列表非空 → 建会话并拉取首条消息', async () => {
    vi.mocked(listConversations).mockResolvedValue({
      conversations: [{ id: 5, title: '茅台研判', updated_at: '2026-11-13T10:00:00Z' }],
    } as never)
    vi.mocked(getConversationMessages).mockResolvedValue({
      id: 5,
      title: '茅台研判',
      messages: [{ role: 'user', content: '分析茅台', ts: 1763023200 }],
    } as never)

    await useXingchenStore.getState().bootstrap()

    const st = useXingchenStore.getState()
    expect(st.order).toContain('s-5')
    expect(st.activeId).toBe('s-5')
    const s = st.sessions['s-5']
    expect(s.convId).toBe(5)
    expect(s.loaded).toBe(true)
    expect(s.messages).toHaveLength(1)
    expect(s.messages[0].kind).toBe('user')
  })

  it('bootstrap：列表 404 → 回退旧单记录历史', async () => {
    vi.mocked(listConversations).mockRejectedValue(new Error('404'))
    vi.mocked(getChatHistory).mockResolvedValue({
      messages: [{ role: 'user', content: '旧历史', ts: 1763023200 }],
    } as never)

    await useXingchenStore.getState().bootstrap()

    const st = useXingchenStore.getState()
    expect(st.order).toContain('s-legacy')
    expect(st.activeId).toBe('s-legacy')
    expect(st.sessions['s-legacy'].messages[0].content).toBe('旧历史')
  })

  it('openConversation：拉取会话消息并标记 loaded', async () => {
    useXingchenStore.setState({
      sessions: {
        's-9': { id: 's-9', convId: 9, messages: [], createdAt: 1, updatedAt: 1, loaded: false },
      },
      order: ['s-9'],
      activeId: 's-9',
    })
    vi.mocked(getConversationMessages).mockResolvedValue({
      id: 9,
      title: '已读',
      messages: [{ role: 'assistant', content: '你好', ts: 1 }],
    } as never)

    await useXingchenStore.getState().openConversation(9)
    const s = useXingchenStore.getState().sessions['s-9']
    expect(s.loaded).toBe(true)
    expect(s.messages[0].kind).toBe('assistant')
  })

  it('deleteSession：有 convId → 调 deleteConversation', async () => {
    useXingchenStore.setState({
      sessions: {
        's-3': { id: 's-3', convId: 3, messages: [], createdAt: 1, updatedAt: 1 },
      },
      order: ['s-3'],
      activeId: 's-3',
    })
    await useXingchenStore.getState().deleteSession('s-3')
    expect(deleteConversation).toHaveBeenCalledWith(3)
    expect(useXingchenStore.getState().sessions['s-3']).toBeUndefined()
  })

  it('exportSession：markdown → 调 exportConversationMarkdown', async () => {
    useXingchenStore.setState({
      sessions: {
        's-7': { id: 's-7', convId: 7, title: '对话7', messages: [], createdAt: 1, updatedAt: 1 },
      },
      order: ['s-7'],
    })
    vi.mocked(exportConversationMarkdown).mockResolvedValue('# 对话7\n\n')
    await useXingchenStore.getState().exportSession('s-7', 'markdown')
    expect(exportConversationMarkdown).toHaveBeenCalledWith(7)
  })
})

describe('useXingchen 自动保存失败留痕', () => {
  let warnSpy: ReturnType<typeof vi.spyOn>

  beforeEach(() => {
    resetXingchen()
    vi.mocked(saveConversationMessages).mockReset()
    warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})
  })
  afterEach(() => {
    vi.useRealTimers()
    warnSpy.mockRestore()
  })

  it('保存失败 → console.warn 留痕含 sid/convId，不外抛且不泄漏消息正文', async () => {
    const SECRET = '绝密用户正文G1SECRET'
    useXingchenStore.setState({
      sessions: {
        's-g1': {
          id: 's-g1',
          convId: 42,
          messages: [
            { id: 'u-g1', kind: 'user', role: 'user', content: SECRET, status: 'done', ts: 1 },
          ],
          createdAt: 1,
          updatedAt: 1,
        },
      },
      order: ['s-g1'],
      activeId: 's-g1',
    })
    vi.mocked(saveConversationMessages).mockRejectedValue(new Error('后端500-保存失败'))

    vi.useFakeTimers()
    // 「你好」→ needsParam 分支直接 scheduleSave(sid, convId)，convId 复用已建会话
    await useXingchenStore.getState().submitQuestion('你好')
    // 推进超过 SAVE_DEBOUNCE(800ms)，触发防抖保存
    await vi.advanceTimersByTimeAsync(900)

    expect(saveConversationMessages).toHaveBeenCalledTimes(1)
    expect(saveConversationMessages).toHaveBeenCalledWith(42, expect.any(Array))

    // ① 留痕被调用，且参数含 sid/convId（Error 用 message 取值，对象走 JSON）
    expect(warnSpy).toHaveBeenCalledTimes(1)
    const warnText = warnSpy.mock.calls[0]
      .map((a: unknown) => (a instanceof Error ? a.message : typeof a === 'string' ? a : JSON.stringify(a)))
      .join(' ')
    expect(warnText).toContain('s-g1')
    expect(warnText).toContain('42')

    // ② rejection 不外抛：store 状态不受影响，消息仍在
    const s = useXingchenStore.getState().sessions['s-g1']
    expect(s).toBeDefined()
    expect(s.messages.some((m) => m.content === SECRET)).toBe(true)

    // ③ 不把对话正文写进控制台
    expect(warnText).not.toContain(SECRET)
    expect(warnText).not.toContain('你好')
  })
})

