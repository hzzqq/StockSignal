import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 决策快照（daily_snapshot / snapshots/<date>）─────────
export const PositionSchema = z.object({
  pct: z.number(),
  band: z.string(),
  color: z.string(),
  reasons: z.array(z.string()).default([]),
})
export type Position = z.infer<typeof PositionSchema>

export const EventFactorSchema = z.object({
  available: z.boolean().optional(),
  long_count: z.number().optional(),
  adj: z.number().optional(),
  as_of: z.string().optional(),
  policy: z.unknown().optional(),
})
export type EventFactor = z.infer<typeof EventFactorSchema>

export const DataFreshnessSourceSchema = z.object({
  as_of: z.string().optional(),
  lag_days: z.number().optional(),
  status: z.string().optional(),
})
export type DataFreshnessSource = z.infer<typeof DataFreshnessSourceSchema>

export const DataFreshnessSchema = z.object({
  status: z.string().optional(),
  max_lag_days: z.number().optional(),
  sources: z.record(z.string(), DataFreshnessSourceSchema).optional(),
})
export type DataFreshness = z.infer<typeof DataFreshnessSchema>

export const ScenarioSchema = z.object({
  name: z.string().optional(),
  prob: z.number().optional(),
  color: z.string().optional(),
  desc: z.string().optional(),
  trigger: z.string().optional(),
})
export type Scenario = z.infer<typeof ScenarioSchema>

export const LadderSchema = z.object({
  distribution: z.array(z.array(z.unknown())).optional(),
  max_boards: z.number().optional(),
  total_connect: z.number().optional(),
})
export type Ladder = z.infer<typeof LadderSchema>

/** 指标字典：键为指标名，值为数值（含 null，缺失即 null 不补零）。 */
export const IndicatorsSchema = z.record(z.string(), z.unknown()).optional()
export type Indicators = z.infer<typeof IndicatorsSchema>

export const DailySnapshotSchema = z.object({
  date: z.string(),
  as_of: z.string().optional(),
  data_age_days: z.number().optional(),
  generated_at: z.string().optional(),
  temperature: z.number().optional(),
  cycle: z.string().optional(),
  score: z.number().optional(),
  bias: z.string().optional(),
  confidence: z.number().optional(),
  promo_overall: z.number().optional(),
  ladder: LadderSchema.optional(),
  position: PositionSchema.optional(),
  event_factor: EventFactorSchema.optional(),
  data_freshness: DataFreshnessSchema.optional(),
  indicators: IndicatorsSchema,
  signals: z.array(z.unknown()).optional(),
  scenario: z.array(ScenarioSchema).optional(),
})
export type DailySnapshot = z.infer<typeof DailySnapshotSchema>

