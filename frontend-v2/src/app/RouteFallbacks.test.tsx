// @vitest-environment jsdom
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { RouteError, RoutePending } from './RouteFallbacks'

describe('RouteFallbacks · 路由加载/错误兜底', () => {
  it('RoutePending 给出可读的加载状态', () => {
    render(<RoutePending />)
    expect(screen.getByRole('status').textContent).toContain('页面加载中')
  })

  it('RouteError 展示错误摘要，并提供重试 / 刷新 / 回首页', () => {
    const reset = vi.fn()
    render(<RouteError error={new Error('chunk load failed')} reset={reset} />)
    expect(screen.getByRole('alert').textContent).toContain('页面加载失败')
    expect(screen.getByText(/chunk load failed/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '重试' }))
    expect(reset).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('button', { name: '刷新页面' })).toBeTruthy()
    expect(screen.getByRole('link', { name: '回到首页' }).getAttribute('href')).toBe('/')
  })

  it('无 reset 时（如直接渲染）不出现重试按钮，仍显示错误原文', () => {
    render(<RouteError error="资源加载失败" />)
    expect(screen.getByText(/资源加载失败/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: '重试' })).toBeNull()
  })
})
