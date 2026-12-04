import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── P1 量化信号（p1_signals/signal_*.json）─────────
export const P1TopItemSchema = z.object({
  symbol: z.string(),
  name: z.string().nullable().optional(),
  pred: z.number().optional(),
  rank: z.number().optional(),
})
export type P1TopItem = z.infer<typeof P1TopItemSchema>

export const P1SignalSchema = z.object({
  generated_at: z.string().optional(),
  latest_date: z.string().optional(),
  top_long: z.array(P1TopItemSchema).optional(),
  top_short: z.array(P1TopItemSchema).optional(),
  daily: z.unknown().optional(),
  model: z.unknown().optional(),
  horizon: z.unknown().optional(),
})
export type P1Signal = z.infer<typeof P1SignalSchema>

