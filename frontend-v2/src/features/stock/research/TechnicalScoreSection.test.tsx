import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { TechnicalScoreSection } from './TechnicalScoreSection'

vi.mock('@/lib/queries', () => ({ useTechnicalScore: vi.fn() }))
import { useTechnicalScore } from '@/lib/queries'
const mocked = vi.mocked(useTechnicalScore)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

function data(patterns: string[]) {
  return {
    technical: {
      trend: 60, momentum: 55, volume: 50, overall: 58,
      patterns,
    },
    periods: { composite: 57, short: 61, mid: 56, long: 54 },
    date: '2026-12-10',
    note: '口径说明',
  } as unknown as ReturnType<typeof useTechnicalScore>['data']
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('TechnicalScoreSection · 形态 chip', () => {
  it('同名形态（后端可给出两条「看跌吞没」）不触发 React 重复 key 警告，两条都渲染', () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    mocked.mockReturnValue({ data: data(['看跌吞没', '看跌吞没']), isLoading: false, isError: false } as ReturnType<typeof useTechnicalScore>)
    const { container } = renderWithClient(<TechnicalScoreSection code="600519" />)
    expect(screen.getAllByText('看跌吞没')).toHaveLength(2)
    const keyWarnings = errSpy.mock.calls
      .map((c) => String(c[0] ?? ''))
      .filter((m) => m.includes('same key') || m.includes('unique "key"'))
    expect(keyWarnings).toEqual([])
    // chip 仍按顺序渲染
    expect(container.textContent).toContain('看跌吞没')
    errSpy.mockRestore()
  })
})
