import { z } from 'zod'
import { apiFetch } from './client'
import { latestAnnualReportLabel } from '@/lib/reportPeriods'
import {
  DailySnapshotSchema,
  P1SignalSchema,
  DailyRecommendationSchema,
  VirtualUsersSimSchema,
  PaperTradeSchema,
  ReviewNotesSchema,
  WebAppSchema,
  BreadthPointSchema,
  LadderDaySchema,
  BreadthHistoryPointSchema,
  EventPoolSchema,
  EventCompareSchema,
  AnnouncementsSchema,
  PredictionLogRowSchema,
  P1SyncStatusSchema,
  BacktestRunsSchema,
  DataRefreshStateSchema,
  FactorAnalysisSchema,
  EventBacktestSchema,
  BacktestSchema,
  DailyPickerResultSchema,
  MarketPanoramaSchema,
  PortfolioSchema,
  PositionAllocationSchema,
  NlScreenSchema,
  DecisionLoopHealthSchema,
  PublicOverviewSchema,
  PublicIndexIntradaySchema,
  PublicPicksSchema,
  FundFlowSchema,
  TradingAccountSchema,
  MacroDataSchema,
  DragonTigerSchema,
  ThemeSchema,
  ThemeTransmissionSchema,
  PolicyDocumentsSchema,
  PolicyTransmissionSchema,
  SectorMapSchema,
  StrongSchema,
  SectorRotationSchema,
  WatchSchema,
  QuoteBoardSchema,
  UserDashboardSchema,
  EarningsCalendarSchema,
  BreadthAnalyticsSchema,
  ZSeriesSchema,
  MomentumBreadthSchema,
  LimitUpReviewSchema,
  MarketSentimentSchema,
  MarketDriversHistorySchema,
  MarketStrengthSchema,
  WatchlistAvgSchema,
  EtfScreenerSchema,
  SkillsResponseSchema,
  SkillsPreviewSchema,
  QuantAgentFlowSchema,
  VoiceEventListSchema,
  MarketCubeSchema,
  SectorListSchema,
  DecisionQaSchema,
  MarketTemperatureSchema,
  MorningWatchlistSchema,
  NewsSchema,
  StockEventSchema,
  EventFactorSignalSchema,
  EventLongListSchema,
  ThesisEvidenceSchema,
  type DailySnapshot,
  type P1Signal,
  type DailyRecommendation,
  type VirtualUsersSim,
  type PaperTrade,
  type ReviewNotes,
  type WebApp,
  type SnapshotDateList,
  type BreadthPoint,
  type LadderDay,
  type BreadthHistoryPoint,
  type EventPool,
  type EventCompare,
  type Announcements,
  type PredictionLogRow,
  type P1SyncStatus,
  type BacktestRuns,
  type DataRefreshState,
  type FactorAnalysis,
  type EventBacktest,
  type Backtest,
  type DailyPickerResult,
  type MarketPanorama,
  type Portfolio,
  type PositionAllocation,
  type NlScreen,
  type FundFlow,
  type TradingAccount,
  type MacroData,
  type DragonTiger,
  type Theme,
  type ThemeTransmission,
  type PolicyDocuments,
  type PolicyTransmission,
  type SectorMap,
  type Strong,
  type SectorRotation,
  type Watch,
  type QuoteBoard,
  type UserDashboard,
  type EarningsCalendar,
  type BreadthAnalytics,
  type ZSeries,
  type MomentumBreadth,
  type LimitUpReview,
  type MarketSentiment,
  type MarketDriversHistory,
  type MarketStrength,
  type WatchlistAvg,
  type EtfScreener,
  type SkillsResponse,
  type SkillsPreview,
  type QuantAgentFlow,
  type VoiceEventList,
  type MarketCube,
  type MarketCubeTab,
  type SectorList,
  type DecisionQa,
  type MarketTemperature,
  type MarketTemperatureWindow,
  type MorningWatchlist,
  type News,
  type DecisionLoopHealth,
  type PublicOverview,
  type PublicIndexIntraday,
  type PublicPicks,
  type StockEvent,
  type EventFactorSignal,
  type EventLongList,
  type ThesisEvidence,
} from './schemas/read'

/**
 * W1 只读端点类型化封装。
 *
 * 设计：每个函数先 `apiFetch<unknown>` 取信封 data（已由 client 解包），
 * 再用专用 Zod schema `parse` 严格校验；缺失/类型不符即抛错（不兜底），
 * 与 PLAN.md §4.3 红线一致。路径斜杠与查询参数按契约精确拼接，不整体 encodeURIComponent
 * （否则会把 `/` 编码成 %2F 破坏路由）。
 */
async function readValidated<T>(
  source: string,
  schema: { parse: (input: unknown) => T },
): Promise<T> {
  const data = await apiFetch<unknown>(`/v2/read/${source}`)
  return schema.parse(data)
}

/** GET /api/v2/read/daily-snapshot —— 今日决策快照（54/90/98 页「今日」单一真理源） */
export function getDailySnapshot(): Promise<DailySnapshot> {
  return readValidated('daily-snapshot', DailySnapshotSchema)
}

/** GET /api/v2/read/public-overview —— 登录页公开摘要（无鉴权，脱敏只读） */
export function getPublicOverview(): Promise<PublicOverview> {
  return readValidated('public-overview', PublicOverviewSchema)
}

/** GET /api/v2/read/public-index-intraday —— 上证指数当日分时（无鉴权，脱敏只读） */
export function getPublicIndexIntraday(): Promise<PublicIndexIntraday> {
  return readValidated('public-index-intraday', PublicIndexIntradaySchema)
}

/** GET /api/v2/read/public-picks —— 今日股票/板块推荐摘要（无鉴权，脱敏只读） */
export function getPublicPicks(): Promise<PublicPicks> {
  return readValidated('public-picks', PublicPicksSchema)
}

/** GET /api/v2/read/snapshot-dates —— 可回放归档日期清单（97 页下拉源） */
export async function getSnapshotDates(): Promise<SnapshotDateList> {
  return z
    .array(z.string())
    .parse(await apiFetch<unknown>('/v2/read/snapshot-dates'))
}

/** GET /api/v2/read/snapshot/<date> —— 指定日期归档快照（97 页回放主体） */
export function getSnapshotByDate(date: string): Promise<DailySnapshot> {
  return readValidated(`snapshot/${encodeURIComponent(date)}`, DailySnapshotSchema)
}

/** GET /api/v2/read/p1-signals —— P1 量化信号目录（54/51 页多头侧参考） */
export async function getP1Signals(): Promise<Record<string, P1Signal>> {
  return z
    .record(z.string(), P1SignalSchema)
    .parse(await apiFetch<unknown>('/v2/read/p1-signals'))
}

/** GET /api/v2/read/daily-recommendation —— 每日荐股（36 页主体） */
export function getDailyRecommendation(): Promise<DailyRecommendation> {
  return readValidated('daily-recommendation', DailyRecommendationSchema)
}

/** GET /api/v2/read/virtual-users-sim —— 虚拟用户蒙特卡洛模拟（36 页历史模拟段） */
export function getVirtualUsersSim(): Promise<VirtualUsersSim> {
  return readValidated('virtual-users-sim', VirtualUsersSimSchema)
}

/**
 * GET /api/v2/read/paper-trades —— 当前用户模拟账本（42 页）。
 * 用户隔离（authz 修复）：账本归属当前 JWT 用户，后端忽略/拒绝 ?user= 自报。
 */
export function getPaperTrades(): Promise<PaperTrade> {
  return readValidated('paper-trades', PaperTradeSchema)
}

/** GET /api/v2/read/review-notes?date=<date> —— 指定日期复盘笔记（51 页复盘段） */
export function getReviewNotes(date: string): Promise<ReviewNotes> {
  return readValidated(`review-notes?date=${encodeURIComponent(date)}`, ReviewNotesSchema)
}

/** GET /api/v2/read/user-dashboard —— 自定义看板偏好（91 页 我的 的数据源） */
export function getUserDashboard(): Promise<UserDashboard> {
  return readValidated('user-dashboard', UserDashboardSchema)
}

/** GET /api/v2/read/earnings-calendar?market=&period= —— 财报披露日历（16 页 财报日历 数据源） */
export function getEarningsCalendar(
  market = '沪深京',
  period: string = latestAnnualReportLabel(),
): Promise<EarningsCalendar> {
  const q = `earnings-calendar?market=${encodeURIComponent(market)}&period=${encodeURIComponent(period)}`
  return readValidated(q, EarningsCalendarSchema)
}

/** GET /api/v2/read/breadth-analytics?window=N —— 离线可靠广度统计四段（65/67/68/69 页 v2 数据源）。
 * window 只认后端白名单 60/120/250/750/2000；非法值后端 400，前端不静默兜底。 */
export function getBreadthAnalytics(window = 250): Promise<BreadthAnalytics> {
  const q = new URLSearchParams({ window: String(window) })
  return readValidated(`breadth-analytics?${q.toString()}`, BreadthAnalyticsSchema)
}

/** GET /api/v2/read/breadth-zseries?dim=&window= —— 单维度 z-score 轨迹（68 页按需取）。 */
export function getBreadthZSeries(dim: string, window = 250): Promise<ZSeries> {
  const q = new URLSearchParams({ dim, window: String(window) })
  return readValidated(`breadth-zseries?${q.toString()}`, ZSeriesSchema)
}

export interface EventBacktestParams {
  metric: 'red_ratio' | 'limit_up_ratio' | 'limit_down_ratio'
  quantile: number
  direction: 'high' | 'low'
  horizon: 1 | 3 | 5 | 10
}

/** GET /api/v2/read/event-backtest —— 事件因子回测实验室（离线 walk-forward）。
 *  严格按后端白名单拼参；解析失败即抛错，禁止 `?? 0` 兜底。 */
export function getEventBacktest(params: EventBacktestParams): Promise<EventBacktest> {
  const q = new URLSearchParams({
    metric: params.metric,
    quantile: String(params.quantile),
    direction: params.direction,
    horizon: String(params.horizon),
  })
  return readValidated(`event-backtest?${q.toString()}`, EventBacktestSchema)
}

/** GET /api/v2/read/momentum-breadth —— 62 动量×广度 共振矩阵（离线可靠）。 */
export function getMomentumBreadth(): Promise<MomentumBreadth> {
  return readValidated('momentum-breadth', MomentumBreadthSchema)
}

/** GET /api/v2/read/limit-up-review?date= —— 70 涨停复盘 × 龙头识别（实时；联网失败诚实降级）。 */
export function getLimitUpReview(date?: string): Promise<LimitUpReview> {
  const q = date ? `?date=${encodeURIComponent(date)}` : ''
  return readValidated(`limit-up-review${q}`, LimitUpReviewSchema)
}

/** GET /api/v2/read/market-sentiment?days= —— 50 市场情绪·广度与情绪温度计（实时）。 */
export function getMarketSentiment(days = 180): Promise<MarketSentiment> {
  const q = new URLSearchParams({ days: String(days) })
  return readValidated(`market-sentiment?${q.toString()}`, MarketSentimentSchema)
}

/** GET /api/v2/read/market-drivers?days= —— 15 市场驱动力 180 天原始面板（含上证参考线）。
 *  与 market-sentiment 同源，但返回完整 days 序列；缺失值为 null，不补 0。 */
export function getMarketDriversHistory(days = 180): Promise<MarketDriversHistory> {
  const q = new URLSearchParams({ days: String(days) })
  return readValidated(`market-drivers?${q.toString()}`, MarketDriversHistorySchema)
}

/** GET /api/v2/read/market-strength?days= —— 13 市场强弱一览原始序列。
 *  前端按区间首值=100 归一化；缺失值为 null，不补 0。 */
export function getMarketStrength(days = 180): Promise<MarketStrength> {
  const q = new URLSearchParams({ days: String(days) })
  return readValidated(`market-strength?${q.toString()}`, MarketStrengthSchema)
}

/** GET /api/v2/read/watchlist-avg?start=&end= —— 自选股区间归一化均值叠加。
 *  只读当前用户自选股（最多 15 只）；失败股票进 missing，全部失败 available=false。 */
export function getWatchlistAvg(start?: string, end?: string): Promise<WatchlistAvg> {
  const q = new URLSearchParams()
  if (start) q.set('start', start)
  if (end) q.set('end', end)
  const qs = q.toString()
  return readValidated(`watchlist-avg${qs ? `?${qs}` : ''}`, WatchlistAvgSchema)
}

/** GET /api/v2/read/etf-screener —— 33 ETF 实时行情快照。
 *  取不到即 available=false + reason，不使用合成样本；缺失字段为 null。 */
export function getEtfScreener(): Promise<EtfScreener> {
  return readValidated('etf-screener', EtfScreenerSchema)
}

/** GET /api/v2/read/skills —— 83 分析规则库全量 + 场景清单。 */
export function getSkills(): Promise<SkillsResponse> {
  return readValidated('skills', SkillsResponseSchema)
}

/** GET /api/v2/read/skills-preview?scope= —— 某场景实际注入的规则片段。 */
export function getSkillsPreview(scope: string): Promise<SkillsPreview> {
  const q = new URLSearchParams({ scope })
  return readValidated(`skills-preview?${q.toString()}`, SkillsPreviewSchema)
}

/** GET /api/v2/read/quantagent-flow —— 25 投研多智能体阶段元信息（只读）。 */
export function getQuantAgentFlow(): Promise<QuantAgentFlow> {
  return readValidated('quantagent-flow', QuantAgentFlowSchema)
}

/** GET /api/v2/read/voice-events?limit= —— 87 语音事件历史（按登录用户隔离）。 */
export function getVoiceEvents(limit = 20): Promise<VoiceEventList> {
  const q = new URLSearchParams({ limit: String(limit) })
  return readValidated(`voice-events?${q.toString()}`, VoiceEventListSchema)
}

/** GET /api/v2/read/market-cube?tab= —— 17 市场魔方分 tab 卡片数据。 */
export function getMarketCube(tab: MarketCubeTab): Promise<MarketCube> {
  const q = new URLSearchParams({ tab })
  return readValidated(`market-cube?${q.toString()}`, MarketCubeSchema)
}

/** GET /api/v2/read/sector-list —— 32 智能选股「指定板块」可选板块名。 */
export function getSectorList(): Promise<SectorList> {
  return readValidated('sector-list', SectorListSchema)
}

/** GET /api/v2/read/decision-qa?q= —— 99 决策问答（本地引擎，附溯源）。 */
export function getDecisionQa(question: string): Promise<DecisionQa> {
  const q = new URLSearchParams({ q: question })
  return readValidated(`decision-qa?${q.toString()}`, DecisionQaSchema)
}

/** GET /api/v2/read/market-temperature?hist_days=60|250|2000 —— 59 市场温度计四块聚合
 *  （牧羊人指标热度贡献 / 极端区信号 / 历史情境类比），基准窗口进查询串。
 *  hist_days 只认后端白名单 60/250/2000；缺失字段 schema 全 nullable，页面显「—」不补 0。 */
export function getMarketTemperature(histDays: MarketTemperatureWindow = 2000): Promise<MarketTemperature> {
  const q = new URLSearchParams({ hist_days: String(histDays) })
  return readValidated(`market-temperature?${q.toString()}`, MarketTemperatureSchema)
}

/** GET /api/v2/read/webapps —— 网页作品集元数据（86 页作品清单） */
export async function getWebApps(): Promise<WebApp[]> {
  return z
    .array(WebAppSchema)
    .parse(await apiFetch<unknown>('/v2/read/webapps'))
}

/** GET /api/v2/read/alert-rules —— 告警规则配置（74 页规则配置） */
export async function getAlertRules(): Promise<Record<string, unknown>> {
  return z
    .record(z.string(), z.unknown())
    .parse(await apiFetch<unknown>('/v2/read/alert-rules'))
}

/** GET /api/v2/read/alert-log —— 告警触发日志原文（74 页写入日志） */
export async function getAlertLog(): Promise<string> {
  return z.string().parse(await apiFetch<unknown>('/v2/read/alert-log'))
}

/** GET /api/v2/read/breadth-timeseries —— 广度时序（snapshots 聚合，W3 广度页时序源） */
export async function getBreadthTimeseries(): Promise<BreadthPoint[]> {
  return z
    .array(BreadthPointSchema)
    .parse(await apiFetch<unknown>('/v2/read/breadth-timeseries'))
}

/** GET /api/v2/read/ladder-detail —— 连板梯队历史明细（W3 连板共振页数据源） */
export async function getLadderDetail(): Promise<LadderDay[]> {
  return z
    .array(LadderDaySchema)
    .parse(await apiFetch<unknown>('/v2/read/ladder-detail'))
}

/** GET /api/v2/read/breadth-history —— 长周期广度历史（shepherd_history，2007→2026） */
export async function getBreadthHistory(): Promise<BreadthHistoryPoint[]> {
  return z
    .array(BreadthHistoryPointSchema)
    .parse(await apiFetch<unknown>('/v2/read/breadth-history'))
}

// ───────── W3 后续簇（5 个真实本地 JSON 数据源，2026-11-07 真扫字段名）─────────
// 全部走 readValidated / z.*.parse 严格校验；解析失败即抛错，禁止 `?? 0` 兜底。
// 数据缺失时后端返回 200 + status=error，client 层会抛 ApiError，页面渲染错误态。

/** GET /api/v2/read/event-pool —— 事件因子池（data/event_pool_brief.json） */
export function getEventPool(): Promise<EventPool> {
  return readValidated('event-pool', EventPoolSchema)
}

/** GET /api/v2/read/event-compare —— 事件信号 × 市场广度对照（60 页 v2 补全）。
 *  对照结论/明细/红盘率趋势；取数失败由后端 available=false + reason 原样透出。 */
export function getEventCompare(): Promise<EventCompare> {
  return readValidated('event-compare', EventCompareSchema)
}

/** GET /api/v2/read/announcements?date=&type=&limit= —— 60 页公告速览（东方财富公告大全）。
 *  date 缺省服务器当天；type 缺省「重大事项」；失败时 available=false + reason，不编造公告。 */
export interface AnnouncementParams {
  date?: string
  type?: string
  limit?: number
}

export function getAnnouncements(params: AnnouncementParams = {}): Promise<Announcements> {
  const q = new URLSearchParams()
  if (params.date) q.set('date', params.date)
  if (params.type) q.set('type', params.type)
  q.set('limit', String(params.limit ?? 50))
  return readValidated(`announcements?${q.toString()}`, AnnouncementsSchema)
}

/** GET /api/v2/read/prediction-log —— 决策预测校准日志（data/prediction_log.json） */
export async function getPredictionLog(): Promise<PredictionLogRow[]> {
  return z
    .array(PredictionLogRowSchema)
    .parse(await apiFetch<unknown>('/v2/read/prediction-log'))
}

/** GET /api/v2/read/p1-sync-status —— P1 信号同步状态（后端已递归剔除 target_dir 绝对路径） */
export function getP1SyncStatus(): Promise<P1SyncStatus> {
  return readValidated('p1-sync-status', P1SyncStatusSchema)
}

/** GET /api/v2/read/backtest-runs —— 回测运行记录（data/backtest_runs.json） */
export function getBacktestRuns(): Promise<BacktestRuns> {
  return readValidated('backtest-runs', BacktestRunsSchema)
}

/** GET /api/v2/read/data-refresh-state —— 数据刷新状态（data/data_refresh_state.json） */
export function getDataRefreshState(): Promise<DataRefreshState> {
  return readValidated('data-refresh-state', DataRefreshStateSchema)
}

// ───────── 因子分析（factor-analysis / modules.factor_analysis 纯函数）─────────
// 逐标的实时取数（page_utils.hist_cached）、独立降级；有效标的<3 时后端返回
// status=error（insufficient_data），client 抛 ApiError → 页面渲染错误态，不兜底。
export interface FactorAnalysisParams {
  codes: string[]
  days?: number
  factor?: string
  n_layers?: number
  forward?: number
}

/** GET /api/v2/read/factor-analysis —— IC/IR、分层收益、多空组合（71 页因子分析 V2 化） */
export function getFactorAnalysis(params: FactorAnalysisParams): Promise<FactorAnalysis> {
  const q = new URLSearchParams()
  if (params.codes?.length) q.set('codes', params.codes.join(','))
  q.set('days', String(params.days ?? 250))
  q.set('factor', params.factor ?? 'momentum')
  q.set('n_layers', String(params.n_layers ?? 5))
  q.set('forward', String(params.forward ?? 1))
  return readValidated(`factor-analysis?${q.toString()}`, FactorAnalysisSchema)
}

// ───────── 策略回测（backtest / modules.backtest.Backtester）─────────
// 单标的实时取数回测；取数为空时后端返回 status=error（insufficient_data），
// client 抛 ApiError → 页面渲染错误态，不兜底补零曲线。
export interface BacktestParams {
  ticker: string
  start?: string
  end?: string
  strategy?: string
}

/** GET /api/v2/read/backtest —— 单标的回测（30 页策略回测 V2 化；策略含 dual_trend） */
export function getBacktest(params: BacktestParams): Promise<Backtest> {
  const q = new URLSearchParams()
  q.set('ticker', params.ticker.trim())
  if (params.start) q.set('start', params.start)
  if (params.end) q.set('end', params.end)
  q.set('strategy', params.strategy ?? 'multi_factor')
  return readValidated(`backtest?${q.toString()}`, BacktestSchema)
}

export interface DailyPickerParams {
  start?: string
  end?: string
  stock_pool_size?: number
  top_k?: number
  hold_days?: number
  min_score?: number
  strategy?: 'multi_factor' | 'dual_trend'
  max_workers?: number
}

/** GET /api/v2/read/backtest-daily-picker —— 每日选股批量回测（30 页 v2 补全）。
 *  池评分重计算，可能耗时 1-3 分钟；无有效数据 available=false + reason。 */
export function getDailyPickerBacktest(params: DailyPickerParams = {}): Promise<DailyPickerResult> {
  const q = new URLSearchParams()
  if (params.start) q.set('start', params.start)
  if (params.end) q.set('end', params.end)
  q.set('stock_pool_size', String(params.stock_pool_size ?? 100))
  q.set('top_k', String(params.top_k ?? 5))
  q.set('hold_days', String(params.hold_days ?? 1))
  q.set('min_score', String(params.min_score ?? 40))
  q.set('strategy', params.strategy ?? 'multi_factor')
  q.set('max_workers', String(params.max_workers ?? 4))
  return readValidated(`backtest-daily-picker?${q.toString()}`, DailyPickerResultSchema)
}

// ───────── 市场全景 / 状态机（market-panorama：regime_report + shepherd 广度）─────────
// 56 页「市场状态机」与 57 页「市场全景」共享同一后端；regime 不可用时后端返回
// status=error（insufficient_data），client 抛 ApiError → 页面渲染错误态，不兜底。
export interface MarketPanoramaParams {
  k?: number
}

/** GET /api/v2/read/market-panorama —— 市场状态五档 + 历史相似日 + 广度快照（56/57 页 V2 化） */
export function getMarketPanorama(params: MarketPanoramaParams = {}): Promise<MarketPanorama> {
  const q = new URLSearchParams()
  q.set('k', String(params.k ?? 8))
  return readValidated(`market-panorama?${q.toString()}`, MarketPanoramaSchema)
}

// ───────── 持仓中心（portfolio：本地模拟持仓 + FIFO 盈亏 + 收益归因）─────────
// 45 页 V2 化。持仓为本地模拟/历史数据；现价为最近可得收盘（离线口径可能为静态样本）；
// 净值曲线为尽力而为的历史还原，curve_available=false 时页面如实标注、不补零。
export interface PortfolioParams {
  /** 预留：目前后端读本地统一持仓文件，暂不接受参数；保留接口形状以便后续按账户筛选。 */
  account?: string
}

/** GET /api/v2/read/portfolio —— 持仓汇总 / 逐批盈亏 / 收益归因 / 市值占比 / 净值曲线（45 页 V2 化） */
export function getPortfolio(_params: PortfolioParams = {}): Promise<Portfolio> {
  return readValidated('portfolio', PortfolioSchema)
}

/** GET /api/v2/read/position-allocation?source= —— 仓位落地（98 页 V2 化）：市场仓位×评分源→个股目标权重 */
export function getPositionAllocation(source: string = 'recommend'): Promise<PositionAllocation> {
  return readValidated(`position-allocation?source=${encodeURIComponent(source)}`, PositionAllocationSchema)
}

/** GET /api/v2/read/nl-screen?query= —— 自然语言选股语义解析（81 页解析层 V2 化，纯函数不触网） */
export function getNlScreen(query: string): Promise<NlScreen> {
  return readValidated(`nl-screen?query=${encodeURIComponent(query)}`, NlScreenSchema)
}

// ───────── 资金流向（fund-flow / 35 页 V2 化）─────────
// 四块各自独立 available；离线或接口受限时该块诚实降级（available=False + 空数据），
// 金额单位为亿元，缺失/未披露为 null，前端显示「—」，绝不补 0。
/** GET /api/v2/read/fund-flow —— 北向 / 行业 / 大盘主力 / 融资融券（35 页 V2 化） */
export function getFundFlow(): Promise<FundFlow> {
  return readValidated('fund-flow', FundFlowSchema)
}

/** GET /api/v2/read/trading-account —— 实盘交易只读概览（账户/持仓/订单流水，43 页 V2 化） */
export function getTradingAccount(): Promise<TradingAccount> {
  return readValidated('trading-account', TradingAccountSchema)
}

/** GET /api/v2/read/macro-data —— 宏观数据聚合（国内 + 全球指标 + 全球风险评分，84 页 V2 化） */
export function getMacroData(): Promise<MacroData> {
  return readValidated('macro-data', MacroDataSchema)
}

/** GET /api/v2/read/dragon-tiger?date=YYYYMMDD —— 龙虎榜席位级资金博弈（85 页 V2 化） */
export function getDragonTiger(date?: string): Promise<DragonTiger> {
  const path = date ? `dragon-tiger?date=${encodeURIComponent(date)}` : 'dragon-tiger'
  return readValidated(path, DragonTigerSchema)
}

/** GET /api/v2/read/theme —— 题材/概念热度快照（75 页 V2 化） */
export function getTheme(): Promise<Theme> {
  return readValidated('theme', ThemeSchema)
}

/** GET /api/v2/read/theme-transmission?limit=N —— 题材事件传导图谱（75 ④，按需触发） */
export function getThemeTransmission(limit = 60): Promise<ThemeTransmission> {
  return readValidated(`theme-transmission?limit=${encodeURIComponent(String(limit))}`, ThemeTransmissionSchema)
}

/** GET /api/v2/read/policy-documents?limit=N —— 政策原文清单（列表不含完整正文，仅派生摘录；sectors_hit 为本地关键词命中派生的影响方面标注） */
export function getPolicyDocuments(limit = 30): Promise<PolicyDocuments> {
  return readValidated(`policy-documents?limit=${encodeURIComponent(String(limit))}`, PolicyDocumentsSchema)
}

/** GET /api/v2/read/policy-transmission?policy_id=<32hex> —— 单条政策的本地传导链（纯只读，不触网） */
export function getPolicyTransmission(policyId: string): Promise<PolicyTransmission> {
  return readValidated(`policy-transmission?policy_id=${encodeURIComponent(policyId)}`, PolicyTransmissionSchema)
}

/** GET /api/v2/read/sector-map?status=<ok|failed|stale> —— 行业映射覆盖 */
export function getSectorMap(status?: string): Promise<SectorMap> {
  const suffix = status ? `?status=${encodeURIComponent(status)}` : ''
  return readValidated(`sector-map${suffix}`, SectorMapSchema)
}

/** GET /api/v2/read/strong —— 实时强势榜（76 页 V2 化，多因子评分，启发式非预测） */
export function getStrong(): Promise<Strong> {
  return readValidated('strong', StrongSchema)
}

/** GET /api/v2/read/sector-rotation —— 板块轮动热力图（12 页 V2 化，行业资金流） */
export function getSectorRotation(): Promise<SectorRotation> {
  return readValidated('sector-rotation', SectorRotationSchema)
}

/** GET /api/v2/read/watch —— 智能盯盘聚合（14 页 V2 化，自选股 + 资金流异动 + 预警） */
export function getWatch(): Promise<Watch> {
  return readValidated('watch', WatchSchema)
}

/** GET /api/v2/read/quote-board —— 行情看板（10 页 V2 化：指数 + 板块涨跌榜 + 市场状态） */
export function getQuoteBoard(): Promise<QuoteBoard> {
  return readValidated('quote-board', QuoteBoardSchema)
}

/** GET /api/v2/read/morning-watchlist —— 51 页晨报自选股快照（行情 + PE + 负债率，缺失为 null）。
 * limit 只认后端白名单 10/20/30/50；非法值后端 400，前端不静默兜底。 */
export function getMorningWatchlist(limit = 30): Promise<MorningWatchlist> {
  return readValidated(`morning-watchlist?limit=${encodeURIComponent(String(limit))}`, MorningWatchlistSchema)
}

/** GET /api/v2/read/news?keyword=&limit= —— 51 页个股相关新闻（关键词必填）。
 * 资讯源不可用时后端 available=false + reason，页面如实展示，不静默空态。 */
export function getNews(keyword: string, limit = 15): Promise<News> {
  const q = new URLSearchParams({ keyword, limit: String(limit) })
  return readValidated(`news?${q.toString()}`, NewsSchema)
}


/** GET /api/v2/read/decision-loop-health —— 决策闭环是否停摆（v2 全局横幅真值源） */
export function getDecisionLoopHealth(): Promise<DecisionLoopHealth> {
  return readValidated('decision-loop-health', DecisionLoopHealthSchema)
}

/** GET /api/v2/read/stock-events —— 个股事件爬取 + 时间轴 + 五档好坏判定（v1 23 页迁移） */
export function getStockEvents(code: string, limit = 50): Promise<StockEvent> {
  return readValidated(
    `stock-events?code=${encodeURIComponent(code)}&limit=${encodeURIComponent(String(limit))}`,
    StockEventSchema,
  )
}

/** GET /api/v2/read/event-factor —— 个股真实事件因子（五源融合，v1 event_factor 适配器） */
export function getEventFactorSignal(code: string): Promise<EventFactorSignal> {
  return readValidated(`event-factor?code=${encodeURIComponent(code)}`, EventFactorSignalSchema)
}

/** GET /api/v2/read/event-long-list —— 事件驱动看多榜（P1 EV top_long 真实信号） */
export function getEventLongList(limit = 20): Promise<EventLongList> {
  return readValidated(`event-long-list?limit=${encodeURIComponent(String(limit))}`, EventLongListSchema)
}

/** GET /api/v2/read/thesis-evidence —— 毕设证据聚合（三算法/评估/归因/非对称发现） */
export function getThesisEvidence(): Promise<ThesisEvidence> {
  return readValidated('thesis-evidence', ThesisEvidenceSchema)
}
