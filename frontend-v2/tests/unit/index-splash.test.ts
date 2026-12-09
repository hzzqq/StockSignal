/**
 * 首屏引导占位守卫：index.html 必须在 #root 内提供 boot-splash，
 * 否则 JS 解析与会话恢复期间用户看到的是全白屏（真实体验缺陷）。
 * 只做静态断言，不依赖浏览器。
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const html = readFileSync(resolve(process.cwd(), 'index.html'), 'utf-8')

describe('index.html 首屏引导占位', () => {
  it('#root 内包含带 role=status 的加载占位（非白屏）', () => {
    const root = html.match(/<div id="root">([\s\S]*?)<\/div>/)
    expect(root, '#root 容器缺失').toBeTruthy()
    const inside = root?.[1] ?? ''
    expect(inside).toContain('id="boot-splash"')
    expect(inside).toContain('role="status"')
    expect(inside).toContain('加载中')
  })

  it('提供 noscript 提示，且占位样式内联（不依赖外链 CSS 先到达）', () => {
    expect(html).toContain('<noscript>')
    expect(html).toContain('#boot-splash')
    expect(html).toContain('boot-spin')
  })
})
