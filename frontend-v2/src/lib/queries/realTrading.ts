import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from '@tanstack/react-query'
import * as api from '@/api/realTrading'
import type {
  BrokerHealth,
  BrokerSyncStats,
  CondOrder,
  RealAccount,
  RealOrder,
  RealPosition,
  ScanStats,
} from '@/api/schemas/read'
import type { CondOrderCreate, RealAccountUpdate, RealOrderRequest } from '@/api/realTrading'

/** 43 实盘交易 / 44 智能条件单查询与写层（2026-12-06 老板授权接入 v2）。 */

const ACCOUNT = ['real', 'account'] as const
const POSITIONS = ['real', 'positions'] as const
const ORDERS = ['real', 'orders'] as const
const COND = ['real', 'cond-orders'] as const

export function useRealAccount(): UseQueryResult<RealAccount> {
  return useQuery({ queryKey: ACCOUNT, queryFn: api.getRealAccount, staleTime: 0, retry: false })
}

export function useRealPositions(): UseQueryResult<RealPosition[]> {
  return useQuery({ queryKey: POSITIONS, queryFn: api.getRealPositions, staleTime: 0, retry: false })
}

export function useRealOrders(): UseQueryResult<RealOrder[]> {
  return useQuery({ queryKey: ORDERS, queryFn: api.getRealOrders, staleTime: 0, retry: false })
}

export function useCondOrders(): UseQueryResult<CondOrder[]> {
  return useQuery({ queryKey: COND, queryFn: api.listCondOrders, staleTime: 0, retry: false })
}

export function useSaveRealAccount(): UseMutationResult<RealAccount, Error, RealAccountUpdate> {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.saveRealAccount,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: [...ACCOUNT] })
    },
  })
}

export function useBrokerHealth(): UseMutationResult<BrokerHealth, Error, void> {
  return useMutation({ mutationFn: api.checkBrokerHealth })
}

export function usePlaceRealOrder(): UseMutationResult<RealOrder, Error, RealOrderRequest> {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.placeRealOrder,
    onSuccess: () => {
      for (const k of [ACCOUNT, POSITIONS, ORDERS]) {
        void qc.invalidateQueries({ queryKey: [...k] })
      }
    },
  })
}

/** 同步券商委托回报：成交/撤单回写后刷新持仓与订单。 */
export function useSyncRealOrders(): UseMutationResult<BrokerSyncStats, Error, void> {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.syncRealOrders,
    onSuccess: () => {
      for (const k of [ACCOUNT, POSITIONS, ORDERS]) {
        void qc.invalidateQueries({ queryKey: [...k] })
      }
    },
  })
}

export function useCreateCondOrder(): UseMutationResult<CondOrder, Error, CondOrderCreate> {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.createCondOrder,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: [...COND] })
    },
  })
}

export function useToggleCondOrder(): UseMutationResult<
  CondOrder,
  Error,
  { id: number; active: boolean }
> {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, active }: { id: number; active: boolean }) =>
      api.toggleCondOrder(id, active),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: [...COND] })
    },
  })
}

export function useDeleteCondOrder(): UseMutationResult<unknown, Error, number> {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.deleteCondOrder,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: [...COND] })
    },
  })
}

export function useScanCondOrders(): UseMutationResult<ScanStats, Error, void> {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.scanCondOrders,
    onSuccess: () => {
      for (const k of [COND, ACCOUNT, POSITIONS, ORDERS]) {
        void qc.invalidateQueries({ queryKey: [...k] })
      }
    },
  })
}
