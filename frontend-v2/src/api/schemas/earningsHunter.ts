import { z } from 'zod'

/**
 * 77 财报猎手 · 业绩预告信号扫描（parity D）。
 * 后端 GET /api/v2/read/earnings-hunter 封装 modules.financial_hunter.scan
 * + modules.fundflow.get_earnings_forecast（东财业绩预告，best-effort，30 分钟缓存）。
 *
 * 诚实红线：available=false 时 rows 为空数组且 reason 原文透出（未到披露期 / 接口异常），
 * 绝不伪造预告行、绝不补 0；NaN 已由后端转为 null。
 */
/**
 * 报告期按「法定披露截止日」推导，与后端 `modules/report_periods.py` 同规则。
 *
 * T-1321：此前这里写死 5 个报告期，2026 三季报（20260930）披露完后下拉里根本没有它，
 * 用户选不到最新财报；而且每过一年就要人改一次，漏改即功能缺失。
 * 现在按当前日期算——1/1–4/30 取上年三季报，5/1–8/31 取本年一季报，
 * 9/1–10/31 取本年中报，11/1 起取本年三季报（只取「截止日已过」的期，保守不超前）。
 */
const QUARTER_ENDS = ['0331', '0630', '0930', '1231'] as const

/**
 * 最近一个「法定披露截止日已过」的报告期。
 *
 * 入参用毫秒时间戳（测试可锁定时间）；缺省取 `Date.now()`。这里用的是日历事实
 * （报告期落在哪一天），不是行情/笔记的「数据日」，所以不构成「机器今天冒充数据日」；
 * 仍坚持零参 `new Date()` 在全仓为零，不留绕过口子。
 */
function latestDisclosedPeriod(nowMs: number = Date.now()): string {
  const now = new Date(nowMs)
  const y = now.getFullYear()
  const md = (now.getMonth() + 1) * 100 + now.getDate()
  if (md >= 1101) return `${y}0930`
  if (md >= 901) return `${y}0630`
  if (md >= 501) return `${y}0331`
  return `${y - 1}0930`
}

function prevPeriod(p: string): string {
  const y = Number(p.slice(0, 4))
  const i = QUARTER_ENDS.indexOf(p.slice(4) as (typeof QUARTER_ENDS)[number])
  return i <= 0 ? `${y - 1}1231` : `${y}${QUARTER_ENDS[i - 1]}`
}

/** 最近 n 个报告期（新 → 旧）。 */
export function recentReportPeriods(n = 5, nowMs: number = Date.now()): string[] {
  const out: string[] = []
  let cur = latestDisclosedPeriod(nowMs)
  for (let k = 0; k < n; k += 1) {
    out.push(cur)
    cur = prevPeriod(cur)
  }
  return out
}

export const EARNINGS_PERIODS: readonly string[] = recentReportPeriods(5)

export type EarningsPeriod = string

/** 报告期中文标签（20260930 → 2026 三季报）；形状不符原样返回。 */
export function earningsPeriodLabel(period: string): string {
  const name: Record<string, string> = {
    '0331': '一季报',
    '0630': '中报',
    '0930': '三季报',
    '1231': '年报',
  }
  const tag = name[period.slice(4)]
  return tag ? `${period.slice(0, 4)} ${tag}` : period
}

/** 兼容旧调用点：按当前可选期间生成标签映射。 */
export const EARNINGS_PERIOD_LABELS: Record<string, string> = Object.fromEntries(
  EARNINGS_PERIODS.map((p) => [p, earningsPeriodLabel(p)]),
)

/** v1 77 页同款五档信号级别（modules.financial_hunter.SIGNAL_ORDER）。 */
export const EARNINGS_SIGNAL_ORDER = ['利好', '偏多', '中性', '偏空', '利空'] as const

export type EarningsSignal = (typeof EARNINGS_SIGNAL_ORDER)[number]

/** 预告行：列名来自东财原始响应（中文动态列），值已 null 安全化。 */
export const EarningsHunterRowSchema = z.record(z.string(), z.unknown())

export const EarningsHunterSchema = z.object({
  available: z.boolean(),
  rows: z.array(EarningsHunterRowSchema).default([]),
  n_total: z.number().int().nonnegative().nullable().default(null),
  n_scanned: z.number().int().nonnegative().nullable().default(null),
  signal_counts: z.record(z.string(), z.number().int().nonnegative()).default({}),
  reason: z.string().nullable().default(null),
})

export type EarningsHunterRow = z.infer<typeof EarningsHunterRowSchema>
export type EarningsHunter = z.infer<typeof EarningsHunterSchema>

export interface EarningsHunterParams {
  period: EarningsPeriod
  min_pct?: number
  signals?: EarningsSignal[]
}
