// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { ScreenerRunResult } from '@/api/schemas/read'
import { SmartScreener } from './SmartScreener'

vi.mock('@/lib/queries/smartScreener', () => ({
  useSectorList: vi.fn(),
  useRunSmartScreener: vi.fn(),
}))

import { useRunSmartScreener, useSectorList } from '@/lib/queries/smartScreener'

const mockedSector = vi.mocked(useSectorList)
const mockedRun = vi.mocked(useRunSmartScreener)

const asState = <T,>(o: Record<string, unknown>) => o as unknown as T

const okResult: ScreenerRunResult = {
  success: true,
  message: 'AND 模式 命中 2 只',
  count: 2,
  results: [
    { code: '000001', name: '平安银行', industry: '银行', score: 88.5 },
    { code: '600519', name: '贵州茅台', industry: '白酒', score: 76.2 },
  ],
  metadata: { total_stocks: 120, execution_time: 3.2, strategy_labels: { trend: '趋势分析' } },
  gated: { kicked: [{ code: '000002', name: '万科A', reasons: ['六维红旗'] }] },
}

function install(over: Record<string, unknown> = {}) {
  const mutate = vi.fn()
  mockedSector.mockReturnValue(asState({ data: { available: false, names: [], reason: '板块列表为空' }, isLoading: false }))
  mockedRun.mockReturnValue(asState({ mutate, isPending: false, error: null, data: undefined, ...over }))
  return { mutate }
}

beforeEach(() => vi.clearAllMocks())

describe('SmartScreener · 页面', () => {
  it('默认勾选策略并渲染表单', () => {
    install()
    render(<SmartScreener />)
    expect(screen.getByText('智能选股 · 策略库')).toBeTruthy()
    expect(screen.getByText('ROE盈利能力')).toBeTruthy()
    expect(screen.getByRole('button', { name: '开始选股' })).toBeTruthy()
  })

  it('点击开始选股提交正确 payload（自选来源）', () => {
    const { mutate } = install()
    render(<SmartScreener />)
    fireEvent.click(screen.getByRole('button', { name: '开始选股' }))
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({
      source: 'watchlist',
      strategies: ['trend', 'low_position', 'macd', 'roe'],
      mode: 'and',
      top_n: 50,
      workers: 4,
    }))
    const body = mutate.mock.calls[0][0] as Record<string, unknown>
    expect(body.limit).toBeUndefined()
    expect(body.sector).toBeUndefined()
    expect((body.params as Record<string, number>)['roe.roe_threshold']).toBe(15)
  })

  it('成功结果渲染表格/统计/二道闸拦截', () => {
    install({ data: okResult })
    render(<SmartScreener />)
    expect(screen.getByText('选股结果（2 只）')).toBeTruthy()
    expect(screen.getByText('平安银行')).toBeTruthy()
    expect(screen.getByText('二道闸拦截')).toBeTruthy()
    expect(screen.getByText(/万科A/)).toBeTruthy()
  })

  it('success=false 如实展示后端原因', () => {
    install({ data: { ...okResult, success: false, count: 0, results: [], message: '股票池为空' } })
    render(<SmartScreener />)
    expect(screen.getByRole('alert').textContent).toContain('股票池为空')
  })

  it('0 命中展示各策略计数与放宽提示', () => {
    install({ data: { ...okResult, count: 0, results: [], metadata: { per_strategy_counts: { trend: 0 }, strategy_labels: { trend: '趋势分析' } } } })
    render(<SmartScreener />)
    expect(screen.getByText(/未命中任何标的/)).toBeTruthy()
    expect(screen.getByText(/趋势分析 命中 0 只/)).toBeTruthy()
  })
})
