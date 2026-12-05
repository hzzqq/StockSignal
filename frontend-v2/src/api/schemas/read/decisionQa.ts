import { z } from 'zod'

/** 99 决策问答（GET /read/decision-qa?q=，本地引擎、只引用归档数据）。 */

export const DecisionQaSchema = z.object({
  status: z.string(),
  intent: z.string().optional(),
  answer: z.string().optional(),
  reason: z.string().optional(),
  sources: z.array(z.string()).optional(),
  data: z.unknown().optional(),
})
export type DecisionQa = z.infer<typeof DecisionQaSchema>
