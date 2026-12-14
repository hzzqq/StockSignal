import { describe, expect, it } from 'vitest'
import { csvCell, rowsToCsv } from './exportCsv'

/**
 * CSV 序列化（T-1328）：转义、缺失留空、BOM。
 * 诚实红线：null/undefined 导出为空单元格，不写 "null"，也不补 0。
 */
describe('csvCell', () => {
  it('普通值原样', () => {
    expect(csvCell('600519')).toBe('600519')
    expect(csvCell(12.5)).toBe('12.5')
  })

  it('逗号 / 引号 / 换行加引号转义', () => {
    expect(csvCell('a,b')).toBe('"a,b"')
    expect(csvCell('say "hi"')).toBe('"say ""hi"""')
    expect(csvCell('line1\nline2')).toBe('"line1\nline2"')
  })

  it('缺失值留空，不写 null / undefined / 0', () => {
    expect(csvCell(null)).toBe('')
    expect(csvCell(undefined)).toBe('')
  })
})

describe('rowsToCsv', () => {
  it('表头取首行键序 + BOM + 行尾换行', () => {
    const csv = rowsToCsv([
      { 代码: '600519', 名称: '贵州茅台' },
      { 代码: '000001', 名称: '平安银行' },
    ])
    expect(csv.startsWith('\uFEFF')).toBe(true)
    expect(csv.split('\n')[0]).toBe('\uFEFF代码,名称')
    expect(csv.endsWith('\n')).toBe(true)
    expect(csv).not.toContain('null')
  })

  it('缺列留空（不同行键不一致时不丢列、不补 0）', () => {
    const csv = rowsToCsv([{ 代码: '600519', 名称: '贵州茅台' }, { 代码: '000001' }])
    expect(csv.split('\n')[2]).toBe('000001,')
  })

  it('空数组返回空串（调用方据此不导出空文件）', () => {
    expect(rowsToCsv([])).toBe('')
  })
})
