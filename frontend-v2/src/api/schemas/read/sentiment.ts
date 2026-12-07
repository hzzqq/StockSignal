import { z } from 'zod'
import { NumOrNull } from './shared'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 50 市场情绪·广度与情绪温度计（GET /market-sentiment?days=，实时）─────────
export const SentimentIndicatorSchema = z.object({
  key: z.string(),
  name: z.string(),
  unit: z.string(),
  value: NumOrNull.optional(),
  spark: z.array(NumOrNull),
  heat: NumOrNull.optional(),
  available: z.boolean(),
})
export type SentimentIndicator = z.infer<typeof SentimentIndicatorSchema>

export const SentimentLevelSchema = z.object({
  label: z.string(),
  emoji: z.string(),
  color: z.string(),
})
export type SentimentLevel = z.infer<typeof SentimentLevelSchema>

export const MarketSentimentSchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  data_as_of: z.string().nullable(),
  temperature: NumOrNull.optional(),
  level: SentimentLevelSchema.nullable(),
  dims: z.record(z.string(), z.array(SentimentIndicatorSchema)),
  unavailable: z.array(z.object({
    dim: z.string(), key: z.string(), reason: z.string(),
  })),
  note: z.string(),
})
export type MarketSentiment = z.infer<typeof MarketSentimentSchema>

// ───────── 15 市场驱动力 · 180 天原始归一化面板（GET /market-drivers?days=）─────────
// 与 /market-sentiment 同源（modules.market_drivers.get_market_drivers），但返回完整
// days 序列 + 上证(参考)线；前端按各序列首个有效值=100 归一化。缺失值为 null，
// 严禁 `?? 0` 补零；available=false 时 series/ref 为空、reason 给出真实原因。
export const MarketDriversSeriesSchema = z.object({
  key: z.string(),
  name: z.string(),
  dim: z.string(),
  unit: z.string(),
  values: z.array(NumOrNull),
})
export type MarketDriversSeries = z.infer<typeof MarketDriversSeriesSchema>

export const MarketDriversHistorySchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  days: z.number(),
  dates: z.array(z.string()),
  series: z.array(MarketDriversSeriesSchema),
  ref: z
    .object({
      key: z.string(),
      name: z.string(),
      values: z.array(NumOrNull),
    })
    .nullable(),
  dims: z.array(z.string()),
  unavailable: z.array(z.object({ dim: z.string(), key: z.string(), reason: z.string() })),
  data_as_of: z.string().nullable(),
  temperature: NumOrNull.optional(),
  level: SentimentLevelSchema.nullable(),
  swr_stale: z.boolean().nullable().optional(),
  swr_age_s: z.number().nullable().optional(),
  swr_note: z.string().nullable().optional(),
  cache_fallback: z.boolean().optional(),
  note: z.string(),
})
export type MarketDriversHistory = z.infer<typeof MarketDriversHistorySchema>

// ───────── 13 市场强弱一览 · 归一化多线原始序列（GET /market-strength?days=）─────────
// 三大指数 + 融资余额 + 北向累计 + 大盘主力累计的原始值；前端按「区间首值=100」
// 归一化并派生信号灯/历史分位。缺失值为 null（断线），严禁 `?? 0` 补零。
export const MarketStrengthSeriesSchema = z.object({
  key: z.string(),
  name: z.string(),
  unit: z.string(),
  values: z.array(NumOrNull),
})
export type MarketStrengthSeries = z.infer<typeof MarketStrengthSeriesSchema>

export const MarketStrengthSchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  days: z.number(),
  dates: z.array(z.string()),
  series: z.array(MarketStrengthSeriesSchema),
  data_as_of: z.string().nullable(),
  note: z.string(),
})
export type MarketStrength = z.infer<typeof MarketStrengthSchema>

// ───────── 13 市场强弱 · 自选股区间归一化均值（GET /watchlist-avg）─────────
// 每只自选股收盘价各自按区间首个有效值=100 归一化后按日求均值；
// 单只失败跳过并列入 missing，全部失败 available=false，缺失值 null 不补 0。
export const WatchlistAvgSchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  start: z.string().nullable().optional(),
  end: z.string().nullable().optional(),
  dates: z.array(z.string()),
  values: z.array(NumOrNull),
  requested: z.number(),
  covered: z.number(),
  missing: z.array(z.string()).optional(),
  note: z.string().optional(),
})
export type WatchlistAvg = z.infer<typeof WatchlistAvgSchema>


