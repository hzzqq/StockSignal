import type { Theme } from '@/lib/theme'

/**
 * 事件五档标签色 —— 单一真理源锚定 modules/event_levels.py::DIR_COLOR（T-287）。
 *
 * 语义与交易屏涨跌色（CHART.up/down）是两件事：这里是「事件好坏档位」，
 * A 股语义利好=红、利空=绿、中性=灰，且「大」档比「小」档深一档。
 * 禁止再借 CHART.up/down 渲染档位——那会随主题/涨跌语义漂移。
 * 色值逐字对齐 Python DIR_COLOR；light 主题按同色相提亮一档（深红→亮红、深绿→亮绿），
 * 保证小字号对比度；未知档位一律中性灰，不臆造。
 */
export const EVENT_LEVEL_COLORS: Readonly<Record<string, string>> = {
  大利好: '#b91c1c', 小利好: '#dc2626', 中性: '#94a3b8',
  小利空: '#16a34a', 大利空: '#15803d',
  利好: '#dc2626', 利空: '#16a34a',
}
export const EVENT_LEVEL_COLORS_LIGHT: Readonly<Record<string, string>> = {
  大利好: '#b91c1c', 小利好: '#dc2626', 中性: '#64748b',
  小利空: '#16a34a', 大利空: '#15803d',
  利好: '#dc2626', 利空: '#16a34a',
}
const NEUTRAL_COLOR = '#94a3b8'

export function levelColor(level: string, theme: Theme = 'dark'): string {
  const palette = theme === 'light' ? EVENT_LEVEL_COLORS_LIGHT : EVENT_LEVEL_COLORS
  return palette[level] ?? NEUTRAL_COLOR
}
