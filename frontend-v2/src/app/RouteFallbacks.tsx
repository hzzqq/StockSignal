/**
 * 路由级加载 / 错误兜底（体验优化，2026-12-09）。
 *
 * - RoutePending：懒加载页面分包期间显示，避免内容区空白闪烁；
 *   由 router 的 defaultPendingMs / defaultPendingMinMs 控制出现时机与最短展示时长。
 * - RouteError：页面渲染或路由加载抛错时的兜底 UI，给出错误摘要与「重试 / 刷新 / 回首页」，
 *   替代 TanStack 默认的极简错误输出。AppShell 的 PageErrorBoundary 仍是最后一道兜底。
 */
export interface RouteErrorProps {
  error?: unknown
  reset?: () => void
}

function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message
  if (typeof error === 'string' && error.trim()) return error
  return '未知错误'
}

const BTN =
  'rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-label text-sf-ink-2 hover:border-sf-accent hover:text-sf-ink'

export function RoutePending() {
  return (
    <div role="status" className="flow">
      <span className="flex items-center gap-2 text-body text-sf-ink-3">
        <span
          aria-hidden="true"
          className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-r-transparent"
        />
        页面加载中…
      </span>
    </div>
  )
}

export function RouteError({ error, reset }: RouteErrorProps) {
  return (
    <div role="alert" className="flow">
      <h2 className="text-title font-semibold text-sf-ink">页面加载失败</h2>
      <p className="text-body text-sf-ink-2">
        可能是网络波动，或版本已更新导致旧资源失效。可以重试，或刷新页面后再试。
      </p>
      <p className="break-all text-label text-sf-ink-3">错误信息：{errorMessage(error)}</p>
      <div className="flex flex-wrap gap-2">
        {reset && (
          <button type="button" className={BTN} onClick={reset}>
            重试
          </button>
        )}
        <button type="button" className={BTN} onClick={() => window.location.reload()}>
          刷新页面
        </button>
        <a className={BTN} href="/">
          回到首页
        </a>
      </div>
    </div>
  )
}
