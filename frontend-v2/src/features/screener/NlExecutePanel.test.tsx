// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { NlExecutePanel } from './NlExecutePanel'

/** 81 自然语言选股执行面板：自定义代码池 UX 守卫。 */
vi.mock('@/lib/queries/screener', () => ({ useNlScreenExecute: vi.fn() }))
import { useNlScreenExecute } from '@/lib/queries/screener'

const mocked = vi.mocked(useNlScreenExecute)

function fakeEx(overrides: Record<string, unknown> = {}) {
  return {
    mutate: vi.fn(),
    reset: vi.fn(),
    data: null,
    isError: false,
    error: null,
    isPending: false,
    ...overrides,
  }
}

beforeEach(() => {
  mocked.mockReset()
  mocked.mockReturnValue(fakeEx() as unknown as ReturnType<typeof useNlScreenExecute>)
})

const POOL_FAIL = {
  available: false,
  reason:
    '候选池获取失败（三级降级均未取得数据，执行需联网）：local_api: RuntimeError: 自选股为空或未配置；akspot: ConnectionError(RemoteDisconnected)；custom: RuntimeError: custom_codes 未提供或解析后为空',
  query: '创业板 市盈率<30 前10',
  scope: 'all',
  spec: { boards: ['cyb'], filters: [], sort: null, sort_dir: null, concepts: [], exclude_boards: [], exclude_concepts: [], unparsed: [], errors: [] },
  n_universe: 0,
  n_matched: 0,
  rows: [],
  gated_out: { count: 0, items: [], note: null },
  elapsed_ms: 0,
}

describe('NlExecutePanel · 自定义代码池诚实 UX', () => {
  it('placeholder 明确标注「例如／请实际输入」，不被误读为预填代码', () => {
    render(<NlExecutePanel />)
    const input = screen.getByRole('textbox', { name: '自定义代码池' }) as HTMLInputElement
    expect(input.placeholder).toContain('例如')
    expect(input.placeholder).toContain('请实际输入')
    expect(input.value).toBe('')
  })

  it('候选池失败且报错指向代码为空 → 给出可操作引导（灰字是示例需手动输入）', () => {
    mocked.mockReturnValue(fakeEx({ data: POOL_FAIL }) as unknown as ReturnType<typeof useNlScreenExecute>)
    render(<NlExecutePanel />)
    const hint = screen.getByTestId('nl-execute-pool-hint')
    expect(hint.textContent).toMatch(/示例格式，并非已填代码/)
    expect(hint.textContent).toMatch(/实际键入 6 位代码/)
    // 真实原因仍原样展示，不因加了引导而掩盖
    expect(screen.getByText(/custom_codes 未提供或解析后为空/)).toBeTruthy()
  })

  it('解析全未理解（非候选池失败）→ 不误报代码池引导', () => {
    mocked.mockReturnValue(fakeEx({
      data: { ...POOL_FAIL, reason: '未能从语句解析出任何选股条件' },
    }) as unknown as ReturnType<typeof useNlScreenExecute>)
    render(<NlExecutePanel />)
    expect(screen.queryByTestId('nl-execute-pool-hint')).toBeNull()
  })

  it('用户实际键入代码后提交 → custom_codes 原样透传给 mutation', () => {
    const ex = fakeEx()
    mocked.mockReturnValue(ex as unknown as ReturnType<typeof useNlScreenExecute>)
    render(<NlExecutePanel />)
    fireEvent.change(screen.getByRole('textbox', { name: '自然语言执行条件' }), {
      target: { value: '市盈率小于30' },
    })
    fireEvent.change(screen.getByRole('textbox', { name: '自定义代码池' }), {
      target: { value: '600519,000001' },
    })
    fireEvent.click(screen.getByRole('button', { name: /执行筛选/ }))
    expect(ex.mutate).toHaveBeenCalledTimes(1)
    const payload = (ex.mutate as ReturnType<typeof vi.fn>).mock.calls[0][0]
    expect(payload.custom_codes).toBe('600519,000001')
    expect(payload.query).toBe('市盈率小于30')
  })

  it('代码池留空 → 不发送 custom_codes 字段（后端走三级降级，不臆造）', () => {
    const ex = fakeEx()
    mocked.mockReturnValue(ex as unknown as ReturnType<typeof useNlScreenExecute>)
    render(<NlExecutePanel />)
    fireEvent.click(screen.getByRole('button', { name: /执行筛选/ }))
    const payload = (ex.mutate as ReturnType<typeof vi.fn>).mock.calls[0][0]
    expect(payload.custom_codes).toBeUndefined()
  })
})
