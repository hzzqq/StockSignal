import { afterEach, describe, expect, it, vi } from 'vitest'
import { csvCell, downloadCsv, rowsToCsv } from './csv'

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

/**
 * downloadCsv：真正触发浏览器下载的那一步。
 * 三态都要能区分——成功、无内容（不生成空文件）、环境不支持（不抛错地失败）。
 */
describe('downloadCsv', () => {
  const originalCreate = URL.createObjectURL
  const originalRevoke = URL.revokeObjectURL
  afterEach(() => {
    URL.createObjectURL = originalCreate
    URL.revokeObjectURL = originalRevoke
    vi.restoreAllMocks()
  })

  it('有内容 → 创建对象 URL 并释放，返回 true', () => {
    const create = vi.fn(() => 'blob:mock')
    const revoke = vi.fn()
    URL.createObjectURL = create
    URL.revokeObjectURL = revoke
    expect(downloadCsv('\uFEFFa,b\n1,2\n', 'test.csv')).toBe(true)
    expect(create).toHaveBeenCalledTimes(1)
    expect(revoke).toHaveBeenCalledWith('blob:mock')
  })

  it('空文本 → 直接返回 false，不创建对象 URL（不生成空文件）', () => {
    const create = vi.fn(() => 'blob:mock')
    URL.createObjectURL = create
    expect(downloadCsv('', 'test.csv')).toBe(false)
    expect(create).not.toHaveBeenCalled()
  })

  it('浏览器不支持 Blob 下载（createObjectURL 抛错）→ 返回 false 且不向上抛', () => {
    URL.createObjectURL = () => {
      throw new Error('not supported')
    }
    expect(() => downloadCsv('\uFEFFa\n1\n', 'test.csv')).not.toThrow()
    expect(downloadCsv('\uFEFFa\n1\n', 'test.csv')).toBe(false)
  })
})
