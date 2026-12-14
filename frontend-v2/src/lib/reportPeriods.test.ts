import { describe, expect, it } from 'vitest'
import { latestAnnualReportLabel, recentAnnualReportLabels } from './reportPeriods'

/**
 * 年报窗口推导（T-1328）：与后端 `modules/report_periods.latest_annual_report_label` 同规则。
 *
 * 缺陷背景：财报日历此前写死 `['2026年报','2025年报',...]` 且默认 `'2025年报'`，
 * 跨年后默认打开的是旧一年度的日历；而后端缺省期早已按当前窗口推导，被前端显式传参覆盖。
 */
describe('latestAnnualReportLabel', () => {
  const at = (y: number, m: number, d: number) => new Date(y, m, d).getTime()

  it.each([
    [at(2026, 11, 14), '2026年报'], // 12 月：次年 1–4 月披露的 2026 年报
    [at(2027, 2, 15), '2026年报'], // 3 月仍在 2026 年报披露窗口
    [at(2027, 3, 30), '2026年报'], // 4 月最后一天
    [at(2027, 4, 1), '2027年报'], // 5 月起进入 2027 年报预约期
    [at(2026, 0, 5), '2025年报'],
  ])('%i → %s', (nowMs, expected) => {
    expect(latestAnnualReportLabel(nowMs)).toBe(expected)
  })
})

describe('recentAnnualReportLabels', () => {
  it('新 → 旧连续 n 年', () => {
    const now = new Date(2026, 11, 14).getTime()
    expect(recentAnnualReportLabels(4, now)).toEqual(['2026年报', '2025年报', '2024年报', '2023年报'])
  })

  it('n=0 返回空数组，不报错', () => {
    expect(recentAnnualReportLabels(0)).toEqual([])
  })
})
