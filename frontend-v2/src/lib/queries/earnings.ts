import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { getEarningsHunter } from '@/api/earningsHunter'
import type { EarningsHunter, EarningsHunterParams } from '@/api/schemas/earningsHunter'

const FIVE_MIN = 5 * 60 * 1000

/**
 * 77 财报猎手 · 业绩预告信号扫描（P2-7：原 queriesBatchD 按领域拆分）。
 * 后端 best-effort 取东财业绩预告（30 分钟缓存）；available=false 属业务降级非接口错误，
 * 由组件按 reason 原文透出。
 */
export function useEarningsHunter(
  params: EarningsHunterParams,
  enabled: boolean,
): UseQueryResult<EarningsHunter> {
  return useQuery({
    queryKey: ['read', 'earnings-hunter', params.period, params.min_pct ?? null, params.signals ?? null],
    queryFn: () => getEarningsHunter(params),
    enabled,
    staleTime: FIVE_MIN,
  })
}
