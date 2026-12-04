import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

/**
 * 登录页公开摘要（GET /api/v2/read/public-overview，无鉴权）—— 2026-11-17 修复
 * 登录页「资金温度/今日市场/AI 信号」全空：旧实现调 daily-snapshot（需鉴权），
 * 未登录永远拿不到。本端点只透传展示必需的脱敏字段；数据缺失字段为 null，
 * 页面诚实显示「—」，不编造。Zod 宽松 nullable/optional 是设计内（缺失=降级路径）。
 */
export const PublicOverviewSchema = z.object({
  date: z.string().nullish(),
  as_of: z.string().nullish(),
  cycle: z.string().nullish(),
  temperature: z.number().nullish(),
  indicators: z
    .object({
      up_count: z.number().nullish(),
      down_count: z.number().nullish(),
      limit_up: z.number().nullish(),
      limit_down: z.number().nullish(),
      red_ratio: z.number().nullish(),
      median_chg: z.number().nullish(),
    })
    .optional(),
  event_factor: z
    .object({
      long_count: z.number().nullish(),
      adj: z.number().nullish(),
      as_of: z.string().nullish(),
    })
    .optional(),
})
export type PublicOverview = z.infer<typeof PublicOverviewSchema>

/**
 * 登录页上证指数当日分时（GET /api/v2/read/public-index-intraday，无鉴权，脱敏只读）。
 * 2026-11-21 老板需求：分时图。rows 只含 time/close 两个脱敏字段；prev_close 为
 * 上一交易日收盘 bar 的 close（真实历史数据）；取不到 -> date=null、rows=[]（诚实空态）。
 */
export const PublicIndexIntradaySchema = z.object({
  code: z.string(),
  name: z.string().nullish(),
  date: z.string().nullish(),
  prev_close: z.number().nullish(),
  rows: z.array(z.object({ time: z.string(), close: z.number() })),
})
export type PublicIndexIntraday = z.infer<typeof PublicIndexIntradaySchema>

/**
 * 登录页「今日推荐」公开摘要（GET /api/v2/read/public-picks，无鉴权，脱敏只读）。
 * stocks = P1 量化信号 top_long 前 5（名称水合未命中 -> null，显示「—」）；
 * sectors = 行业资金流净额前 3；都带 disclaimer，不构成投资建议。
 */
export const PublicPicksSchema = z.object({
  stocks: z.array(
    z.object({
      code: z.string(),
      name: z.string().nullable(),
      pred: z.number().nullable(),
    }),
  ),
  stocks_as_of: z.string().nullish(),
  sectors: z.array(
    z.object({
      industry: z.string(),
      chg_pct: z.number().nullish(),
      net: z.string().nullish(),
    }),
  ),
  disclaimer: z.string().nullish(),
})
export type PublicPicks = z.infer<typeof PublicPicksSchema>

