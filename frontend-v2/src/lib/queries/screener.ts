import { useWriteMutation } from '@/lib/mutations'
import {
  NlExecuteResultSchema,
  type NlExecuteInput,
  type NlExecuteResult,
} from '@/api/schemas/nlExecute'

/**
 * 自然语言选股执行（P2-7：原 queriesBatchD 按领域拆分）。
 * POST 走统一写层；无缓存失效（一次性执行结果）。
 * available=false 属业务降级（候选池取不到 / 全未理解），由 UI 按 reason 原文透出。
 */
export function useNlScreenExecute() {
  return useWriteMutation<NlExecuteInput, NlExecuteResult>({
    path: '/v2/nl-screen/execute',
    method: 'POST',
    body: (vars) => ({ query: vars.query, scope: vars.scope, custom_codes: vars.custom_codes }),
    schema: NlExecuteResultSchema,
    invalidateKeys: [],
  })
}
