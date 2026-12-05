import { useMutation, useQuery, type UseMutationResult, type UseQueryResult } from '@tanstack/react-query'
import * as api from '@/api/read'
import { runSmartScreener } from '@/api/smartScreener'
import type {
  DecisionQa,
  ScreenerRunRequest,
  ScreenerRunResult,
  SectorList,
} from '@/api/schemas/read'

/** 32 智能选股 / 99 决策问答查询与运行钩子。 */

export function useSectorList(enabled = true): UseQueryResult<SectorList> {
  return useQuery({
    queryKey: ['read', 'sector-list'],
    queryFn: api.getSectorList,
    staleTime: 10 * 60_000,
    retry: false,
    enabled,
  })
}

export function useRunSmartScreener(): UseMutationResult<
  ScreenerRunResult,
  Error,
  ScreenerRunRequest
> {
  return useMutation({ mutationFn: runSmartScreener })
}

export function useDecisionQa(
  question: string,
  enabled = true,
): UseQueryResult<DecisionQa> {
  return useQuery({
    queryKey: ['read', 'decision-qa', question],
    queryFn: () => api.getDecisionQa(question),
    staleTime: 0,
    retry: false,
    enabled: enabled && question.trim().length > 0,
  })
}
