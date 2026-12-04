import { z } from 'zod'

/** 离线广度统计共用基元（P2-6：从 read.ts 抽出）。 */

// ───────── 离线广度统计分析（65/67/68/69 页 v2 等价数据源）─────────
// 后端逐段独立降级：任一模块异常/数据不足只让该段 available=false + reason，
// 其余段照常返回。前端按段显「暂无」，绝不整包吞成空数据。
export const NumOrNull = z.number().nullable()
export const AnalyticsSectionBase = z.object({
  available: z.boolean(),
  reason: z.string().nullable().optional(),
}).catchall(z.unknown())


