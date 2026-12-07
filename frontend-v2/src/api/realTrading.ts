import { apiFetch } from './client'
import { apiMutate } from './write'
import {
  BrokerHealthSchema,
  BrokerSyncStatsSchema,
  CondOrderListSchema,
  CondOrderSchema,
  RealAccountSchema,
  RealOrderListSchema,
  RealOrderSchema,
  RealPositionListSchema,
  ScanStatsSchema,
  type BrokerHealth,
  type BrokerSyncStats,
  type CondOrder,
  type RealAccount,
  type RealOrder,
  type RealPosition,
  type ScanStats,
} from './schemas/read'

/**
 * 43 实盘交易 / 44 智能条件单 API（2026-12-06 老板明确授权接入 v2）。
 *
 * 所有写请求经统一写层 apiMutate（Bearer + 401 单飞刷新 + 信封解包 + Zod 严格解析）。
 * 安全边界仍在后端：live_mode 默认 False、sim 不得开 live、下单经风控并写 order 流水。
 */

// ── 43 账户 / 持仓 / 订单 ──
export function getRealAccount(): Promise<RealAccount> {
  return apiFetch<unknown>('/trade/account').then((d) => RealAccountSchema.parse(d))
}

export interface RealAccountUpdate {
  broker_type?: string
  broker_config?: Record<string, unknown> | null
  live_mode?: boolean
  max_order_amount?: number
  daily_loss_limit?: number
  clear_risk_pause?: boolean
}

export function saveRealAccount(body: RealAccountUpdate): Promise<RealAccount> {
  return apiMutate('/trade/account', 'PUT', body, RealAccountSchema)
}

export function checkBrokerHealth(): Promise<BrokerHealth> {
  return apiMutate('/trade/account/health', 'POST', undefined, BrokerHealthSchema)
}

export function getRealPositions(): Promise<RealPosition[]> {
  return apiFetch<unknown>('/trade/positions').then((d) => RealPositionListSchema.parse(d))
}

export function getRealOrders(): Promise<RealOrder[]> {
  return apiFetch<unknown>('/trade/orders').then((d) => RealOrderListSchema.parse(d))
}

export interface RealOrderRequest {
  stock_code: string
  stock_name?: string
  side: 'buy' | 'sell'
  quantity: number
  price?: number | null
}

export function placeRealOrder(body: RealOrderRequest): Promise<RealOrder> {
  return apiMutate('/trade/orders', 'POST', body, RealOrderSchema)
}

/** 手动同步券商委托回报（仅 live 账户；券商不可用时后端如实返回错误）。 */
export function syncRealOrders(): Promise<BrokerSyncStats> {
  return apiMutate('/trade/orders/sync', 'POST', undefined, BrokerSyncStatsSchema)
}

// ── 44 智能条件单 ──
export function listCondOrders(): Promise<CondOrder[]> {
  return apiFetch<unknown>('/cond-orders').then((d) => CondOrderListSchema.parse(d))
}

export interface CondOrderCreate {
  stock_code: string
  stock_name?: string
  trigger_type: 'margin_stock' | 'margin_market' | 'ma5_break_up' | 'ma5_break_down'
  action: 'buy' | 'sell'
  trigger_params: Record<string, number>
  quantity: number
  expire_date?: string | null
}

export function createCondOrder(body: CondOrderCreate): Promise<CondOrder> {
  return apiMutate('/cond-orders', 'POST', body, CondOrderSchema)
}

export function toggleCondOrder(id: number, active: boolean): Promise<CondOrder> {
  return apiMutate(`/cond-orders/${id}`, 'PUT', { active }, CondOrderSchema)
}

export function deleteCondOrder(id: number): Promise<unknown> {
  return apiMutate(`/cond-orders/${id}`, 'DELETE', undefined, null)
}

export function scanCondOrders(): Promise<ScanStats> {
  return apiMutate('/cond-orders/scan', 'POST', undefined, ScanStatsSchema)
}
