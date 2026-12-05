import { useMutation, useQuery, type UseMutationResult, type UseQueryResult } from '@tanstack/react-query'
import * as api from '@/api/quantagent'
import type { QuantAgentTask, QuantResearchSubmit } from '@/api/schemas/read'

/** 25 QuantAgent 投研任务钩子：提交 / 轮询 / 取消（轮询按任务态自动停）。 */

export function useSubmitQuantResearch(): UseMutationResult<string, Error, QuantResearchSubmit> {
  return useMutation({ mutationFn: api.submitQuantResearch })
}

export function useCancelQuantTask(): UseMutationResult<void, Error, string> {
  return useMutation({ mutationFn: api.cancelQuantTask })
}

export function useQuantTask(taskId: string | null): UseQueryResult<QuantAgentTask> {
  return useQuery({
    queryKey: ['task', 'quantagent', taskId],
    queryFn: () => api.getQuantTask(taskId as string),
    enabled: Boolean(taskId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status === 'pending' || status === 'running' ? 2500 : false
    },
    retry: false,
  })
}
