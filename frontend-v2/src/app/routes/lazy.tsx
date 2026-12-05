import { lazy } from 'react'
import { lazyRouteComponent } from '@tanstack/react-router'

/**
 * 路由级懒加载声明（P2-6：从 router.tsx 拆出，按域模块共用）。
 *
 * 历史：26 个页面组件全部静态 import，首屏必须下载整站代码（index 493 kB）。
 * 现用 TanStack 官方 lazyRouteComponent（支持 preload / 模块缺失重载），
 * 只有命中该路由才拉取对应 chunk；LoginPage 与 AppShell 是首屏/外壳，保持静态。
 * 5 个需要 route.useSearch() 传参的 wrapper 不能整块懒加载，改为内部 React.lazy。
 * ⚠️ 新增页面必须走 lazyRouteComponent，别把静态 import 加回来（守卫见
 * tests/unit/route-lazy.test.ts）。
 */
export const LazyDashboard = lazyRouteComponent(() => import('@/features/dashboard/Dashboard'), 'Dashboard')
export const LazyDecisionPanel = lazyRouteComponent(() => import('@/features/decision/DecisionPanel'), 'DecisionPanel')
export const LazyDecisionReplay = lazyRouteComponent(() => import('@/features/decision/DecisionReplay'), 'DecisionReplay')
export const LazyMorningReport = lazyRouteComponent(() => import('@/features/morning/MorningReport'), 'MorningReport')
export const LazyP1Signals = lazyRouteComponent(() => import('@/features/p1/P1Tabbed'), 'P1Tabbed')
export const LazyRecommendation = lazyRouteComponent(() => import('@/features/recommend/Recommendation'), 'Recommendation')
export const LazyPaperTrades = lazyRouteComponent(() => import('@/features/paper/PaperTrades'), 'PaperTrades')
export const LazyAlerts = lazyRouteComponent(() => import('@/features/alerts/Alerts'), 'Alerts')
export const LazyWebApps = lazyRouteComponent(() => import('@/features/webapps/WebApps'), 'WebApps')
export const LazyBreadthOverview = lazyRouteComponent(() => import('@/features/breadth/BreadthOverview'), 'BreadthOverview')
// parity B：61 广度结构分化 / 63 温度档回测（v1 纯算法模块后端化后的 v2 页面）
export const LazyBreadthDivergence = lazyRouteComponent(() => import('@/features/breadth/BreadthDivergence'), 'BreadthDivergence')
export const LazyTemperatureBacktest = lazyRouteComponent(() => import('@/features/breadth/TemperatureBacktest'), 'TemperatureBacktest')
export const LazyPatternScan = lazyRouteComponent(() => import('@/features/pattern/PatternScan'), 'PatternScan')
export const LazyLadderResonance = lazyRouteComponent(() => import('@/features/breadth/LadderResonance'), 'LadderResonance')
export const LazyEventPoolView = lazyRouteComponent(() => import('@/features/ops/EventPoolView'), 'EventPoolView')
// 23 事件追踪 V2 化：个股事件爬取 + 时间轴 + 五档好坏判定（与事件因子池是不同能力）
export const LazyStockEventTracker = lazyRouteComponent(() => import('@/features/event/StockEventTracker'), 'StockEventTracker')
export const LazyPredictionLogView = lazyRouteComponent(() => import('@/features/ops/PredictionLogView'), 'PredictionLogView')
export const LazySystemStatusView = lazyRouteComponent(() => import('@/features/ops/SystemStatusView'), 'SystemStatusView')
export const LazyDiagnosticsView = lazyRouteComponent(() => import('@/features/ops/DiagnosticsView'), 'DiagnosticsView')
export const LazySixDimView = lazyRouteComponent(() => import('@/features/stock/SixDimView'), 'SixDimView')
export const LazySettingsView = lazyRouteComponent(() => import('@/features/settings/SettingsView'), 'SettingsView')
export const LazyCatalogView = lazyRouteComponent(() => import('@/features/catalog/CatalogView'), 'CatalogView')
export const LazyLeadLagMatrixView = lazyRouteComponent(() => import('@/features/matrix/LeadLagMatrixView'), 'LeadLagMatrixView')
export const LazyGuideView = lazyRouteComponent(() => import('@/features/guide/GuideView'), 'GuideView')
export const LazyFactorAnalysis = lazyRouteComponent(() => import('@/features/factor/FactorAnalysis'), 'FactorAnalysis')
export const LazyBacktest = lazyRouteComponent(() => import('@/features/backtest/Backtest'), 'Backtest')
export const LazyMarketPanorama = lazyRouteComponent(() => import('@/features/market/MarketPanoramaTabbed'), 'MarketPanoramaTabbed')
export const LazyPortfolio = lazyRouteComponent(() => import('@/features/portfolio/Portfolio'), 'Portfolio')
export const LazyFundFlow = lazyRouteComponent(() => import('@/features/fundflow/FundFlow'), 'FundFlow')
export const LazyTradingAccount = lazyRouteComponent(() => import('@/features/trading/TradingAccount'), 'TradingAccount')
export const LazyMacroData = lazyRouteComponent(() => import('@/features/macro/MacroData'), 'MacroData')
export const LazyDragonTiger = lazyRouteComponent(() => import('@/features/dragontiger/DragonTiger'), 'DragonTiger')
export const LazyTheme = lazyRouteComponent(() => import('@/features/theme/Theme'), 'Theme')
export const LazyStrong = lazyRouteComponent(() => import('@/features/strong/Strong'), 'Strong')
export const LazySectorRotation = lazyRouteComponent(() => import('@/features/sector-rotation/SectorRotation'), 'SectorRotation')
export const LazyWatch = lazyRouteComponent(() => import('@/features/watch/Watch'), 'Watch')
export const LazyQuoteBoard = lazyRouteComponent(() => import('@/features/quote-board/QuoteBoard'), 'QuoteBoard')
export const LazyUserManagement = lazyRouteComponent(() => import('@/features/admin/UserManagement'), 'UserManagement')
export const LazyDashboardCustom = lazyRouteComponent(() => import('@/features/dashboard/DashboardCustom'), 'DashboardCustom')
export const LazyDataExport = lazyRouteComponent(() => import('@/features/export/DataExport'), 'DataExport')
export const LazyMe = lazyRouteComponent(() => import('@/features/me/Me'), 'Me')
export const LazyEarningsCalendar = lazyRouteComponent(() => import('@/features/calendar/EarningsCalendar'), 'EarningsCalendar')
export const LazyReviewNotes = lazyRouteComponent(() => import('@/features/review/ReviewNotes'), 'ReviewNotes')
export const LazySentimentClock = lazyRouteComponent(() => import('@/features/analytics/BreadthLabTabbed'), 'BreadthLabTabbed')
export const LazyLimitUpReview = lazyRouteComponent(() => import('@/features/breadth/LimitUpReview'), 'LimitUpReview')
export const LazyMarketSentiment = lazyRouteComponent(() => import('@/features/market/MarketSentimentTabbed'), 'MarketSentimentTabbed')
// 13 市场强弱一览：归一化多线 + 信号灯（与 /market-sentiment 互为简化/详细视图）
export const LazyMarketStrength = lazyRouteComponent(() => import('@/features/market/MarketStrength'), 'MarketStrength')
// 33 ETF 筛选器：实时行情快照 + 前端筛选/排序（不合成样本兜底）
export const LazyEtfScreener = lazyRouteComponent(() => import('@/features/etf/EtfScreener'), 'EtfScreener')
// 83 分析规则库：规则 CRUD（启停/新增/删除/恢复默认）+ 场景注入预览
export const LazyRulesLibrary = lazyRouteComponent(() => import('@/features/rules/RulesLibrary'), 'RulesLibrary')
// 25 QuantAgent 多智能体投研：后台任务提交 + 实时进度 + 报告渲染
export const LazyQuantAgent = lazyRouteComponent(() => import('@/features/quantagent/QuantAgent'), 'QuantAgent')
// 87 语音事件：上传音频 → ASR 转写 → 规则标注 → 用户隔离存档
export const LazyVoiceEvents = lazyRouteComponent(() => import('@/features/voice/VoiceEvents'), 'VoiceEvents')
// 17 市场魔方：全球 / 日韩 / 有色 / AI 四 tab 卡片
export const LazyMarketCube = lazyRouteComponent(() => import('@/features/market/MarketCube'), 'MarketCube')
// 32 智能选股（12 策略组合 + 二道闸）/ 99 决策问答（本地归档问答）
export const LazySmartScreener = lazyRouteComponent(() => import('@/features/screener/SmartScreener'), 'SmartScreener')
export const LazyDecisionQa = lazyRouteComponent(() => import('@/features/decision/DecisionQa'), 'DecisionQa')
// 43 实盘交易 / 44 智能条件单（2026-12-06 老板明确授权接入真实下单）
export const LazyRealTrading = lazyRouteComponent(() => import('@/features/trading/RealTrading'), 'RealTrading')
export const LazyCondOrders = lazyRouteComponent(() => import('@/features/trading/CondOrders'), 'CondOrders')
export const LazyXingchen = lazyRouteComponent(() => import('@/features/xingchen/XingchenPage'), 'XingchenPage')
export const LazyEventBacktest = lazyRouteComponent(() => import('@/features/eventbacktest/EventFactorBacktest'), 'EventFactorBacktest')
export const LazyPolicyTransmission = lazyRouteComponent(() => import('@/features/policy/PolicyTransmission'), 'PolicyTransmission')
export const LazyScreener = lazyRouteComponent(() => import('@/features/screener/Screener'), 'Screener')
// 52 股吧社区 V2 化：后端 /api/forum 完整 CRUD，v1 也是同一套后端（非社区抓取遗留）
export const LazyForumView = lazyRouteComponent(() => import('@/features/community/ForumView'), 'ForumView')
// 毕设证据页（v1 冻结不迁）：三算法对照 / 第6章评估 / SHAP 归因 / 非对称发现
export const LazyThesisEvidence = lazyRouteComponent(() => import('@/features/thesis/ThesisEvidence'), 'ThesisEvidenceView')

// wrapper 内部按需加载纯组件（它们依赖 route.useSearch()，wrapper 本身必须静态）
export const LazyDataSourceView = lazy(() => import('@/features/catalog/DataSourceView').then((m) => ({ default: m.DataSourceView })))
export const LazyResearchView = lazy(() => import('@/features/stock/ResearchView').then((m) => ({ default: m.ResearchView })))
export const LazyFundamentalsView = lazy(() => import('@/features/stock/FundamentalsView').then((m) => ({ default: m.FundamentalsView })))
export const LazyCompareView = lazy(() => import('@/features/stock/CompareView').then((m) => ({ default: m.CompareView })))
export const LazyFinancialHunter = lazy(() => import('@/features/stock/FinancialHunter').then((m) => ({ default: m.FinancialHunter })))

/** 懒加载期间的诚实占位：不编造数据、不显示旧页面。 */
export function RouteLoading() {
  return <div role="status" className="flow">页面加载中…</div>
}
