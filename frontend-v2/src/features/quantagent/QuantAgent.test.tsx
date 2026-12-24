// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { QuantAgentTask } from '@/api/schemas/read'
import { QuantAgent, agentState, verdictColor } from './QuantAgent'

vi.mock('@/lib/queries', () => ({ useQuantAgentFlow: vi.fn() }))
vi.mock('@/lib/queries/quantagent', () => ({
  useQuantTask: vi.fn(),
  useSubmitQuantResearch: vi.fn(),
  useCancelQuantTask: vi.fn(),
}))

import { useQuantAgentFlow } from '@/lib/queries'
import {
  useCancelQuantTask,
  useQuantTask,
  useSubmitQuantResearch,
} from '@/lib/queries/quantagent'

const mockedFlow = vi.mocked(useQuantAgentFlow)
const mockedTask = vi.mocked(useQuantTask)
const mockedSubmit = vi.mocked(useSubmitQuantResearch)
const mockedCancel = vi.mocked(useCancelQuantTask)

const asState = <T,>(o: Record<string, unknown>) => o as unknown as T

const flow = {
  agents: [
    { key: 'data', icon: '📡', name: '数据采集', cls: 'DataAgent' },
    { key: 'fundamental', icon: '🏢', name: '基本面分析', cls: 'FundamentalAgent' },
    { key: 'technical', icon: '📈', name: '技术面分析', cls: 'TechnicalAgent' },
    { key: 'sentiment', icon: '💬', name: '舆情分析', cls: 'SentimentAgent' },
    { key: 'risk', icon: '🛡️', name: '风控评估', cls: 'RiskAgent' },
    { key: 'rag_inject', icon: '🧠', name: 'FinRAG 复盘记忆', cls: 'FinRAG' },
    { key: 'chief', icon: '🏁', name: '首席决策', cls: 'ChiefAgent' },
  ],
  debate: [
    { key: 'debate_bull', icon: '🐂', name: '牛派首席' },
    { key: 'debate_bear', icon: '🐻', name: '熊派首席' },
    { key: 'debate_risk', icon: '🛡️', name: '风控首席' },
    { key: 'debate_mod', icon: '⚖️', name: '主持合成' },
  ],
}

const runningTask: QuantAgentTask = {
  task_id: 't1',
  task_type: 'quant_research',
  status: 'running',
  progress: 45,
  stage: 'technical',
  logs: [{ stage: 'technical', message: '计算 RSI 与量比', ts: 1 }],
}

const successTask: QuantAgentTask = {
  task_id: 't2',
  task_type: 'quant_research',
  status: 'success',
  result: {
    chief_report: {
      verdict: '看多', composite: 78, target_price: 1800, stop_price: 1450,
      rationale: '技术面与基本面共振。',
    },
    debate: [{ icon: '🐂', name: '牛派首席', lean: '看多', text: '订单增长。' }],
    technical_report: { text: '站上 MA20。' },
    fundamental_report: { text: 'ROE 24%。' },
    sentiment_report: { text: '舆情偏正面。' },
    risk_report: { text: '注意回撤。' },
    rag_context: '历史复盘：类似形态后 5 日胜率 60%。',
    trace: [{ node: 'TechnicalAgent', log: '完成' }],
    errors: [],
    used_real_data: true,
    used_llm: false,
  },
}

function installMutations() {
  const submitMutate = vi.fn()
  const cancelMutate = vi.fn()
  mockedSubmit.mockReturnValue(asState({ mutate: submitMutate, isPending: false, error: null }))
  mockedCancel.mockReturnValue(asState({ mutate: cancelMutate, isPending: false, error: null }))
  return { submitMutate, cancelMutate }
}

beforeEach(() => {
  vi.clearAllMocks()
  mockedTask.mockReturnValue(asState({ data: undefined, isError: false, error: null }))
})

describe('QuantAgent · 页面', () => {
  it('阶段元信息加载中显示占位', () => {
    mockedFlow.mockReturnValue(asState({ isLoading: true }))
    installMutations()
    render(<QuantAgent />)
    expect(screen.getByRole('status')).toBeTruthy()
  })

  it('阶段元信息失败显示错误态', () => {
    mockedFlow.mockReturnValue(asState({ isError: true, error: new Error('flow down') }))
    installMutations()
    render(<QuantAgent />)
    expect(screen.getByRole('alert').textContent).toContain('flow down')
  })

  it('代码非法时按钮禁用；合法时提交正确 payload', () => {
    mockedFlow.mockReturnValue(asState({ data: flow }))
    const { submitMutate } = installMutations()
    render(<QuantAgent />)
    const input = screen.getByPlaceholderText('如 600519')
    const submitBtn = screen.getByRole('button', { name: '发起多智能体投研' })
    expect((submitBtn as HTMLButtonElement).disabled).toBe(false)

    fireEvent.change(input, { target: { value: '123' } })
    expect((submitBtn as HTMLButtonElement).disabled).toBe(true)

    fireEvent.change(input, { target: { value: '600519' } })
    fireEvent.click(submitBtn)
    expect(submitMutate).toHaveBeenCalledWith(
      {
        ticker: '600519', engine: 'auto', use_browser: true, use_rag: true,
        force_human_review: false, human_approval_enabled: false,
      },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    )
  })

  it('运行中显示进度/当前阶段/日志', () => {
    mockedFlow.mockReturnValue(asState({ data: flow }))
    mockedTask.mockReturnValue(asState({ data: runningTask, isError: false, error: null }))
    installMutations()
    render(<QuantAgent />)
    expect(screen.getByText(/多智能体协作中 · 45%/)).toBeTruthy()
    expect(screen.getByText(/当前：技术面分析/)).toBeTruthy()
    expect(screen.getByText(/计算 RSI 与量比/)).toBeTruthy()
    expect(screen.getByText(/实时协作日志（1 条）/)).toBeTruthy()
  })

  it('成功态渲染结论/目标价/四类报告/辩论', () => {
    mockedFlow.mockReturnValue(asState({ data: flow }))
    mockedTask.mockReturnValue(asState({ data: successTask, isError: false, error: null }))
    installMutations()
    render(<QuantAgent />)
    expect(screen.getByText('看多')).toBeTruthy()
    expect(screen.getByText('78')).toBeTruthy()
    expect(screen.getByText('¥1800')).toBeTruthy()
    expect(screen.getByText('站上 MA20。')).toBeTruthy()
    expect(screen.getByText('订单增长。')).toBeTruthy()
    expect(screen.getByText(/类似形态后 5 日胜率/)).toBeTruthy()
    // 缺失字段不补 0：止损有值、但错误列表为空时无「运行提示」卡
    expect(screen.queryByText('运行提示')).toBeNull()
  })

  it('失败态如实展示后端原因', () => {
    mockedFlow.mockReturnValue(asState({ data: flow }))
    mockedTask.mockReturnValue(asState({
      data: { ...runningTask, status: 'error', error: 'LLM 超时' },
      isError: false, error: null,
    }))
    installMutations()
    render(<QuantAgent />)
    expect(screen.getByRole('alert').textContent).toContain('LLM 超时')
  })
})

describe('QuantAgent · 纯函数', () => {
  it('agentState：成功全 done；运行中按阶段推进；辩论阶段 chief 进行中', () => {
    const stages = flow.agents.map((a) => a.key)
    expect(agentState(0, 'technical', stages, 'success')).toBe('done')
    expect(agentState(0, 'technical', stages, 'running')).toBe('done')
    expect(agentState(2, 'technical', stages, 'running')).toBe('running')
    expect(agentState(4, 'technical', stages, 'running')).toBe('waiting')
    expect(agentState(6, 'debate_bull', stages, 'running')).toBe('running')
    expect(agentState(0, '', stages, 'pending')).toBe('waiting')
  })

  it('verdictColor：看多红 / 看空绿 / 持有琥珀', () => {
    expect(verdictColor('看多')).toBe('var(--ss-up-ink)')
    expect(verdictColor('看空')).toBe('var(--ss-down-ink)')
    expect(verdictColor('持有')).toBe('var(--color-sf-warn)')
  })
})

describe('QuantAgent · 深链（T-1352）', () => {
  const TASK = '3f2b8c1e-9d4a-4b6f-8c2d-7e5a1b0f9c33'

  it('?task= 入边：打开即轮询该任务并直接看到报告（不再是一张空表单）', () => {
    mockedFlow.mockReturnValue(asState({ data: flow }))
    mockedTask.mockReturnValue(asState({ data: successTask, isError: false, error: null }))
    installMutations()
    render(<QuantAgent search={{ task: TASK }} />)
    expect(mockedTask).toHaveBeenCalledWith(TASK)
    expect(screen.getByText('看多')).toBeTruthy()
    expect(screen.getByText('¥1800')).toBeTruthy()
  })

  it('发起参数入边：代码与三个开关回填，且高级区自动展开（否则看不见被恢复的设置）', () => {
    mockedFlow.mockReturnValue(asState({ data: flow }))
    installMutations()
    render(
      <QuantAgent
        search={{ ticker: '000002', engine: 'crewai', browser: false, rag: false, human: true }}
      />,
    )
    expect((screen.getByPlaceholderText('如 600519') as HTMLInputElement).value).toBe('000002')
    expect((screen.getByRole('combobox') as HTMLSelectElement).value).toBe('crewai')
    expect((screen.getByLabelText(/FinBrowser 采集/) as HTMLInputElement).checked).toBe(false)
    expect((screen.getByLabelText(/FinRAG 记忆/) as HTMLInputElement).checked).toBe(false)
    expect((screen.getByLabelText(/强制人工复核/) as HTMLInputElement).checked).toBe(true)
  })

  it('发起成功后回写任务 id + 本次参数（刷新/换设备回到同一份视图）', () => {
    mockedFlow.mockReturnValue(asState({ data: flow }))
    mockedTask.mockReturnValue(asState({ data: undefined, isError: false, error: null }))
    const onSearchChange = vi.fn()
    const submitMutate = vi.fn((_body: unknown, opts?: { onSuccess?: (id: string) => void }) =>
      opts?.onSuccess?.(TASK),
    )
    mockedSubmit.mockReturnValue(asState({ mutate: submitMutate, isPending: false, error: null }))
    mockedCancel.mockReturnValue(asState({ mutate: vi.fn(), isPending: false, error: null }))
    render(<QuantAgent onSearchChange={onSearchChange} />)

    fireEvent.click(screen.getByRole('button', { name: '发起多智能体投研' }))
    expect(onSearchChange).toHaveBeenCalledWith({ task: TASK })
    // 任务卡片里能直接看到 id（与 URL 一致）
    expect(screen.getByText(`任务 ${TASK}`)).toBeTruthy()
  })
})
