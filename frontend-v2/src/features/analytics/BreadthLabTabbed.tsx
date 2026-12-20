import { useState } from 'react'
import { SentimentClock } from '@/features/analytics/SentimentClock'
import { RegimeDuration } from '@/features/analytics/RegimeDuration'
import { SimilarDays } from '@/features/analytics/SimilarDays'
import { InflectionScan } from '@/features/analytics/InflectionScan'
import { MomentumResonance } from '@/features/breadth/MomentumResonance'
import { PageTabs } from '@/shared/ui/PageTabs'
import {
  serializeBreadthLabSearch,
  type BreadthLabRouteSearch,
  type BreadthLabTab,
  type SentimentClockWindow,
} from '@/lib/deeplink'

/** /sentiment-clock 页面五 tab：广度情绪衍生视图聚合。
 *
 *  2026-11-23 合并取证：情绪时钟/温度持续期/历史相似日/拐点扫描四页均走
 *  useBreadthAnalytics → 同一 /breadth-analytics 端点（仅取不同段），动量共振
 *  走同族 useMomentumBreadth；五页均属「广度·温度与情绪」语义簇，合并为
 *  一个页面的 5 个 tab，旧四个路径 redirect（深链兼容），视图零丢失。
 *
 *  T-1342：tab 与情绪时钟窗口都写进 URL（原先只存本机/组件状态），
 *  优先级 URL > sessionStorage > 默认 clock。 */
const TAB_KEY = 'ss_breadth_lab_tab'

const TABS = [
  { key: 'clock', label: '情绪时钟' },
  { key: 'duration', label: '温度持续期' },
  { key: 'similar', label: '历史相似日' },
  { key: 'inflection', label: '拐点扫描' },
  { key: 'momentum', label: '动量共振' },
] as const

/** 除情绪时钟外的四个视图（情绪时钟要透传 window，单独处理）。 */
const VIEWS: Record<string, () => React.JSX.Element> = {
  duration: RegimeDuration,
  similar: SimilarDays,
  inflection: InflectionScan,
  momentum: MomentumResonance,
}

/** 会话内记忆的 tab（存储不可用或值非法都回默认，不影响功能）。 */
function storedTab(): BreadthLabTab {
  try {
    const v = sessionStorage.getItem(TAB_KEY)
    return v !== null && (v === 'clock' || v in VIEWS) ? (v as BreadthLabTab) : 'clock'
  } catch {
    // ui_audit_exempt: 已知静默降级 — sessionStorage 不可用时回默认 tab
    return 'clock'
  }
}

export function BreadthLabTabbed({
  search,
  onSearchChange,
}: {
  /** 来自 validateSearch 的 ?tab=&window=（T-1342）。 */
  search?: BreadthLabRouteSearch
  /** 切 tab / 改窗口后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: BreadthLabRouteSearch) => void
} = {}) {
  const [tab, setTab] = useState<BreadthLabTab>(() => search?.tab ?? storedTab())
  // 窗口在容器里留存：切到别的视图时 URL 不写它（避免废键），切回情绪时钟仍用同一档。
  const [windowSize, setWindowSize] = useState<SentimentClockWindow>(
    search?.window ?? 250,
  )

  const pick = (k: string) => {
    const next: BreadthLabTab = k === 'clock' || k in VIEWS ? (k as BreadthLabTab) : 'clock'
    setTab(next)
    try {
      sessionStorage.setItem(TAB_KEY, next)
    } catch {
      // ui_audit_exempt: 已知静默降级 — 存储失败仅失去会话记忆，切换仍生效
    }
    onSearchChange?.(serializeBreadthLabSearch(next, windowSize))
  }

  const onWindowChange = (s: BreadthLabRouteSearch) => {
    const w = s.window ?? windowSize
    setWindowSize(w)
    onSearchChange?.(serializeBreadthLabSearch('clock', w))
  }

  const View = VIEWS[tab]
  return (
    <PageTabs tabs={TABS} active={tab} onChange={pick} ariaLabel="广度情绪视图切换" wide>
      {tab === 'clock' || !View ? (
        <SentimentClock search={{ window: windowSize }} onSearchChange={onWindowChange} />
      ) : (
        <View />
      )}
    </PageTabs>
  )
}
