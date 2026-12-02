import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { useState } from 'react'
import { useModalFocus } from './modalFocus'

/** 测试宿主：受控 open 的双按钮弹窗。 */
function Host({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { dialogRef } = useModalFocus(open, onClose)
  if (!open) return null
  return (
    <div ref={dialogRef} role="dialog" aria-modal="true" tabIndex={-1} data-testid="dialog">
      <button type="button" onClick={onClose}>
        按钮 A
      </button>
      <button type="button">按钮 B</button>
    </div>
  )
}

/** 可开合的包装：外部点击按钮打开弹窗，便于验证焦点回归。 */
function Wrapper({ onClose }: { onClose: () => void }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        打开弹窗
      </button>
      <Host open={open} onClose={() => { setOpen(false); onClose() }} />
    </>
  )
}

describe('useModalFocus 焦点可达性', () => {
  it('① open 后 dialog 容器获得焦点', () => {
    const { getByTestId } = render(<Host open onClose={() => {}} />)
    const dialog = getByTestId('dialog')
    expect(document.activeElement).toBe(dialog)
  })

  it('② Tab 在 dialog 内两个按钮间循环，不逃逸到 dialog 外', () => {
    render(
      <div>
        <button type="button">dialog 外前置按钮</button>
        <Host open onClose={() => {}} />
        <button type="button">dialog 外后置按钮</button>
      </div>,
    )
    const dialog = screen.getByTestId('dialog')
    const btnA = screen.getByRole('button', { name: '按钮 A' })
    const btnB = screen.getByRole('button', { name: '按钮 B' })

    // 从按钮 A 开始 Tab → 按钮 B
    btnA.focus()
    fireEvent.keyDown(window, { key: 'Tab' })
    expect(document.activeElement).toBe(btnB)

    // 再 Tab → 环绕回按钮 A（不会落到「dialog 外后置按钮」）
    fireEvent.keyDown(window, { key: 'Tab' })
    expect(document.activeElement).toBe(btnA)

    // Shift+Tab 反向环绕：按钮 A → 按钮 B
    fireEvent.keyDown(window, { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(btnB)
    expect(dialog.contains(document.activeElement)).toBe(true)
  })

  it('③ Escape 触发 onClose', () => {
    const onClose = vi.fn()
    render(<Host open onClose={onClose} />)
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('④ 关闭后焦点回归打开前的触发元素', () => {
    const onClose = vi.fn()
    render(<Wrapper onClose={onClose} />)
    const opener = screen.getByRole('button', { name: '打开弹窗' })
    opener.focus()
    fireEvent.click(opener)

    // 打开后焦点在 dialog 内
    const dialog = screen.getByTestId('dialog')
    expect(dialog.contains(document.activeElement)).toBe(true)

    // Esc 关闭（经 Wrapper setOpen(false) 卸载弹窗，cleanup 内焦点回归触发元素）
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
    expect(document.activeElement).toBe(opener)
  })

  it('⑥ 父组件重渲染（onClose 引用变化）不抖动焦点，Escape 仍调最新 onClose', () => {
    const onClose1 = vi.fn()
    const { rerender } = render(<Host open onClose={onClose1} />)
    const dialog = screen.getByTestId('dialog')
    expect(document.activeElement).toBe(dialog)
    const btnA = screen.getByRole('button', { name: '按钮 A' })
    btnA.focus()

    // 父组件重渲染：传入新的内联 onClose（引用变化，模拟调用方真实用法）
    const onClose2 = vi.fn()
    rerender(<Host open onClose={onClose2} />)

    // 焦点仍停留在 dialog 内原元素——不因 effect teardown 把焦点拉回触发元素
    expect(document.activeElement).toBe(btnA)
    expect(dialog.contains(document.activeElement)).toBe(true)

    // Escape 仍生效，且调用的是最新 onClose
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose2).toHaveBeenCalledTimes(1)
    expect(onClose1).not.toHaveBeenCalled()
  })

  it('⑤ 无可聚焦元素时 Tab 被 preventDefault 防逃逸', () => {
    render(
      <div>
        <button type="button">dialog 外按钮</button>
        <div data-testid="empty-host">
          <EmptyDialog />
        </div>
      </div>,
    )
    const evt = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true })
    window.dispatchEvent(evt)
    expect(evt.defaultPrevented).toBe(true)
  })
})

/** 空 dialog：只有容器无任何可聚焦子元素。 */
function EmptyDialog() {
  const { dialogRef } = useModalFocus(true, () => {})
  return (
    <div ref={dialogRef} role="dialog" tabIndex={-1} data-testid="empty-dialog">
      <span>纯文本无控件</span>
    </div>
  )
}
