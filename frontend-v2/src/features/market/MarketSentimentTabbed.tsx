import { useState } from 'react'
import { MarketSentiment } from './MarketSentiment'
import { MarketDrivers } from './MarketDrivers'
import { PageTabs } from '@/shared/ui/PageTabs'
import { AutoRefreshBar } from '@/shared/ui/AutoRefresh'
import {
  serializeSentimentSearch,
  type SentimentRouteSearch,
  type SentimentTab,
} from '@/lib/deeplink'

/** /market-sentiment 页面双 tab：情绪温度计（主）+ 市场驱动力五维。
 *
 *  2026-11-22 侧栏减臃肿：原独立页 /market-drivers 并入本页 tab（两者本就
 *  复用同一端点 /api/v2/read/market-sentiment 的 21 指标数据），旧路径
 *  redirect 到 /market-sentiment；tab 选择会话内记忆（sessionStorage）。
 *
 *  T-1338：tab 也写进 URL（?tab=drivers）——sessionStorage 只能记在自己这台机器上，
 *  链接发给别人永远落在情绪温度计。优先级：URL > 会话记忆 > 默认。 */
const TAB_KEY = 'ss_market_tab'

const TABS = [
  { key: 'sentiment', label: '情绪温度计' },
  { key: 'drivers', label: '市场驱动力' },
] as const

/** 会话内记忆的 tab（存储不可用就回默认，不影响功能）。 */
function storedTab(): SentimentTab {
  try {
    return sessionStorage.getItem(TAB_KEY) === 'drivers' ? 'drivers' : 'sentiment'
  } catch {
    // ui_audit_exempt: 已知静默降级 — sessionStorage 不可用时回默认 tab，不影响功能
    return 'sentiment'
  }
}

export function MarketSentimentTabbed({
  search,
  onSearchChange,
}: {
  /** 来自 validateSearch 的 ?days=&tab=（T-1334 / T-1338）。 */
  search?: SentimentRouteSearch
  /** 改 tab 后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: SentimentRouteSearch) => void
} = {}) {
  const [tab, setTab] = useState<SentimentTab>(() => search?.tab ?? storedTab())

  const pick = (k: string) => {
    const next: SentimentTab = k === 'drivers' ? 'drivers' : 'sentiment'
    setTab(next)
    try {
      sessionStorage.setItem(TAB_KEY, next)
    } catch {
      // ui_audit_exempt: 已知静默降级 — 存储失败仅失去会话记忆，切换仍生效
    }
    // days 一并带上：在情绪 tab 改过回溯天数再切到驱动力，切回来天数不丢。
    onSearchChange?.(serializeSentimentSearch(search?.days, next))
  }

  return (
    <div className="flow">
      <AutoRefreshBar />
      <PageTabs tabs={TABS} active={tab} onChange={pick} ariaLabel="市场情绪视图切换">
      {tab === 'drivers' ? <MarketDrivers /> : <MarketSentiment search={search} onSearchChange={onSearchChange} />}
    </PageTabs>
    </div>
  )
}
