// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { CondOrders } from './CondOrders'

vi.mock('@/lib/queries/realTrading', () => ({
  useCondOrders: vi.fn(),
  useRealAccount: vi.fn(),
  useCreateCondOrder: vi.fn(),
  useToggleCondOrder: vi.fn(),
  useDeleteCondOrder: vi.fn(),
  useScanCondOrders: vi.fn(),
}))

import {
  useCondOrders,
  useCreateCondOrder,
  useDeleteCondOrder,
  useRealAccount,
  useScanCondOrders,
  useToggleCondOrder,
} from '@/lib/queries/realTrading'

const mList = vi.mocked(useCondOrders)
const mAcc = vi.mocked(useRealAccount)
const mCreate = vi.mocked(useCreateCondOrder)
const mToggle = vi.mocked(useToggleCondOrder)
const mDelete = vi.mocked(useDeleteCondOrder)
const mScan = vi.mocked(useScanCondOrders)
const asState = <T,>(o: Record<string, unknown>) => o as unknown as T
/** 页面顶部有 AutoRefreshBar（用 useQueryClient），测试需提供 QueryClient。 */
function renderPage(node: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>)
}


const pending = {
  id: 7, stock_code: '600519', stock_name: '贵州茅台', trigger_type: 'margin_stock',
  trigger_params: { threshold: 5000 }, action: 'buy', quantity: 100, status: 'pending',
  active: true, expire_date: '2026-12-31', triggered_at: null, triggered_info: null,
  last_checked_at: null, created_at: null,
}

function install(over: Record<string, unknown> = {}, accOver: Record<string, unknown> = {}) {
  const createMutate = vi.fn()
  const toggleMutate = vi.fn()
  const deleteMutate = vi.fn()
  const scanMutate = vi.fn()
  mAcc.mockReturnValue(asState({
    data: { live_mode: false, broker_type: 'sim' },
    isLoading: false,
    isError: false,
    ...accOver,
  }))
  mList.mockReturnValue(asState({ data: [pending], isLoading: false, isError: false, ...over }))
  mCreate.mockReturnValue(asState({ mutate: createMutate, isPending: false, error: null, data: null }))
  mToggle.mockReturnValue(asState({ mutate: toggleMutate, isPending: false, error: null }))
  mDelete.mockReturnValue(asState({ mutate: deleteMutate, isPending: false, error: null }))
  mScan.mockReturnValue(asState({ mutate: scanMutate, isPending: false, data: null, error: null }))
  return { createMutate, toggleMutate, deleteMutate, scanMutate }
}

beforeEach(() => vi.clearAllMocks())

describe('CondOrders · 页面', () => {
  it('列表加载中显示占位', () => {
    install({ isLoading: true, data: undefined })
    renderPage(<CondOrders />)
    expect(screen.getByRole('status')).toBeTruthy()
  })

  it('渲染条件单摘要与状态', () => {
    install()
    renderPage(<CondOrders />)
    expect(screen.getByText('贵州茅台')).toBeTruthy()
    expect(screen.getByText(/融资买入额 ≥ 5000 万元/)).toBeTruthy()
    expect(screen.getByText('待触发')).toBeTruthy()
  })

  it('创建条件单提交正确 payload', () => {
    const { createMutate } = install()
    renderPage(<CondOrders />)
    fireEvent.click(screen.getByRole('button', { name: '创建条件单' }))
    expect(createMutate).toHaveBeenCalledWith(
      expect.objectContaining({
        stock_code: '600519', trigger_type: 'margin_stock', action: 'buy',
        trigger_params: { threshold: 5000 }, quantity: 100, expire_date: null,
      }),
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    )
  })

  it('启停与删除二次确认调用正确', () => {
    const { toggleMutate, deleteMutate } = install()
    renderPage(<CondOrders />)
    fireEvent.click(screen.getByRole('button', { name: '停用' }))
    expect(toggleMutate).toHaveBeenCalledWith({ id: 7, active: false })

    fireEvent.click(screen.getByRole('button', { name: '删除' }))
    fireEvent.click(screen.getByRole('button', { name: '确认删除' }))
    expect(deleteMutate).toHaveBeenCalledWith(7, expect.objectContaining({ onSettled: expect.any(Function) }))
  })

  it('手动扫描调用并展示统计', () => {
    const { scanMutate } = install()
    renderPage(<CondOrders />)
    fireEvent.click(screen.getByRole('button', { name: '立即扫描一轮' }))
    expect(scanMutate).toHaveBeenCalled()
    mScan.mockReturnValue(asState({
      mutate: scanMutate, isPending: false, error: null,
      data: { checked: 3, triggered: 1, filled: 1, failed: 0, expired: 0 },
    }))
    renderPage(<CondOrders />)
    expect(screen.getByText(/检查 3 · 触发 1/)).toBeTruthy()
  })

  it('实盘账户显示真实资金警告', () => {
    install({}, { data: { live_mode: true, broker_type: 'qmt' } })
    renderPage(<CondOrders />)
    expect(screen.getByText(/当前为实盘，将触发真实资金委托/)).toBeTruthy()
  })

  it('实盘创建条件单必须先勾选确认，改字段后自动失效', () => {
    const { createMutate } = install({}, { data: { live_mode: true, broker_type: 'qmt' } })
    renderPage(<CondOrders />)
    const btn = screen.getByRole('button', { name: '创建条件单' }) as HTMLButtonElement
    expect(btn.disabled).toBe(true)

    fireEvent.click(screen.getByLabelText(/我确认这是实盘条件单/))
    expect(btn.disabled).toBe(false)

    // 改数量 → 确认签名变化，自动取消勾选并重新禁用
    fireEvent.change(screen.getByLabelText(/数量/), { target: { value: '200' } })
    expect(btn.disabled).toBe(true)
    expect((screen.getByLabelText(/我确认这是实盘条件单/) as HTMLInputElement).checked).toBe(false)

    fireEvent.click(screen.getByLabelText(/我确认这是实盘条件单/))
    fireEvent.click(btn)
    expect(createMutate).toHaveBeenCalledWith(
      expect.objectContaining({ quantity: 200 }),
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    )
  })

  it('账户未就绪时不谎报模拟，创建与扫描均禁用', () => {
    install({}, { data: undefined, isLoading: false, isError: false })
    renderPage(<CondOrders />)
    expect(screen.getByText(/账户模式未知/)).toBeTruthy()
    expect((screen.getByRole('button', { name: '创建条件单' }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: '立即扫描一轮' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('账户加载失败同样禁用并提示，不显示模拟账本', () => {
    install({}, { data: undefined, isError: true, error: new Error('account down') })
    renderPage(<CondOrders />)
    expect(screen.getByText(/账户模式加载失败/)).toBeTruthy()
    expect(screen.queryByText(/当前为模拟账本/)).toBeNull()
    expect((screen.getByRole('button', { name: '创建条件单' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('实盘手动扫描需二次点击确认', () => {
    const { scanMutate } = install({}, { data: { live_mode: true, broker_type: 'qmt' } })
    renderPage(<CondOrders />)
    fireEvent.click(screen.getByRole('button', { name: '立即扫描一轮' }))
    expect(scanMutate).not.toHaveBeenCalled()
    expect(screen.getByText(/再次点击将立即扫描/)).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /确认扫描/ }))
    expect(scanMutate).toHaveBeenCalled()
  })
})
