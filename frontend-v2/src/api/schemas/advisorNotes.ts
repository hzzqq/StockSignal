import { z } from 'zod'

/**
 * B1 批次 · 投研笔记（shepherd 情绪笔记）写契约。
 * 后端真契约见 backend/api/advisor_note_routes.py（A4-T1，逐字复用
 * modules/shepherd_note.py 的落盘语义，落 data/shepherd_notes.json）。
 *
 * 诚实边界（与后端同口径，绝不伪造成功）：
 *  - PUT 失败返回 saved=False（HTTP 仍 200，靠字段判断，非抛错）；
 *  - DELETE 幂等：笔记不存在返回 deleted=False；
 *  - backfill 真源缺失返回 available=False + reason，backfilled=None（不补 0）；
 *  - backtest 失败返回 available=False + reason，analysis 为空结构。
 *
 * 笔记记录为动态结构（indicators/forecast/actual_next 等由后端算法生成），
 * 只锁日期锚点字段，其余 catchall 透传，不前端臆造字段。
 */
export const AdvisorNoteRecordSchema = z
  .object({
    date: z.string().optional(),
    user_note: z.string().optional(),
  })
  .catchall(z.unknown())
export type AdvisorNoteRecord = z.infer<typeof AdvisorNoteRecordSchema>

/** GET /api/v2/read/advisor-notes → data = {notes: {date_str: record}, count} */
export const AdvisorNotesDataSchema = z.object({
  notes: z.record(z.string(), AdvisorNoteRecordSchema),
  count: z.number().int().nonnegative(),
})
export type AdvisorNotesData = z.infer<typeof AdvisorNotesDataSchema>

/** PUT /api/v2/read/advisor-notes 入参（后端校验：indicators 非空对象、date 为真实日历日） */
export const AdvisorNoteWriteInputSchema = z.object({
  date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, 'date 须为 YYYY-MM-DD'),
  indicators: z
    .record(z.string(), z.unknown())
    .refine((v) => Object.keys(v).length > 0, 'indicators 必须是非空对象'),
  forecast: z.record(z.string(), z.unknown()).optional(),
  user_note: z.string().optional(),
})
export type AdvisorNoteWriteInput = z.infer<typeof AdvisorNoteWriteInputSchema>

/** PUT 响应（保存失败时 saved=False，message 带真实原因） */
export const AdvisorNoteSaveResultSchema = z
  .object({
    saved: z.boolean(),
    date: z.string(),
  })
  .catchall(z.unknown())
export type AdvisorNoteSaveResult = z.infer<typeof AdvisorNoteSaveResultSchema>

/** DELETE 响应（幂等：笔记不存在 deleted=False） */
export const AdvisorNoteDeleteResultSchema = z
  .object({
    deleted: z.boolean(),
    date: z.string(),
  })
  .catchall(z.unknown())
export type AdvisorNoteDeleteResult = z.infer<typeof AdvisorNoteDeleteResultSchema>

/** POST backfill 响应（真源不可用：available=False + reason，backfilled=null） */
export const AdvisorNotesBackfillResultSchema = z.object({
  available: z.boolean(),
  backfilled: z.number().int().nullable(),
  reason: z.string().nullable(),
})
export type AdvisorNotesBackfillResult = z.infer<typeof AdvisorNotesBackfillResultSchema>

/**
 * GET backtest 响应。analysis 由后端 analyze_history 产出（rows/by_cycle/
 * accuracy/verdict_dist），结构动态，这里只锁页面要渲染的汇总字段；
 * 回测失败时 available=False + reason，analysis 为空结构，不伪造命中率。
 */
export const AdvisorNotesBacktestDataSchema = z.object({
  analysis: z
    .object({
      rows: z.array(z.record(z.string(), z.unknown())).default([]),
      by_cycle: z.array(z.record(z.string(), z.unknown())).default([]),
      accuracy: z
        .object({
          total: z.number().int(),
          valid: z.number().int().optional(),
          hit: z.number().int(),
          rate: z.number().nullable().optional(),
        })
        .catchall(z.unknown()),
      verdict_dist: z.record(z.string(), z.number()).default({}),
    })
    .catchall(z.unknown()),
  summary: z.string(),
  available: z.boolean(),
  reason: z.string().nullable(),
})
export type AdvisorNotesBacktestData = z.infer<typeof AdvisorNotesBacktestDataSchema>
