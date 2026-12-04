import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 每日荐股（daily_recommendation.json，可能 unavailable）─────────
export const DailyRecommendationSchema = z
  .object({
    status: z.string().optional(),
    reason: z.string().optional(),
    generated_at: z.string().optional(),
    disclaimer: z.string().optional(),
    data_staleness: z
      .object({
        latest: z.string().nullable().optional(),
        lag_days: z.number().nullable().optional(),
        stale: z.boolean().optional(),
        freshness: z.enum(['ok', 'warn', 'stale', 'unknown']).optional(),
        note: z.string().optional(),
      })
      .optional(),
  })
  .catchall(z.unknown())
export type DailyRecommendation = z.infer<typeof DailyRecommendationSchema>

// ───────── 虚拟用户模拟（reports/virtual_users_sim.json）─────────
export const VirtualUsersSimSchema = z
  .object({
    meta: z.record(z.string(), z.unknown()).optional(),
    aggregate: z.unknown().optional(),
    profiles: z.unknown().optional(),
  })
  .catchall(z.unknown())
export type VirtualUsersSim = z.infer<typeof VirtualUsersSimSchema>

