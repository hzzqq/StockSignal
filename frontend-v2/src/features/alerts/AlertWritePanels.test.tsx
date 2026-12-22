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

// B2：evaluate 触发端点封装（面板内部走统一写层 apiMutate，这里 mock 掉网络层）。
const { evalPriceAlerts, evalAlertRules } = vi.hoisted(() => ({
  evalPriceAlerts: vi.fn(),
  evalAlertRules: vi.fn(),
}))
vi.mock('@/api/alertWrite', () => ({
  evaluatePriceAlerts: evalPriceAlerts,
  evaluateAlertRules: evalAlertRules,
}))

type ConfigData = { config: Record<string, unknown>; runtime_overrides: Record<string, unknown> }

const state: { config: ConfigData } = {
  config: { config: { threshold: 1 }, runtime_overrides: {} },
}
const mutate = vi.fn()

vi.mock('@/lib/queries/alerts', () => ({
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
  evalPriceAlerts.mockReset()
  evalAlertRules.mockReset()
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

describe('AlertWritePanels · 立即评估触发（B2 evaluate 接线）', () => {
  it('个股预警：点击「立即评估」调用 evaluate 端点并如实展示三值结果（null=待验证）', async () => {
    evalPriceAlerts.mockResolvedValue([
      {
        id: 1,
        stock_code: '600519',
        stock_name: '贵州茅台',
        alert_type: 'price',
        triggered: true,
        detail: '现价 1900.00 / 目标 1850.00',
      },
      { id: 2, stock_code: '000001', stock_name: '', alert_type: 'pattern', triggered: null, detail: '行情不可用' },
      { id: 3, stock_code: '300750', stock_name: '宁德时代', alert_type: 'volume', triggered: false, detail: '量比 1.20×（阈值 2.50×）' },
    ])
    setup()
    fireEvent.click(screen.getByText('立即评估启用中的预警'))
    // mutation 异步执行：先等结果渲染，再断言调用
    expect(await screen.findByText('评估 3 条：触发 1，未触发 1，待验证 1')).toBeTruthy()
    expect(evalPriceAlerts).toHaveBeenCalledTimes(1)
    // 待验证（null）必须原样展示，不得洗成「未触发」
    expect(screen.getByText(/000001：待验证（行情不可用）/)).toBeTruthy()
    expect(screen.getByText(/600519 贵州茅台：触发（现价 1900.00 \/ 目标 1850.00）/)).toBeTruthy()
  })

  it('个股预警：无启用中预警时如实展示「评估 0 条」，不编造结果', async () => {
    evalPriceAlerts.mockResolvedValue([])
    setup()
    fireEvent.click(screen.getByText('立即评估启用中的预警'))
    expect(await screen.findByText('评估完成：当前无启用中的预警（评估 0 条）')).toBeTruthy()
  })

  it('个股预警：评估失败如实展示错误，不谎报成功', async () => {
    evalPriceAlerts.mockRejectedValue(new Error('评估服务不可用'))
    setup()
    fireEvent.click(screen.getByText('立即评估启用中的预警'))
    expect(await screen.findByText('操作失败：评估服务不可用')).toBeTruthy()
    expect(screen.queryByText(/评估 0 条/)).toBeNull()
  })

  it('市场规则：展示触发条数、日志写入情况与缺失指标明细', async () => {
    evalAlertRules.mockResolvedValue({
      snapshot: { temperature: 15 },
      results: [
        {
          id: 'r1',
          name: '炸板率过高',
          logic: 'AND',
          triggered: true,
          detail: { logic: 'AND', results: [[{ metric: 'zt_fail_ratio', op: 'gt', value: 40 }, true]], unknown: [] },
        },
        {
          id: 'r2',
          name: '情绪冰点',
          logic: 'AND',
          triggered: false,
          detail: {
            logic: 'AND',
            results: [[{ metric: 'temperature', op: 'lt', value: 20 }, null]],
            unknown: [{ metric: 'temperature', op: 'lt', value: 20 }],
          },
        },
      ],
      triggered_count: 1,
      log_written: true,
      push: null,
    })
    setup()
    fireEvent.click(screen.getByText('立即评估市场规则'))
    expect(await screen.findByText('共评估 2 条规则：触发 1，其余未确认为真')).toBeTruthy()
    expect(screen.getByText('告警日志：触发规则已写入 data/alerts.log')).toBeTruthy()
    // 缺失指标原样透出（缺失=无法确认为真），不按误报处理
    expect(screen.getByText(/缺失指标：temperature/)).toBeTruthy()
    expect(screen.queryByText(/推送：/)).toBeNull()
  })

  it('市场规则：无触发规则时如实展示「未写日志」，推送失败展示真实原因', async () => {
    evalAlertRules.mockResolvedValue({
      snapshot: {},
      results: [],
      triggered_count: 0,
      log_written: null,
      push: { sent: false, channel: 'none', reason: '未配置任何推送通道' },
    })
    setup()
    fireEvent.click(screen.getByLabelText('同时推送触发规则（需推送通道凭证）'))
    fireEvent.click(screen.getByText('立即评估市场规则'))
    expect(await screen.findByText('告警日志：无触发规则，未写日志')).toBeTruthy()
    expect(evalAlertRules).toHaveBeenCalledWith(true)
    expect(screen.getByText(/推送：未发送：未配置任何推送通道/)).toBeTruthy()
    expect(screen.getByText(/快照指标：（空/)).toBeTruthy()
  })

  it('市场规则：评估失败如实展示错误', async () => {
    evalAlertRules.mockRejectedValue(new Error('规则评估失败'))
    setup()
    fireEvent.click(screen.getByText('立即评估市场规则'))
    expect(await screen.findByText('操作失败：规则评估失败')).toBeTruthy()
  })
})
