import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  resolveResearchSearch,
  resolveCompareSearch,
  serializeResearchSearch,
  serializeCompareSearch,
  resolveEarningsSearch,
  serializeEarningsSearch,
  resolveSentimentSearch,
  serializeSentimentSearch,
  SENTIMENT_CLOCK_WINDOWS,
  SENTIMENT_DAYS_MAX,
  resolveCodeSearch,
  serializeCodeSearch,
  resolveStrengthSearch,
  serializeStrengthSearch,
  resolveBacktestSearch,
  serializeBacktestSearch,
  resolveWatchSearch,
  serializeWatchSearch,
  resolveMarketCubeSearch,
  serializeMarketCubeSearch,
  resolveBreadthLabSearch,
  serializeBreadthLabSearch,
  resolveLimitUpSearch,
  serializeLimitUpSearch,
  resolveAnnouncementsSearch,
  serializeAnnouncementsSearch,
  resolveScreenerSearch,
  serializeScreenerSearch,
  SCREENER_QUERY_MAX,
  resolveSmartScreenerSearch,
  serializeSmartScreenerSearch,
  parseSmartScreenerAdv,
  SMART_SCREENER_ADV_DEFAULTS,
  SMART_SCREENER_DEFAULT_STRATEGIES,
  SMART_SCREENER_LIMIT_DEFAULT,
  SMART_SCREENER_TOP_N_DEFAULT,
  resolveFactorSearch,
  serializeFactorSearch,
  FACTOR_DEFAULT_CODES,
  FACTOR_KEYS,
  resolveFinancialHunterSearch,
  serializeFinancialHunterSearch,
  HUNTER_SIGNALS,
  HUNTER_SIGNALS_ALL,
  HUNTER_MIN_PCT_MAX,
  resolveQuantAgentSearch,
  serializeQuantAgentSearch,
  resolveDecisionQaSearch,
  serializeDecisionQaSearch,
  DECISION_QA_QUERY_MAX,
  resolvePortfolioSearch,
  serializePortfolioSearch,
} from './deeplink'
import { EARNINGS_SIGNAL_ORDER } from '@/api/schemas/earningsHunter'
import { MARKET_CUBE_TABS } from '@/api/schemas/read'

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
    // T-1357：北交所不在后端白名单（akshare 无北交所披露日历）→ 不写键，
    // 否则链接放行、后端静默回落沪深京、页面上又没有这个选项（下拉空白且看的是别的市场）。
    expect(resolveEarningsSearch({ market: '北交所' })).toEqual({})
  })

  it('序列化与解析对偶（页面改选 → URL → 再打开还原同一视图）', () => {
    const s = serializeEarningsSearch('深市', '2024年报')
    expect(s).toEqual({ market: '深市', period: '2024年报' })
    expect(resolveEarningsSearch(s)).toEqual(s)
  })

  it('弹窗个股 6 位才写键；三表 tab 只认 balance/cash（默认 income 不写）', () => {
    expect(resolveEarningsSearch({ code: '600519', report: 'balance' })).toEqual({
      code: '600519',
      report: 'balance',
    })
    expect(resolveEarningsSearch({ code: '60051' })).toEqual({})
    expect(resolveEarningsSearch({ code: 'abcdef' })).toEqual({})
    expect(resolveEarningsSearch({ report: 'income' })).toEqual({})
    expect(resolveEarningsSearch({ report: 'magic' })).toEqual({})
  })

  it('report 没有归属个股时不写键（地址栏不留孤立 tab），四项可共存', () => {
    expect(serializeEarningsSearch('沪市', '2022年报', undefined, 'balance')).toEqual({
      market: '沪市',
      period: '2022年报',
    })
    const full = serializeEarningsSearch('沪市', '2022年报', '600519', 'cash')
    expect(full).toEqual({
      market: '沪市',
      period: '2022年报',
      code: '600519',
      report: 'cash',
    })
    expect(resolveEarningsSearch(full)).toEqual(full)
  })
})

describe('50 市场情绪回溯天数（T-1334）', () => {
  it('合法域是 1~1200（与后端同界），档位外的合法天数也要写键', () => {
    expect(resolveSentimentSearch({ days: '250' })).toEqual({ days: 250 })
    expect(resolveSentimentSearch({ days: 90 })).toEqual({ days: 90 })
    // T-1358：365 是后端算得出来的合法天数，此前被当成非法值丢弃 → 静默回落 180
    expect(resolveSentimentSearch({ days: '365' })).toEqual({ days: 365 })
    expect(resolveSentimentSearch({ days: 'abc' })).toEqual({})
    expect(resolveSentimentSearch({ days: '0' })).toEqual({})
    expect(resolveSentimentSearch({ days: '1201' })).toEqual({})
    expect(resolveSentimentSearch({ days: '365.5' })).toEqual({})
    expect(resolveSentimentSearch({})).toEqual({})
  })

  it('序列化与解析对偶（改档 → URL → 再打开同档）', () => {
    const s = serializeSentimentSearch(750)
    expect(s).toEqual({ days: 750 })
    expect(resolveSentimentSearch(s)).toEqual(s)
  })
})

/**
 * T-1358 · 数值白名单必须与后端同界。
 * 真实缺陷：前端把「下拉档位」当成「合法域」，后端能算的天数被前端丢掉 → 静默回落默认值。
 * 这里直接读后端源码比对，任何一边单独改都会红。
 */
describe('数值参数与后端同界（T-1358）', () => {
  const backend = readFileSync(resolve(process.cwd(), '../backend/api/read_routes.py'), 'utf-8')

  it('情绪时钟窗口档位与后端 _ANALYTICS_WINDOWS 逐值一致', () => {
    const m = backend.match(/_ANALYTICS_WINDOWS\s*=\s*\(([^)]*)\)/)
    expect(m, '后端缺 _ANALYTICS_WINDOWS').toBeTruthy()
    const nums = (m![1].match(/\d+/g) ?? []).map(Number)
    expect(nums).toEqual([...SENTIMENT_CLOCK_WINDOWS])
  })

  it('市场情绪 days 上限与后端 400 判断同界（不静默截断）', () => {
    expect(backend).toContain(`d > ${SENTIMENT_DAYS_MAX}`)
  })
})

describe('15 市场驱动力 tab 深链（T-1338）', () => {
  it('只认 drivers；默认 sentiment 与非法值不写键', () => {
    expect(resolveSentimentSearch({ tab: 'drivers' })).toEqual({ tab: 'drivers' })
    expect(resolveSentimentSearch({ tab: 'sentiment' })).toEqual({})
    expect(resolveSentimentSearch({ tab: 'magic' })).toEqual({})
    expect(resolveSentimentSearch({})).toEqual({})
  })

  it('与 days 共存：切 tab 不丢回溯天数，且与解析对偶', () => {
    const s = serializeSentimentSearch(250, 'drivers')
    expect(s).toEqual({ days: 250, tab: 'drivers' })
    expect(resolveSentimentSearch(s)).toEqual(s)
    expect(serializeSentimentSearch(250, 'sentiment')).toEqual({ days: 250 })
  })
})

describe('通用单只代码深链（T-1334）', () => {
  it('合法 6 位写键，非法/缺省不写（不产生空壳）', () => {
    expect(resolveCodeSearch({ code: '600519' })).toEqual({ code: '600519' })
    expect(resolveCodeSearch({ code: 'abc' })).toEqual({})
    expect(resolveCodeSearch({ code: '60051' })).toEqual({})
    expect(resolveCodeSearch({})).toEqual({})
    expect(serializeCodeSearch('000001')).toEqual({ code: '000001' })
    expect(serializeCodeSearch('xxxxxx')).toEqual({})
  })
})

describe('13 市场强弱区间（T-1335）', () => {
  it('只接受按钮组里真实存在的档位，其它值不写键', () => {
    expect(resolveStrengthSearch({ window: '30' })).toEqual({ window: 30 })
    expect(resolveStrengthSearch({ window: 180 })).toEqual({ window: 180 })
    expect(resolveStrengthSearch({ window: '365' })).toEqual({})
    expect(resolveStrengthSearch({ window: '0' })).toEqual({})
    expect(resolveStrengthSearch({ window: 'abc' })).toEqual({})
    expect(resolveStrengthSearch({})).toEqual({})
  })

  it('序列化与解析对偶（改区间 → URL → 再打开同区间）', () => {
    const s = serializeStrengthSearch(60)
    expect(s).toEqual({ window: 60 })
    expect(resolveStrengthSearch(s)).toEqual(s)
    expect(serializeStrengthSearch(999)).toEqual({})
  })
})

describe('30 策略回测（T-1336）', () => {
  it('四个字段全合法才全写键', () => {
    expect(
      resolveBacktestSearch({
        ticker: '000001',
        start: '2023-01-01',
        end: '2023-06-30',
        strategy: 'dual_trend',
      }),
    ).toEqual({ ticker: '000001', start: '2023-01-01', end: '2023-06-30', strategy: 'dual_trend' })
  })

  it('非法值逐个丢弃，不产生空壳键', () => {
    expect(
      resolveBacktestSearch({
        ticker: '60051',
        start: '2026-02-30', // 日历上不存在
        end: '2023/06/30', // 格式不对
        strategy: 'magic',
      }),
    ).toEqual({})
    expect(resolveBacktestSearch({ start: '2024-02-29' })).toEqual({ start: '2024-02-29' })
    expect(resolveBacktestSearch({ start: '2023-02-29' })).toEqual({})
    expect(resolveBacktestSearch({})).toEqual({})
  })

  it('部分字段合法时只写合法项，序列化与解析对偶', () => {
    const s = serializeBacktestSearch({
      ticker: '600519',
      start: '2024-01-01',
      end: '2024-12-31',
      strategy: 'ma_cross',
    })
    expect(s).toEqual({
      ticker: '600519',
      start: '2024-01-01',
      end: '2024-12-31',
      strategy: 'ma_cross',
    })
    expect(resolveBacktestSearch(s)).toEqual(s)
    expect(serializeBacktestSearch({ ticker: 'abc', strategy: 'x' })).toEqual({})
  })
})

describe('14 智能盯盘筛选（T-1337）', () => {
  it('只认 in/out，all 与非法档位不写键；alert 只认真值写法', () => {
    expect(resolveWatchSearch({ flow: 'in' })).toEqual({ flow: 'in' })
    expect(resolveWatchSearch({ flow: 'out', alert: '1' })).toEqual({ flow: 'out', alert: true })
    expect(resolveWatchSearch({ flow: 'out', alert: true })).toEqual({ flow: 'out', alert: true })
    expect(resolveWatchSearch({ flow: 'all' })).toEqual({})
    expect(resolveWatchSearch({ flow: 'up' })).toEqual({})
    expect(resolveWatchSearch({ alert: '0' })).toEqual({})
    expect(resolveWatchSearch({ alert: 'false' })).toEqual({})
    expect(resolveWatchSearch({})).toEqual({})
  })

  it('序列化与解析对偶；取消筛选回到空 search（地址栏不留空壳）', () => {
    const s = serializeWatchSearch('out', true)
    expect(s).toEqual({ flow: 'out', alert: true })
    expect(resolveWatchSearch(s)).toEqual(s)
    expect(serializeWatchSearch('all', false)).toEqual({})
  })
})

describe('17 市场魔方 tab 深链（T-1341）', () => {
  it('只认五个真实 tab；global（默认）与非法值不写键', () => {
    expect(resolveMarketCubeSearch({ tab: 'metals' })).toEqual({ tab: 'metals' })
    expect(resolveMarketCubeSearch({ tab: 'settings' })).toEqual({ tab: 'settings' })
    expect(resolveMarketCubeSearch({ tab: 'global' })).toEqual({})
    expect(resolveMarketCubeSearch({ tab: 'magic' })).toEqual({})
    expect(resolveMarketCubeSearch({})).toEqual({})
  })

  it('白名单与后端 schema 的四 tab 完全对齐（后端加 tab 时这里会红，防深链静默失效）', () => {
    for (const t of MARKET_CUBE_TABS) {
      expect(resolveMarketCubeSearch({ tab: t }), `${t} 应可写键`).toEqual(
        t === 'global' ? {} : { tab: t },
      )
    }
  })

  it('序列化与解析对偶（切到 AI → URL → 再打开仍是 AI）', () => {
    const s = serializeMarketCubeSearch('ai')
    expect(s).toEqual({ tab: 'ai' })
    expect(resolveMarketCubeSearch(s)).toEqual(s)
    expect(serializeMarketCubeSearch('global')).toEqual({})
  })
})

describe('65 广度情绪实验室 tab + 窗口深链（T-1342）', () => {
  it('tab 只认四个非默认视图；clock（默认）与非法值不写键', () => {
    expect(resolveBreadthLabSearch({ tab: 'similar' })).toEqual({ tab: 'similar' })
    expect(resolveBreadthLabSearch({ tab: 'inflection' })).toEqual({ tab: 'inflection' })
    expect(resolveBreadthLabSearch({ tab: 'clock' })).toEqual({})
    expect(resolveBreadthLabSearch({ tab: 'magic' })).toEqual({})
    expect(resolveBreadthLabSearch({})).toEqual({})
  })

  it('窗口只认后端支持的五个档位，其它值不写键（后端对非法窗口直接 400）', () => {
    expect(resolveBreadthLabSearch({ window: '750' })).toEqual({ window: 750 })
    expect(resolveBreadthLabSearch({ window: 250 })).toEqual({ window: 250 })
    expect(resolveBreadthLabSearch({ window: '365' })).toEqual({})
    expect(resolveBreadthLabSearch({ window: 'abc' })).toEqual({})
  })

  it('序列化：默认 clock 不写 tab；window 只跟 clock 走，切到别的视图不留废键', () => {
    expect(serializeBreadthLabSearch('clock', 750)).toEqual({ window: 750 })
    expect(serializeBreadthLabSearch('similar', 750)).toEqual({ tab: 'similar' })
    expect(serializeBreadthLabSearch('clock', 999)).toEqual({})
    for (const t of ['duration', 'similar', 'inflection', 'momentum']) {
      const s = serializeBreadthLabSearch(t)
      expect(s).toEqual({ tab: t })
      expect(resolveBreadthLabSearch(s)).toEqual(s)
    }
  })
})

describe('70 涨停复盘日期深链（T-1344）', () => {
  it('只认真实存在的 YYYYMMDD，其它格式与不存在的日期都不写键', () => {
    expect(resolveLimitUpSearch({ date: '20261106' })).toEqual({ date: '20261106' })
    expect(resolveLimitUpSearch({ date: '20260231' })).toEqual({})
    expect(resolveLimitUpSearch({ date: '20261345' })).toEqual({})
    expect(resolveLimitUpSearch({ date: '2026-11-06' })).toEqual({})
    expect(resolveLimitUpSearch({ date: '2026110' })).toEqual({})
    expect(resolveLimitUpSearch({ date: 20261106 })).toEqual({})
    expect(resolveLimitUpSearch({})).toEqual({})
  })

  it('序列化与解析对偶；清空回到空 search（地址栏干净）', () => {
    const s = serializeLimitUpSearch('20241231')
    expect(s).toEqual({ date: '20241231' })
    expect(resolveLimitUpSearch(s)).toEqual(s)
    expect(serializeLimitUpSearch(undefined)).toEqual({})
    expect(serializeLimitUpSearch('20260230')).toEqual({})
  })
})

describe('20 事件因子池公告速览深链（T-1345）', () => {
  it('日期须真实存在；类型只认 7 个后端类型（「全部」与默认「重大事项」不写键）', () => {
    expect(
      resolveAnnouncementsSearch({ ann_date: '2026-12-01', ann_type: '财务报告' }),
    ).toEqual({ ann_date: '2026-12-01', ann_type: '财务报告' })
    expect(resolveAnnouncementsSearch({ ann_date: '2026-02-31' })).toEqual({})
    expect(resolveAnnouncementsSearch({ ann_type: '全部' })).toEqual({})
    expect(resolveAnnouncementsSearch({ ann_type: '重大事项' })).toEqual({})
    expect(resolveAnnouncementsSearch({ ann_type: '随便' })).toEqual({})
    expect(resolveAnnouncementsSearch({})).toEqual({})
  })

  it('序列化与解析对偶；非法字段逐个丢弃，默认类型不写', () => {
    const s = serializeAnnouncementsSearch('2026-12-01', '风险提示')
    expect(s).toEqual({ ann_date: '2026-12-01', ann_type: '风险提示' })
    expect(resolveAnnouncementsSearch(s)).toEqual(s)
    expect(serializeAnnouncementsSearch('', '重大事项')).toEqual({})
    expect(serializeAnnouncementsSearch('2026-02-30', '财务报告')).toEqual({
      ann_type: '财务报告',
    })
  })
})

describe('27 选股框架自然语言条件深链（T-1347）', () => {
  it('空串 / 纯空白 / 非字符串 / 超长条件都不写键（地址栏不留空壳）', () => {
    expect(resolveScreenerSearch({ q: '创业板 市盈率<30' })).toEqual({ q: '创业板 市盈率<30' })
    expect(resolveScreenerSearch({ q: '  ' })).toEqual({})
    expect(resolveScreenerSearch({ q: '' })).toEqual({})
    expect(resolveScreenerSearch({ q: 123 })).toEqual({})
    expect(resolveScreenerSearch({})).toEqual({})
    // 超长（贴大段文本）不进 URL：防止地址栏失控与分享链路截断
    const tooLong = '创'.repeat(SCREENER_QUERY_MAX + 1)
    expect(resolveScreenerSearch({ q: tooLong })).toEqual({})
    expect(resolveScreenerSearch({ q: '创'.repeat(SCREENER_QUERY_MAX) })).toEqual({
      q: '创'.repeat(SCREENER_QUERY_MAX),
    })
  })

  it('序列化与解析对偶；前后空白归一后再写键', () => {
    const s = serializeScreenerSearch('  创业板 剔除ST 前10  ')
    expect(s).toEqual({ q: '创业板 剔除ST 前10' })
    expect(resolveScreenerSearch(s)).toEqual(s)
    expect(serializeScreenerSearch('   ')).toEqual({})
    expect(serializeScreenerSearch(undefined)).toEqual({})
  })
})

describe('28 智能选股运行配置深链（T-1348）', () => {
  it('默认配置不写任何键（地址栏干净）', () => {
    expect(resolveSmartScreenerSearch({})).toEqual({})
    expect(
      serializeSmartScreenerSearch({
        source: 'watchlist',
        strategies: [...SMART_SCREENER_DEFAULT_STRATEGIES],
        mode: 'and',
        topN: SMART_SCREENER_TOP_N_DEFAULT,
        adv: { ...SMART_SCREENER_ADV_DEFAULTS },
      }),
    ).toEqual({})
  })

  it('策略集合只认真实 key、去未知、按白名单规范顺序；与默认集合相同则不写', () => {
    expect(resolveSmartScreenerSearch({ st: 'trend,roe' })).toEqual({ st: 'roe,trend' })
    expect(resolveSmartScreenerSearch({ st: 'trend,foo,,roe' })).toEqual({ st: 'roe,trend' })
    expect(resolveSmartScreenerSearch({ st: 'trend,macd,roe,low_position' })).toEqual({})
    expect(resolveSmartScreenerSearch({ st: 'foo' })).toEqual({})
    expect(resolveSmartScreenerSearch({ st: 123 })).toEqual({})
  })

  it('来源池互斥：sector 只在指定板块时保留，limit 只在全市场时保留并裁到后端同界', () => {
    expect(resolveSmartScreenerSearch({ src: 'sector', sector: ' 银行 ' })).toEqual({
      src: 'sector',
      sector: '银行',
    })
    expect(resolveSmartScreenerSearch({ sector: '银行' })).toEqual({})
    expect(resolveSmartScreenerSearch({ src: 'market', limit: '500' })).toEqual({
      src: 'market',
      limit: 500,
    })
    expect(resolveSmartScreenerSearch({ src: 'market', limit: SMART_SCREENER_LIMIT_DEFAULT })).toEqual({
      src: 'market',
    })
    expect(resolveSmartScreenerSearch({ src: 'market', limit: 9999 })).toEqual({
      src: 'market',
      limit: 1500,
    })
    expect(resolveSmartScreenerSearch({ src: 'market', limit: 1 })).toEqual({
      src: 'market',
      limit: 20,
    })
    expect(resolveSmartScreenerSearch({ src: 'market', limit: 'abc' })).toEqual({ src: 'market' })
    expect(resolveSmartScreenerSearch({ src: 'sector', sector: '银'.repeat(51) })).toEqual({
      src: 'sector',
    })
  })

  it('取前 N 与组合方式：默认不写，越界裁到 0..500', () => {
    expect(resolveSmartScreenerSearch({ top: 30 })).toEqual({ top: 30 })
    expect(resolveSmartScreenerSearch({ top: 0 })).toEqual({ top: 0 })
    expect(resolveSmartScreenerSearch({ top: SMART_SCREENER_TOP_N_DEFAULT })).toEqual({})
    expect(resolveSmartScreenerSearch({ top: 900 })).toEqual({ top: 500 })
    expect(resolveSmartScreenerSearch({ mode: 'or' })).toEqual({ mode: 'or' })
    expect(resolveSmartScreenerSearch({ mode: 'score' })).toEqual({ mode: 'score' })
    expect(resolveSmartScreenerSearch({ mode: 'and' })).toEqual({})
    expect(resolveSmartScreenerSearch({ mode: 'xor' })).toEqual({})
  })

  it('阈值只写偏离默认值，且所属策略必须已选（未选策略的阈值是废键）', () => {
    expect(
      parseSmartScreenerAdv('valuation.max_pe:18,unknown.key:9,trend.adx_min:abc'),
    ).toEqual({ 'valuation.max_pe': 18 })
    // valuation 不在默认集合里 → 丢弃，不发废键
    expect(
      serializeSmartScreenerSearch({
        strategies: ['trend'],
        adv: { 'valuation.max_pe': 18 },
      }),
    ).toEqual({ st: 'trend' })
    // 选了 valuation 且偏离默认 → 写键；adx 仍是默认值 → 不写
    expect(
      serializeSmartScreenerSearch({
        strategies: ['trend', 'valuation'],
        adv: { 'valuation.max_pe': 18, 'trend.adx_min': 20 },
      }),
    ).toEqual({ st: 'valuation,trend', adv: 'valuation.max_pe:18' })
    expect(resolveSmartScreenerSearch({ adv: 'trend.adx_min:28' })).toEqual({
      adv: 'trend.adx_min:28',
    })
  })

  it('序列化与解析对偶（分享出去再打开，配置不丢不改）', () => {
    const s = serializeSmartScreenerSearch({
      source: 'market',
      limit: 500,
      strategies: ['trend', 'volume_surge'],
      mode: 'or',
      topN: 30,
      adv: { 'trend.adx_min': 28 },
    })
    expect(s).toEqual({
      src: 'market',
      limit: 500,
      st: 'volume_surge,trend',
      mode: 'or',
      top: 30,
      adv: 'trend.adx_min:28',
    })
    expect(resolveSmartScreenerSearch(s)).toEqual(s)
  })
})

describe('29 因子分析参数深链（T-1349）', () => {
  it('默认参数不写任何键（地址栏干净）', () => {
    expect(resolveFactorSearch({})).toEqual({})
    expect(
      serializeFactorSearch({
        codes: [...FACTOR_DEFAULT_CODES],
        factor: 'momentum',
        days: 250,
        n_layers: 5,
        forward: 1,
      }),
    ).toEqual({})
  })

  it('代码列表逐个校验 6 位、去重保序、截到后端 50 只上限', () => {
    expect(resolveFactorSearch({ codes: '600519, 300750 ,abc,60051' })).toEqual({
      codes: '600519,300750',
    })
    // 去重后恰好等于后端缺省三只 → 不写键
    expect(resolveFactorSearch({ codes: '600519,600519,000001,300750' })).toEqual({})
    const many = Array.from({ length: 60 }, (_, i) => String(600000 + i))
    expect(resolveFactorSearch({ codes: many.join(',') }).codes?.split(',')).toHaveLength(50)
  })

  it('因子只认四个真实档位；momentum（默认）与非法值不写键', () => {
    for (const k of FACTOR_KEYS) {
      expect(resolveFactorSearch({ factor: k }), k).toEqual(k === 'momentum' ? {} : { factor: k })
    }
    expect(resolveFactorSearch({ factor: 'alpha101' })).toEqual({})
    expect(resolveFactorSearch({ factor: 123 })).toEqual({})
  })

  it('回看天数/分层数/持有期裁到后端同界，默认值不写', () => {
    expect(resolveFactorSearch({ days: 500 })).toEqual({ days: 500 })
    expect(resolveFactorSearch({ days: 5 })).toEqual({ days: 20 })
    expect(resolveFactorSearch({ days: 5000 })).toEqual({ days: 1000 })
    expect(resolveFactorSearch({ days: 250 })).toEqual({})
    expect(resolveFactorSearch({ layers: 3 })).toEqual({ layers: 3 })
    expect(resolveFactorSearch({ layers: 1 })).toEqual({ layers: 2 })
    expect(resolveFactorSearch({ layers: 99 })).toEqual({ layers: 10 })
    expect(resolveFactorSearch({ layers: 5 })).toEqual({})
    expect(resolveFactorSearch({ forward: 5 })).toEqual({ forward: 5 })
    expect(resolveFactorSearch({ forward: 99 })).toEqual({ forward: 20 })
    // 0 裁到下限 1，恰好等于默认值 → 不写键（不是漏裁）
    expect(resolveFactorSearch({ forward: 0 })).toEqual({})
    expect(resolveFactorSearch({ forward: 1 })).toEqual({})
    expect(resolveFactorSearch({ days: 'abc' })).toEqual({})
  })

  it('序列化与解析对偶（分享出去再打开，那组参数一个不丢）', () => {
    const s = serializeFactorSearch({
      codes: ['300750', '600519', '000001'],
      factor: 'reversal',
      days: 500,
      n_layers: 3,
      forward: 5,
    })
    expect(s).toEqual({
      codes: '300750,600519,000001',
      factor: 'reversal',
      days: 500,
      layers: 3,
      forward: 5,
    })
    expect(resolveFactorSearch(s)).toEqual(s)
  })
})

describe('30 财报猎手深链（T-1350）', () => {
  it('默认状态不写任何键（地址栏干净）', () => {
    expect(resolveFinancialHunterSearch({})).toEqual({})
    expect(serializeFinancialHunterSearch({ scanned: false })).toEqual({})
  })

  it('代码须 6 位；报表只认资产负债表/现金流量表（默认利润表不写）', () => {
    expect(resolveFinancialHunterSearch({ code: '000002' })).toEqual({ code: '000002' })
    expect(resolveFinancialHunterSearch({ code: '60051' })).toEqual({})
    expect(resolveFinancialHunterSearch({ report: 'balance' })).toEqual({ report: 'balance' })
    expect(resolveFinancialHunterSearch({ report: 'cash' })).toEqual({ report: 'cash' })
    expect(resolveFinancialHunterSearch({ report: 'income' })).toEqual({})
    expect(resolveFinancialHunterSearch({ report: 'equity' })).toEqual({})
  })

  it('报告期只认季末（后端非季末直接 422）', () => {
    expect(resolveFinancialHunterSearch({ period: '20260930' })).toEqual({ period: '20260930' })
    expect(resolveFinancialHunterSearch({ period: '20260331' })).toEqual({ period: '20260331' })
    expect(resolveFinancialHunterSearch({ period: '20260131' })).toEqual({})
    expect(resolveFinancialHunterSearch({ period: '2026' })).toEqual({})
    expect(resolveFinancialHunterSearch({ period: 'abc' })).toEqual({})
  })

  it('最小幅度：0（默认）不写，越界丢弃而非裁剪（后端越界是 422，不能记录一个从未跑成的阈值）', () => {
    expect(resolveFinancialHunterSearch({ min_pct: 50 })).toEqual({ min_pct: 50 })
    expect(resolveFinancialHunterSearch({ min_pct: '-50' })).toEqual({ min_pct: -50 })
    expect(resolveFinancialHunterSearch({ min_pct: HUNTER_MIN_PCT_MAX })).toEqual({
      min_pct: HUNTER_MIN_PCT_MAX,
    })
    expect(resolveFinancialHunterSearch({ min_pct: 0 })).toEqual({})
    expect(resolveFinancialHunterSearch({ min_pct: 999 })).toEqual({})
    expect(resolveFinancialHunterSearch({ min_pct: -999 })).toEqual({})
    expect(resolveFinancialHunterSearch({ min_pct: 'abc' })).toEqual({})
  })

  it('信号级别：默认「利好+偏多」不写，空集写 all（后端 if signals 才过滤，省略会被读成默认）', () => {
    expect(resolveFinancialHunterSearch({ signals: '偏多,利好' })).toEqual({})
    expect(resolveFinancialHunterSearch({ signals: '利好' })).toEqual({ signals: '利好' })
    expect(resolveFinancialHunterSearch({ signals: '偏多,利好,利空' })).toEqual({
      signals: '利好,偏多,利空',
    })
    expect(resolveFinancialHunterSearch({ signals: HUNTER_SIGNALS_ALL })).toEqual({
      signals: HUNTER_SIGNALS_ALL,
    })
    expect(resolveFinancialHunterSearch({ signals: '' })).toEqual({})
    expect(resolveFinancialHunterSearch({ signals: '垃圾级别' })).toEqual({})
  })

  it('信号白名单与 schema 的五档逐值对齐（后端加档位时这里会红）', () => {
    expect([...HUNTER_SIGNALS]).toEqual([...EARNINGS_SIGNAL_ORDER])
  })

  it('scanned 只认真值写法；序列化与解析对偶', () => {
    expect(resolveFinancialHunterSearch({ scanned: '1' })).toEqual({ scanned: true })
    expect(resolveFinancialHunterSearch({ scanned: true })).toEqual({ scanned: true })
    expect(resolveFinancialHunterSearch({ scanned: '0' })).toEqual({})
    const s = serializeFinancialHunterSearch({
      code: '000002',
      report: 'cash',
      period: '20260331',
      min_pct: 30,
      signals: '利好',
      scanned: true,
    })
    expect(s).toEqual({
      code: '000002',
      report: 'cash',
      period: '20260331',
      min_pct: 30,
      signals: '利好',
      scanned: true,
    })
    expect(resolveFinancialHunterSearch(s)).toEqual(s)
  })
})

describe('31 QuantAgent 深链（T-1352）', () => {
  const TASK = '3f2b8c1e-9d4a-4b6f-8c2d-7e5a1b0f9c33'

  it('默认状态不写任何键（600519 / auto / 浏览器与 RAG 开 / 不强制复核）', () => {
    expect(resolveQuantAgentSearch({})).toEqual({})
    expect(
      serializeQuantAgentSearch({
        ticker: '600519',
        engine: 'auto',
        browser: true,
        rag: true,
        human: false,
        task: null,
      }),
    ).toEqual({})
  })

  it('task 只认后端 uuid4 形状（不制造 404 链接）', () => {
    expect(resolveQuantAgentSearch({ task: TASK })).toEqual({ task: TASK })
    expect(resolveQuantAgentSearch({ task: 't1' })).toEqual({})
    expect(resolveQuantAgentSearch({ task: 123 })).toEqual({})
  })

  it('代码须 6 位；编排引擎只认四个，auto 默认不写', () => {
    expect(resolveQuantAgentSearch({ ticker: '000002' })).toEqual({ ticker: '000002' })
    expect(resolveQuantAgentSearch({ ticker: '60051' })).toEqual({})
    expect(resolveQuantAgentSearch({ engine: 'crewai' })).toEqual({ engine: 'crewai' })
    expect(resolveQuantAgentSearch({ engine: 'auto' })).toEqual({})
    expect(resolveQuantAgentSearch({ engine: 'magic' })).toEqual({})
  })

  it('三个开关只在偏离默认时写（浏览器/RAG 关才有键，人工复核开才有键）', () => {
    expect(resolveQuantAgentSearch({ browser: '0' })).toEqual({ browser: false })
    expect(resolveQuantAgentSearch({ browser: false })).toEqual({ browser: false })
    expect(resolveQuantAgentSearch({ browser: '1' })).toEqual({})
    expect(resolveQuantAgentSearch({ rag: 'false' })).toEqual({ rag: false })
    expect(resolveQuantAgentSearch({ human: '1' })).toEqual({ human: true })
    expect(resolveQuantAgentSearch({ human: '0' })).toEqual({})
  })

  it('序列化与解析对偶（发起成功写进去的链接，重开是同一视图）', () => {
    const s = serializeQuantAgentSearch({
      task: TASK,
      ticker: '000002',
      engine: 'langgraph',
      browser: false,
      rag: false,
      human: true,
    })
    expect(s).toEqual({
      task: TASK,
      ticker: '000002',
      engine: 'langgraph',
      browser: false,
      rag: false,
      human: true,
    })
    expect(resolveQuantAgentSearch(s)).toEqual(s)
  })
})

describe('32 决策问答深链（T-1353）', () => {
  it('空串 / 纯空白 / 非字符串 / 超长问题都不写键（地址栏不留空壳）', () => {
    expect(resolveDecisionQaSearch({ q: '今天仓位多少？' })).toEqual({ q: '今天仓位多少？' })
    expect(resolveDecisionQaSearch({ q: '   ' })).toEqual({})
    expect(resolveDecisionQaSearch({ q: '' })).toEqual({})
    expect(resolveDecisionQaSearch({ q: 123 })).toEqual({})
    expect(resolveDecisionQaSearch({})).toEqual({})
    const tooLong = '问'.repeat(DECISION_QA_QUERY_MAX + 1)
    expect(resolveDecisionQaSearch({ q: tooLong })).toEqual({})
    const atLimit = '问'.repeat(DECISION_QA_QUERY_MAX)
    expect(resolveDecisionQaSearch({ q: atLimit })).toEqual({ q: atLimit })
  })

  it('序列化与解析对偶；前后空白归一后再写键', () => {
    const s = serializeDecisionQaSearch('  今天仓位多少？ ')
    expect(s).toEqual({ q: '今天仓位多少？' })
    expect(resolveDecisionQaSearch(s)).toEqual(s)
    expect(serializeDecisionQaSearch('  ')).toEqual({})
    expect(serializeDecisionQaSearch(undefined)).toEqual({})
  })
})

describe('33 持仓中心深链（T-1354）', () => {
  it('默认不写键；view 只认三段（positions 默认不写）', () => {
    expect(resolvePortfolioSearch({})).toEqual({})
    expect(resolvePortfolioSearch({ view: 'positions' })).toEqual({})
    expect(resolvePortfolioSearch({ view: 'attribution' })).toEqual({ view: 'attribution' })
    expect(resolvePortfolioSearch({ view: 'landing' })).toEqual({ view: 'landing' })
    expect(resolvePortfolioSearch({ view: 'magic' })).toEqual({})
    expect(resolvePortfolioSearch({ view: 123 })).toEqual({})
  })

  it('source 只在 landing 下有语义：其它视图里是废键，读取即丢弃', () => {
    expect(resolvePortfolioSearch({ view: 'landing', source: 'equal' })).toEqual({
      view: 'landing',
      source: 'equal',
    })
    expect(resolvePortfolioSearch({ view: 'landing', source: 'recommend' })).toEqual({
      view: 'landing',
    })
    expect(resolvePortfolioSearch({ view: 'landing', source: 'magic' })).toEqual({
      view: 'landing',
    })
    expect(resolvePortfolioSearch({ view: 'attribution', source: 'user' })).toEqual({
      view: 'attribution',
    })
    expect(resolvePortfolioSearch({ source: 'user' })).toEqual({})
  })

  it('序列化与解析对偶（切到归因时 source 自动丢弃，地址栏不留废键）', () => {
    const s = serializePortfolioSearch('landing', 'user')
    expect(s).toEqual({ view: 'landing', source: 'user' })
    expect(resolvePortfolioSearch(s)).toEqual(s)
    expect(serializePortfolioSearch('attribution', 'user')).toEqual({ view: 'attribution' })
    expect(serializePortfolioSearch('positions', 'recommend')).toEqual({})
  })
})
