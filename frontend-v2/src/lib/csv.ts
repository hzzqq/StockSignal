/**
 * 前端 CSV 导出（T-1328 起）：纯前端序列化 + 触发下载，多处页面共用。
 *
 * 为什么共用：v1 有 11 个页面带 `st.download_button`，v2 迁过来后「能看不能存」。
 * 补导出时口径必须与页面表格一致——**表格展示什么列，CSV 就是什么列**，
 * 缺失留空，绝不写 null、绝不补 0（诚实数据红线）。
 *
 * 当前使用者：16 财报日历 / 财报三表、35 资金流向（行业·大盘·融资融券）、
 * 34 批量体检（六维）、31 形态扫描。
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
