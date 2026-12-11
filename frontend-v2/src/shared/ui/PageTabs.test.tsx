// @vitest-environment jsdom
import { describe, it, expect } from 'vitest'
import { useState } from 'react'
import { render, screen, fireEvent } from '@testing-library/react'
import { PageTabs } from './PageTabs'

const TABS = [
  { key: 'a', label: '视图 A' },
  { key: 'b', label: '视图 B' },
  { key: 'c', label: '视图 C' },
] as const

function Harness() {
  const [tab, setTab] = useState<string>('a')
  return (
    <PageTabs tabs={TABS} active={tab} onChange={setTab} ariaLabel="测试视图切换">
      <p>{`当前内容：${tab}`}</p>
    </PageTabs>
  )
}

describe('PageTabs · WAI-ARIA tabs（roving tabindex + 方向键）', () => {
  it('只有一个 Tab 停点：选中 tab 为 tabIndex=0，其余 -1', () => {
    render(<Harness />)
    const tabs = screen.getAllByRole('tab')
    expect(tabs.map((t) => t.getAttribute('tabindex'))).toEqual(['0', '-1', '-1'])
    expect(tabs[0].getAttribute('aria-selected')).toBe('true')
    expect(tabs[1].getAttribute('aria-selected')).toBe('false')
  })

  it('每个 tab 用 aria-controls 指向自身面板，激活面板有 role=tabpanel 且被 aria-labelledby 关联', () => {
    render(<Harness />)
    const [first] = screen.getAllByRole('tab')
    const panel = screen.getByRole('tabpanel')
    expect(first.getAttribute('aria-controls')).toBe(panel.id)
    expect(panel.getAttribute('aria-labelledby')).toBe(first.id)
    expect(panel.textContent).toContain('当前内容：a')
  })

  it('方向键 → 切换并移动焦点，循环到尾部再回到首个', () => {
    render(<Harness />)
    const tabs = screen.getAllByRole('tab')
    tabs[0].focus()
    fireEvent.keyDown(tabs[0], { key: 'ArrowRight' })
    expect(screen.getByRole('tabpanel').textContent).toContain('当前内容：b')
    expect(document.activeElement).toBe(screen.getAllByRole('tab')[1])

    fireEvent.keyDown(document.activeElement as Element, { key: 'ArrowRight' })
    expect(screen.getByRole('tabpanel').textContent).toContain('当前内容：c')
    fireEvent.keyDown(document.activeElement as Element, { key: 'ArrowRight' })
    // 末尾循环回首项
    expect(screen.getByRole('tabpanel').textContent).toContain('当前内容：a')
  })

  it('方向键 ← / Home / End 同样生效', () => {
    render(<Harness />)
    const tabs = screen.getAllByRole('tab')
    tabs[0].focus()
    fireEvent.keyDown(tabs[0], { key: 'ArrowLeft' })
    expect(screen.getByRole('tabpanel').textContent).toContain('当前内容：c')

    fireEvent.keyDown(screen.getAllByRole('tab')[2], { key: 'Home' })
    expect(screen.getByRole('tabpanel').textContent).toContain('当前内容：a')

    fireEvent.keyDown(screen.getAllByRole('tab')[0], { key: 'End' })
    expect(screen.getByRole('tabpanel').textContent).toContain('当前内容：c')
  })

  it('点击 tab 也会切换（鼠标路径不回归）', () => {
    render(<Harness />)
    fireEvent.click(screen.getByRole('tab', { name: '视图 B' }))
    expect(screen.getByRole('tabpanel').textContent).toContain('当前内容：b')
    expect(screen.getByRole('tab', { name: '视图 B' }).getAttribute('aria-selected')).toBe('true')
  })
})
