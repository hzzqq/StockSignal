/**
 * 年报披露窗口标签（T-1328，与后端 `modules/report_periods.latest_annual_report_label` 同规则）。
 *
 * 为什么要有：财报日历的下拉与默认期此前写死 `['2026年报','2025年报',...]` + 默认
 * `'2025年报'`，跨年后页面默认打开的是旧一年度的日历（数据看着正常、其实是过期口径），
 * 而且后端缺省期早已按当前披露窗口推导（T-1321）——前端显式传值反而覆盖掉了它。
 *
 * 规则：5 月起进入本年度年报预约期；1–4 月仍是上一年度的年报披露窗口。
 * 入参用毫秒时间戳便于测试锁定时间；缺省取 `Date.now()`（日历事实，不是行情数据日）。
 */
export function latestAnnualReportLabel(nowMs: number = Date.now()): string {
  const d = new Date(nowMs)
  const y = d.getMonth() + 1 >= 5 ? d.getFullYear() : d.getFullYear() - 1
  return `${y}年报`
}

/** 最近 n 个年报标签（新 → 旧），供下拉使用。 */
export function recentAnnualReportLabels(n = 4, nowMs: number = Date.now()): string[] {
  const latest = Number(latestAnnualReportLabel(nowMs).slice(0, 4))
  return Array.from({ length: Math.max(0, n) }, (_, i) => `${latest - i}年报`)
}
