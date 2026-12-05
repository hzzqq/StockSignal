import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── W3 后续簇：事件因子池（event-pool / data/event_pool_brief.json）─────────
// 2026-11-07 真扫：顶层 DICT {date, model, source, note, count, pool}；
// pool 元素 {rank, symbol, score, raw_rank, raw_pred, signal, source}。
// ⚠️ note 原文是「统计意义上的超额收益概率排序，非买卖指令」，页面必须原样带出，
// 不得把本页包装成荐股/买卖信号（诚实红线）。
export const EventPoolItemSchema = z
  .object({
    rank: z.number(),
    symbol: z.string(),
    score: z.number().nullable().optional(),
    raw_rank: z.number().nullable().optional(),
    raw_pred: z.number().nullable().optional(),
    signal: z.string().nullable().optional(),
    source: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type EventPoolItem = z.infer<typeof EventPoolItemSchema>

export const EventPoolSchema = z
  .object({
    date: z.string(),
    model: z.string().optional(),
    source: z.string().optional(),
    note: z.string().optional(),
    count: z.number().nullable().optional(),
    pool: z.array(EventPoolItemSchema).optional(),
  })
  .catchall(z.unknown())
export type EventPool = z.infer<typeof EventPoolSchema>

// ───────── 事件信号 × 市场广度对照（event-compare / 60 页 v2 补全）─────────
export const EventCompareRowSchema = z
  .object({
    rank: z.number().nullable().optional(),
    symbol: z.string().nullable().optional(),
    signal: z.string().nullable().optional(),
    score: z.number().nullable().optional(),
    source: z.string().nullable().optional(),
    market_red_ratio: z.number().nullable().optional(),
  })
  .catchall(z.unknown())
export type EventCompareRow = z.infer<typeof EventCompareRowSchema>

export const EventCompareSummarySchema = z
  .object({
    n: z.number().nullable().optional(),
    bull: z.number().nullable().optional(),
    bear: z.number().nullable().optional(),
    bull_pct: z.number().nullable().optional(),
    bull_score_avg: z.number().nullable().optional(),
    bear_score_avg: z.number().nullable().optional(),
    red_ratio: z.number().nullable().optional(),
    alignment: z.string().nullable().optional(),
    alignment_kind: z.string().nullable().optional(),
    pool_date: z.string().nullable().optional(),
    breadth_date: z.string().nullable().optional(),
    pool_available: z.boolean().nullable().optional(),
    breadth_available: z.boolean().nullable().optional(),
    pool_note: z.string().nullable().optional(),
    breadth_note: z.string().nullable().optional(),
    pool_stale: z.boolean().nullable().optional(),
    pool_live: z.boolean().nullable().optional(),
  })
  .catchall(z.unknown())
export type EventCompareSummary = z.infer<typeof EventCompareSummarySchema>

export const EventCompareSchema = z
  .object({
    available: z.boolean(),
    reason: z.string().nullable().optional(),
    compare: EventCompareSummarySchema.nullable().optional(),
    rows: z.array(EventCompareRowSchema).optional(),
    trend: z
      .object({
        available: z.boolean(),
        dates: z.array(z.string()).optional(),
        red_ratio: z.array(z.number().nullable()).optional(),
        note: z.string().nullable().optional(),
      })
      .catchall(z.unknown())
      .optional(),
    note: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type EventCompare = z.infer<typeof EventCompareSchema>

// ───────── 预测校准日志（prediction-log / data/prediction_log.json）─────────
// 真扫：LIST 32 行；并集 keys = date/temp/cycle/bias/pct/event_adj/event_available/realized/hit。
// hit 为 boolean|null、realized 为 number|null：尚未兑现的预测**没有**结果，禁止补 0 或补 false。
export const PredictionLogRowSchema = z
  .object({
    date: z.string(),
    temp: z.number().nullable().optional(),
    cycle: z.string().nullable().optional(),
    bias: z.string().nullable().optional(),
    pct: z.number().nullable().optional(),
    event_adj: z.number().nullable().optional(),
    event_available: z.boolean().nullable().optional(),
    realized: z.number().nullable().optional(),
    hit: z.boolean().nullable().optional(),
  })
  .catchall(z.unknown())
export type PredictionLogRow = z.infer<typeof PredictionLogRowSchema>

export const PredictionLogSchema = z.array(PredictionLogRowSchema)
export type PredictionLog = z.infer<typeof PredictionLogSchema>



// ───────── 60 页公告速览（announcements / 东方财富公告大全）─────────
// 后端 GET /api/v2/read/announcements：date/type/limit 均有默认值；
// 失败时 available=false + reason，绝不编造公告；空结果 total=0 属真实数据。
export const AnnouncementRowSchema = z
  .object({
    code: z.string().nullable().optional(),
    name: z.string().nullable().optional(),
    title: z.string().nullable().optional(),
    type: z.string().nullable().optional(),
    date: z.string().nullable().optional(),
    url: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type AnnouncementRow = z.infer<typeof AnnouncementRowSchema>

export const AnnouncementsSchema = z
  .object({
    available: z.boolean(),
    reason: z.string().nullable().optional(),
    date: z.string(),
    symbol: z.string(),
    total: z.number(),
    by_type: z.record(z.string(), z.number()),
    rows: z.array(AnnouncementRowSchema),
    shown: z.number(),
    types: z.array(z.string()),
    note: z.string().optional(),
  })
  .catchall(z.unknown())
export type Announcements = z.infer<typeof AnnouncementsSchema>
