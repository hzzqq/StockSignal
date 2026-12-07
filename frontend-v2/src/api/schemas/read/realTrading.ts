import { z } from 'zod'

/**
 * 43 实盘交易 / 44 智能条件单（2026-12-06 老板明确授权接入 v2）。
 *
 * 安全红线由后端强制：RealAccount.live_mode 默认 False；broker_type=sim 时后端拒绝
 * 开启实盘；下单统一经 execute_order（交易时段/单笔上限/当日亏损停手风控）；
 * 所有订单写 real_orders 流水。前端只做表单与展示，另加 live 下单二次确认。
 */

export const RealBrokerConfigSchema = z.record(z.string(), z.unknown())

export const RealAccountSchema = z
  .object({
    id: z.number(),
    user_id: z.number(),
    broker_type: z.string(),
    broker_config: RealBrokerConfigSchema,
    live_mode: z.boolean(),
    cash: z.number(),
    total_assets: z.number(),
    max_order_amount: z.number(),
    daily_loss_limit: z.number(),
    risk_paused_date: z.string().nullable().optional(),
    created_at: z.string().nullable().optional(),
    updated_at: z.string().nullable().optional(),
  })
  .passthrough()
export type RealAccount = z.infer<typeof RealAccountSchema>

export const BrokerHealthSchema = z
  .object({ ok: z.boolean(), message: z.string() })
  .passthrough()
export type BrokerHealth = z.infer<typeof BrokerHealthSchema>

export const RealPositionSchema = z
  .object({
    id: z.number(),
    stock_code: z.string(),
    stock_name: z.string(),
    quantity: z.number(),
    available: z.number(),
    avg_cost: z.number(),
    last_price: z.number().nullable(),
    market_value: z.number().nullable(),
    pnl: z.number().nullable(),
    pnl_pct: z.number().nullable(),
    updated_at: z.string().nullable().optional(),
  })
  .passthrough()
export type RealPosition = z.infer<typeof RealPositionSchema>

export const RealOrderSchema = z
  .object({
    id: z.number(),
    stock_code: z.string(),
    stock_name: z.string(),
    side: z.string(),
    price: z.number(),
    quantity: z.number(),
    amount: z.number(),
    status: z.string(),
    mode: z.string(),
    source: z.string(),
    cond_order_id: z.number().nullable().optional(),
    broker_order_id: z.string().nullable().optional(),
    filled_qty: z.number().optional(),
    filled_amount: z.number().optional(),
    broker_status: z.string().nullable().optional(),
    synced_at: z.string().nullable().optional(),
    message: z.string().nullable().optional(),
    created_at: z.string().nullable().optional(),
  })
  .passthrough()
export type RealOrder = z.infer<typeof RealOrderSchema>

export const CondOrderSchema = z
  .object({
    id: z.number(),
    stock_code: z.string(),
    stock_name: z.string(),
    trigger_type: z.string(),
    trigger_params: z.record(z.string(), z.unknown()),
    action: z.string(),
    quantity: z.number(),
    status: z.string(),
    active: z.boolean(),
    expire_date: z.string().nullable().optional(),
    triggered_at: z.string().nullable().optional(),
    triggered_info: z.string().nullable().optional(),
    last_checked_at: z.string().nullable().optional(),
    created_at: z.string().nullable().optional(),
  })
  .passthrough()
export type CondOrder = z.infer<typeof CondOrderSchema>

export const CondOrderListSchema = z.array(CondOrderSchema)
export const RealPositionListSchema = z.array(RealPositionSchema)
export const RealOrderListSchema = z.array(RealOrderSchema)

export const ScanStatsSchema = z
  .object({
    checked: z.number(),
    triggered: z.number(),
    filled: z.number(),
    failed: z.number(),
    expired: z.number(),
  })
  .passthrough()
export type ScanStats = z.infer<typeof ScanStatsSchema>

export const BrokerSyncStatsSchema = z
  .object({
    ok: z.boolean().optional(),
    available: z.boolean().optional(),
    busy: z.boolean().optional(),
    synced: z.number(),
    matched: z.number(),
    unmatched: z.number(),
    booked_qty: z.number(),
    message: z.string().optional(),
  })
  .passthrough()
export type BrokerSyncStats = z.infer<typeof BrokerSyncStatsSchema>
