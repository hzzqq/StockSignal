import { describe, expect, it } from 'vitest'
import {
  EARNINGS_PERIODS,
  earningsPeriodLabel,
  recentReportPeriods,
} from './earningsHunter'

/**
 * 报告期推导守卫（T-1321）。
 *
 * 此前这里写死 5 个报告期，随着时间推移越查越旧：2026 三季报披露完后下拉里没有它，
 * 用户选不到最新财报。同规则见后端 `modules/report_periods.py`，两边必须一致。
 */
describe('recentReportPeriods · 按法定披露截止日推导', () => {
  const at = (y: number, m: number, d: number) => new Date(y, m, d).getTime()

  it.each([
    [at(2026, 11, 14), '20260930'], // 三季报截止 10/31
    [at(2026, 10, 1), '20260930'],
    [at(2026, 9, 31), '20260630'],
    [at(2026, 8, 1), '20260630'],
    [at(2026, 7, 31), '20260331'],
    [at(2026, 4, 1), '20260331'],
    [at(2026, 3, 30), '20250930'], // 年报 4/30 才截止，保守取上年三季报
    [at(2026, 0, 5), '20250930'],
    [at(2027, 0, 2), '20260930'], // 跨年不跳期：1 月仍看上年三季报
  ])('%i → %s', (nowMs, expected) => {
    expect(recentReportPeriods(1, nowMs)).toEqual([expected])
  })

  it('最近 5 期为季末且新→旧降序（2026-12-14）', () => {
    expect(recentReportPeriods(5, at(2026, 11, 14))).toEqual([
      '20260930',
      '20260630',
      '20260331',
      '20251231',
      '20250930',
    ])
  })

  it('默认下拉列表取最近 5 期、无重复、全为季末', () => {
    expect(EARNINGS_PERIODS).toHaveLength(5)
    expect(new Set(EARNINGS_PERIODS).size).toBe(5)
    expect(EARNINGS_PERIODS.every((p) => ['0331', '0630', '0930', '1231'].includes(p.slice(4)))).toBe(
      true,
    )
  })

  it('导出的下拉列表必须等于按当天推导的最近 5 期（改回写死在此变红）', () => {
    expect(EARNINGS_PERIODS).toEqual(recentReportPeriods(5))
  })
})

describe('earningsPeriodLabel', () => {
  it('季末转中文标签', () => {
    expect(earningsPeriodLabel('20260930')).toBe('2026 三季报')
    expect(earningsPeriodLabel('20251231')).toBe('2025 年报')
    expect(earningsPeriodLabel('20260331')).toBe('2026 一季报')
    expect(earningsPeriodLabel('20260630')).toBe('2026 中报')
  })

  it('形状不符时原样返回（不编造标签）', () => {
    expect(earningsPeriodLabel('2026年报')).toBe('2026年报')
  })
})
