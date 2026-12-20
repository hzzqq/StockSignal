// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { BreadthLabTabbed } from './BreadthLabTabbed'

/**
 * T-1342：/sentiment-clock 实为 5 tab 聚合页，tab 与情绪时钟窗口原本只活在本机。
 * 本文件把五个子视图换成轻替身，只验证容器的 tab/窗口深链接线（子视图内容各有专测）。
 */
vi.mock('@/features/analytics/SentimentClock', () => ({
  SentimentClock: ({
    search,
    onSearchChange,
  }: {
    search?: { window?: number }
    onSearchChange?: (s: { window?: number }) => void
  }) => (
    <div data-testid="view-clock" data-window={search?.window}>
      <button type="button" onClick={() => onSearchChange?.({ window: 2000 })}>
        切到 2000 日
      </button>
    </div>
  ),
}))
vi.mock('@/features/analytics/RegimeDuration', () => ({
  RegimeDuration: () => <div data-testid="view-duration" />,
}))
vi.mock('@/features/analytics/SimilarDays', () => ({
  SimilarDays: () => <div data-testid="view-similar" />,
}))
vi.mock('@/features/analytics/InflectionScan', () => ({
  InflectionScan: () => <div data-testid="view-inflection" />,
}))
vi.mock('@/features/breadth/MomentumResonance', () => ({
  MomentumResonance: () => <div data-testid="view-momentum" />,
}))

beforeEach(() => sessionStorage.clear())

const selected = (name: string) =>
  screen.getByRole('tab', { name }).getAttribute('aria-selected')

describe('BreadthLabTabbed · tab 与窗口深链（T-1342）', () => {
  it('?tab=similar 打开即落在历史相似日，不依赖会话记忆', () => {
    render(<BreadthLabTabbed search={{ tab: 'similar' }} />)
    expect(selected('历史相似日')).toBe('true')
    expect(sessionStorage.getItem('ss_breadth_lab_tab')).toBeNull()
    expect(screen.getByTestId('view-similar')).toBeTruthy()
  })

  it('切 tab 回写 URL：切到别的视图不带 window（不留废键），切回时钟仍用原窗口', () => {
    const onChange = vi.fn()
    render(<BreadthLabTabbed search={{ window: 750 }} onSearchChange={onChange} />)
    expect(screen.getByTestId('view-clock').getAttribute('data-window')).toBe('750')

    fireEvent.click(screen.getByRole('tab', { name: '拐点扫描' }))
    expect(onChange).toHaveBeenLastCalledWith({ tab: 'inflection' })
    expect(selected('拐点扫描')).toBe('true')

    fireEvent.click(screen.getByRole('tab', { name: '情绪时钟' }))
    expect(onChange).toHaveBeenLastCalledWith({ window: 750 })
    expect(screen.getByTestId('view-clock').getAttribute('data-window')).toBe('750')
  })

  it('?tab=clock 默认视图不写 tab 键；情绪时钟改窗口只回写 window', () => {
    const onChange = vi.fn()
    render(<BreadthLabTabbed onSearchChange={onChange} />)
    expect(selected('情绪时钟')).toBe('true')

    fireEvent.click(screen.getByText('切到 2000 日'))
    expect(onChange).toHaveBeenLastCalledWith({ window: 2000 })
  })
})
