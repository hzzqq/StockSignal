import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// 持仓中心（45）：本地模拟持仓 + FIFO 盈亏 + 收益归因 + 尽力而为净值曲线。
export const PortfolioPositionSchema = z.object({
  ticker: z.string(),
  name: z.string().optional(),
  buy_date: z.string().optional(),
  buy_price: z.number().nullable().optional(),
  shares: z.number().nullable().optional(),
  remaining_shares: z.number().nullable().optional(),
  cost: z.number().nullable().optional(),
  current_price: z.number().nullable().optional(),
  market_value: z.number().nullable().optional(),
  realized_pnl: z.number().nullable().optional(),
  pnl: z.number().nullable().optional(),
  pnl_pct: z.number().nullable().optional(),
})
export type PortfolioPosition = z.infer<typeof PortfolioPositionSchema>

export const PortfolioAttributionSchema = z.object({
  ticker: z.string(),
  name: z.string().optional(),
  pnl: z.number().nullable().optional(),
  pnl_pct: z.number().nullable().optional(),
  contribution: z.number().nullable().optional(),
})
export type PortfolioAttribution = z.infer<typeof PortfolioAttributionSchema>

export const PortfolioWeightSchema = z.object({
  ticker: z.string(),
  name: z.string().optional(),
  weight_pct: z.number().nullable().optional(),
})
export type PortfolioWeight = z.infer<typeof PortfolioWeightSchema>

export const PortfolioCurvePointSchema = z.object({
  date: z.string(),
  portfolio: z.number().nullable().optional(),
  benchmark: z.number().nullable().optional(),
})
export type PortfolioCurvePoint = z.infer<typeof PortfolioCurvePointSchema>

export const PortfolioSchema = z
  .object({
    summary: z
      .object({
        total_cost: z.number().nullable().optional(),
        total_market_value: z.number().nullable().optional(),
        total_pnl: z.number().nullable().optional(),
        total_pnl_pct: z.number().nullable().optional(),
        position_count: z.number().nullable().optional(),
      })
      .catchall(z.unknown())
      .optional(),
    positions: z.array(PortfolioPositionSchema).optional(),
    attribution: z.array(PortfolioAttributionSchema).optional(),
    weights: z.array(PortfolioWeightSchema).optional(),
    curve: z.array(PortfolioCurvePointSchema).optional(),
    curve_available: z.boolean().optional(),
    date: z.string().nullable().optional(),
    note: z.string().optional(),
    unavailable: z.array(z.unknown()).optional(),
  })
  .catchall(z.unknown())
export type Portfolio = z.infer<typeof PortfolioSchema>

// ───────── 仓位落地（position-allocation / 98 页 V2 化）─────────
// 复用 modules.position_allocator.build_allocation：市场仓位×评分源→个股目标权重（纯建议层）。
// 诚实红线：status=unavailable 时前端判空；meta 内 market/source 溯源；score 可空（缺失剔除）；
// 所有数值可空，严禁 ?? 0 兜底。
export const PositionAllocationMetaSchema = z
  .object({
    mode: z.string().nullable().optional(),
    degraded: z.boolean().nullable().optional(),
    cap_pct: z.number().nullable().optional(),
    target_pct: z.number().nullable().optional(),
    sum_pct: z.number().nullable().optional(),
    n_alloc: z.number().nullable().optional(),
    n_excluded: z.number().nullable().optional(),
    capped: z.array(z.string()).optional(),
    overflow_pct: z.number().nullable().optional(),
    market: z.record(z.string(), z.unknown()).nullable().optional(),
    source: z.record(z.string(), z.unknown()).nullable().optional(),
  })
  .catchall(z.unknown())
export type PositionAllocationMeta = z.infer<typeof PositionAllocationMetaSchema>

export const PositionAllocationItemSchema = z.object({
  code: z.string(),
  name: z.string().optional(),
  score: z.number().nullable().optional(),
  weight: z.number().nullable().optional(),
  pct: z.number().nullable().optional(),
})
export type PositionAllocationItem = z.infer<typeof PositionAllocationItemSchema>

export const PositionAllocationSchema = z
  .object({
    status: z.string().optional(),
    source: z.string().optional(),
    meta: PositionAllocationMetaSchema.nullable().optional(),
    allocations: z.array(PositionAllocationItemSchema).optional(),
    excluded: z
      .array(
        z.object({
          code: z.string(),
          name: z.string().optional(),
          reason: z.string().optional(),
        }),
      )
      .optional(),
    note: z.string().optional(),
    unavailable: z.array(z.unknown()).optional(),
  })
  .catchall(z.unknown())
export type PositionAllocation = z.infer<typeof PositionAllocationSchema>

