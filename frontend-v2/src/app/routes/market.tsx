import { Suspense } from 'react'
import { createRoute, redirect, useNavigate } from '@tanstack/react-router'
import { appRoute } from './base'
import {
  resolveAnnouncementsSearch,
  resolveBreadthLabSearch,
  resolveCodeSearch,
  resolveLimitUpSearch,
  resolveMarketCubeSearch,
  resolveSentimentSearch,
  resolveStrengthSearch,
  resolveWatchSearch,
  resolveSmartScreenerSearch,
  resolveQuantAgentSearch,
  resolveDecisionQaSearch,
  resolvePortfolioSearch,
} from '@/lib/deeplink'
import type {
  AnnouncementsRouteSearch,
  BreadthLabRouteSearch,
  CodeRouteSearch,
  DecisionQaRouteSearch,
  LimitUpRouteSearch,
  MarketCubeRouteSearch,
  PortfolioRouteSearch,
  QuantAgentRouteSearch,
  SentimentRouteSearch,
  SmartScreenerRouteSearch,
  StrengthRouteSearch,
  WatchRouteSearch,
} from '@/lib/deeplink'
import { RouteLoading } from './lazy'
import {
  LazyAlerts,
  LazyBreadthDivergence,
  LazyBreadthOverview,
  LazyCondOrders,
  LazyDashboard,
  LazyDecisionPanel,
  LazyDecisionQa,
  LazyDecisionReplay,
  LazyDragonTiger,
  LazyEtfScreener,
  LazyEventPoolView,
  LazyFundFlow,
  LazyLadderResonance,
  LazyLimitUpReview,
  LazyMacroData,
  LazyMarketCube,
  LazyMarketPanorama,
  LazyMarketSentiment,
  LazyMarketStrength,
  LazyMorningReport,
  LazyP1Signals,
  LazyPaperTrades,
  LazyPatternScan,
  LazyPortfolio,
  LazyQuantAgent,
  LazyQuoteBoard,
  LazyRealTrading,
  LazyRecommendation,
  LazySectorRotation,
  LazySentimentClock,
  LazySmartScreener,
  LazyStockEventTracker,
  LazyStrong,
  LazyTemperatureBacktest,
  LazyTheme,
  LazyTradingAccount,
  LazyVoiceEvents,
  LazyWatch,
  LazyWebApps,
} from './lazy'

/** 行情 / 市场广度·情绪 / 板块资金 / 组合交易（P2-6：从 router.tsx 按域拆出）。 */

const dashboardRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/',
  component: LazyDashboard,
})

const decisionRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/decision',
  component: LazyDecisionPanel,
})

// 99 决策问答（v1 → v2 迁移，2026-12-06）：本地引擎 + 归档数据溯源。
// T-1353：?q= 只表达已提问的那句（点「提问」才回写），打开链接即出同一条带溯源的回答。
const decisionQaRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/decision-qa',
  validateSearch: (raw: Record<string, unknown>): DecisionQaRouteSearch =>
    resolveDecisionQaSearch(raw),
  component: DecisionQaRouteView,
})

function DecisionQaRouteView() {
  const search = decisionQaRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyDecisionQa
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/decision-qa', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 32 智能选股（v1 → v2 迁移，2026-12-06）：12 策略组合 + 二道闸。
// T-1348：运行配置可分享（来源池/策略集合/组合方式/前 N/阈值），URL 只表达已运行的那次。
const smartScreenerRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/smart-screener',
  validateSearch: (raw: Record<string, unknown>): SmartScreenerRouteSearch =>
    resolveSmartScreenerSearch(raw),
  component: SmartScreenerRouteView,
})

/** 薄 wrapper：点「开始选股」后 `replace` 回写配置；深链只回填表单，不自动复跑。 */
function SmartScreenerRouteView() {
  const search = smartScreenerRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazySmartScreener
        search={search}
        onSearchChange={(s) =>
          void navigate({ to: '/smart-screener', search: s, replace: true })
        }
      />
    </Suspense>
  )
}

// 43 实盘交易 / 44 智能条件单（2026-12-06 老板明确授权接入真实下单）。
const realTradingRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/real-trading',
  component: LazyRealTrading,
})
const condOrdersRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/cond-orders',
  component: LazyCondOrders,
})

const replayRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/replay',
  component: LazyDecisionReplay,
})

const morningRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/morning',
  component: LazyMorningReport,
})

const p1Route = createRoute({
  getParentRoute: () => appRoute,
  path: '/p1',
  component: LazyP1Signals,
})

const p1ConstructionRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/p1-construction',
  // 2026-11-22 侧栏减臃肿：组合构建诊断并入 /p1 tab（P1Tabbed），旧路径永久重定向。
  beforeLoad: () => {
    throw redirect({ to: '/p1' })
  },
})

const recommendRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/recommend',
  component: LazyRecommendation,
})

const paperRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/paper',
  component: LazyPaperTrades,
})

const alertsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/alerts',
  component: LazyAlerts,
})

const webappsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/webapps',
  component: LazyWebApps,
})

const breadthRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/breadth',
  component: LazyBreadthOverview,
})

const breadthDivergenceRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/breadth-divergence',
  component: LazyBreadthDivergence,
})

const temperatureBacktestRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/temperature-backtest',
  component: LazyTemperatureBacktest,
})

// 31 形态选股：v1 离线纯函数算法后端化（parity C）
const patternScanRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/pattern-scan',
  component: LazyPatternScan,
})

const ladderRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/ladder',
  component: LazyLadderResonance,
})

// 20 事件因子池：T-1345 公告速览的 ?ann_date=&ann_type= 入边与回写。
const eventsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/events',
  validateSearch: (raw: Record<string, unknown>): AnnouncementsRouteSearch =>
    resolveAnnouncementsSearch(raw),
  component: EventsRouteView,
})

function EventsRouteView() {
  const search = eventsRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyEventPoolView
        search={search}
        onSearchChange={(next) => void navigate({ to: '/events', search: next, replace: true })}
      />
    </Suspense>
  )
}

// 23 个股事件追踪（T-1334）：?code= 入边 + 选股回写，分享即某只票的事件时间轴。
const stockEventsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/stock-events',
  validateSearch: (raw: Record<string, unknown>): CodeRouteSearch => resolveCodeSearch(raw),
  component: StockEventsRouteView,
})

function StockEventsRouteView() {
  const search = stockEventsRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyStockEventTracker
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/stock-events', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

const panoramaRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/panorama',
  component: LazyMarketPanorama,
})

const regimeRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/regime',
  // 2026-11-23 相似页合并：市场状态机并入 /panorama 的 tab，旧路径永久重定向。
  beforeLoad: () => {
    throw redirect({ to: '/panorama' })
  },
})

// 45 持仓中心：T-1354 分段视图（持仓/收益归因/决策落地）与落地权重来源可分享。
const portfolioRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/portfolio',
  validateSearch: (raw: Record<string, unknown>): PortfolioRouteSearch =>
    resolvePortfolioSearch(raw),
  component: PortfolioRouteView,
})

function PortfolioRouteView() {
  const search = portfolioRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyPortfolio
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/portfolio', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

const fundFlowRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/fund-flow',
  component: LazyFundFlow,
})

const tradingAccountRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/trading-account',
  component: LazyTradingAccount,
})

const macroDataRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/macro-data',
  component: LazyMacroData,
})

const dragonTigerRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/dragon-tiger',
  component: LazyDragonTiger,
})

const themeRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/theme',
  component: LazyTheme,
})

const strongRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/strong',
  component: LazyStrong,
})

const sectorRotationRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/sector-rotation',
  component: LazySectorRotation,
})

// 14 智能盯盘：T-1337 加 ?flow=&alert=（v1 存在 session_state 的筛选项，关页即丢）。
const watchRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/watch',
  validateSearch: (raw: Record<string, unknown>): WatchRouteSearch => resolveWatchSearch(raw),
  component: WatchRouteView,
})

function WatchRouteView() {
  const search = watchRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyWatch
        search={search}
        onSearchChange={(next) => void navigate({ to: '/watch', search: next, replace: true })}
      />
    </Suspense>
  )
}

const quoteBoardRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/quote-board',
  component: LazyQuoteBoard,
})

// 65 投机情绪周期时钟（v2 native /sentiment-clock）：离线可靠广度统计真页面。
// T-1342：?tab=（5 个视图）+ ?window=（情绪时钟区间）入边与回写，视图可直接分享。
const sentimentClockRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/sentiment-clock',
  validateSearch: (raw: Record<string, unknown>): BreadthLabRouteSearch =>
    resolveBreadthLabSearch(raw),
  component: SentimentClockRouteView,
})

function SentimentClockRouteView() {
  const search = sentimentClockRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazySentimentClock
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/sentiment-clock', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 67 历史相似日聚类（v2 native /similar-days）：离线可靠广度统计真页面。
const similarDaysRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/similar-days',
  // 2026-11-23 相似页合并：并入 /sentiment-clock 的广度情绪 tab，旧路径永久重定向。
  beforeLoad: () => { throw redirect({ to: '/sentiment-clock' }) },
})

// 68 情绪拐点扫描器（v2 native /inflection-scan）：离线可靠广度统计真页面。
const inflectionScanRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/inflection-scan',
  // 2026-11-23 相似页合并：并入 /sentiment-clock 的广度情绪 tab，旧路径永久重定向。
  beforeLoad: () => { throw redirect({ to: '/sentiment-clock' }) },
})

// 69 温度持续期与回归时长（v2 native /regime-duration）：离线可靠广度统计真页面。
const regimeDurationRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/regime-duration',
  // 2026-11-23 相似页合并：并入 /sentiment-clock 的广度情绪 tab，旧路径永久重定向。
  beforeLoad: () => { throw redirect({ to: '/sentiment-clock' }) },
})

// 62 动量×广度共振（v2 native /momentum-resonance）：离线广度统计真页面。
const momentumResonanceRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/momentum-resonance',
  // 2026-11-23 相似页合并：并入 /sentiment-clock 的广度情绪 tab，旧路径永久重定向。
  beforeLoad: () => { throw redirect({ to: '/sentiment-clock' }) },
})

// 70 涨停复盘 × 龙头识别（v2 native /limit-up-review）：实时涨停池（东财，10 分钟缓存）。
// T-1344：?date= 入边 + 点查询回写，某日复盘可分享。
const limitUpReviewRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/limit-up-review',
  validateSearch: (raw: Record<string, unknown>): LimitUpRouteSearch =>
    resolveLimitUpSearch(raw),
  component: LimitUpReviewRouteView,
})

function LimitUpReviewRouteView() {
  const search = limitUpReviewRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyLimitUpReview
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/limit-up-review', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 50 市场情绪·广度与情绪温度计（v2 native /market-sentiment）：实时市场驱动力（21 指标）。
// T-1334：?days= 入边 + 改档回写，回溯窗口可分享（v1 是 session_state，刷新就丢）。
const marketSentimentRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/market-sentiment',
  validateSearch: (raw: Record<string, unknown>): SentimentRouteSearch =>
    resolveSentimentSearch(raw),
  component: MarketSentimentRouteView,
})

function MarketSentimentRouteView() {
  const search = marketSentimentRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyMarketSentiment
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/market-sentiment', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 13 市场强弱一览（v1 → v2 迁移，2026-12-06）：归一化多线 + 信号灯。
// T-1335：?window= 入边 + 改区间回写，看图区间可分享（v1 是 session_state，刷新就丢）。
const marketStrengthRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/market-strength',
  validateSearch: (raw: Record<string, unknown>): StrengthRouteSearch =>
    resolveStrengthSearch(raw),
  component: MarketStrengthRouteView,
})

function MarketStrengthRouteView() {
  const search = marketStrengthRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyMarketStrength
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/market-strength', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 17 市场魔方（v1 → v2 迁移，2026-12-06）：全球/日韩/有色/AI 四 tab。
// T-1341：?tab= 入边 + 切 tab 回写，五个 tab（含设置）都可分享。
const marketCubeRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/market-cube',
  validateSearch: (raw: Record<string, unknown>): MarketCubeRouteSearch =>
    resolveMarketCubeSearch(raw),
  component: MarketCubeRouteView,
})

function MarketCubeRouteView() {
  const search = marketCubeRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyMarketCube
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/market-cube', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 87 语音事件（v1 → v2 迁移，2026-12-06）：上传 → ASR → 规则标注 → 存档。
const voiceEventsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/voice-events',
  component: LazyVoiceEvents,
})

// 25 QuantAgent 多智能体投研（v1 → v2 迁移，2026-12-06）：后台任务 + 轮询。
// T-1352：?task= 打开即回看该任务（进度/报告），发起成功后回写任务 id + 本次参数。
const quantAgentRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/quantagent',
  validateSearch: (raw: Record<string, unknown>): QuantAgentRouteSearch =>
    resolveQuantAgentSearch(raw),
  component: QuantAgentRouteView,
})

function QuantAgentRouteView() {
  const search = quantAgentRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyQuantAgent
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/quantagent', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 33 ETF 筛选器（v1 → v2 迁移，2026-12-06）：实时行情 + 前端筛选/排序。
const etfScreenerRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/etf-screener',
  component: LazyEtfScreener,
})

// 15 市场驱动力（2026-11-22 侧栏减臃肿）：并入 /market-sentiment tab
// （MarketSentimentTabbed，两视图本就复用同一端点 21 指标数据），旧路径永久重定向。
const marketDriversRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/market-drivers',
  beforeLoad: () => {
    throw redirect({ to: '/market-sentiment' })
  },
})

export const marketRoutes = [
  dashboardRoute,
  decisionRoute,
  decisionQaRoute,
  smartScreenerRoute,
  realTradingRoute,
  condOrdersRoute,
  replayRoute,
  morningRoute,
  p1Route,
  p1ConstructionRoute,
  recommendRoute,
  paperRoute,
  alertsRoute,
  webappsRoute,
  breadthRoute,
  breadthDivergenceRoute,
  temperatureBacktestRoute,
  patternScanRoute,
  ladderRoute,
  eventsRoute,
  stockEventsRoute,
  panoramaRoute,
  regimeRoute,
  portfolioRoute,
  fundFlowRoute,
  tradingAccountRoute,
  macroDataRoute,
  dragonTigerRoute,
  themeRoute,
  strongRoute,
  sectorRotationRoute,
  watchRoute,
  quoteBoardRoute,
  sentimentClockRoute,
  similarDaysRoute,
  inflectionScanRoute,
  regimeDurationRoute,
  momentumResonanceRoute,
  limitUpReviewRoute,
  marketSentimentRoute,
  marketStrengthRoute,
  etfScreenerRoute,
  quantAgentRoute,
  voiceEventsRoute,
  marketCubeRoute,
  marketDriversRoute,
]
