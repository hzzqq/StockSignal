import { apiFetch } from './client'
import { apiMutate } from './write'
import {
  AdvisorNoteWriteInputSchema,
  AdvisorNoteSaveResultSchema,
  AdvisorNoteDeleteResultSchema,
  AdvisorNotesBackfillResultSchema,
  AdvisorNotesBacktestDataSchema,
  AdvisorNotesDataSchema,
  type AdvisorNoteWriteInput,
  type AdvisorNoteSaveResult,
  type AdvisorNoteDeleteResult,
  type AdvisorNotesBackfillResult,
  type AdvisorNotesBacktestData,
  type AdvisorNotesData,
} from './schemas/advisorNotes'

/**
 * B1 批次 · 投研笔记（shepherd 情绪笔记）API client。
 *
 * 读：apiFetch<unknown> 取信封 data（client 已解包），专用 Zod schema.parse 严格校验；
 * 写：统一走 apiMutate（Bearer + 401 单飞刷新 + 信封解包），入参先 parse 挡非法值，
 *     响应 schema 严格解包。路径按契约拼到 /api 前缀之后，不整体 encode。
 *
 * 诚实红线：保存/删除失败时后端 HTTP 仍为 200 但字段 saved/deleted=False，
 *     调用方必须检查该字段如实展示，绝不把失败洗成成功。
 */

/** GET /api/v2/read/advisor-notes —— 全部情绪笔记与条数（文件缺失/损坏诚实返回空）。 */
export function getAdvisorNotes(): Promise<AdvisorNotesData> {
  return apiFetch<unknown>('/v2/read/advisor-notes').then((raw) =>
    AdvisorNotesDataSchema.parse(raw),
  )
}

/** PUT /api/v2/read/advisor-notes —— 保存/更新某日笔记（saved=False 表示落盘失败）。 */
export function putAdvisorNote(input: AdvisorNoteWriteInput): Promise<AdvisorNoteSaveResult> {
  const body = AdvisorNoteWriteInputSchema.parse(input)
  return apiMutate<AdvisorNoteSaveResult>(
    '/v2/read/advisor-notes',
    'PUT',
    body,
    AdvisorNoteSaveResultSchema,
  )
}

/** DELETE /api/v2/read/advisor-notes?date= —— 幂等删除某日笔记。 */
export function deleteAdvisorNote(date: string): Promise<AdvisorNoteDeleteResult> {
  const suffix = `?date=${encodeURIComponent(date)}`
  return apiMutate<AdvisorNoteDeleteResult>(
    `/v2/read/advisor-notes${suffix}`,
    'DELETE',
    undefined,
    AdvisorNoteDeleteResultSchema,
  )
}

/** POST /api/v2/read/advisor-notes/backfill?days= —— 后端真源 CSV 回填次日实际走势（available=False 时 reason 为真实原因）。 */
export function backfillAdvisorNotes(days?: number): Promise<AdvisorNotesBackfillResult> {
  const suffix = days !== undefined ? `?days=${days}` : ''
  return apiMutate<AdvisorNotesBackfillResult>(
    `/v2/read/advisor-notes/backfill${suffix}`,
    'POST',
    undefined,
    AdvisorNotesBackfillResultSchema,
  )
}

/** GET /api/v2/read/advisor-notes/backtest?days=60 —— 真机历史回测（days 1~365，默认 60）。 */
export function getAdvisorNotesBacktest(days?: number): Promise<AdvisorNotesBacktestData> {
  const suffix = days !== undefined ? `?days=${days}` : ''
  return apiFetch<unknown>(`/v2/read/advisor-notes/backtest${suffix}`).then((raw) =>
    AdvisorNotesBacktestDataSchema.parse(raw),
  )
}
