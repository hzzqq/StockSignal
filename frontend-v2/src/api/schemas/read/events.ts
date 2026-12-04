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

