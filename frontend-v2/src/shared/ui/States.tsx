import type { ReactNode } from 'react'
import { EmptyStateModern } from './EmptyStateModern'
import { Button } from './Button'

/**
 * 轻量卡片流 · 加载 / 空 / 错误 三态。
 * 诚实红线：取不到即显示「无数据」，不补零、不编造。
 * 语义纠偏：错误态不再用交易屏跌色（绿，属价格语义误用），
 *   改为中性 hairline 细框 + 琥珀点（sf-warn），并带 role=alert 通知读屏。
 */

/** 加载中占位（圆点脉冲，尊重 prefers-reduced-motion）。 */
export function Loading({ label = '加载中…' }: { label?: string }) {
  return (
    <div role="status" className="py-10 flex items-center justify-center gap-2 text-body text-sf-ink-3">
      <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-sf-accent animate-pulse" />
      {label}
    </div>
  )
}

/** 数据缺失态（诚实红线：取不到即显示「无数据」，不补零/不编造）。 */
export function EmptyState({ label = '暂无数据', hint }: { label?: string; hint?: ReactNode }) {
  return (
    <div role="status" className="py-10 text-center">
      <svg
        aria-hidden="true"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="mx-auto mb-2 w-6 h-6 text-sf-ink-3"
      >
        {/* 证据文档缺页隐喻：纸张 + 折角 + 省略行 */}
        <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
        <path d="M14 3v5h5" />
        <path d="M9 13h6M9 16h4" />
      </svg>
      <div className="text-body text-sf-ink-2">{label}</div>
      {hint && <div className="text-label text-sf-ink-3 mt-1">{hint}</div>}
    </div>
  )
}

/** 错误态（解析失败 / 网络错误 / 鉴权过期）。 */
export function ErrorState({
  message,
  onRetry,
  retrying = false,
}: {
  message: string
  /** 可选页内重试；不传时与历史渲染完全一致（零视觉回归）。 */
  onRetry?: () => void
  retrying?: boolean
}) {
  return (
    <div
      role="alert"
      className="my-2 flex items-start gap-2 rounded-tile border border-sf-line bg-sf-surface px-4 py-3 text-body text-sf-ink-2"
    >
      <span aria-hidden="true" className="mt-1.5 w-1.5 h-1.5 shrink-0 rounded-full bg-sf-warn" />
      <span>{message}</span>
      {onRetry && (
        <Button
          variant="secondary"
          size="sm"
          className="ml-auto shrink-0"
          onClick={onRetry}
          disabled={retrying}
        >
          {retrying ? '重试中…' : '重试'}
        </Button>
      )}
    </div>
  )
}

/** 由 useQuery 结果统一分发 加载/错误/空/有数据 四态。 */
export function QueryState({
  isLoading,
  isError,
  error,
  isEmpty,
  children,
  emptyLabel,
  emptyHint,
  onRetry,
  retrying,
  loadingLabel,
}: {
  isLoading: boolean
  isError: boolean
  error?: unknown
  isEmpty?: boolean
  children: ReactNode
  emptyLabel?: string
  emptyHint?: ReactNode
  onRetry?: () => void
  retrying?: boolean
  /** 可选加载文案：同页有多块数据源时，让用户分得清哪块在加载（默认「加载中…」）。 */
  loadingLabel?: string
}) {
  if (isLoading) return <Loading label={loadingLabel} />
  if (isError) {
    const msg = error instanceof Error ? error.message : '加载失败'
    return <ErrorState message={msg} onRetry={onRetry} retrying={retrying} />
  }
  if (isEmpty) return <EmptyStateModern title={emptyLabel ?? '暂无数据'} description={emptyHint} />
  return <>{children}</>
}
