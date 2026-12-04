import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 数据刷新状态（data-refresh-state / data/data_refresh_state.json）─────────
// 真扫：DICT {attempts_today, last_run_date, last_result, finished_at, last_csv_date, detail}。
export const DataRefreshStateSchema = z
  .object({
    attempts_today: z.number().nullable().optional(),
    last_run_date: z.string().optional(),
    last_result: z.string().optional(),
    finished_at: z.string().optional(),
    last_csv_date: z.string().optional(),
    detail: z.string().optional(),
  })
  .catchall(z.unknown())
export type DataRefreshState = z.infer<typeof DataRefreshStateSchema>

// ───────── 决策闭环健康度（v2 全局停摆告警，AC3 严格契约）─────────
// 真值源 modules.decision.assess_decision_loop_health()；未知 status 一律 parse 失败，
// 前端进 error 态显示「健康状态不可得」，绝不把异常状态洗成 ok。
export const DecisionLoopHealthSchema = z.object({
  status: z.enum(['ok', 'warn', 'stale', 'dead', 'unknown']),
  rank: z.number().int().min(0).max(3),
  generated_at: z.string().nullable(),
  as_of: z.string().nullable(),
  gen_lag_hours: z.number().nullable(),
  data_lag_days: z.number().nullable(),
  message: z.string(),
})
export type DecisionLoopHealth = z.infer<typeof DecisionLoopHealthSchema>

