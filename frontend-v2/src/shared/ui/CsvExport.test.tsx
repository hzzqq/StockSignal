import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { CsvExportButton } from './CsvExport'

/**
 * CsvExportButton（T-1329）：三页导出共用的按钮壳。
 * 锁三件事：① CSV 为空**不渲染按钮**（绝不导出只有表头的文件）；
 * ② 有内容时如实报行数；③ 浏览器拒绝下载时如实提示失败，不谎报「已导出」。
 */
const originalCreate = URL.createObjectURL
const originalRevoke = URL.revokeObjectURL
afterEach(() => {
  URL.createObjectURL = originalCreate
  URL.revokeObjectURL = originalRevoke
  cleanup()
})

describe('CsvExportButton', () => {
  it('csv 为空串 → 不渲染按钮（与行数无关）', () => {
    render(<CsvExportButton csv="" filename="a.csv" label="测试数据" count={0} />)
    expect(screen.queryByRole('button', { name: '导出测试数据CSV' })).toBeNull()
  })

  it('有内容 → 按钮可访问名带业务对象，提示如实报行数并声明缺失留空', () => {
    render(<CsvExportButton csv={'\uFEFFa\n1\n'} filename="a.csv" label="行业资金流" count={3} />)
    expect(screen.getByRole('button', { name: '导出行业资金流CSV' })).toBeTruthy()
    expect(screen.getByText('导出当前 3 条；缺失字段在 CSV 中留空，不补 0')).toBeTruthy()
  })

  it('点击且浏览器允许 → 提示「已导出」并带上文件名与行数', () => {
    URL.createObjectURL = vi.fn(() => 'blob:mock')
    URL.revokeObjectURL = vi.fn()
    render(<CsvExportButton csv={'\uFEFFa\n1\n'} filename="a.csv" label="体检结果" count={2} />)
    fireEvent.click(screen.getByRole('button', { name: '导出体检结果CSV' }))
    expect(screen.getByText('已导出 a.csv（2 条）')).toBeTruthy()
  })

  it('浏览器拒绝下载 → 如实提示「文件未生成」，不谎报成功', () => {
    URL.createObjectURL = () => {
      throw new Error('blocked')
    }
    render(<CsvExportButton csv={'\uFEFFa\n1\n'} filename="a.csv" label="体检结果" count={2} />)
    fireEvent.click(screen.getByRole('button', { name: '导出体检结果CSV' }))
    expect(screen.getByText('浏览器未允许下载，文件未生成')).toBeTruthy()
    expect(screen.queryByText(/已导出/)).toBeNull()
  })
})
