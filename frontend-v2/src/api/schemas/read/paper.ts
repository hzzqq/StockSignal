import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 模拟交易账本（paper_<user>.json）─────────
export const PaperPositionSchema = z.object({
  name: z.string().optional(),
  qty: z.number().optional(),
  avg_cost: z.number().optional(),
})
export type PaperPosition = z.infer<typeof PaperPositionSchema>

export const PaperTradeRowSchema = z.object({
  // parity C：新写入的模拟成交带服务端 id；历史账本记录无 id，故为可选（不伪造）。
  id: z.number().int().optional(),
  time: z.string().optional(),
  code: z.string().optional(),
  name: z.string().optional(),
  side: z.string().optional(),
  price: z.number().optional(),
  qty: z.number().optional(),
  amount: z.number().optional(),
})
export type PaperTradeRow = z.infer<typeof PaperTradeRowSchema>

export const PaperTradeSchema = z.object({
  init_cash: z.number().optional(),
  cash: z.number().optional(),
  positions: z.record(z.string(), PaperPositionSchema).optional(),
  trades: z.array(PaperTradeRowSchema).optional(),
  equity: z.array(z.array(z.unknown())).optional(),
})
export type PaperTrade = z.infer<typeof PaperTradeSchema>

