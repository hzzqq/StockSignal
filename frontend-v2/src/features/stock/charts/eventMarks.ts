import type { Theme } from '@/lib/theme'
import { levelColor } from '@/lib/eventLevels'
import type { KlineBar } from './klineMath'

/**
 * K 线事件标注映射（v1 `modules/visualizer_kline.py` 事件标注同口径）。
 *
 * 规则：
 *  - 只标注「基本面/情感」明确为正面或负面的事件；中性事件不画（避免噪音）；
 *  - 事件日期落不到 K 线（非交易日）时，映射到**之前最近一根** K 线；
 *  - 早于全部 K 线的事件跳过；
 *  - 颜色取事件档位色单一真理源 `@/lib/eventLevels`，不借涨跌色，避免语义漂移。
 */

export interface KlineEventInput {
  date?: string | null
  title?: string
  sentiment?: string
  level?: string
  is_major?: boolean
}

export interface KlineEventMark {
  /** 映射到的 K 线索引（bars 升序）。 */
  barIndex: number
  /** 实际标注的 K 线日期（非事件原始日期）。 */
  date: string
  title: string
  kind: 'bull' | 'bear'
  color: string
  isMajor: boolean
}

const BULL_WORDS = new Set(['正面', 'positive', '利好', '看涨', 'bullish', '买入'])
const BEAR_WORDS = new Set(['负面', 'negative', '利空', '看跌', 'bearish', '卖出'])

function classify(e: KlineEventInput): 'bull' | 'bear' | null {
  const sentiment = (e.sentiment ?? '').trim().toLowerCase()
  if (BULL_WORDS.has(sentiment)) return 'bull'
  if (BEAR_WORDS.has(sentiment)) return 'bear'
  const level = e.level ?? ''
  if (level.includes('利好')) return 'bull'
  if (level.includes('利空')) return 'bear'
  return null
}

export function mapEventsToBars(
  bars: KlineBar[],
  events: KlineEventInput[] | undefined,
  theme: Theme = 'dark',
): KlineEventMark[] {
  if (!events || events.length === 0 || bars.length === 0) return []
  const out: KlineEventMark[] = []
  for (const e of events) {
    const rawDate = typeof e.date === 'string' ? e.date.slice(0, 10) : ''
    const title = typeof e.title === 'string' ? e.title.trim() : ''
    if (!/^\d{4}-\d{2}-\d{2}$/.test(rawDate) || title === '') continue
    const kind = classify(e)
    if (kind === null) continue
    let barIndex = -1
    for (let i = bars.length - 1; i >= 0; i--) {
      if (bars[i].date <= rawDate) {
        barIndex = i
        break
      }
    }
    if (barIndex < 0) continue
    out.push({
      barIndex,
      date: bars[barIndex].date,
      title,
      kind,
      color: levelColor(e.level ?? (kind === 'bull' ? '利好' : '利空'), theme),
      isMajor: e.is_major === true,
    })
  }
  return out
}
