import { z } from 'zod'

/** 17 市场魔方（GET /read/market-cube?tab=global|korea|metals|ai）。 */

export const MarketCubeCardSchema = z.object({
  label: z.string(),
  value: z.string(),
  delta: z.string(),
  delta_dir: z.enum(['up', 'down', 'flat']),
  meta: z.string(),
  status: z.enum(['ok', 'unavailable']),
  tone: z.enum(['up', 'down']).nullable().optional(),
})
export type MarketCubeCard = z.infer<typeof MarketCubeCardSchema>

export const MarketCubeSectionSchema = z.object({
  title: z.string(),
  cards: z.array(MarketCubeCardSchema),
})
export type MarketCubeSection = z.infer<typeof MarketCubeSectionSchema>

export const MarketCubeSchema = z.object({
  tab: z.string(),
  available: z.boolean(),
  reason: z.string().nullable().optional(),
  updated_at: z.string(),
  sections: z.array(MarketCubeSectionSchema),
  note: z.string(),
})
export type MarketCube = z.infer<typeof MarketCubeSchema>

export const MARKET_CUBE_TABS = ['global', 'korea', 'metals', 'ai'] as const
export type MarketCubeTab = (typeof MARKET_CUBE_TABS)[number]
