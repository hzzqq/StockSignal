import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── P1 同步状态（p1-sync-status / data/p1_sync_status.json）─────────
// 真扫：health{status,message,latest,age_days,models,rows[]}、counts{copy,unchanged,target_newer,skip}。
// ⚠️ 真实文件含 target_dir 绝对路径（本机盘符），后端 /p1-sync-status 已递归剔除该 key。
// schema 刻意**不声明** target_dir；catchall 收下额外键但页面绝不渲染任何路径类信息。
export const P1SyncHealthRowSchema = z
  .object({
    file: z.string().optional(),
    model_key: z.string().optional(),
    latest_date: z.string().optional(),
    age_days: z.number().nullable().optional(),
    structural_ok: z.boolean().optional(),
    freshness_ok: z.boolean().optional(),
    errors: z.array(z.string()).optional(),
  })
  .catchall(z.unknown())

export const P1SyncHealthSchema = z
  .object({
    status: z.string().optional(),
    message: z.string().optional(),
    latest: z.string().optional(),
    age_days: z.number().nullable().optional(),
    models: z.array(z.string()).optional(),
    rows: z.array(P1SyncHealthRowSchema).optional(),
  })
  .catchall(z.unknown())

export const P1SyncStatusSchema = z
  .object({
    run_at: z.string().optional(),
    mode: z.string().optional(),
    interval_minutes: z.number().nullable().optional(),
    dry_run: z.boolean().optional(),
    ok: z.boolean().optional(),
    written: z.array(z.string()).optional(),
    skipped: z.array(z.string()).optional(),
    errors: z.array(z.string()).optional(),
    all_invalid: z.boolean().optional(),
    counts: z.record(z.string(), z.number()).optional(),
    health: P1SyncHealthSchema.optional(),
    prev_run_at: z.string().optional(),
  })
  .catchall(z.unknown())
export type P1SyncStatus = z.infer<typeof P1SyncStatusSchema>

