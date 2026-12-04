import { z } from 'zod'
import { NumOrNull } from './shared'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 70 涨停复盘 × 龙头识别（GET /limit-up-review?date=，实时）─────────
export const LeaderRowSchema = z.object({
  name: z.string(),
  code: z.string(),
  industry: z.string(),
  boards: z.number(),
  score: NumOrNull.optional(),
  s_height: NumOrNull.optional(),
  s_seal: NumOrNull.optional(),
  s_ind: NumOrNull.optional(),
  s_amt: NumOrNull.optional(),
  ind_n: z.number().nullable().optional(),
  seal: NumOrNull.optional(),
  amount: NumOrNull.optional(),
  /** 该行不可得的字段名（缺列/缺格）；后端绝不用 0 冒充缺失。 */
  unavailable_fields: z.array(z.string()).optional(),
})
export type LeaderRow = z.infer<typeof LeaderRowSchema>

export const LimitUpPoolSchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  date: z.string(),
  count: z.number(),
  first_boards: z.number(),
  connect_boards: z.number(),
  max_boards: z.number(),
  broken_count: z.number(),
  bands: z.record(z.string(), z.number()),
  rows: z.array(z.object({
    code: z.string(),
    name: z.string(),
    industry: z.string(),
    boards: z.number(),
    seal: NumOrNull.optional(),
    amount: NumOrNull.optional(),
    first_seal_band: z.string(),
    broken: z.number(),
    /** 该行不可得的字段名（缺列/缺格）；后端绝不用 0 冒充缺失。 */
    unavailable_fields: z.array(z.string()).optional(),
  })),
  leaderboard: z.array(LeaderRowSchema),
  themes: z.array(z.object({ industry: z.string(), count: z.number() })),
  broken_list: z.array(z.object({
    name: z.string(), code: z.string(), boards: z.number(), broken: z.number(),
  })),
  /** 整池不可得的字段名（对应列在源数据中缺失）。 */
  unavailable_fields: z.array(z.string()).optional(),
})
export type LimitUpPool = z.infer<typeof LimitUpPoolSchema>

export const LimitUpLadderSchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  distribution: z.array(z.tuple([z.number(), z.number()])),
  max_boards: z.number(),
  total_connect: z.number(),
  gaps: z.array(z.number()),
})
export type LimitUpLadder = z.infer<typeof LimitUpLadderSchema>

export const LimitUpContextSchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  fail_ratio: NumOrNull.optional(),
  limit_up_cnt: NumOrNull.optional(),
  cycle: z.string().nullable().optional(),
  temperature: NumOrNull.optional(),
  state: z.string().nullable().optional(),
  confidence: NumOrNull.optional(),
})
export type LimitUpContext = z.infer<typeof LimitUpContextSchema>

export const LimitUpReviewSchema = z.object({
  available: z.boolean(),
  date: z.string(),
  note: z.string(),
  pool: LimitUpPoolSchema,
  ladder: LimitUpLadderSchema,
  context: LimitUpContextSchema,
})
export type LimitUpReview = z.infer<typeof LimitUpReviewSchema>

