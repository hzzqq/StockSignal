import { useId, useRef, type KeyboardEvent, type ReactNode } from 'react'

/** 页面级双 tab 切换条（2026-11-22 侧栏减臃肿：相似页并入同一路由的 tab 视图）。
 *
 *  语义约定（WAI-ARIA Tabs，2026-12-11 补齐）：
 *   - role=tablist + role=tab + aria-selected；
 *   - **roving tabindex**：只有选中 tab 在 Tab 序列里（tabIndex=0），其余 -1；
 *   - 方向键 ←/→ 循环切换、Home/End 跳首尾，并同步移动焦点 + 激活；
 *   - 每个 tab 用 aria-controls 指向对应 role=tabpanel（id 由 useId 生成，避免多页冲突）。
 *
 *  注意：内容由调用方作为 children 传入，本组件负责包一层 tabpanel，
 *  保证读屏把「选项条 → 内容区」的从属关系念出来。
 *  持久化由调用方负责（本组件只受控渲染）。
 */
export interface PageTab {
  key: string
  label: string
}

export function PageTabs({
  tabs,
  active,
  onChange,
  ariaLabel,
  wide = false,
  children,
}: {
  tabs: readonly PageTab[]
  active: string
  onChange: (key: string) => void
  ariaLabel: string
  wide?: boolean
  /** 当前 tab 的内容；外层自动包 role=tabpanel 并与选中 tab 关联。 */
  children?: ReactNode
}) {
  const base = useId()
  const refs = useRef<Array<HTMLButtonElement | null>>([])
  const last = tabs.length - 1
  const idx = Math.max(0, tabs.findIndex((t) => t.key === active))

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    let next = -1
    if (e.key === 'ArrowRight') next = idx >= last ? 0 : idx + 1
    else if (e.key === 'ArrowLeft') next = idx <= 0 ? last : idx - 1
    else if (e.key === 'Home') next = 0
    else if (e.key === 'End') next = last
    if (next < 0 || next === idx) {
      // 首尾同键也拦下默认行为（避免把焦点丢出 tablist）
      if (next >= 0) e.preventDefault()
      return
    }
    e.preventDefault()
    onChange(tabs[next].key)
    refs.current[next]?.focus()
  }

  const panelId = `${base}-panel-${tabs[idx]?.key ?? 'x'}`

  return (
    <>
      {/* oxlint-disable-next-line jsx-a11y/interactive-supports-focus --
          tablist 自身不该进焦点序列：焦点由内部 role=tab 承担（WAI-ARIA Tabs 模式） */}
      <div
        className={`flex rounded-tile border border-sf-line bg-sf-surface-2 p-1 mb-4 ${wide ? 'max-w-[720px]' : 'max-w-[420px]'}`}
        role="tablist"
        aria-label={ariaLabel}
        onKeyDown={onKeyDown}
      >
        {tabs.map((t, i) => (
          <button
            key={t.key}
            ref={(el) => {
              refs.current[i] = el
            }}
            type="button"
            role="tab"
            id={`${base}-tab-${t.key}`}
            aria-selected={active === t.key}
            aria-controls={`${base}-panel-${t.key}`}
            tabIndex={active === t.key ? 0 : -1}
            onClick={() => onChange(t.key)}
            className={`flex-1 py-1.5 rounded-tile border-0 cursor-pointer text-label font-semibold ${
              active === t.key ? 'text-white' : 'text-sf-ink-2 bg-transparent hover:text-sf-ink'
            }`}
            style={
              active === t.key
                ? { background: 'linear-gradient(90deg, var(--color-brand-1), var(--color-brand-2))' }
                : undefined
            }
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={panelId} aria-labelledby={`${base}-tab-${tabs[idx]?.key ?? ''}`}>
        {children}
      </div>
    </>
  )
}
