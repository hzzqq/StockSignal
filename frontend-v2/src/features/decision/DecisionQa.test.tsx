// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { DecisionQa } from './DecisionQa'

vi.mock('@/lib/queries/smartScreener', () => ({ useDecisionQa: vi.fn() }))

import { useDecisionQa } from '@/lib/queries/smartScreener'

const mocked = vi.mocked(useDecisionQa)
const asState = (o: Record<string, unknown>) => o as unknown as ReturnType<typeof useDecisionQa>

beforeEach(() => vi.clearAllMocks())

describe('DecisionQa · 页面', () => {
  it('渲染输入与快捷问题', () => {
    mocked.mockReturnValue(asState({ data: undefined, isLoading: false, isError: false }))
    render(<DecisionQa />)
    expect(screen.getByPlaceholderText(/今天仓位多少/)).toBeTruthy()
    // 输入框必须有可访问名称（placeholder 不是名称；2026-12-11 语义巡检命中）
    expect(screen.getByLabelText('决策问答提问')).toBeTruthy()
    expect(screen.getByRole('button', { name: '今天仓位多少？' })).toBeTruthy()
  })

  it('点击快捷问题会以该问题发起查询', () => {
    mocked.mockReturnValue(asState({ data: undefined, isLoading: false, isError: false }))
    render(<DecisionQa />)
    fireEvent.click(screen.getByRole('button', { name: '今日推荐有哪些？' }))
    expect(mocked).toHaveBeenLastCalledWith('今日推荐有哪些？')
  })

  it('ok 渲染回答与溯源', () => {
    mocked.mockReturnValue(asState({
      data: {
        status: 'ok', intent: 'position',
        answer: '今日建议仓位 **50%**。',
        sources: ['快照 data/daily_snapshot.json'],
      },
      isLoading: false, isError: false,
    }))
    render(<DecisionQa />)
    fireEvent.click(screen.getByRole('button', { name: '今天仓位多少？' }))
    expect(screen.getByText(/今日建议仓位/)).toBeTruthy()
    expect(screen.getByText(/data\/daily_snapshot\.json/)).toBeTruthy()
  })

  it('unavailable 如实展示原因，不编造回答', () => {
    mocked.mockReturnValue(asState({
      data: { status: 'unavailable', reason: '无当日市场快照' },
      isLoading: false, isError: false,
    }))
    render(<DecisionQa />)
    fireEvent.click(screen.getByRole('button', { name: '今天仓位多少？' }))
    expect(screen.getByRole('alert').textContent).toContain('无当日市场快照')
    expect(screen.getByText(/无数据不臆算/)).toBeTruthy()
  })

  it('fabllback 意图提示去星辰 AI', () => {
    mocked.mockReturnValue(asState({
      data: { status: 'ok', intent: 'fallback', answer: '可以问：仓位/推荐/风险', sources: [] },
      isLoading: false, isError: false,
    }))
    render(<DecisionQa />)
    fireEvent.click(screen.getByRole('button', { name: '今天仓位多少？' }))
    expect(screen.getByText(/去「星辰 AI」/)).toBeTruthy()
  })
})

describe('DecisionQa · 深链（T-1353）', () => {
  it('?q= 入边：打开即按该问题出答案，输入框回填并说明「链接不冻结结论」', () => {
    mocked.mockReturnValue(asState({
      data: {
        status: 'ok', intent: 'position',
        answer: '今日建议仓位 **50%**。',
        sources: ['快照 data/daily_snapshot.json'],
      },
      isLoading: false, isError: false,
    }))
    render(<DecisionQa search={{ q: '今天仓位多少？' }} />)
    expect(mocked).toHaveBeenLastCalledWith('今天仓位多少？')
    expect((screen.getByLabelText('决策问答提问') as HTMLInputElement).value).toBe('今天仓位多少？')
    expect(screen.getByText(/已从分享链接恢复该问题/)).toBeTruthy()
    expect(screen.getByText(/同一个问题、可能不同的答案/)).toBeTruthy()
    expect(screen.getByText(/今日建议仓位/)).toBeTruthy()
  })

  it('改草稿不导航；点「提问」才回写已提问的问题（前后空白归一）', () => {
    mocked.mockReturnValue(asState({ data: undefined, isLoading: false, isError: false }))
    const onSearchChange = vi.fn()
    render(<DecisionQa onSearchChange={onSearchChange} />)
    fireEvent.change(screen.getByLabelText('决策问答提问'), {
      target: { value: '  有什么风险？  ' },
    })
    expect(onSearchChange).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '提问' }))
    expect(onSearchChange).toHaveBeenCalledTimes(1)
    expect(onSearchChange).toHaveBeenCalledWith({ q: '有什么风险？' })
  })

  it('点快问按钮也回写（与输入提问走同一条路径）', () => {
    mocked.mockReturnValue(asState({ data: undefined, isLoading: false, isError: false }))
    const onSearchChange = vi.fn()
    render(<DecisionQa onSearchChange={onSearchChange} />)
    fireEvent.click(screen.getByRole('button', { name: '今日推荐有哪些？' }))
    expect(onSearchChange).toHaveBeenCalledWith({ q: '今日推荐有哪些？' })
  })
})
