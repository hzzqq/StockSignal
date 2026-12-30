import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { pinOption } from './pinnedOption'

const OPTIONS = ['2026年报', '2025年报', '2024年报'] as const

describe('pinOption · 旧选项并入下拉（T-1355）', () => {
  it('没给 pinned（或空串）→ 原样返回，不制造空选项', () => {
    expect(pinOption(OPTIONS)).toBe(OPTIONS)
    expect(pinOption(OPTIONS, '')).toBe(OPTIONS)
  })

  it('pinned 已在列表里 → 原样返回（不重复插入、不改顺序）', () => {
    expect(pinOption(OPTIONS, '2025年报')).toBe(OPTIONS)
  })

  it('pinned 不在列表里 → 前置到首位（下拉能显示当前值，而不是空白）', () => {
    expect(pinOption(OPTIONS, '2015年报')).toEqual(['2015年报', ...OPTIONS])
  })

  it('不修改入参数组（调用点会把返回值直接渲染，原数组还要复用）', () => {
    const src = [...OPTIONS]
    pinOption(src, '2015年报')
    expect(src).toEqual([...OPTIONS])
  })
})

/**
 * 接线守卫：两处报告期下拉必须走同一实现。
 * 真实风险：以后有人觉得「就一行三元」又抄回去，时间一长两处行为分叉
 * （一边并进下拉、一边静默回落默认期），而这正是本轮要消灭的问题。
 */
describe('接线：报告期下拉统一走 pinOption', () => {
  const files = {
    财报日历: resolve(process.cwd(), 'src/features/calendar/EarningsCalendar.tsx'),
    财报猎手: resolve(process.cwd(), 'src/features/stock/EarningsHunterPanel.tsx'),
  }

  for (const [name, path] of Object.entries(files)) {
    it(`${name} 用 pinOption，且没有内联并选项实现`, () => {
      const src = readFileSync(path, 'utf-8')
      expect(src, `${name} 未使用 pinOption`).toContain('pinOption(')
      // 内联写法特征：`[period, ...OPTIONS]` 这类把 pinned 拼进选项的手写数组
      // （注意别误伤 `const [period, setPeriod] = useState(...)` 这类解构赋值）
      expect(src, `${name} 又写回了内联并选项实现`).not.toMatch(/\[\s*period\s*,\s*\.\.\./)
    })
  }
})
