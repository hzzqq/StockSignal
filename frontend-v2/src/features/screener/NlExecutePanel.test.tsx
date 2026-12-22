// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { NlExecutePanel } from './NlExecutePanel'

/** 81 自然语言选股执行面板：自定义代码池 UX 守卫 + 方案保存/清空（B3）诚实 UX。 */
vi.mock('@/lib/queries/screener', () => ({ useNlScreenExecute: vi.fn() }))
import { useNlScreenExecute } from '@/lib/queries/screener'

vi.mock('@/api/nlExecute', () => ({
  getNlScreenPresets: vi.fn(),
  postNlScreenPreset: vi.fn(),
  deleteNlScreenPresets: vi.fn(),
}))
import {
  getNlScreenPresets,
  postNlScreenPreset,
  deleteNlScreenPresets,
} from '@/api/nlExecute'

const mocked = vi.mocked(useNlScreenExecute)
const mockedGet = vi.mocked(getNlScreenPresets)
const mockedSave = vi.mocked(postNlScreenPreset)
const mockedClear = vi.mocked(deleteNlScreenPresets)

const GLOBAL_NOTE = '全局共享，非账号隔离'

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

function makeClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
}

function renderPanel() {
  const client = makeClient()
  return render(
    <QueryClientProvider client={client}>
      <NlExecutePanel />
    </QueryClientProvider>,
  )
}

const PRESETS_FIXTURE = {
  presets: [
    { query: '市盈率小于20', ts: '2026-12-22 10:00:00' },
    { query: '白酒且ROE大于15', ts: '2026-12-21 09:00:00' },
  ],
  count: 2,
  global: true as const,
  note: GLOBAL_NOTE,
}

beforeEach(() => {
  mocked.mockReset()
  mocked.mockReturnValue(fakeEx() as unknown as ReturnType<typeof useNlScreenExecute>)
  mockedGet.mockReset()
  mockedSave.mockReset()
  mockedClear.mockReset()
  // 缺省：空方案列表（现有 5 条用例不关心 presets 细节，但组件会发 GET）
  mockedGet.mockResolvedValue({ presets: [], count: 0, global: true, note: GLOBAL_NOTE })
})

afterEach(() => {
  vi.restoreAllMocks()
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
    renderPanel()
    const input = screen.getByRole('textbox', { name: '自定义代码池' }) as HTMLInputElement
    expect(input.placeholder).toContain('例如')
    expect(input.placeholder).toContain('请实际输入')
    expect(input.value).toBe('')
  })

  it('候选池失败且报错指向代码为空 → 给出可操作引导（灰字是示例需手动输入）', () => {
    mocked.mockReturnValue(fakeEx({ data: POOL_FAIL }) as unknown as ReturnType<typeof useNlScreenExecute>)
    renderPanel()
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
    renderPanel()
    expect(screen.queryByTestId('nl-execute-pool-hint')).toBeNull()
  })

  it('用户实际键入代码后提交 → custom_codes 原样透传给 mutation', () => {
    const ex = fakeEx()
    mocked.mockReturnValue(ex as unknown as ReturnType<typeof useNlScreenExecute>)
    renderPanel()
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
    renderPanel()
    fireEvent.click(screen.getByRole('button', { name: /执行筛选/ }))
    const payload = (ex.mutate as ReturnType<typeof vi.fn>).mock.calls[0][0]
    expect(payload.custom_codes).toBeUndefined()
  })
})

describe('NlExecutePanel · 方案保存/清空（B3）诚实 UX', () => {
  it('方案列表如实渲染，点击一条 → 回填到选股意图输入框', async () => {
    mockedGet.mockResolvedValue(PRESETS_FIXTURE)
    renderPanel()
    const item = await screen.findByText('市盈率小于20')
    expect(screen.getByText('白酒且ROE大于15')).toBeTruthy()
    fireEvent.click(item)
    const input = screen.getByRole('textbox', { name: '自然语言执行条件' }) as HTMLInputElement
    expect(input.value).toBe('市盈率小于20')
  })

  it('如实标注「全局共享，非账号隔离」（对齐后端 note 语义）', async () => {
    mockedGet.mockResolvedValue(PRESETS_FIXTURE)
    renderPanel()
    await screen.findByText('市盈率小于20')
    const section = screen.getByTestId('nl-presets-section')
    expect(section.textContent).toContain(GLOBAL_NOTE)
    expect(section.textContent).toContain('2 条')
  })

  it('列表为空 → 如实展示空态，不伪造方案', async () => {
    mockedGet.mockResolvedValue({ presets: [], count: 0, global: true, note: GLOBAL_NOTE })
    renderPanel()
    await waitFor(() => expect(screen.getByText(/暂无已保存方案/)).toBeTruthy())
  })

  it('方案读取失败 → 如实展示错误，不静默空态', async () => {
    mockedGet.mockRejectedValue(new Error('network down'))
    renderPanel()
    await waitFor(() => expect(screen.getByText(/方案读取失败：network down/)).toBeTruthy())
  })

  it('保存为方案 → 以当前输入文本调用 POST，请求体不含多余字段', async () => {
    mockedSave.mockResolvedValue({ saved: true, query: '市盈率小于20', global: true, note: GLOBAL_NOTE })
    renderPanel()
    fireEvent.change(screen.getByRole('textbox', { name: '自然语言执行条件' }), {
      target: { value: '市盈率小于20' },
    })
    fireEvent.click(screen.getByTestId('nl-preset-save'))
    await waitFor(() => expect(mockedSave).toHaveBeenCalledTimes(1))
    expect(mockedSave.mock.calls[0][0]).toBe('市盈率小于20')
  })

  it('后端 saved=false（200 包裹的真实失败）→ 如实展示保存失败，不洗成成功', async () => {
    mockedSave.mockResolvedValue({ saved: false, query: '市盈率小于20', global: true, note: GLOBAL_NOTE })
    renderPanel()
    fireEvent.click(screen.getByTestId('nl-preset-save'))
    await waitFor(() => expect(screen.getByTestId('nl-preset-save-failed')).toBeTruthy())
    const section = screen.getByTestId('nl-presets-section')
    expect(section.textContent).toContain('保存失败')
    expect(section.textContent).not.toContain('保存成功')
  })

  it('保存请求失败（网络/HTTP 错误）→ 如实展示错误', async () => {
    mockedSave.mockRejectedValue(new Error('boom'))
    renderPanel()
    fireEvent.click(screen.getByTestId('nl-preset-save'))
    await waitFor(() => expect(screen.getByText(/保存方案请求失败：boom/)).toBeTruthy())
  })

  it('清空方案须两步确认：第一次点击不触发 DELETE，确认后才触发', async () => {
    mockedGet.mockResolvedValue(PRESETS_FIXTURE)
    mockedClear.mockResolvedValue({ cleared: 2, global: true, note: GLOBAL_NOTE })
    renderPanel()
    await screen.findByText('市盈率小于20')
    fireEvent.click(screen.getByTestId('nl-preset-clear'))
    expect(mockedClear).not.toHaveBeenCalled()
    // 确认上下文说明如实点出全局共享影响面
    expect(screen.getByTestId('nl-presets-section').textContent).toContain('不可恢复')
    fireEvent.click(screen.getByTestId('nl-preset-clear-confirm'))
    await waitFor(() => expect(mockedClear).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(screen.getByText(/已清空 2 条方案/)).toBeTruthy())
  })

  it('确认后取消 → 不触发 DELETE', async () => {
    renderPanel()
    // 清空按钮在方案读取中为 disabled，先等列表加载完成
    await waitFor(() =>
      expect((screen.getByTestId('nl-preset-clear') as HTMLButtonElement).disabled).toBe(false),
    )
    fireEvent.click(screen.getByTestId('nl-preset-clear'))
    fireEvent.click(screen.getByTestId('nl-preset-clear-cancel'))
    expect(mockedClear).not.toHaveBeenCalled()
    expect(screen.queryByTestId('nl-preset-clear-confirm')).toBeNull()
  })

  it('后端 cleared=-1（清空失败）→ 如实展示清空失败', async () => {
    mockedClear.mockResolvedValue({ cleared: -1, global: true, note: GLOBAL_NOTE })
    renderPanel()
    await waitFor(() =>
      expect((screen.getByTestId('nl-preset-clear') as HTMLButtonElement).disabled).toBe(false),
    )
    fireEvent.click(screen.getByTestId('nl-preset-clear'))
    fireEvent.click(screen.getByTestId('nl-preset-clear-confirm'))
    await waitFor(() => expect(screen.getByTestId('nl-preset-clear-failed')).toBeTruthy())
    expect(screen.getByTestId('nl-presets-section').textContent).toContain('清空失败')
  })
})
