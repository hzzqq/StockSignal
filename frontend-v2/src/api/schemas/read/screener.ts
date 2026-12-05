import { z } from 'zod'
import { NumOrNull } from './shared'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 33 ETF 筛选器（GET /etf-screener，实时 akshare 行情）─────────
// 诚实红线：取不到就 available=false + reason，不用合成样本冒充实时行情；
// 缺失字段为 null，页面显「—」，严禁补 0。
export const EtfScreenerRowSchema = z.object({
  code: z.string(),
  name: z.string(),
  price: NumOrNull,
  change_pct: NumOrNull,
  amount_yi: NumOrNull,
  turnover_rate: NumOrNull,
})
export type EtfScreenerRow = z.infer<typeof EtfScreenerRowSchema>

export const EtfScreenerSchema = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  source: z.string().nullable().optional(),
  fetched_at: z.string().nullable().optional(),
  count: z.number(),
  rows: z.array(EtfScreenerRowSchema),
  note: z.string(),
})
export type EtfScreener = z.infer<typeof EtfScreenerSchema>

// ───────── 自然语言选股 · 语义解析（nl-screen / 81 页解析层 V2 化）─────────
// 复用 modules.nl_screen.parse_query（纯函数、确定性、不触网）。
// ⚠️ 诚实红线：只返回结构化 QuerySpec，绝不返回候选标的；未识别的词进 unparsed，
//    解析不出的字段为 null（前端显示「—」），严禁补默认值假装听懂。
export const NlFilterSchema = z
  .object({
    field: z.string(),
    op: z.string(),
    value: z.unknown().optional(),
    unit: z.string().nullable().optional(),
    raw: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type NlFilter = z.infer<typeof NlFilterSchema>

export const NlSpecSchema = z
  .object({
    boards: z.array(z.string()).optional(),
    filters: z.array(NlFilterSchema).optional(),
    sort: z.string().nullable().optional(),
    sort_dir: z.string().nullable().optional(),
    limit: z.number().nullable().optional(),
    concepts: z.array(z.string()).optional(),
    exclude_boards: z.array(z.string()).optional(),
    exclude_concepts: z.array(z.string()).optional(),
    unparsed: z.array(z.string()).optional(),
    errors: z.array(z.string()).optional(),
  })
  .catchall(z.unknown())
export type NlSpec = z.infer<typeof NlSpecSchema>

export const NlScreenSchema = z
  .object({
    status: z.string().optional(),
    query: z.string().optional(),
    spec: NlSpecSchema.nullable().optional(),
    note: z.string().optional(),
    unavailable: z.array(z.unknown()).optional(),
  })
  .catchall(z.unknown())
export type NlScreen = z.infer<typeof NlScreenSchema>

