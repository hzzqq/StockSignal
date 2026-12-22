import { describe, expect, it } from 'vitest'
import { resolveResearchSearch } from '@/lib/deeplink'

/**
 * W4-B · 深链归一纯函数单测（零 DOM 依赖）。
 * 覆盖 view 回落（缺/非法/'quick'/中文旧值）、code 6 位校验（非法不写键）、
 * 非法 code 不进入最终 search。
 * B6：resolveLegacySearch（/legacy?hub_gyj_view=...&pick_stock=...）已随 v1 退役
 * 与 /legacy 兼容层一并删除，对应用例移除；运行时负断言见 w4b-legacy-redirect.test.tsx。
 */
describe('resolveResearchSearch', () => {
  it('缺 view → quick，且不含 code 键', () => {
    const r = resolveResearchSearch({})
    expect(r).toEqual({ view: 'quick' })
    expect('code' in r).toBe(false)
  })

  it("view='deep' → deep；view='quick' → quick", () => {
    expect(resolveResearchSearch({ view: 'deep' })).toEqual({ view: 'deep' })
    expect(resolveResearchSearch({ view: 'quick' })).toEqual({ view: 'quick' })
  })

  it('非法 view（含中文旧值）一律回落 quick', () => {
    expect(resolveResearchSearch({ view: 'garbage' })).toEqual({ view: 'quick' })
    expect(resolveResearchSearch({ view: '🔬 深度分析' })).toEqual({ view: 'quick' })
    expect(resolveResearchSearch({ view: 1 })).toEqual({ view: 'quick' })
  })

  it('合法 6 位 code 保留并写键', () => {
    expect(resolveResearchSearch({ view: 'deep', code: '000001' })).toEqual({
      view: 'deep',
      code: '000001',
    })
  })

  it("非法 code 不写 code 键（禁 ?? '' 兜底）", () => {
    for (const code of ['abc', '60051', '6005190', 600519, null, undefined, {}]) {
      const r = resolveResearchSearch({ view: 'deep', code })
      expect(r).toEqual({ view: 'deep' })
      expect('code' in r).toBe(false)
    }
  })
})
