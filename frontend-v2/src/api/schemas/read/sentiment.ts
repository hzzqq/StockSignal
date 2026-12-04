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


