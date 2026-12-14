import { rowsToCsv } from '@/lib/csv'
import type { PatternScan as PatternScanResult } from '@/api/schemas/patternScan'

/**
 * 31 形态选股导出（T-1329）：v2 形态扫描结果转 CSV（逐形态一行）。
 *
 * 诚实红线——页面看到什么，文件里就是什么，一行不编：
 *  - 命中形态 → 每个形态一行（日期 / 形态名 / 方向）；
 *  - 可扫描但窗口内没命中 → 一行「未命中形态」，日期与形态留空；
 *  - 该标的取数失败 → 一行「不可用」并把后端 reason 原样写进备注，不伪造形态。
 *
 * 形态是历史技术描述、不是收益预测，CSV 不带任何评分或收益列。
 */

const COLUMNS = ['代码', '名称', '日期', '形态', '方向', '状态', '样本根数', '备注']

export function buildPatternCsv(result: PatternScanResult): string {
  const rows: Record<string, unknown>[] = []
  for (const r of result.results) {
    const base = {
      代码: r.code,
      名称: r.name ?? '',
      样本根数: r.n_bars,
    }
    if (!r.available) {
      rows.push({ ...base, 日期: '', 形态: '', 方向: '', 状态: '不可用', 备注: r.reason ?? '' })
    } else if (r.patterns.length === 0) {
      rows.push({ ...base, 日期: '', 形态: '', 方向: '', 状态: '未命中形态', 备注: '' })
    } else {
      for (const p of r.patterns) {
        rows.push({
          ...base,
          日期: p.date,
          形态: p.name,
          方向: p.bias,
          状态: '命中',
          备注: '',
        })
      }
    }
  }
  return rowsToCsv(rows, COLUMNS)
}
