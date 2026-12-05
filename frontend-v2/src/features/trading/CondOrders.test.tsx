// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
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

const pending = {
  id: 7, stock_code: '600519', stock_name: '贵州茅台', trigger_type: 'margin_stock',
  trigger_params: { threshold: 5000 }, action: 'buy', quantity: 100, status: 'pending',
  active: true, expire_date: '2026-12-31', triggered_at: null, triggered_info: null,
  last_checked_at: null, created_at: null,
}

function install(over: Record<string, unknown> = {}) {
  const createMutate = vi.fn()
  const toggleMutate = vi.fn()
  const deleteMutate = vi.fn()
  const scanMutate = vi.fn()
  mAcc.mockReturnValue(asState({ data: { live_mode: false, broker_type: 'sim' } }))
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
    render(<CondOrders />)
    expect(screen.getByRole('status')).toBeTruthy()
  })

  it('渲染条件单摘要与状态', () => {
    install()
    render(<CondOrders />)
    expect(screen.getByText('贵州茅台')).toBeTruthy()
    expect(screen.getByText(/融资买入额 ≥ 5000 万元/)).toBeTruthy()
    expect(screen.getByText('待触发')).toBeTruthy()
  })

  it('创建条件单提交正确 payload', () => {
    const { createMutate } = install()
    render(<CondOrders />)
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
    render(<CondOrders />)
    fireEvent.click(screen.getByRole('button', { name: '停用' }))
    expect(toggleMutate).toHaveBeenCalledWith({ id: 7, active: false })

    fireEvent.click(screen.getByRole('button', { name: '删除' }))
    fireEvent.click(screen.getByRole('button', { name: '确认删除' }))
    expect(deleteMutate).toHaveBeenCalledWith(7, expect.objectContaining({ onSettled: expect.any(Function) }))
  })

  it('手动扫描调用并展示统计', () => {
    const { scanMutate } = install()
    render(<CondOrders />)
    fireEvent.click(screen.getByRole('button', { name: '立即扫描一轮' }))
    expect(scanMutate).toHaveBeenCalled()
    mScan.mockReturnValue(asState({
      mutate: scanMutate, isPending: false, error: null,
      data: { checked: 3, triggered: 1, filled: 1, failed: 0, expired: 0 },
    }))
    render(<CondOrders />)
    expect(screen.getByText(/检查 3 · 触发 1/)).toBeTruthy()
  })

  it('实盘账户显示真实资金警告', () => {
    install()
    mAcc.mockReturnValue(asState({ data: { live_mode: true, broker_type: 'qmt' } }))
    render(<CondOrders />)
    expect(screen.getByText(/当前为实盘，将触发真实资金委托/)).toBeTruthy()
  })
})
