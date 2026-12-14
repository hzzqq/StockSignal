/**
 * 财报日历 / 三表导出（T-1328）：纯前端 CSV 序列化。
 *
 * 背景：v1 的 16 财报日历有 3 处「导出 CSV」（业绩报表、个股业绩报表、财务三表），
 * v2 只做了展示，用户迁过来会发现「能看不能存」——本模块补上导出，且口径与展示一致：
 * 表格展示什么列，导出的 CSV 就是什么列（缺失留空，绝不写 null / 补 0）。
 */

/** 单元格转义：含逗号 / 引号 / 换行时加引号并双写内部引号；缺失值留空。 */
export function csvCell(v: unknown): string {
  if (v === null || v === undefined) return ''
  const s = typeof v === 'string' ? v : String(v)
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

/**
 * 记录数组 → CSV 文本（带 BOM，Excel 打开中文不乱码）。
 *
 * @param rows 行数据；空数组返回空串（调用方据此禁用按钮，不导出空文件）
 * @param columns 列顺序；缺省取第一行的键（与表格表头一致）
 */
export function rowsToCsv(rows: Record<string, unknown>[], columns?: string[]): string {
  if (rows.length === 0) return ''
  const cols = columns ?? Object.keys(rows[0])
  if (cols.length === 0) return ''
  const lines = [cols.map(csvCell).join(',')]
  for (const r of rows) lines.push(cols.map((c) => csvCell(r[c])).join(','))
  return `\uFEFF${lines.join('\n')}\n`
}

/** 触发浏览器下载；返回是否成功创建链接（jsdom 下为 false，调用方据此给提示）。 */
export function downloadCsv(text: string, filename: string): boolean {
  if (!text) return false
  try {
    const blob = new Blob([text], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
    return true
  } catch {
    // ui_audit_exempt: 浏览器不支持 Blob/下载时如实返回 false，由调用方提示「未能保存」
    return false
  }
}
