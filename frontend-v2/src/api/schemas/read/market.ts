import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 实时强势榜（76 页 V2 化）─────────
export const StrongItemSchema = z
  .object({
    rank: z.number().nullable().optional(),
    code: z.string().nullable().optional(),
    name: z.string().nullable().optional(),
    price: z.number().nullable().optional(),
    chg: z.number().nullable().optional(),
    amount: z.number().nullable().optional(),
    turnover: z.number().nullable().optional(),
    vol_ratio: z.number().nullable().optional(),
    score: z.number().nullable().optional(),
    s_chg: z.number().nullable().optional(),
    s_vr: z.number().nullable().optional(),
    s_to: z.number().nullable().optional(),
    s_amt: z.number().nullable().optional(),
  })
  .catchall(z.unknown())
export type StrongItem = z.infer<typeof StrongItemSchema>

export const StrongSchema = z
  .object({
    items: z.array(StrongItemSchema).optional(),
    src_label: z.string().nullable().optional(),
    kicked: z.array(z.unknown()).optional(),
    unavailable: z.array(z.unknown()).optional(),
    date: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type Strong = z.infer<typeof StrongSchema>

// ───────── 板块轮动（sector-rotation / 12 页 V2 化）─────────
// 复用 modules.fundflow.get_industry_fund_flow：行业级 涨跌幅 + 资金净额(亿) + 领涨股。
// 字段以真实接口返回为准；净额缺失（仅涨跌幅降级源）为 null，前端显示「—」，绝不补 0。
export const SectorItemSchema = z
  .object({
    name: z.string().nullable().optional(),
    chg_pct: z.number().nullable().optional(),
    net: z.number().nullable().optional(),
    leader: z.string().nullable().optional(),
    leader_chg_pct: z.number().nullable().optional(),
  })
  .catchall(z.unknown())
export type SectorItem = z.infer<typeof SectorItemSchema>

export const SectorRotationSchema = z
  .object({
    items: z.array(SectorItemSchema).optional(),
    src_label: z.string().nullable().optional(),
    unavailable: z.array(z.unknown()).optional(),
    date: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type SectorRotation = z.infer<typeof SectorRotationSchema>

// ───────── 智能盯盘（watch / 14 页 V2 化）─────────
// 只读聚合：自选股 + 逐只主力资金流 + 板块资金异动 + 资金流阈值预警。
// 金额单位为亿元（后端已 _ff_yi 折算），缺失/未披露为 null，前端显示「—」，绝不补 0。
// 实时现价/涨跌幅未在此端点聚合（Flask 只读上下文不可用 Streamlit 实时行情单例），前端如实标注。
export const WatchFundSchema = z
  .object({
    source: z.string().nullable().optional(),
    main_net: z.number().nullable().optional(),
    main_net_pct: z.number().nullable().optional(),
    big_net: z.number().nullable().optional(),
    super_net: z.number().nullable().optional(),
    latest_date: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type WatchFund = z.infer<typeof WatchFundSchema>

/** 逐只实时行情快照（/watch quote）：缺失字段为 null，前端「—」，不补 0。 */
export const WatchQuoteSchema = z
  .object({
    price: z.number().nullable().optional(),
    prev_close: z.number().nullable().optional(),
    change_amt: z.number().nullable().optional(),
    change_pct: z.number().nullable().optional(),
    amplitude: z.number().nullable().optional(),
    volume: z.number().nullable().optional(),
    amount: z.number().nullable().optional(),
    date: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type WatchQuote = z.infer<typeof WatchQuoteSchema>

export const WatchlistItemSchema = z
  .object({
    code: z.string().nullable().optional(),
    name: z.string().nullable().optional(),
    note: z.string().nullable().optional(),
    fund: WatchFundSchema.optional(),
    quote: WatchQuoteSchema.optional(),
  })
  .catchall(z.unknown())
export type WatchlistItem = z.infer<typeof WatchlistItemSchema>

export const WatchAlertSchema = z
  .object({
    code: z.string().nullable().optional(),
    name: z.string().nullable().optional(),
    level: z.string().nullable().optional(),
    reason: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type WatchAlert = z.infer<typeof WatchAlertSchema>

export const WatchSummarySchema = z
  .object({
    watch_count: z.number().nullable().optional(),
    with_fund: z.number().nullable().optional(),
    with_quote: z.number().nullable().optional(),
    strong_count: z.number().nullable().optional(),
    weak_count: z.number().nullable().optional(),
    sector_available: z.boolean().nullable().optional(),
  })
  .catchall(z.unknown())
export type WatchSummary = z.infer<typeof WatchSummarySchema>

export const WatchSchema = z
  .object({
    watchlist: z.array(WatchlistItemSchema).optional(),
    sector_items: z.array(SectorItemSchema).optional(),
    alerts: z.array(WatchAlertSchema).optional(),
    summary: WatchSummarySchema.optional(),
    src_labels: z
      .object({
        watchlist_fund: z.string().nullable().optional(),
        watchlist_quote: z.string().nullable().optional(),
        sector: z.string().nullable().optional(),
      })
      .catchall(z.unknown())
      .optional(),
    unavailable: z.array(z.unknown()).optional(),
    note: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type Watch = z.infer<typeof WatchSchema>

// ───────── 行情看板（quote-board / 10 页 V2 化）─────────
// 只读聚合：主要指数报价（akshare 日线，离线为确定性静态样例）+ 行业板块涨跌榜
// （行业资金流，net 单位亿元）+ 市场状态（服务器北京时间真实计算，非伪造数据日）。
// 指数取不到 → current/change/change_pct=null（诚实降级，前端显示「—」，绝不补 0）；
// 板块取不到 → sectors=[] + unavailable 标注；市场状态是真实「当前时段」计算，不是数据日。
export const QuoteBoardIndexSchema = z
  .object({
    code: z.string().nullable().optional(),
    name: z.string().nullable().optional(),
    current: z.number().nullable().optional(),
    prev_close: z.number().nullable().optional(),
    change: z.number().nullable().optional(),
    change_pct: z.number().nullable().optional(),
    date: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type QuoteBoardIndex = z.infer<typeof QuoteBoardIndexSchema>

export const QuoteBoardMarketStatusSchema = z
  .object({
    is_open: z.boolean().nullable().optional(),
    text: z.string().nullable().optional(),
    refresh_ms: z.number().nullable().optional(),
  })
  .catchall(z.unknown())
export type QuoteBoardMarketStatus = z.infer<typeof QuoteBoardMarketStatusSchema>

export const QuoteBoardSummarySchema = z
  .object({
    index_count: z.number().nullable().optional(),
    index_available: z.number().nullable().optional(),
    sector_count: z.number().nullable().optional(),
    sector_available: z.boolean().nullable().optional(),
  })
  .catchall(z.unknown())
export type QuoteBoardSummary = z.infer<typeof QuoteBoardSummarySchema>

export const QuoteBoardSchema = z
  .object({
    indices: z.array(QuoteBoardIndexSchema).optional(),
    sectors: z.array(SectorItemSchema).optional(),
    market_status: QuoteBoardMarketStatusSchema.optional(),
    summary: QuoteBoardSummarySchema.optional(),
    src_labels: z
      .object({
        indices: z.string().nullable().optional(),
        sectors: z.string().nullable().optional(),
      })
      .catchall(z.unknown())
      .optional(),
    unavailable: z.array(z.unknown()).optional(),
    note: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type QuoteBoard = z.infer<typeof QuoteBoardSchema>

// ───────── 每日晨报自选股快照（morning-watchlist / 51 页 v2 补全）─────────
// 逐只：实时行情（现价/涨跌额/涨跌幅/振幅/成交量/成交额）+ 市盈率TTM + 资产负债率。
// 任一字段取不到为 null（前端「—」），绝不补 0；date 为行情自带时间戳的数据日，缺失为 null。
export const MorningWatchItemSchema = z
  .object({
    code: z.string(),
    name: z.string().nullable(),
    price: z.number().nullable(),
    change_amt: z.number().nullable(),
    change_pct: z.number().nullable(),
    amplitude: z.number().nullable(),
    volume: z.number().nullable(),
    amount: z.number().nullable(),
    pe: z.number().nullable(),
    alr: z.number().nullable(),
    date: z.string().nullable(),
  })
  .catchall(z.unknown())
export type MorningWatchItem = z.infer<typeof MorningWatchItemSchema>

export const MorningWatchlistSchema = z
  .object({
    items: z.array(MorningWatchItemSchema),
    count: z.number(),
    unavailable: z.array(z.unknown()).optional(),
    note: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type MorningWatchlist = z.infer<typeof MorningWatchlistSchema>

// ───────── 个股相关新闻（news / 51 页 v2 补全）─────────
// 资讯源不可用 / 超时：available=false + reason，items=[]；绝不编造标题。
export const NewsItemSchema = z
  .object({
    title: z.string(),
    url: z.string().nullable(),
    date: z.string().nullable(),
    source: z.string().nullable(),
  })
  .catchall(z.unknown())
export type NewsItem = z.infer<typeof NewsItemSchema>

export const NewsSchema = z
  .object({
    keyword: z.string(),
    items: z.array(NewsItemSchema),
    count: z.number(),
    available: z.boolean(),
    reason: z.string().nullable().optional(),
    note: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type News = z.infer<typeof NewsSchema>


