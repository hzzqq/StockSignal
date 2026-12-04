import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import * as api from '@/api/batchB'
import type { BreadthDivergenceParams } from '@/api/batchB'
import type { BreadthDivergence } from '@/api/schemas/breadthDivergence'
import type { TemperatureBacktest } from '@/api/schemas/temperatureBacktest'

/**
 * 市场广度分化 / 温度回测读层。
 * P2-7：原 queriesBatchB 按领域拆分；queryKey 前缀改为领域名，不再用批次号。
 */

export const BREADTH_KEYS = {
  breadthDivergence: ['breadth-divergence'] as const,
  temperatureBacktest: ['temperature-backtest'] as const,
}

export function useBreadthDivergence(
  params?: BreadthDivergenceParams,
): UseQueryResult<BreadthDivergence> {
  return useQuery({
    queryKey: params ? [...BREADTH_KEYS.breadthDivergence, params] : BREADTH_KEYS.breadthDivergence,
    queryFn: () => api.getBreadthDivergence(params),
  })
}

export function useTemperatureBacktest(
  params?: { window_days?: number },
): UseQueryResult<TemperatureBacktest> {
  const windowDays = params?.window_days
  return useQuery({
    queryKey:
      windowDays === undefined
        ? BREADTH_KEYS.temperatureBacktest
        : [...BREADTH_KEYS.temperatureBacktest, windowDays],
    queryFn: () => api.getTemperatureBacktest(params),
  })
}
