import { apiFetch } from './client'
import { apiMutate } from './write'
import { TaskSubmitResultSchema } from './schemas/chat'
import {
  QuantAgentTaskSchema,
  QuantResearchSubmitSchema,
  type QuantAgentTask,
  type QuantResearchSubmit,
} from './schemas/read'

/**
 * 25 QuantAgent 投研任务通道。
 * 提交/取消走统一写层；轮询为只读 GET，严格按 schema 解析，失败即抛错。
 */

export async function submitQuantResearch(
  input: QuantResearchSubmit,
): Promise<string> {
  const body = QuantResearchSubmitSchema.parse(input)
  const parsed = await apiMutate(
    '/tasks/',
    'POST',
    { type: 'quant_research', payload: body },
    TaskSubmitResultSchema,
  )
  return parsed.task_id
}

export async function getQuantTask(taskId: string): Promise<QuantAgentTask> {
  const data = await apiFetch<unknown>(`/tasks/${encodeURIComponent(taskId)}`)
  return QuantAgentTaskSchema.parse(data)
}

export async function cancelQuantTask(taskId: string): Promise<void> {
  await apiMutate(`/tasks/${encodeURIComponent(taskId)}`, 'DELETE', undefined, null)
}
