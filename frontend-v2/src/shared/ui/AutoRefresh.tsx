import { useEffect, useState } from 'react'
import { useQueryClient, type Query, type QueryClient, type QueryKey } from '@tanstack/react-query'

/**
 * 自动刷新（T-1331 起，T-1332 扩到全部盯盘 / 实时类页面）：
 * v1 的 24 个页面靠 `@st.fragment(run_every=60)` 每 60 秒重取，
 * v2 迁过来只有「进页取一次」的快照（staleTime 普遍 30 分钟），用户会明显感觉「数据不动了」。
 *
 * 三条约束（都是诚实语义）：
 *  - **默认关闭**：不做背地里消耗接口的事；关着时如实说明「当前是进页快照」；
 *  - 页面隐藏（切后台/切标签页）时**暂停**，回来立即补刷一次，不在你看不见时偷偷刷；
 *  - 开启后如实显示间隔与上次刷新时刻，取数失败由各页已有的错误态呈现，不在这里吞。
 *
 * 刷新范围：只失效**只读数据查询**（全站统一 `['read', ...]` 前缀）。
 * 不碰登录态 / 健康检查 / 搜索建议——那些按需触发，跟着定时刷只会浪费请求。
 * 用前缀 predicate 而不是逐页维护 queryKey 清单：页面换查询时不会漏接，也不会刷错。
 *
 * 交互形态刻意用**按钮组**而不是下拉框：页面里已有大量股票筛选下拉（role=combobox），
 * 再塞一个下拉会和既有测试/无障碍查询撞名，按钮 + aria-pressed 既清楚又不歧义。
 *
 * 用法：页面顶部一行 `<AutoRefreshBar />`（须在 QueryClientProvider 内）。
 */

const DATA_KEY_PREFIX = 'read'

/** 是否为页面数据查询（避免把登录态 / 搜索建议也定时重取）。 */
function isDataQuery(key: QueryKey): boolean {
  return key[0] === DATA_KEY_PREFIX
}

const OPTIONS = [
  { ms: 0, label: '关' },
  { ms: 60_000, label: '60 秒' },
  { ms: 120_000, label: '120 秒' },
] as const

function clock(ts: number): string {
  return new Date(ts).toLocaleTimeString('zh-CN', { hour12: false })
}

/** 只失效当前挂载的只读数据查询（refetchType 默认 active，不会连带拉别的页面）。 */
function invalidateDataQueries(qc: QueryClient): void {
  void qc.invalidateQueries({ predicate: (q: Query) => isDataQuery(q.queryKey) })
}

export function AutoRefreshBar() {
  const qc = useQueryClient()
  const [intervalMs, setIntervalMs] = useState<number>(0)
  const [lastAt, setLastAt] = useState<number | null>(null)

  function refreshNow() {
    invalidateDataQueries(qc)
    setLastAt(Date.now())
  }

  useEffect(() => {
    if (!intervalMs) return
    const tick = () => {
      // 页面不可见时不刷（避免后台空转 + 攒一堆没人看的请求）
      if (document.hidden) return
      invalidateDataQueries(qc)
      setLastAt(Date.now())
    }
    const id = window.setInterval(tick, intervalMs)
    // 从后台切回来时立即补一次，别让用户盯着停住的数据
    const onVisible = () => {
      if (!document.hidden) tick()
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      window.clearInterval(id)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [intervalMs, qc])

  return (
    <div
      role="group"
      aria-label="自动刷新设置"
      className="flex flex-wrap items-center gap-2 text-[11px] text-sf-ink-3"
    >
      <span>自动刷新</span>
      {OPTIONS.map((o) => (
        <button
          key={o.ms}
          type="button"
          aria-pressed={intervalMs === o.ms}
          onClick={() => setIntervalMs(o.ms)}
          className={`rounded-tile border px-2 py-0.5 ${
            intervalMs === o.ms
              ? 'border-sf-accent text-sf-ink'
              : 'border-sf-line text-sf-ink-3 hover:border-sf-accent'
          }`}
        >
          {o.label}
        </button>
      ))}
      <button
        type="button"
        onClick={refreshNow}
        className="rounded-tile border border-sf-line px-2 py-0.5 text-sf-ink-2 hover:border-sf-accent"
      >
        立即刷新
      </button>
      <span aria-live="polite">
        {intervalMs === 0
          ? '当前为进入页面时的快照，不会自己更新'
          : `每 ${intervalMs / 1000} 秒重取；页面切走或隐藏时暂停，切回来立即补一次`}
        {lastAt == null ? '' : ` · 上次刷新 ${clock(lastAt)}`}
      </span>
    </div>
  )
}
