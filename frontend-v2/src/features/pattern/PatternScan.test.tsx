import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { PatternScan } from './PatternScan'
import { usePatternScanStore } from './usePatternScan'
import type { PatternScan as PatternScanResult } from '@/api/schemas/patternScan'

/**
 * 31 形态扫描导出（T-1329）。
 *
 * 结果走模块级 store（内存态），这里直接预置 done 态，不重复测任务轮询；
 * 只锁两件事：① 没有结果时不给导出按钮（不生成只有表头的空文件）；
 * ② 有结果时点击真的走 Blob 下载路径。
 */
const result: PatternScanResult = {
  n_scanned: 2,
  available: true,
  reason: null,
  results: [
    {
      code: '600519',
      name: '贵州茅台',
      available: true,
      patterns: [{ date: '2026-12-01', name: 'MACD金叉', bias: '看涨' }],
      reason: null,
      n_bars: 120,
    },
    { code: '000001', name: '平安银行', available: false, patterns: [], reason: 'K 线不足 60 根', n_bars: 12 },
  ],
}

function renderScan() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 0 } } })
  return render(
    <QueryClientProvider client={client}>
      <PatternScan />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  usePatternScanStore.setState({ phase: 'idle', taskId: null, progress: 0, result: null, error: null })
})
afterEach(cleanup)

describe('形态扫描导出', () => {
  it('未扫描（idle）→ 不出导出按钮', () => {
    renderScan()
    expect(screen.queryByRole('button', { name: '导出形态扫描结果CSV' })).toBeNull()
  })

  it('扫描完成 → 出现导出按钮，点击走 Blob 下载（文件名与页面对应）', () => {
    const createUrl = vi.fn(() => 'blob:mock')
    URL.createObjectURL = createUrl
    URL.revokeObjectURL = vi.fn()
    usePatternScanStore.setState({ phase: 'done', result })
    renderScan()
    fireEvent.click(screen.getByRole('button', { name: '导出形态扫描结果CSV' }))
    expect(createUrl).toHaveBeenCalledTimes(1)
    expect(screen.getByText('已导出 形态扫描结果.csv（2 条）')).toBeTruthy()
  })
})
