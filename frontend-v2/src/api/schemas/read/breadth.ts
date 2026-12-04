import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 广度时序（breadth-timeseries 聚合 snapshots）─────────
// 字段以真实 data/snapshots/*.json 的 indicators + 顶层 temperature 为准。
// 数值可能为 null（快照缺失该字段），严禁 `?? 0` 兜底。
export const BreadthPointSchema = z
  .object({
    date: z.string(),
    temperature: z.number().nullable().optional(),
    up_count: z.number().nullable().optional(),
    down_count: z.number().nullable().optional(),
    limit_up: z.number().nullable().optional(),
    limit_down: z.number().nullable().optional(),
    red_ratio: z.number().nullable().optional(),
    median_chg: z.number().nullable().optional(),
  })
  .catchall(z.unknown())
export type BreadthPoint = z.infer<typeof BreadthPointSchema>

export const BreadthSeriesSchema = z.array(BreadthPointSchema)
export type BreadthSeries = z.infer<typeof BreadthSeriesSchema>

// ───────── 连板梯队明细（ladder-detail / shepherd_ladder_history）─────────
// 结构 {date, distribution{连板数:家数}, max_boards, total_connect, updated_at, suspect?}
export const LadderDaySchema = z
  .object({
    date: z.string(),
    distribution: z.record(z.string(), z.number()).optional(),
    max_boards: z.number().nullable().optional(),
    total_connect: z.number().nullable().optional(),
    updated_at: z.string().optional(),
    // 后端对历史日返回 null（未判定），近期被标记日返回 true/false；与 max_boards/
    // total_connect 一致用 nullable 接受「未知」空态，绝不把 null 当 false 兜底。
    suspect: z.boolean().nullable().optional(),
  })
  .catchall(z.unknown())
export type LadderDay = z.infer<typeof LadderDaySchema>

export const LadderHistorySchema = z.array(LadderDaySchema)
export type LadderHistory = z.infer<typeof LadderHistorySchema>

// ───────── 长周期广度历史（breadth-history / shepherd_history）─────────
// 字段以真实 data/shepherd_history.json 的逐日行准（2007→2026，个别字段为 NaN）。
// 数值可空（NaN 后端已清洗为 null），严禁 `?? 0` 兜底。
export const BreadthHistoryPointSchema = z
  .object({
    date: z.string(),
    up_count: z.number().nullable().optional(),
    down_count: z.number().nullable().optional(),
    flat_count: z.number().nullable().optional(),
    limit_up: z.number().nullable().optional(),
    limit_down: z.number().nullable().optional(),
    red_ratio: z.number().nullable().optional(),
    connect_hl: z.number().nullable().optional(),
    zt_fail_ratio: z.number().nullable().optional(),
    zt_prev_ret: z.number().nullable().optional(),
  })
  .catchall(z.unknown())
export type BreadthHistoryPoint = z.infer<typeof BreadthHistoryPointSchema>

export const BreadthHistorySeriesSchema = z.array(BreadthHistoryPointSchema)
export type BreadthHistorySeries = z.infer<typeof BreadthHistorySeriesSchema>

