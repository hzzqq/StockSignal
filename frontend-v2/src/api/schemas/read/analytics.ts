import { z } from 'zod'
import { NumOrNull, AnalyticsSectionBase } from './shared'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

/** 65 投机情绪相位时钟：当前相位 + 归一化时序 */
export const SentimentPhaseSchema = AnalyticsSectionBase.extend({
  date: z.string().nullable().optional(),
  phase: z.string().nullable().optional(),
  red_ratio: NumOrNull.optional(),
  red_ratio_pct: NumOrNull.optional(),
  limit_up: NumOrNull.optional(),
  limit_up_pct: NumOrNull.optional(),
  limit_down: NumOrNull.optional(),
})
export type SentimentPhase = z.infer<typeof SentimentPhaseSchema>

export const SentimentSeriesSchema = AnalyticsSectionBase.extend({
  dates: z.array(z.string()).optional(),
  labels: z.record(z.string(), z.string()).optional(),
  series: z.record(z.string(), z.array(NumOrNull)).optional(),
})
export type SentimentSeries = z.infer<typeof SentimentSeriesSchema>

/** 67 历史相似日：top-N 相似日 + 后继 5/10/20 日红盘占比分布 */
export const SimilarDayRowSchema = z.object({
  date: z.string(),
  dist: z.number().nullable().optional(),
  fwd: z.record(z.string(), NumOrNull).optional(),
}).catchall(z.unknown())
export const ForwardStatSchema = z.object({
  n: z.number().nullable().optional(),
  mean: NumOrNull.optional(),
  median: NumOrNull.optional(),
  p10: NumOrNull.optional(),
  p90: NumOrNull.optional(),
  up_ratio: NumOrNull.optional(),
}).catchall(z.unknown())
export const SimilarDaysSchema = AnalyticsSectionBase.extend({
  target_date: z.string().nullable().optional(),
  n_total: z.number().nullable().optional(),
  exclude_window: z.number().nullable().optional(),
  dims: z.array(z.string()).optional(),
  dropped: z.record(z.string(), z.unknown()).optional(),
  similar: z.array(SimilarDayRowSchema).optional(),
  forward_stats: z.record(z.string(), ForwardStatSchema).optional(),
})
export type SimilarDays = z.infer<typeof SimilarDaysSchema>

/** 68 情绪拐点扫描：z-score 极端后反转事件 */
export const InflectionEventSchema = z.object({
  dim: z.string(),
  label: z.string().nullable().optional(),
  date: z.string().nullable().optional(),
  type: z.string().nullable().optional(),
  extreme: NumOrNull.optional(),
  current: NumOrNull.optional(),
}).catchall(z.unknown())
export const InflectionScanSchema = AnalyticsSectionBase.extend({
  dims: z.array(z.string()).optional(),
  dropped: z.record(z.string(), z.unknown()).optional(),
  events: z.array(InflectionEventSchema).optional(),
})
export type InflectionScan = z.infer<typeof InflectionScanSchema>

/** 69 温度持续期：五档持续期 + 冰点回归中性磨底时长 */
export const DurationStatSchema = z.object({
  n: z.number().nullable().optional(),
  mean: NumOrNull.optional(),
  median: NumOrNull.optional(),
}).catchall(z.unknown())
export const RegimeDurationSchema = AnalyticsSectionBase.extend({
  band_labels: z.array(z.string()).optional(),
  durations: z.record(z.string(), DurationStatSchema).optional(),
  recovery: DurationStatSchema.nullable().optional(),
  total_runs: z.number().nullable().optional(),
})
export type RegimeDuration = z.infer<typeof RegimeDurationSchema>

export const BreadthAnalyticsSchema = z.object({
  data_as_of: z.string().nullable(),
  window: z.number(),
  reliable_dims: z.array(z.string()),
  reliable_labels: z.record(z.string(), z.string()),
  offline_missing: z.record(z.string(), z.string()),
  note: z.string(),
  sections: z.object({
    phase: z.object({
      current: SentimentPhaseSchema,
      series: SentimentSeriesSchema,
    }),
    similar: SimilarDaysSchema,
    inflection: InflectionScanSchema,
    duration: RegimeDurationSchema,
  }),
})
export type BreadthAnalytics = z.infer<typeof BreadthAnalyticsSchema>

/** 68 拐点扫描器单维度 z-score 轨迹（GET /breadth-zseries?dim=&window=）。
 * 真端点按 window 截末段并显式 truncated；dates/z/raw 等长，markers 下标已重映射。 */
export const ZSeriesSchema = z.object({
  dim: z.string(),
  label: z.string(),
  data_as_of: z.string().nullable(),
  window: z.number(),
  available: z.boolean(),
  reason: z.string().nullable(),
  dates: z.array(z.string()),
  z: z.array(NumOrNull),
  raw: z.array(NumOrNull),
  markers: z.array(z.number()),
  truncated: z.boolean(),
  note: z.string(),
})
export type ZSeries = z.infer<typeof ZSeriesSchema>

// ───────── 62 动量×广度 共振矩阵（GET /momentum-breadth，离线）─────────
export const MomentumCellSchema = z.object({
  available: z.boolean(),
  date: z.string().nullable().optional(),
  rr_band: NumOrNull.optional(),
  mom_band: NumOrNull.optional(),
  rr_label: z.string().nullable().optional(),
  mom_label: z.string().nullable().optional(),
  red_ratio: NumOrNull.optional(),
  zt_prev_ret: NumOrNull.optional(),
})
export type MomentumCell = z.infer<typeof MomentumCellSchema>

export const MomentumStatsSchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  co_hot: NumOrNull.optional(),
  co_cold: NumOrNull.optional(),
  dominant_cell: z.array(z.unknown()).nullable().optional(),
  n_days: z.number().nullable().optional(),
})
export type MomentumStats = z.infer<typeof MomentumStatsSchema>

export const MomentumTrajectorySchema = z.object({
  available: z.boolean(),
  dates: z.array(z.string()),
  rr_band: z.array(z.number()),
  mom_band: z.array(z.number()),
})
export type MomentumTrajectory = z.infer<typeof MomentumTrajectorySchema>

export const MomentumBreadthSchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  rr_labels: z.array(z.string()),
  mom_labels: z.array(z.string()),
  matrix: z.array(z.array(z.number())),
  totals_row: z.array(z.number()),
  totals_col: z.array(z.number()),
  n_days: z.number(),
  current: MomentumCellSchema,
  stats: MomentumStatsSchema,
  trajectory: MomentumTrajectorySchema,
  note: z.string(),
})
export type MomentumBreadth = z.infer<typeof MomentumBreadthSchema>

