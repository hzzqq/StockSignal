import { useState } from 'react'
import { Button } from './Button'
import { downloadCsv } from '@/lib/csv'

/**
 * 「导出 CSV」按钮（T-1329）：CSV 文本由调用方用纯函数构建（便于单测），
 * 这里只负责点击 → 下载 → 结果提示。
 *
 * 诚实红线：
 *  - `csv` 为空串（无数据）时**不渲染按钮**，绝不导出只有表头的空文件；
 *  - 浏览器不允许下载时如实提示「未生成文件」，不假装成功。
 */
export function CsvExportButton({
  csv,
  filename,
  label,
  count,
}: {
  csv: string
  filename: string
  /** 对象名，用于无障碍标签，如「行业资金流」「体检结果」 */
  label: string
  /** 当前导出的行数（提示文案用，与表格所见一致） */
  count: number
}) {
  const [msg, setMsg] = useState<string | null>(null)
  if (!csv) return null
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <Button
        variant="secondary"
        size="sm"
        aria-label={`导出${label}CSV`}
        onClick={() => setMsg(downloadCsv(csv, filename) ? `已导出 ${filename}（${count} 条）` : '浏览器未允许下载，文件未生成')}
      >
        导出 CSV
      </Button>
      <span className="text-[11px] text-sf-ink-3" role="status">
        {msg ?? `导出当前 ${count} 条；缺失字段在 CSV 中留空，不补 0`}
      </span>
    </div>
  )
}
