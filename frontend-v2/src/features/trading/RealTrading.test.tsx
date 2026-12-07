// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { RealAccount } from '@/api/schemas/read'
import { RealTrading } from './RealTrading'

vi.mock('@/lib/queries/realTrading', () => ({
  useRealAccount: vi.fn(),
  useRealPositions: vi.fn(),
  useRealOrders: vi.fn(),
  useSaveRealAccount: vi.fn(),
  useBrokerHealth: vi.fn(),
  usePlaceRealOrder: vi.fn(),
  useSyncRealOrders: vi.fn(),
}))

import {
  useBrokerHealth,
  usePlaceRealOrder,
  useRealAccount,
  useRealOrders,
  useRealPositions,
  useSaveRealAccount,
  useSyncRealOrders,
} from '@/lib/queries/realTrading'

const mA = vi.mocked(useRealAccount)
const mP = vi.mocked(useRealPositions)
const mO = vi.mocked(useRealOrders)
const mSave = vi.mocked(useSaveRealAccount)
const mHealth = vi.mocked(useBrokerHealth)
const mPlace = vi.mocked(usePlaceRealOrder)
const mSync = vi.mocked(useSyncRealOrders)
const asState = <T,>(o: Record<string, unknown>) => o as unknown as T

const simAcc: RealAccount = {
  id: 1, user_id: 1, broker_type: 'sim', broker_config: {}, live_mode: false,
  cash: 1000000, total_assets: 1000000, max_order_amount: 50000, daily_loss_limit: 20000,
  risk_paused_date: null, created_at: null, updated_at: null,
}
const liveAcc: RealAccount = {
  ...simAcc, broker_type: 'qmt', broker_config: { qmt_path: 'C:/QMT', account_id: '123' },
  live_mode: true,
}
const pausedAcc: RealAccount = { ...simAcc, risk_paused_date: '2026-12-05' }

function install(acc: RealAccount) {
  const saveMutate = vi.fn()
  const placeMutate = vi.fn()
  const healthMutate = vi.fn()
  const syncMutate = vi.fn()
  mA.mockReturnValue(asState({ data: acc, isLoading: false, isError: false }))
  mP.mockReturnValue(asState({ data: [], isLoading: false, isError: false }))
  mO.mockReturnValue(asState({ data: [], isLoading: false, isError: false }))
  mSave.mockReturnValue(asState({ mutate: saveMutate, isPending: false, error: null }))
  mHealth.mockReturnValue(asState({ mutate: healthMutate, isPending: false, data: null, error: null }))
  mPlace.mockReturnValue(asState({ mutate: placeMutate, isPending: false, data: null, error: null }))
  mSync.mockReturnValue(asState({ mutate: syncMutate, isPending: false, data: null, error: null }))
  return { saveMutate, placeMutate, healthMutate, syncMutate }
}

beforeEach(() => vi.clearAllMocks())

describe('RealTrading · 页面', () => {
  it('账户加载中显示占位', () => {
    install(simAcc)
    mA.mockReturnValue(asState({ isLoading: true }))
    render(<RealTrading />)
    // 账户占位 + 空持仓/空订单空态都会带 role=status，取「至少有一个」即可。
    expect(screen.getAllByRole('status').length).toBeGreaterThan(0)
  })

  it('账户加载失败显示错误态', () => {
    install(simAcc)
    mA.mockReturnValue(asState({ isError: true, error: new Error('account down') }))
    render(<RealTrading />)
    expect(screen.getAllByRole('alert').some((el) => (el.textContent ?? '').includes('account down'))).toBe(true)
  })

  it('sim 账户渲染配置与模拟委托，不要求实盘确认', () => {
    install(simAcc)
    render(<RealTrading />)
    expect(screen.getByText('模拟账本')).toBeTruthy()
    expect(screen.getByText('提交模拟委托')).toBeTruthy()
    expect(screen.queryByText(/我确认这是真实资金下单/)).toBeNull()
    expect(screen.queryByRole('button', { name: '同步委托' })).toBeNull()
  })

  it('live 账户显示同步委托按钮并触发同步', () => {
    const { syncMutate } = install(liveAcc)
    render(<RealTrading />)
    fireEvent.click(screen.getByRole('button', { name: '同步委托' }))
    expect(syncMutate).toHaveBeenCalledTimes(1)
  })

  it('live 账户下单必须先勾选真实资金确认', () => {
    const { placeMutate } = install(liveAcc)
    render(<RealTrading />)
    const btn = screen.getByRole('button', { name: '提交真实委托' }) as HTMLButtonElement
    expect(btn.disabled).toBe(true)
    fireEvent.click(screen.getByLabelText(/我确认这是真实资金下单/))
    expect(btn.disabled).toBe(false)
    fireEvent.click(btn)
    expect(placeMutate).toHaveBeenCalledWith(
      { stock_code: '600519', side: 'buy', quantity: 100, price: null },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    )
  })

  it('live 下单改字段后确认自动失效，必须重新勾选', () => {
    install(liveAcc)
    render(<RealTrading />)
    const btn = screen.getByRole('button', { name: '提交真实委托' }) as HTMLButtonElement
    fireEvent.click(screen.getByLabelText(/我确认这是真实资金下单/))
    expect(btn.disabled).toBe(false)

    fireEvent.change(screen.getByLabelText(/股票代码/), { target: { value: '600000' } })
    expect(btn.disabled).toBe(true)
    expect((screen.getByLabelText(/我确认这是真实资金下单/) as HTMLInputElement).checked).toBe(false)
  })

  it('sim 下单直接提交正确 payload', () => {
    const { placeMutate } = install(simAcc)
    render(<RealTrading />)
    fireEvent.click(screen.getByRole('button', { name: '提交模拟委托' }))
    expect(placeMutate).toHaveBeenCalledWith(
      { stock_code: '600519', side: 'buy', quantity: 100, price: null },
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    )
  })

  it('保存配置提交当前券商参数（sim 不带 broker_config）', () => {
    const { saveMutate } = install(simAcc)
    render(<RealTrading />)
    fireEvent.click(screen.getByRole('button', { name: '保存配置' }))
    expect(saveMutate).toHaveBeenCalledWith(expect.objectContaining({
      broker_type: 'sim', live_mode: false,
      max_order_amount: 50000, daily_loss_limit: 20000,
    }))
    expect((saveMutate.mock.calls[0][0] as Record<string, unknown>).broker_config).toBeUndefined()
  })

  it('负价禁止提交，不静默回落为市价单', () => {
    const { placeMutate } = install(simAcc)
    render(<RealTrading />)
    fireEvent.change(screen.getByLabelText(/限价/), { target: { value: '-5' } })
    const btn = screen.getByRole('button', { name: '提交模拟委托' }) as HTMLButtonElement
    expect(btn.disabled).toBe(true)
    expect(screen.getByText(/限价须为 0（市价）或正数/)).toBeTruthy()
    fireEvent.click(btn)
    expect(placeMutate).not.toHaveBeenCalled()
  })

  it('清除停手标记需二次确认', () => {
    const { saveMutate } = install(pausedAcc)
    render(<RealTrading />)
    fireEvent.click(screen.getByRole('button', { name: '清除停手标记' }))
    expect(saveMutate).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: /确认清除/ }))
    expect(saveMutate).toHaveBeenCalledWith(
      { clear_risk_pause: true },
      expect.objectContaining({ onSettled: expect.any(Function) }),
    )
  })

  it('持仓与订单流水正常渲染', () => {
    install(simAcc)
    mP.mockReturnValue(asState({
      data: [{ id: 1, stock_code: '600519', stock_name: '贵州茅台', quantity: 100, available: 100,
        avg_cost: 1500, last_price: 1520, market_value: 152000, pnl: 2000, pnl_pct: 1.33, updated_at: null }],
      isLoading: false, isError: false,
    }))
    mO.mockReturnValue(asState({
      data: [{ id: 1, stock_code: '600519', stock_name: '贵州茅台', side: 'buy', price: 1500,
        quantity: 100, amount: 150000, status: 'filled', mode: 'sim', source: 'manual',
        cond_order_id: null, broker_order_id: null, message: null, created_at: null }],
      isLoading: false, isError: false,
    }))
    render(<RealTrading />)
    expect(screen.getByText('当前持仓（1）')).toBeTruthy()
    expect(screen.getByText('订单流水（1）')).toBeTruthy()
    expect(screen.getAllByText('贵州茅台').length).toBeGreaterThanOrEqual(2)
  })
})
