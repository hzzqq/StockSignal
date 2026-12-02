import { useEffect, useRef, type RefObject } from 'react'

/**
 * 共享弹窗焦点管理（focus-a11y 批次 F1）：
 *  - open 变 true：保存当前 document.activeElement，把焦点移入 dialog；
 *  - open 期间：Escape → onClose；Tab / Shift+Tab 在 dialog 内做焦点循环（不可逃逸）；
 *  - open 变 false / 卸载：把焦点归还给打开前的元素（若仍在 DOM）。
 *
 * 三处消费方：KLineModal / EarningsFinancialModal / admin UserManagement 内部 Modal。
 * 注意：dialog div 需带 ref={dialogRef} + tabIndex={-1} 才能被编程聚焦。
 */

/** dialog 内可见可聚焦元素选择器：排除 disabled / hidden / 显式 display:none。 */
const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(', ')

function isVisible(el: Element): boolean {
  if (el.getAttribute('hidden') !== null) return false
  if ((el as HTMLButtonElement).disabled) return false
  const style = window.getComputedStyle(el)
  if (style.display === 'none' || style.visibility === 'hidden') return false
  return true
}

export interface ModalFocusResult {
  dialogRef: RefObject<HTMLDivElement | null>
}

export function useModalFocus(open: boolean, onClose: () => void): ModalFocusResult {
  const dialogRef = useRef<HTMLDivElement | null>(null)
  const prevActiveRef = useRef<HTMLElement | null>(null)
  // onClose 经 ref 持有：调用方（EarningsCalendar / UserManagement 等）常传内联箭头，
  // 父组件重渲染即换引用；若进依赖数组，effect 会 teardown/重挂，焦点在触发元素与
  // 弹窗间抖动。最新引用通过每次渲染同步进 ref，Escape 时取 ref.current 调用。
  const onCloseRef = useRef(onClose)
  useEffect(() => {
    onCloseRef.current = onClose
  })

  useEffect(() => {
    if (!open) return
    // 打开：记录触发元素并移焦入 dialog（渲染已完成，ref 可用）。
    prevActiveRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null
    dialogRef.current?.focus()

    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onCloseRef.current()
        return
      }
      if (e.key !== 'Tab') return
      const dialog = dialogRef.current
      if (!dialog) return
      const items = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
        (el) => isVisible(el) && el.tabIndex >= 0,
      )
      if (items.length === 0) {
        // 无可聚焦元素：拦住 Tab 防焦点逃逸。
        e.preventDefault()
        return
      }
      const current = document.activeElement
      const idx = items.findIndex((el) => el === current)
      let next: HTMLElement
      if (idx === -1) {
        next = items[0]
      } else if (e.shiftKey) {
        next = items[(idx - 1 + items.length) % items.length]
      } else {
        next = items[(idx + 1) % items.length]
      }
      e.preventDefault()
      next.focus()
    }

    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      // 关闭 / 卸载：焦点回归触发元素（若仍在 DOM，避免聚焦到孤立节点）。
      const prev = prevActiveRef.current
      if (prev && prev.isConnected) {
        prev.focus()
      }
      prevActiveRef.current = null
    }
  }, [open])

  return { dialogRef }
}
