import { describe, expect, it } from 'vitest'
import { buildPatternCsv } from './buildPatternCsv'
import type { PatternScan } from '@/api/schemas/patternScan'

/**
 * 31 形态扫描导出（T-1329）：逐形态一行；未命中 / 不可用各留一行并如实标状态。
 * 反向守卫：不可用的标的不得被编成「命中」，reason 必须原样带出。
 */
function scan(over: Partial<PatternScan> = {}): PatternScan {
  return {
    n_scanned: 2,
    available: true,
    reason: null,
    results: [
      {
        code: '600519',
        name: '贵州茅台',
        available: true,
        patterns: [
          { date: '2026-12-01', name: 'MACD金叉', bias: '看涨' },
          { date: '2026-12-03', name: 'KDJ死叉', bias: '看跌' },
        ],
        reason: null,
        n_bars: 120,
      },
      { code: '000001', name: '平安银行', available: true, patterns: [], reason: null, n_bars: 118 },
    ],
    ...over,
  }
}

describe('buildPatternCsv', () => {
  it('命中形态逐行展开，列序固定', () => {
    const csv = buildPatternCsv(scan())
    expect(csv.split('\n')[0]).toBe('\uFEFF代码,名称,日期,形态,方向,状态,样本根数,备注')
    expect(csv).toContain('600519,贵州茅台,2026-12-01,MACD金叉,看涨,命中,120,')
    expect(csv).toContain('600519,贵州茅台,2026-12-03,KDJ死叉,看跌,命中,120,')
  })

  it('窗口内没命中 → 一行「未命中形态」，日期与形态留空', () => {
    const csv = buildPatternCsv(scan())
    expect(csv).toContain('000001,平安银行,,,,未命中形态,118,')
  })

  it('取数失败 → 状态「不可用」，reason 原样进备注、不伪造形态', () => {
    const csv = buildPatternCsv(
      scan({
        results: [
          { code: '300750', name: '宁德时代', available: false, patterns: [], reason: 'K 线不足 60 根', n_bars: 12 },
        ],
      }),
    )
    expect(csv.split('\n')[1]).toBe('300750,宁德时代,,,,不可用,12,K 线不足 60 根')
    expect(csv).not.toContain('命中')
  })

  it('不可用但没有 reason → 备注留空，不写 null', () => {
    const csv = buildPatternCsv(
      scan({
        results: [{ code: '601318', available: false, patterns: [], reason: null, n_bars: 0 }],
      }),
    )
    expect(csv.split('\n')[1]).toBe('601318,,,,,不可用,0,')
    expect(csv).not.toContain('null')
  })

  it('无结果 → 空串（不导出只有表头的文件）', () => {
    expect(buildPatternCsv(scan({ results: [], n_scanned: 0 }))).toBe('')
  })
})
