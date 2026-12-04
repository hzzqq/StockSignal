import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 个股事件追踪（stock-events / v1 23_事件追踪.py 迁移）─────────
// 后端契约 GET /api/v2/read/stock-events?code=600519&limit=50。
// 诚实红线：score/date/name/source/url 缺失必须是 null（页面渲染 '—'），
// 绝不用 0 / '' 伪造；distribution 三个字段是真实计数，为 0 即真实为 0。
export const StockEventItemSchema = z
  .object({
    date: z.string().nullable().optional(),
    title: z.string(),
    source: z.string().nullable().optional(),
    url: z.string().nullable().optional(),
    sentiment: z.string(),
    level: z.string(),
    score: z.number().nullable().optional(),
    is_major: z.boolean(),
  })
  .catchall(z.unknown())
export type StockEventItem = z.infer<typeof StockEventItemSchema>

export const StockEventSchema = z
  .object({
    code: z.string(),
    name: z.string().nullable().optional(),
    date: z.string().nullable().optional(),
    available: z.boolean(),
    events: z.array(StockEventItemSchema).default([]),
    distribution: z
      .object({
        正面: z.number().nullable().optional(),
        负面: z.number().nullable().optional(),
        中性: z.number().nullable().optional(),
      })
      .optional(),
    count: z.number(),
    note: z.string(),
  })
  .catchall(z.unknown())
export type StockEvent = z.infer<typeof StockEventSchema>

/**
 * I3 事件因子五源适配器（GET /event-factor）—— 与上方 DailySnapshot.event_factor
 * 的 `EventFactorSchema` 是两个不同契约，勿混用。字段逐字对齐后端 event_factor()。
 * 缺失数值一律 nullable（None），不补 0；失败态 available=false + reason 原样透出。
 */
export const EventFactorSignalSchema = z
  .object({
    available: z.boolean(),
    symbol: z.string(),
    score: z.number().nullable().optional(),
    signal: z.string().nullable().optional(),
    rank: z.number().nullable().optional(),
    date: z.string().nullable().optional(),
    source: z.string().nullable().optional(),
    horizon: z.unknown().optional(),
    hard_logic: z.unknown().optional(),
    reason: z.string().nullable().optional(),
    note: z.string().optional(),
  })
  .catchall(z.unknown())
export type EventFactorSignal = z.infer<typeof EventFactorSignalSchema>

/** I3 事件驱动看多榜单项（GET /event-long-list items[]）。 */
export const EventLongItemSchema = z
  .object({
    symbol: z.string().nullable().optional(),
    score: z.number().nullable().optional(),
    raw_rank: z.number().nullable().optional(),
    raw_pred: z.unknown().optional(),
    signal: z.string().nullable().optional(),
    source: z.string().nullable().optional(),
    horizon: z.unknown().optional(),
    hard_logic: z.unknown().optional(),
  })
  .catchall(z.unknown())
export type EventLongItem = z.infer<typeof EventLongItemSchema>

/** I3 事件驱动看多榜信封 data。 */
export const EventLongListSchema = z
  .object({
    items: z.array(EventLongItemSchema).default([]),
    count: z.number().default(0),
    note: z.string().optional(),
  })
  .catchall(z.unknown())
export type EventLongList = z.infer<typeof EventLongListSchema>

