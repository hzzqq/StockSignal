/**
 * 回测运行记录的成本口径格式化（与后端 `modules/backtest_runs.format_cost_cell` 同语义）。
 *
 * T-1325：费率单源化后，run 记录会带三档成本；旧记录（T-1322 前）没有这三个键。
 * 诚实红线：缺字段如实写「未记录（旧版本）」或「—」，**绝不补当前默认值**——
 * 补了等于谎报「当时是按现行费率算的」，用户横向对比两个 run 会被误导。
 */
const COST_KEYS = ['commission', 'slippage_pct', 'stamp_tax_pct'] as const

const LABELS: Record<(typeof COST_KEYS)[number], string> = {
  commission: '佣金',
  slippage_pct: '滑点',
  stamp_tax_pct: '印花税(卖出)',
}

function pct(v: unknown): string {
  // 只认 number：params 来自 JSON，字符串脏值宁可显示「—」也不猜（不把 "abc" 变成 0）
  return typeof v === 'number' && Number.isFinite(v) ? `${(v * 100).toFixed(3)}%` : '—'
}

export function formatCostCell(params: Record<string, unknown> | undefined): string {
  const p = params ?? {}
  const vals = COST_KEYS.map((k) => p[k])
  if (vals.every((v) => v === undefined || v === null)) return '未记录（旧版本）'
  return COST_KEYS.map((k, i) => {
    const v = vals[i]
    return `${LABELS[k]} ${v === undefined || v === null ? '—' : pct(v)}`
  }).join(' · ')
}
