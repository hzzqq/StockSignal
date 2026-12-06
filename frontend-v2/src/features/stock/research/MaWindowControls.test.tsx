// @vitest-environment jsdom
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { MaWindowControls, parseCustomMa } from './MaWindowControls'

function setup(value: number[]) {
  const onChange = vi.fn()
  render(<MaWindowControls value={value} onChange={onChange} />)
  return { onChange }
}

describe('parseCustomMa · 自定义均线解析', () => {
  it('英文/中文逗号、空格均可用，正整数才生效', () => {
    expect(parseCustomMa('30, 90，120')).toEqual({ periods: [30, 90, 120], invalid: [] })
  })

  it('负数/零/小数/字母 → 无效 token，不混入有效周期', () => {
    expect(parseCustomMa('30,abc,0,-5,10.5')).toEqual({
      periods: [30],
      invalid: ['abc', '0', '-5', '10.5'],
    })
  })

  it('空串与多余逗号忽略，不误报无效', () => {
    expect(parseCustomMa(' , 30, ,')).toEqual({ periods: [30], invalid: [] })
  })
})

describe('MaWindowControls · 均线选择交互', () => {
  it('默认 5/10/20 选中，其余未选中', () => {
    setup([5, 10, 20])
    expect(screen.getByRole('button', { name: 'MA5' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', { name: 'MA10' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', { name: 'MA20' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', { name: 'MA60' }).getAttribute('aria-pressed')).toBe('false')
  })

  it('点选 MA60 → 合并进当前选择', () => {
    const { onChange } = setup([5, 10, 20])
    fireEvent.click(screen.getByRole('button', { name: 'MA60' }))
    expect(onChange).toHaveBeenCalledWith([5, 10, 20, 60])
  })

  it('再次点选 MA10 → 从选择中移除', () => {
    const { onChange } = setup([5, 10, 20])
    fireEvent.click(screen.getByRole('button', { name: 'MA10' }))
    expect(onChange).toHaveBeenCalledWith([5, 20])
  })

  it('自定义 30,90 → 合并去重、输入清空、无无效提示', () => {
    const { onChange } = setup([5, 10, 20])
    const input = screen.getByLabelText('自定义均线') as HTMLInputElement
    fireEvent.change(input, { target: { value: '30,90' } })
    fireEvent.click(screen.getByRole('button', { name: '添加' }))
    expect(onChange).toHaveBeenCalledWith([5, 10, 20, 30, 90])
    expect(input.value).toBe('')
    expect(screen.queryByText(/已忽略无效均线周期/)).toBeNull()
  })

  it('无效 token → 提示且不触发 onChange', () => {
    const { onChange } = setup([5, 10, 20])
    fireEvent.change(screen.getByLabelText('自定义均线'), { target: { value: 'abc,0,-5' } })
    fireEvent.click(screen.getByRole('button', { name: '添加' }))
    expect(onChange).not.toHaveBeenCalled()
    expect(screen.getByText(/已忽略无效均线周期：abc、0、-5/)).toBeTruthy()
  })

  it('回车也能添加自定义周期', () => {
    const { onChange } = setup([5, 10, 20])
    const input = screen.getByLabelText('自定义均线')
    fireEvent.change(input, { target: { value: '35' } })
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onChange).toHaveBeenCalledWith([5, 10, 20, 35])
  })

  it('自定义周期（非预设）以可移除 chip 渲染，点击即移除', () => {
    const { onChange } = setup([5, 10, 20, 35])
    const chip = screen.getByRole('button', { name: 'MA35' })
    expect(chip.textContent).toContain('35')
    fireEvent.click(chip)
    expect(onChange).toHaveBeenCalledWith([5, 10, 20])
  })

  it('中文逗号自定义也能解析', () => {
    const { onChange } = setup([5])
    fireEvent.change(screen.getByLabelText('自定义均线'), { target: { value: '30，90' } })
    fireEvent.click(screen.getByRole('button', { name: '添加' }))
    expect(onChange).toHaveBeenCalledWith([5, 30, 90])
  })
})
