import { describe, it, expect } from 'vitest'
import {
  resolveResearchSearch,
  resolveCompareSearch,
  serializeResearchSearch,
  serializeCompareSearch,
  resolveEarningsSearch,
  serializeEarningsSearch,
} from './deeplink'

describe('resolveCompareSearch 多股对比深链归一', () => {
  it('codes 逗号字符串 → 6 位数组，period 合法保留', () => {
    expect(resolveCompareSearch({ codes: '600519,000001', period: 'daily' })).toEqual({
      codes: ['600519', '000001'],
      period: 'daily',
    })
  })

  it('过滤非 6 位码，去重', () => {
    expect(resolveCompareSearch({ codes: '600519,abc,000001,600519' })).toEqual({
      codes: ['600519', '000001'],
    })
  })

  it('period 非法 → undefined（不写键）', () => {
    expect(resolveCompareSearch({ codes: '600519', period: 'yearly' })).toEqual({
      codes: ['600519'],
    })
  })

  it('空/缺省 → 空对象（不写键）', () => {
    expect(resolveCompareSearch({})).toEqual({})
    expect(resolveCompareSearch({ codes: 'abc', period: 'x' })).toEqual({})
  })

  it('codes 非字符串 → 忽略', () => {
    expect(resolveCompareSearch({ codes: 123 })).toEqual({})
  })
})

/**
 * T-1333 · 出边序列化：与 resolve* 对偶，且**非法值一律不写键**
 * （不许出现 ?code= 这种空壳把地址栏弄脏）。
 */
describe('serializeResearchSearch / serializeCompareSearch', () => {
  it('research：合法 code 写键，非法/缺省不写（不产生空壳）', () => {
    expect(serializeResearchSearch('deep', '600519')).toEqual({ view: 'deep', code: '600519' })
    expect(serializeResearchSearch('quick', 'abc')).toEqual({ view: 'quick' })
    expect(serializeResearchSearch('quick', '60051')).toEqual({ view: 'quick' })
    expect(serializeResearchSearch('quick')).toEqual({ view: 'quick' })
  })

  it('research：与 resolve 对偶（写出去再读回来等价）', () => {
    const s = serializeResearchSearch('deep', '000001')
    expect(resolveResearchSearch(s)).toEqual({ view: 'deep', code: '000001' })
  })

  it('compare：去重保序、过滤非 6 位码、非法 period 不写', () => {
    expect(serializeCompareSearch(['600519', '000001', '600519'])).toEqual({ codes: '600519,000001' })
    expect(serializeCompareSearch(['abc', '600519'], 'monthly')).toEqual({
      codes: '600519',
      period: 'monthly',
    })
    expect(serializeCompareSearch(['600519'], 'yearly')).toEqual({ codes: '600519' })
    expect(serializeCompareSearch([])).toEqual({})
  })

  it('compare：与 resolve 对偶', () => {
    const s = serializeCompareSearch(['600519', '000001'], 'weekly')
    expect(resolveCompareSearch(s)).toEqual({ codes: ['600519', '000001'], period: 'weekly' })
  })
})

describe('财报日历深链（resolveEarningsSearch / serializeEarningsSearch）', () => {
  it('市场白名单内才写键；报告期必须是「YYYY年报」', () => {
    expect(resolveEarningsSearch({ market: '沪市', period: '2022年报' })).toEqual({
      market: '沪市',
      period: '2022年报',
    })
    expect(resolveEarningsSearch({ market: '火星', period: '2022中报' })).toEqual({})
    expect(resolveEarningsSearch({ market: '', period: '26年报' })).toEqual({})
  })

  it('序列化与解析对偶（页面改选 → URL → 再打开还原同一视图）', () => {
    const s = serializeEarningsSearch('深市', '2024年报')
    expect(s).toEqual({ market: '深市', period: '2024年报' })
    expect(resolveEarningsSearch(s)).toEqual(s)
  })
})
