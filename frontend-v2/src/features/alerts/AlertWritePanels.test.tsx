/**
 * AlertWritePanels · 配置编辑不被后台刷新覆盖。
 *
 * 背景：配置 textarea 原先只要 `configQ.data` 变化就整体重置为服务端值，
 * 用户正在改 JSON 时若后台重新取数成功，未保存的编辑会被静默覆盖。
 * 这里锁三条行为：
 *  1. 未编辑时，配置刷新正常同步到文本框；
 *  2. 用户编辑后，后台刷新不得覆盖未保存内容；
 *  3. 保存成功后解除标记，后续刷新重新同步。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('@/lib/auth', () => ({ getCurrentUser: () => ({ role: 'admin' }) }))

type ConfigData = { config: Record<string, unknown>; runtime_overrides: Record<string, unknown> }

const state: { config: ConfigData } = {
  config: { config: { threshold: 1 }, runtime_overrides: {} },
}
const mutate = vi.fn()

vi.mock('@/lib/queriesAlertWrite', () => ({
  usePriceAlerts: () => ({ data: [], isLoading: false, isError: false, error: null }),
  useCreatePriceAlert: () => ({ mutate: vi.fn(), isPending: false, error: null, isSuccess: false }),
  useTogglePriceAlert: () => ({ mutate: vi.fn(), isPending: false }),
  useDeletePriceAlert: () => ({ mutate: vi.fn(), isPending: false }),
  useMarketAlerts: () => ({
    data: { items: [], unread_count: 0, total: 0 },
    isLoading: false,
    isError: false,
    error: null,
  }),
  useMarketAlertConfig: () => ({
    data: state.config,
    isLoading: false,
    isError: false,
    error: null,
  }),
  useMarkMarketAlertRead: () => ({ mutate: vi.fn(), isPending: false, error: null }),
  useMarkAllMarketAlertsRead: () => ({ mutate: vi.fn(), isPending: false, error: null }),
  useScanMarketAlerts: () => ({ mutate: vi.fn(), isPending: false, error: null, isSuccess: false }),
  useUpdateMarketAlertConfig: () => ({
    mutate,
    reset: vi.fn(),
    isPending: false,
    error: null,
  }),
}))

import { AlertWritePanels } from './AlertWritePanels'

/** 同一 client + 同一元素树 rerender，避免 Provider 变化导致子树重挂载丢 state。 */
function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  const ui = () => (
    <QueryClientProvider client={client}>
      <AlertWritePanels />
    </QueryClientProvider>
  )
  const { rerender } = render(ui())
  return { rerender: () => rerender(ui()) }
}

const configTextarea = () => screen.getByLabelText('扫描策略配置') as HTMLTextAreaElement

beforeEach(() => {
  mutate.mockReset()
  state.config = { config: { threshold: 1 }, runtime_overrides: {} }
})

describe('AlertWritePanels · 配置编辑不被后台刷新覆盖', () => {
  it('未编辑时，配置刷新同步到文本框', () => {
    const { rerender } = setup()
    expect(configTextarea().value).toContain('"threshold": 1')

    state.config = { config: { threshold: 2 }, runtime_overrides: {} }
    rerender()

    expect(configTextarea().value).toContain('"threshold": 2')
  })

  it('用户编辑后，后台配置刷新不得覆盖未保存内容', () => {
    const { rerender } = setup()
    fireEvent.change(configTextarea(), { target: { value: '{"threshold":99}' } })

    state.config = { config: { threshold: 2 }, runtime_overrides: {} }
    rerender()

    expect(configTextarea().value).toBe('{"threshold":99}')
  })

  it('保存成功后解除标记，后续刷新重新同步', () => {
    const { rerender } = setup()
    fireEvent.change(configTextarea(), { target: { value: '{"threshold":99}' } })
    fireEvent.click(screen.getByText('保存配置'))

    const options = mutate.mock.calls[0]?.[1] as { onSuccess: () => void } | undefined
    expect(options).toBeTruthy()
    options?.onSuccess()

    state.config = { config: { threshold: 99 }, runtime_overrides: {} }
    rerender()

    expect(configTextarea().value).toContain('"threshold": 99')
  })
})
