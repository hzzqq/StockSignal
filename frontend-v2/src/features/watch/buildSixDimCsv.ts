import { rowsToCsv } from '@/lib/csv'
import type { SixDim } from '@/api/schemas/stock'
import { DIM_CN } from './dims'

/**
 * 34 体检扫描导出（T-1329）：v2 的「批量体检（六维评分）」结果转 CSV。
 *
 * 诚实红线：
 *  - 单只失败（查询 isError）→ 状态列写「取数失败」，综合分留空，不补 0；
 *  - 数据未回来 → 状态「未完成」，其余列留空；
 *  - 缺失维写中文名列（与表格一致），无缺失写「无」；数据日取权威 K 线日，
 *    取不到就留空，绝不用当前日期兜底。
 */

export interface SixDimCsvRow {
  code: string
  name?: string | null
  data?: SixDim
  failed: boolean
}

const COLUMNS = ['名称', '代码', '综合分', '覆盖', '缺失维', '数据日', '状态']

export function buildSixDimCsv(rows: SixDimCsvRow[]): string {
  return rowsToCsv(
    rows.map((r) => {
      const d = r.data
      const missing = d?.missing ?? []
      const status = r.failed ? '取数失败' : d ? '成功' : '未完成'
      return {
        名称: r.name ?? '',
        代码: r.code,
        综合分: typeof d?.overall === 'number' && Number.isFinite(d.overall) ? d.overall : '',
        覆盖: d ? `${d.coverage}/6` : '',
        缺失维: d ? (missing.length ? missing.map((k) => DIM_CN[k] ?? k).join('、') : '无') : '',
        数据日: d?.date ?? '',
        状态: status,
      }
    }),
    COLUMNS,
  )
}
