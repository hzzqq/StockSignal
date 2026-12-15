import { useEffect, useState } from 'react'
import { useQueryClient, type QueryKey } from '@tanstack/react-query'

/**
 * 自动刷新（T-1331）：v1 的盯盘类页面靠 `@st.fragment(run_every=60)` 每 60 秒重取，
 * v2 迁过来只有「进页取一次」的快照（staleTime 30 分钟），用户会明显感觉「数据不动了」。
 * 这里补一个可复用开关，不偷偷刷、也不默认刷。
 *
 * 三条约束（都是诚实语义）：
 *  - **默认关闭**：不做背地里消耗接口的事；关着时如实说明「当前是进页快照」；
 *  - 页面隐藏（切后台/切标签页）时**暂停**，回来立即补刷一次，不在你看不见时偷偷刷；
 *  - 开启后如实显示间隔与上次刷新时刻，取数失败由各页已有的错误态呈现，不在这里吞。
 *
 * 用法（queryKeys 必须是模块级常量，否则每次渲染换引用会让定时器反复重建）：
 *   const REFRESH_KEYS: QueryKey[] = [['read', 'watch']]
 *   <AutoRefreshBar queryKeys={REFRESH_KEYS} />
 */

const OPTIONS = [
  { ms: 0, label: '关闭' },
  { ms: 60_000, label: '60 秒' },
  { ms: 120_000, label: '120 秒' },
] as const

function clock(ts: number): string {
  return new Date(ts).toLocaleTimeString('zh-CN', { hour12: false })
}

export function AutoRefreshBar({ queryKeys }: { queryKeys: QueryKey[] }) {
  const qc = useQueryClient()
  const [intervalMs, setIntervalMs] = useState<number>(0)
  const [lastAt, setLastAt] = useState<number | null>(null)

  useEffect(() => {
    if (!intervalMs) return
    const tick = () => {
      // 页面不可见时不刷（避免后台空转 + 攒一堆没人看的请求）
      if (document.hidden) return
      queryKeys.forEach((k) => {
        void qc.invalidateQueries({ queryKey: k })
      })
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
  }, [intervalMs, qc, queryKeys])

  function refreshNow() {
    queryKeys.forEach((k) => {
      void qc.invalidateQueries({ queryKey: k })
    })
    setLastAt(Date.now())
  }

  return (
    <div
      role="group"
      aria-label="自动刷新设置"
      className="flex flex-wrap items-center gap-2 text-[11px] text-sf-ink-3"
    >
      <label className="flex items-center gap-1">
        自动刷新
        <select
          aria-label="自动刷新间隔"
          value={intervalMs}
          onChange={(e) => setIntervalMs(Number(e.target.value))}
          className="rounded-tile border border-sf-line bg-sf-surface px-1.5 py-0.5 text-[11px] text-sf-ink-2"
        >
          {OPTIONS.map((o) => (
            <option key={o.ms} value={o.ms}>
              {o.label}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        onClick={refreshNow}
        className="rounded-tile border border-sf-line px-2 py-0.5 text-sf-ink-2 hover:border-sf-accent"
      >
        立即刷新
      </button>
      <span role="status">
        {intervalMs === 0
          ? '当前为进入页面时的快照，不会自己更新'
          : `每 ${intervalMs / 1000} 秒重取；页面切走或隐藏时暂停，切回来立即补一次`}
        {lastAt == null ? '' : ` · 上次刷新 ${clock(lastAt)}`}
      </span>
    </div>
  )
}
