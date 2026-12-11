// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

// 路由薄 mock：useRouterState 从外部可变路径读取，便于验证「pathname 变化 → main 获焦」。
let currentPath = '/'
vi.mock('@tanstack/react-router', () => ({
  useRouterState: ({ select }: { select?: (st: unknown) => unknown }) =>
    select ? select({ location: { pathname: currentPath } }) : null,
  useNavigate: () => () => {},
  Link: (props: { to: string; children?: ReactNode }) => (
    <a href={props.to}>{props.children}</a>
  ),
  Outlet: () => <div data-testid="outlet-stub" />,
}))

import { AppShell } from './AppShell'

function renderShell() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <AppShell />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  cleanup()
  currentPath = '/'
})

describe('AppShell 焦点可达性（F3 批次）', () => {
  it('main 带 id="main-content" 且 tabIndex=-1 可编程聚焦', () => {
    renderShell()
    const main = document.querySelector('main')
    expect(main?.id).toBe('main-content')
    expect(main?.getAttribute('tabindex')).toBe('-1')
  })

  it('存在「跳到主内容」skip link，指向 #main-content', () => {
    renderShell()
    const skip = screen.getByText('跳到主内容')
    expect(skip.tagName).toBe('A')
    expect(skip.getAttribute('href')).toBe('#main-content')
    // sr-only：默认视觉隐藏，键盘聚焦时恢复可见
    expect(skip.className).toContain('sr-only')
    expect(skip.className).toContain('focus:not-sr-only')
  })

  it('skip link 排在侧栏之前（首个 Tab 停点，否则要先 Tab 过整条导航）', () => {
    const { container } = renderShell()
    const skip = screen.getByText('跳到主内容')
    const aside = container.querySelector('aside')
    expect(aside).toBeTruthy()
    // DOCUMENT_POSITION_FOLLOWING：aside 在 skip link 之后 → skip 是外壳里第一个可聚焦元素
    const pos = skip.compareDocumentPosition(aside as Node)
    expect(pos & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // 同一容器内第一个交互元素也应是它（不含 <main> 的 tabIndex=-1）
    const focusables = container.querySelectorAll('a[href], button, input, select, textarea')
    expect(focusables[0]).toBe(skip)
  })

  it('侧栏分组总开关有可读名称（窄屏只显 +/− 时不退化成符号）', () => {
    renderShell()
    const toggle = screen.getByRole('button', { name: '展开全部' })
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    // 窄屏可见文字只有 +，名称靠 aria-label 撑住（2026-12-11 390px 读屏名称扫描命中）
    expect(toggle.getAttribute('aria-label')).toBe('展开全部')
  })

  it('pathname 变化后焦点移入 main；首次挂载不抢焦点', () => {
    const { rerender } = renderShell()
    const main = document.querySelector('main')
    // 首挂载：焦点不在 main（不抢初始焦点）
    expect(document.activeElement).not.toBe(main)

    // 模拟路由跳转：更新 mock 路径后重渲染
    currentPath = '/breadth'
    rerender(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AppShell />
      </QueryClientProvider>,
    )
    expect(document.activeElement).toBe(main)
  })
})
