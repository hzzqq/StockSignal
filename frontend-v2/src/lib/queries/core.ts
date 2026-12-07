import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { HEALTH_REFETCH_INTERVAL_MS } from '@/lib/health'
import * as api from '@/api/read'
import type { FactorAnalysisParams, BacktestParams, MarketPanoramaParams, PortfolioParams, EventBacktestParams } from '@/api/read'
import { getSixDim, getFundamentals, getFinancials, getStockKline, getStockIntraday, getIndexQuotes, getIndexKline, getStockProfile, getTechnicalScore } from '@/api/stock'
import type { FinancialReport, KlineParams } from '@/api/stock'
import { getDiagnostics } from '@/api/diagnostics'
import { getStockSearch } from '@/api/stockSearch'
import type { StockSearchResult } from '@/api/schemas/stockSearch'
import type { SixDim, Fundamentals, Financials, StockKline, StockIntraday, IndexQuotes, IndexKline, StockProfile, TechnicalScore } from '@/api/schemas/stock'
import type { Diagnostics } from '@/api/schemas/diagnostics'
import type {
  DailySnapshot,
  P1Signal,
  DailyRecommendation,
  VirtualUsersSim,
  PaperTrade,
  ReviewNotes,
  WebApp,
  SnapshotDateList,
  BreadthPoint,
  LadderDay,
  BreadthHistoryPoint,
  EventPool,
  EventCompare,
  PredictionLogRow,
  P1SyncStatus,
  BacktestRuns,
  DataRefreshState,
  FactorAnalysis,
  Backtest,
  MarketPanorama,
  Portfolio,
  PositionAllocation,
  NlScreen,
  FundFlow,
  TradingAccount,
  MacroData,
  DragonTiger,
  Theme,
  ThemeTransmission,
  PolicyDocuments,
  PolicyTransmission,
  SectorMap,
  Strong,
  SectorRotation,
  Watch,
  QuoteBoard,
  UserDashboard,
  EarningsCalendar,
  BreadthAnalytics,
  ZSeries,
  MomentumBreadth,
  LimitUpReview,
  MarketSentiment,
  MarketDriversHistory,
  MarketStrength,
  WatchlistAvg,
  EtfScreener,
  QuantAgentFlow,
  MarketCube,
  MarketCubeTab,
  MarketTemperature,
  MarketTemperatureWindow,
  MorningWatchlist,
  News,
  DecisionLoopHealth,
  EventBacktest,
  StockEvent,
  EventFactorSignal,
  EventLongList,
  ThesisEvidence,
} from '@/api/schemas/read'

/**
 * 只读端点的 TanStack Query hooks（W1）。
 * 缓存分层（PLAN.md §7）：快照 5min / 历史归档 30min / 作品集静态 Infinity。
 * 取数失败（Zod 解析失败 / 网络错误 / 401）→ query 进入 error 态，由页面渲染错误态，不兜底。
 */

const FIVE_MIN = 5 * 60_000
const THIRTY_MIN = 30 * 60_000

export function useDailySnapshot(): UseQueryResult<DailySnapshot> {
  return useQuery({
    queryKey: ['read', 'daily-snapshot'],
    queryFn: api.getDailySnapshot,
    staleTime: FIVE_MIN,
  })
}

export function useSnapshotDates(): UseQueryResult<SnapshotDateList> {
  return useQuery({
    queryKey: ['read', 'snapshot-dates'],
    queryFn: api.getSnapshotDates,
    staleTime: THIRTY_MIN,
  })
}

export function useSnapshot(date: string | null): UseQueryResult<DailySnapshot> {
  return useQuery({
    queryKey: ['read', 'snapshot', date],
    queryFn: () => api.getSnapshotByDate(date as string),
    enabled: !!date,
    staleTime: THIRTY_MIN,
  })
}

export function useP1Signals(): UseQueryResult<Record<string, P1Signal>> {
  return useQuery({
    queryKey: ['read', 'p1-signals'],
    queryFn: api.getP1Signals,
    staleTime: THIRTY_MIN,
  })
}

export function useDailyRecommendation(): UseQueryResult<DailyRecommendation> {
  return useQuery({
    queryKey: ['read', 'daily-recommendation'],
    queryFn: api.getDailyRecommendation,
    staleTime: THIRTY_MIN,
  })
}

export function useVirtualUsersSim(): UseQueryResult<VirtualUsersSim> {
  return useQuery({
    queryKey: ['read', 'virtual-users-sim'],
    queryFn: api.getVirtualUsersSim,
    staleTime: THIRTY_MIN,
  })
}

/** 账本归属当前 JWT 用户（authz 修复）：不再按 ?user= 参数缓存多份账本。 */
export function usePaperTrades(): UseQueryResult<PaperTrade> {
  return useQuery({
    queryKey: ['read', 'paper-trades'],
    queryFn: () => api.getPaperTrades(),
    staleTime: THIRTY_MIN,
  })
}

export function useReviewNotes(date: string): UseQueryResult<ReviewNotes> {
  return useQuery({
    queryKey: ['read', 'review-notes', date],
    queryFn: () => api.getReviewNotes(date),
    enabled: !!date,
    staleTime: THIRTY_MIN,
  })
}

/** 我的（91 页 v2 /me）：自定义看板偏好种子。 */
export function useUserDashboard(): UseQueryResult<UserDashboard> {
  return useQuery({
    queryKey: ['read', 'user-dashboard'],
    queryFn: api.getUserDashboard,
    staleTime: THIRTY_MIN,
  })
}

/** 财报披露日历（16 页 v2 /earnings-calendar）：按市场 + 报告期取真实披露日历。 */
export function useEarningsCalendar(market: string, period: string): UseQueryResult<EarningsCalendar> {
  return useQuery({
    queryKey: ['read', 'earnings-calendar', market, period],
    queryFn: () => api.getEarningsCalendar(market, period),
    staleTime: THIRTY_MIN,
  })
}

/** 离线可靠广度统计四段（65/67/68/69 页 v2 共用）；按窗口分缓存，日级数据 30min。 */
export function useBreadthAnalytics(window = 250): UseQueryResult<BreadthAnalytics> {
  return useQuery({
    queryKey: ['read', 'breadth-analytics', window],
    queryFn: () => api.getBreadthAnalytics(window),
    staleTime: THIRTY_MIN,
  })
}

/** 68 页单维度 z-score 轨迹：维度为空时不发请求（enabled=false），避免 400 刷屏。 */
export function useBreadthZSeries(
  dim: string,
  window = 250,
  enabled = true,
): UseQueryResult<ZSeries> {
  return useQuery({
    queryKey: ['read', 'breadth-zseries', dim, window],
    queryFn: () => api.getBreadthZSeries(dim, window),
    enabled: enabled && !!dim,
    staleTime: THIRTY_MIN,
  })
}

export function useWebApps(): UseQueryResult<WebApp[]> {
  return useQuery({
    queryKey: ['read', 'webapps'],
    queryFn: api.getWebApps,
    staleTime: Infinity,
  })
}

export function useAlertRules(): UseQueryResult<Record<string, unknown>> {
  return useQuery({
    queryKey: ['read', 'alert-rules'],
    queryFn: api.getAlertRules,
    staleTime: THIRTY_MIN,
  })
}

export function useAlertLog(): UseQueryResult<string> {
  return useQuery({
    queryKey: ['read', 'alert-log'],
    queryFn: api.getAlertLog,
    staleTime: THIRTY_MIN,
  })
}

export function useBreadthTimeseries(): UseQueryResult<BreadthPoint[]> {
  return useQuery({
    queryKey: ['read', 'breadth-timeseries'],
    queryFn: api.getBreadthTimeseries,
    staleTime: THIRTY_MIN,
  })
}

export function useLadderDetail(): UseQueryResult<LadderDay[]> {
  return useQuery({
    queryKey: ['read', 'ladder-detail'],
    queryFn: api.getLadderDetail,
    staleTime: THIRTY_MIN,
  })
}

export function useBreadthHistory(): UseQueryResult<BreadthHistoryPoint[]> {
  return useQuery({
    queryKey: ['read', 'breadth-history'],
    queryFn: api.getBreadthHistory,
    staleTime: THIRTY_MIN,
  })
}

// ───────── W3 后续簇（5 个真实数据源）─────────
// 事件池/预测日志/回测记录属「日更或更低频」，30min；同步状态与刷新状态属运维态，
// 变化比行情慢但需比归档勤，统一 5min（不设 refetchOnWindowFocus，由全局默认关闭）。

export function useEventPool(): UseQueryResult<EventPool> {
  return useQuery({
    queryKey: ['read', 'event-pool'],
    queryFn: api.getEventPool,
    staleTime: THIRTY_MIN,
  })
}

/** 60 事件对比分析：信号极性 × 当日广度截面对照（离线快照，30min 缓存）。 */
export function useEventCompare(): UseQueryResult<EventCompare> {
  return useQuery({
    queryKey: ['read', 'event-compare'],
    queryFn: api.getEventCompare,
    staleTime: THIRTY_MIN,
  })
}

export function usePredictionLog(): UseQueryResult<PredictionLogRow[]> {
  return useQuery({
    queryKey: ['read', 'prediction-log'],
    queryFn: api.getPredictionLog,
    staleTime: THIRTY_MIN,
  })
}

export function useP1SyncStatus(): UseQueryResult<P1SyncStatus> {
  return useQuery({
    queryKey: ['read', 'p1-sync-status'],
    queryFn: api.getP1SyncStatus,
    staleTime: FIVE_MIN,
  })
}

export function useBacktestRuns(): UseQueryResult<BacktestRuns> {
  return useQuery({
    queryKey: ['read', 'backtest-runs'],
    queryFn: api.getBacktestRuns,
    staleTime: THIRTY_MIN,
  })
}

export function useDataRefreshState(): UseQueryResult<DataRefreshState> {
  return useQuery({
    queryKey: ['read', 'data-refresh-state'],
    queryFn: api.getDataRefreshState,
    staleTime: FIVE_MIN,
  })
}

// ───────── 因子分析（factor-analysis / 71 页 V2 化）─────────
// 逐标的实时取数，参数变化即重新取；有效标的<3 时后端返回 status=error → 进入 error 态。
export function useFactorAnalysis(params: FactorAnalysisParams): UseQueryResult<FactorAnalysis> {
  return useQuery({
    queryKey: ['read', 'factor-analysis', params],
    queryFn: () => api.getFactorAnalysis(params),
    staleTime: THIRTY_MIN,
  })
}

export function useBacktest(params: BacktestParams): UseQueryResult<Backtest> {
  return useQuery({
    queryKey: ['read', 'backtest', params],
    queryFn: () => api.getBacktest(params),
    staleTime: THIRTY_MIN,
  })
}

export function useMarketPanorama(params: MarketPanoramaParams = {}): UseQueryResult<MarketPanorama> {
  return useQuery({
    queryKey: ['read', 'market-panorama', params],
    queryFn: () => api.getMarketPanorama(params),
    staleTime: THIRTY_MIN,
  })
}

export function usePortfolio(params: PortfolioParams = {}): UseQueryResult<Portfolio> {
  return useQuery({
    queryKey: ['read', 'portfolio', params],
    queryFn: () => api.getPortfolio(params),
    staleTime: THIRTY_MIN,
  })
}

/** 仓位落地（98 页 V2 化）：市场仓位×评分源→个股目标权重。纯建议层，只读。 */
export function usePositionAllocation(source: string = 'recommend'): UseQueryResult<PositionAllocation> {
  return useQuery({
    queryKey: ['read', 'position-allocation', source],
    queryFn: () => api.getPositionAllocation(source),
    staleTime: THIRTY_MIN,
  })
}

/** 自然语言选股语义解析（81 页解析层 V2 化）：仅解析、不触网、不返回候选标的。
 *  query 为空时 disabled，页面显示提示而非臆造解析结果。 */
export function useNlScreen(query: string): UseQueryResult<NlScreen> {
  return useQuery({
    queryKey: ['read', 'nl-screen', query],
    queryFn: () => api.getNlScreen(query),
    enabled: query.trim().length > 0,
    staleTime: Infinity,
  })
}

// ───────── 资金流向（fund-flow / 35 页 V2 化）─────────
// 四块各自独立 available；离线/接口受限时该块诚实降级，页面如实标注、不补零。
export function useFundFlow(): UseQueryResult<FundFlow> {
  return useQuery({
    queryKey: ['read', 'fund-flow'],
    queryFn: api.getFundFlow,
    staleTime: THIRTY_MIN,
  })
}

/** 实盘交易只读概览（43 页 V2 化）：账户 / 持仓 / 订单流水，聚合本地模拟账本。 */
export function useTradingAccount(): UseQueryResult<TradingAccount> {
  return useQuery({
    queryKey: ['read', 'trading-account'],
    queryFn: api.getTradingAccount,
    staleTime: THIRTY_MIN,
  })
}

// ───────── 宏观数据（macro-data / 84 页 V2 化）─────────
// 复用 modules.macro_data：库优先 / 网络兜底，离线时多数指标取不到 → null 诚实降级。
export function useMacroData(): UseQueryResult<MacroData> {
  return useQuery({
    queryKey: ['read', 'macro-data'],
    queryFn: api.getMacroData,
    staleTime: THIRTY_MIN,
  })
}

// ───────── 龙虎榜（dragon-tiger / 85 页 V2 化）─────────
// 复用 modules.lhb：东财龙虎榜明细；净买列识别不到→buy/sell_top 降级 None（detail 仍保留）。
export function useDragonTiger(date?: string): UseQueryResult<DragonTiger> {
  return useQuery({
    queryKey: ['read', 'dragon-tiger', date ?? 'today'],
    queryFn: () => api.getDragonTiger(date),
    staleTime: THIRTY_MIN,
  })
}

// ───────── 题材热点（theme / 75 页 V2 化）─────────
// 复用 modules.theme_heat：东财概念板块快照；取不到→concepts=[]、unavailable 标注。
export function useTheme(): UseQueryResult<Theme> {
  return useQuery({
    queryKey: ['read', 'theme'],
    queryFn: api.getTheme,
    staleTime: THIRTY_MIN,
  })
}

// 事件传导图谱（theme-transmission / 75 ④，按需触发）：默认不自动请求，点击按钮 refetch。
export function useThemeTransmission(limit = 60, enabled = false): UseQueryResult<ThemeTransmission> {
  return useQuery({
    queryKey: ['read', 'theme-transmission', limit],
    queryFn: () => api.getThemeTransmission(limit),
    staleTime: 0,
    enabled,
  })
}

// ───────── 政策事件传导工作台（只读三层）─────────
export function usePolicyDocuments(limit = 30): UseQueryResult<PolicyDocuments> {
  return useQuery({
    queryKey: ['read', 'policy-documents', limit],
    queryFn: () => api.getPolicyDocuments(limit),
    staleTime: FIVE_MIN,
  })
}

// 单条政策传导链：policyId 为空默认不请求，选中政策后才按 policyId 拉取。
export function usePolicyTransmission(policyId: string | null | undefined, enabled = !!policyId): UseQueryResult<PolicyTransmission> {
  return useQuery({
    queryKey: ['read', 'policy-transmission', policyId ?? ''],
    queryFn: () => api.getPolicyTransmission(policyId ?? ''),
    staleTime: FIVE_MIN,
    enabled: enabled && !!policyId,
  })
}

export function useSectorMap(status?: string): UseQueryResult<SectorMap> {
  return useQuery({
    queryKey: ['read', 'sector-map', status ?? 'all'],
    queryFn: () => api.getSectorMap(status),
    staleTime: THIRTY_MIN,
  })
}

// ───────── 实时强势榜（strong / 76 页 V2 化）─────────
// 复用 modules.spot_rank：东财实时快照多因子评分；取不到→items=[]、unavailable 标注。
export function useStrong(): UseQueryResult<Strong> {
  return useQuery({
    queryKey: ['read', 'strong'],
    queryFn: api.getStrong,
    staleTime: THIRTY_MIN,
  })
}

// ───────── 板块轮动（sector-rotation / 12 页 V2 化）─────────
// 复用 modules.fundflow：行业资金流（涨跌幅 + 净额 + 领涨股）；取不到→items=[]、unavailable 标注。
export function useSectorRotation(): UseQueryResult<SectorRotation> {
  return useQuery({
    queryKey: ['read', 'sector-rotation'],
    queryFn: api.getSectorRotation,
    staleTime: THIRTY_MIN,
  })
}

// ───────── 智能盯盘（watch / 14 页 V2 化）─────────
// 只读聚合：自选股 + 逐只主力资金流 + 板块资金异动 + 资金流阈值预警；取不到→对应块为空、unavailable 标注。
export function useWatch(): UseQueryResult<Watch> {
  return useQuery({
    queryKey: ['read', 'watch'],
    queryFn: api.getWatch,
    staleTime: THIRTY_MIN,
  })
}

// ───────── 行情看板（quote-board / 10 页 V2 化）─────────
// 只读聚合：主要指数 + 行业板块涨跌榜 + 市场状态；任一块取不到→对应块为空 + unavailable 标注。
export function useQuoteBoard(): UseQueryResult<QuoteBoard> {
  return useQuery({
    queryKey: ['read', 'quote-board'],
    queryFn: api.getQuoteBoard,
    staleTime: THIRTY_MIN,
  })
}

// ───────── 每日晨报（51 页 v2 补全）─────────
// 自选股快照：行情 + PE + 资产负债率，逐字段缺失为 null（页面「—」，不补 0）。
export function useMorningWatchlist(limit = 30): UseQueryResult<MorningWatchlist> {
  return useQuery({
    queryKey: ['read', 'morning-watchlist', limit],
    queryFn: () => api.getMorningWatchlist(limit),
    staleTime: FIVE_MIN,
  })
}

// 个股相关新闻：空关键词不发请求；资讯源失败由后端 available=false 如实透出。
export function useNews(keyword: string, limit = 15): UseQueryResult<News> {
  return useQuery({
    queryKey: ['read', 'news', keyword, limit],
    queryFn: () => api.getNews(keyword, limit),
    enabled: keyword.trim().length > 0,
    staleTime: FIVE_MIN,
    retry: false,
  })
}

// ───────── W4-A · 个股六维评分（按 6 位代码查询，5min 缓存）─────────
// 非法代码 enabled=false，不发起请求；取数失败进入 error 态，由页面诚实渲染。
export function useSixDim(code: string): UseQueryResult<SixDim> {
  return useQuery({
    queryKey: ['read', 'six-dim', code],
    queryFn: () => getSixDim(code),
    enabled: /^\d{6}$/.test(code),
    staleTime: FIVE_MIN,
  })
}

// ───────── W4-B · 个股域三端点（按 6 位代码查询，5min 缓存）─────────
// 非法代码 enabled=false，不发起请求；取数失败进入 error 态，由页面诚实渲染。
export function useFundamentals(code: string): UseQueryResult<Fundamentals> {
  return useQuery({
    queryKey: ['read', 'fundamentals', code],
    queryFn: () => getFundamentals(code),
    enabled: /^\d{6}$/.test(code),
    staleTime: FIVE_MIN,
  })
}

export function useFinancials(code: string): UseQueryResult<Financials> {
  return useQuery({
    queryKey: ['read', 'financials', code],
    queryFn: () => getFinancials(code),
    enabled: /^\d{6}$/.test(code),
    staleTime: FIVE_MIN,
  })
}

/** 77 财报猎手：按 report（income/balance/cash）取多期财报三表之一，支持切换报表。 */
export function useFinancialsReport(
  code: string,
  report: FinancialReport,
): UseQueryResult<Financials> {
  return useQuery({
    queryKey: ['read', 'financials', code, report],
    queryFn: () => getFinancials(code, report),
    enabled: /^\d{6}$/.test(code),
    staleTime: FIVE_MIN,
  })
}

/** 周期 / 起止日期变更即换 queryKey，触发重新取数；未提供时归一为 daily/null。 */
export function useStockKline(code: string, params: KlineParams = {}): UseQueryResult<StockKline> {
  return useQuery({
    queryKey: [
      'read',
      'stock-kline',
      code,
      params.period ?? 'daily',
      params.start ?? null,
      params.end ?? null,
    ],
    queryFn: () => getStockKline(code, params),
    enabled: /^\d{6}$/.test(code),
    staleTime: FIVE_MIN,
  })
}

// ───────── 个股分时（staleTime 60s：分时数据时效性高，快过 K 线）─────────
// 非法代码 enabled=false，不发起请求；取数失败进入 error 态，由页面诚实渲染。
export function useStockIntraday(code: string): UseQueryResult<StockIntraday> {
  return useQuery({
    queryKey: ['read', 'stock-intraday', code],
    queryFn: () => getStockIntraday(code),
    enabled: /^\d{6}$/.test(code),
    staleTime: 60 * 1000,
  })
}

// ───────── 主要指数报价（staleTime 5min：指数日级，变化慢）─────────
export function useIndexQuotes(): UseQueryResult<IndexQuotes> {
  return useQuery({
    queryKey: ['read', 'index-quotes'],
    queryFn: () => getIndexQuotes(),
    staleTime: FIVE_MIN,
  })
}

// ───────── 指数日线 K 线（staleTime 5min：日级，变化慢）─────────
// 非法代码 enabled=false，不发起请求；取数失败进入 error 态，由页面诚实渲染。
export function useIndexKline(code: string): UseQueryResult<IndexKline> {
  return useQuery({
    queryKey: ['read', 'index-kline', code],
    queryFn: () => getIndexKline(code),
    enabled: /^(sh|sz)\d{6}$/.test(code),
    staleTime: FIVE_MIN,
  })
}

// ───────── v2 个股研究页：名称/简介信息卡 + 技术面打分（5min 缓存）─────────
// 非法代码 enabled=false，不发起请求；取数失败进入 error 态，由页面诚实渲染。
export function useStockProfile(code: string): UseQueryResult<StockProfile> {
  return useQuery({
    queryKey: ['read', 'stock-profile', code],
    queryFn: () => getStockProfile(code),
    enabled: /^\d{6}$/.test(code),
    staleTime: FIVE_MIN,
  })
}

export function useTechnicalScore(code: string): UseQueryResult<TechnicalScore> {
  return useQuery({
    queryKey: ['read', 'technical-score', code],
    queryFn: () => getTechnicalScore(code),
    enabled: /^\d{6}$/.test(code),
    staleTime: FIVE_MIN,
  })
}

// ───────── 数据源 / 接口检测（staleTime 0：检测是即时动作，不缓存旧结论）─────────
// probe 进 queryKey：默认零网络；点「真实网络探测」时才切到 probe=true 重新取一次。
// nonce 让「重新探测」每次点击都换 queryKey —— 旧实现只 setWantProbe(true)，
// 第二次点击 React bail out、queryKey 不变，按钮是彻底 no-op。
export function useDiagnostics(probe = false, nonce = 0): UseQueryResult<Diagnostics> {
  return useQuery({
    queryKey: ['read', 'diagnostics', probe, nonce],
    queryFn: () => getDiagnostics(probe),
    staleTime: 0,
    retry: false,
  })
}

// ───────── 62 动量×广度 共振矩阵（offline，慢变）─────────
export function useMomentumBreadth(): UseQueryResult<MomentumBreadth> {
  return useQuery({
    queryKey: ['read', 'momentum-breadth'],
    queryFn: () => api.getMomentumBreadth(),
    staleTime: THIRTY_MIN,
  })
}

// ───────── 70 涨停复盘 × 龙头识别（实时；日期进 queryKey，缺省取最近交易日）─────────
export function useLimitUpReview(date?: string): UseQueryResult<LimitUpReview> {
  return useQuery({
    queryKey: ['read', 'limit-up-review', date ?? 'latest'],
    queryFn: () => api.getLimitUpReview(date),
    staleTime: FIVE_MIN,
    retry: false,
  })
}

// ───────── 50 市场情绪·广度与情绪温度计（实时；days 进 queryKey）─────────
export function useMarketSentiment(days = 180): UseQueryResult<MarketSentiment> {
  return useQuery({
    queryKey: ['read', 'market-sentiment', days],
    queryFn: () => api.getMarketSentiment(days),
    staleTime: FIVE_MIN,
    retry: false,
  })
}

// ───────── 15 市场驱动力 180 天原始面板（与 50 同源，但返回完整序列 + 上证参考线）─────────
export function useMarketDriversHistory(days = 180): UseQueryResult<MarketDriversHistory> {
  return useQuery({
    queryKey: ['read', 'market-drivers', days],
    queryFn: () => api.getMarketDriversHistory(days),
    staleTime: FIVE_MIN,
    retry: false,
  })
}

// ───────── 13 市场强弱一览（原始序列；前端归一化 + 信号灯派生）─────────
export function useMarketStrength(days = 180): UseQueryResult<MarketStrength> {
  return useQuery({
    queryKey: ['read', 'market-strength', days],
    queryFn: () => api.getMarketStrength(days),
    staleTime: FIVE_MIN,
    retry: false,
  })
}

// ───────── 13 市场强弱 · 自选股区间归一化均值叠加（仅开启时请求）─────────
export function useWatchlistAvg(
  start: string | null,
  end: string | null,
  enabled: boolean,
): UseQueryResult<WatchlistAvg> {
  return useQuery({
    queryKey: ['read', 'watchlist-avg', start, end],
    queryFn: () => api.getWatchlistAvg(start ?? undefined, end ?? undefined),
    enabled: enabled && Boolean(start && end),
    staleTime: 120_000,
    retry: false,
  })
}

// ───────── 33 ETF 筛选器（实时行情，3 分钟缓存）─────────
export function useEtfScreener(): UseQueryResult<EtfScreener> {
  return useQuery({
    queryKey: ['read', 'etf-screener'],
    queryFn: api.getEtfScreener,
    staleTime: 3 * 60_000,
    retry: false,
  })
}

// ───────── 25 QuantAgent 多智能体阶段元信息（静态，30 分钟缓存）─────────
export function useQuantAgentFlow(): UseQueryResult<QuantAgentFlow> {
  return useQuery({
    queryKey: ['read', 'quantagent-flow'],
    queryFn: api.getQuantAgentFlow,
    staleTime: 30 * 60_000,
    retry: false,
  })
}

// ───────── 17 市场魔方（分 tab 取数，5 分钟缓存）─────────
export function useMarketCube(tab: MarketCubeTab): UseQueryResult<MarketCube> {
  return useQuery({
    queryKey: ['read', 'market-cube', tab],
    queryFn: () => api.getMarketCube(tab),
    staleTime: 5 * 60_000,
    retry: false,
  })
}

// ───────── 59 市场温度计四块（实时聚合；hist_days 进 queryKey，切换窗口即重取）─────────
export function useMarketTemperature(
  histDays: MarketTemperatureWindow = 2000,
): UseQueryResult<MarketTemperature> {
  return useQuery({
    queryKey: ['read', 'market-temperature', histDays],
    queryFn: () => api.getMarketTemperature(histDays),
    staleTime: FIVE_MIN,
    retry: false,
  })
}

// ───────── 事件因子回测（event-backtest / 全新页）─────────
// 离线 walk-forward：参数变化即重新取；解析失败/取数失败进入 error 态，由页面诚实渲染。
export function useEventBacktest(params: EventBacktestParams): UseQueryResult<EventBacktest> {
  return useQuery({
    queryKey: ['read', 'event-backtest', params],
    queryFn: () => api.getEventBacktest(params),
    staleTime: THIRTY_MIN,
  })
}


// ───────── 决策闭环健康度（v2 全局停摆告警）─────────
// 60s 轮询：调度静默停摆时，用户不会一直看到「旧仓位建议」而无任何提示。
// 解析失败/接口失败进 error 态，由横幅显示「健康状态不可得」，不兜底。
export function useDecisionLoopHealth(): UseQueryResult<DecisionLoopHealth> {
  return useQuery({
    queryKey: ['read', 'decision-loop-health'],
    queryFn: () => api.getDecisionLoopHealth(),
    staleTime: 30_000,
    refetchInterval: HEALTH_REFETCH_INTERVAL_MS,
  })
}

// ───────── 股票搜索（代码 / 名称 / 拼音首字母 / 全拼）─────────
// 空查询不发请求；解析失败/接口失败进 error 态，由输入组件如实显示「搜索失败」，
// 绝不与「未找到匹配」混为一谈。防抖在 StockSearchInput 内完成。
export function useStockSearch(q: string, limit = 10): UseQueryResult<StockSearchResult> {
  return useQuery({
    queryKey: ['stock-search', q, limit],
    queryFn: () => getStockSearch(q, limit),
    enabled: q.trim().length > 0,
    staleTime: 60_000,
    retry: false,
  })
}

// ───────── 个股事件追踪（v1 23 页迁移）─────────
// 仅在合法 6 位代码时发请求；事件爬取属低频数据，与事件池同用 30min staleTime。
export function useStockEvents(code: string | null, limit = 50): UseQueryResult<StockEvent> {
  return useQuery({
    queryKey: ['stock-events', code, limit],
    queryFn: () => api.getStockEvents(code!, limit),
    enabled: !!code && /^\d{6}$/.test(code),
    staleTime: THIRTY_MIN,
  })
}

/** I3 事件因子五源信号：仅合法 6 位代码发请求，低频数据 30min 缓存。 */
export function useEventFactorSignal(code: string | null): UseQueryResult<EventFactorSignal> {
  return useQuery({
    queryKey: ['event-factor', code],
    queryFn: () => api.getEventFactorSignal(code!),
    enabled: !!code && /^\d{6}$/.test(code),
    staleTime: THIRTY_MIN,
  })
}

/** I3 事件驱动看多榜：P1 EV 真实信号，低频 5min 缓存。 */
export function useEventLongList(limit = 20): UseQueryResult<EventLongList> {
  return useQuery({
    queryKey: ['event-long-list', limit],
    queryFn: () => api.getEventLongList(limit),
    staleTime: FIVE_MIN,
  })
}

/** 毕设证据聚合：静态研究数据，30min 缓存，页面错误态可重试。 */
export function useThesisEvidence(): UseQueryResult<ThesisEvidence> {
  return useQuery({
    queryKey: ['thesis-evidence'],
    queryFn: () => api.getThesisEvidence(),
    staleTime: THIRTY_MIN,
  })
}
