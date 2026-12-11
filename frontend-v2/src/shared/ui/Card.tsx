import type { ReactNode } from 'react'

/**
 * 轻量卡片流 · 通用卡片容器。
 * 扁平实色表面 + 1px hairline 边框 + 20px 留白（DESIGN.md §2.3）。
 * 克制层次：默认零阴影，hover 时以 e2 阴影轻微抬升（transition-shadow）。
 * 无障碍：有标题时以 region 语义 + aria-label 命名，读屏可逐块跳转。
 * 注：title 可为 ReactNode，仅 string 时作为 aria-label（节点无法可靠转文本）。
 */
export function Card({
  title,
  children,
  className = '',
  right,
}: {
  title?: ReactNode
  children: ReactNode
  className?: string
  right?: ReactNode
}) {
  const ariaLabel = typeof title === 'string' ? title : undefined
  return (
    <section
      role={ariaLabel ? 'region' : undefined}
      aria-label={ariaLabel}
      className={`rounded-card bg-sf-surface border border-sf-line p-5 transition-shadow hover:shadow-e2 ${className}`}
    >
      {(title || right) && (
        <header className="flex items-center justify-between mb-4">
          {/* 卡片标题是页面 h1 之下的一级分区 → h2（2026-12-11 标题层级收敛：
              原先 h3 使页面结构变成 h1 → h3 跳级；卡片内子节随之用 h3） */}
          {title && <h2 className="text-title font-medium text-sf-ink-2">{title}</h2>}
          {right}
        </header>
      )}
      {children}
    </section>
  )
}
