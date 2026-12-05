import { z } from 'zod'
import { TaskLogSchema, TaskStatusSchema } from '@/api/schemas/chat'

/** 25 QuantAgent 投研（GET /read/quantagent-flow + 后台任务通道）。 */

export const QuantAgentStepSchema = z.object({
  key: z.string(),
  icon: z.string(),
  name: z.string(),
  cls: z.string(),
})
export type QuantAgentStep = z.infer<typeof QuantAgentStepSchema>

export const QuantAgentDebateStepSchema = z.object({
  key: z.string(),
  icon: z.string(),
  name: z.string(),
})
export type QuantAgentDebateStep = z.infer<typeof QuantAgentDebateStepSchema>

export const QuantAgentFlowSchema = z.object({
  agents: z.array(QuantAgentStepSchema),
  debate: z.array(QuantAgentDebateStepSchema),
})
export type QuantAgentFlow = z.infer<typeof QuantAgentFlowSchema>

/** GET /api/tasks/<id> 的任务态；result 为 ResearchState.to_dict()（结构由页面按字段渲染）。 */
export const QuantAgentTaskSchema = z.object({
  task_id: z.string(),
  task_type: z.string(),
  status: TaskStatusSchema,
  progress: z.number().optional(),
  stage: z.string().optional(),
  logs: z.array(TaskLogSchema).optional(),
  result: z.unknown().nullable().optional(),
  error: z.string().nullable().optional(),
  created_at: z.number().optional(),
  updated_at: z.number().optional(),
})
export type QuantAgentTask = z.infer<typeof QuantAgentTaskSchema>

/** 发起投研的入参（对齐 backend/tasks/worker.py:_handle_quant_research）。 */
export const QuantResearchSubmitSchema = z.object({
  ticker: z.string().regex(/^\d{6}$/, '请输入 6 位数字 A股代码'),
  use_browser: z.boolean().default(true),
  use_rag: z.boolean().default(true),
  engine: z.enum(['auto', 'crewai', 'langgraph', 'simple']).default('auto'),
  force_human_review: z.boolean().default(false),
  human_approval_enabled: z.boolean().default(false),
})
export type QuantResearchSubmit = z.infer<typeof QuantResearchSubmitSchema>
