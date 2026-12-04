/** 数值格式化：null/undefined → 占位符「—」；整数原样、浮点保留两位。禁止补零造假。 */
export function fmtNum(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number') return Number.isInteger(v) ? String(v) : v.toFixed(2)
  return String(v)
}

/** 时间戳展示格式化：ISO 的 T 换成空格便于阅读；缺失显「—」，不改值本身。 */
export function fmtStamp(v?: string | null): string {
  if (!v) return '—'
  return String(v).replace('T', ' ')
}
