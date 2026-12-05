import type { CompositeResult } from '../scoreTask'

/**
 * 20/24 深度分析 · 情报面多空归因（2026-12-05 补）。
 *
 * 口径对齐 v1 `modules/stock_analysis_helpers.py`：
 *  - `_build_rise_fall_factors`：利好/利空清单（1–3 星强度，前两名标「核心」）；
 *  - `_build_logic_lists`：利好逻辑 / 利空逻辑 / 致命风险（叙事级 + 高置信风险）。
 *
 * 与 v1 的差异（刻意更保守）：v1 对缺失字段用默认值（trend_score=50、vol_ratio=1 等）
 * 继续套规则；本实现只在**字段真实返回**时参与判定，缺失项不生成对应结论，避免
 * 用假设值编造多空理由。清单为空时给「暂无明显…」的诚实默认项。
 *
 * 配色：个股研究页报告体「绿涨红跌」——利好=--color-doc-up（绿）、利空/风险=--color-doc-down（红）。
 */

export interface FactorItem {
  title: string
  desc: string
  stars: number
  tag?: string
}

export interface LogicItem {
  title: string
  desc: string
  core: boolean
}

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

function patternNames(r: CompositeResult): string[] {
  return (r.patterns ?? [])
    .map((p) => (typeof p === 'string' ? p : String(p.name ?? '')))
    .filter((s) => s.length > 0)
}

const BULL_WORDS = ['底', '金叉', '突破', '阳', '多', '红三', '启明']
const BEAR_WORDS = ['顶', '死叉', '跌破', '阴', '空', '黑三', '乌云']

function hasWord(name: string, words: string[]): boolean {
  return words.some((w) => name.includes(w))
}

/** v1 `_build_rise_fall_factors` 的等价实现（缺失字段不参与判定）。 */
export function buildRiseFallFactors(r: CompositeResult): { rise: FactorItem[]; fall: FactorItem[] } {
  const rise: FactorItem[] = []
  const fall: FactorItem[] = []

  const arrangement = r.trend?.arrangement ?? ''
  const trendScore = num(r.trend?.trend_score)
  const volRatio = num(r.volume_info?.vol_ratio)
  const sectorScore = num(r.sector_score)
  const short = num(r.technical_profile?.short)
  const mid = num(r.technical_profile?.mid)
  const long = num(r.technical_profile?.long)
  const r5 = num(r.momentum?.returns?.['5日'])
  const r20 = num(r.momentum?.returns?.['20日'])
  const deviation = num(r.deviation)
  const pos52 = num(r.pos52)
  const current = num(r.current_price)
  const support = num(r.support)
  const resistance = num(r.resistance)
  const news = r.news_rows ?? []
  const posNews = news.filter((n) => n.sentiment === '正面')
  const negNews = news.filter((n) => n.sentiment === '负面')
  const names = patternNames(r)
  const bullPatterns = names.filter((n) => hasWord(n, BULL_WORDS))
  const bearPatterns = names.filter((n) => hasWord(n, BEAR_WORDS))

  // ── 上涨因素 ──
  if (arrangement === '多头排列') {
    rise.push({ title: '均线多头排列', desc: '短期/中期/长期均线呈多头排列，5日/10日/20日MA向上发散，趋势方向向上，支撑逐级抬升。', stars: 3 })
  } else if (arrangement === '震荡偏多') {
    rise.push({ title: '均线震荡偏多', desc: '均线系统总体偏向多头，价格运行于主要均线上方，但尚未完全发散。', stars: 2 })
  }
  if (trendScore !== null && trendScore >= 60) {
    rise.push({ title: '趋势动能偏强', desc: `趋势得分 ${trendScore.toFixed(0)}，价格运行在强势区间，短期均线斜率为正，回调受支撑。`, stars: trendScore >= 75 ? 3 : 2 })
  }
  if (volRatio !== null && volRatio >= 1.3) {
    rise.push({ title: '量能明显放大', desc: `量比 ${volRatio.toFixed(2)}，成交量高于近期平均水平 ${(volRatio * 100 - 100).toFixed(0)}%，资金关注度提升，量价配合健康。`, stars: volRatio >= 2 ? 3 : 2 })
  }
  if (sectorScore !== null && sectorScore >= 60) {
    rise.push({ title: '所属板块强势', desc: `板块强度得分 ${sectorScore.toFixed(0)}，行业热度居前，板块内资金流入明显，龙头带动效应突出。`, stars: sectorScore >= 75 ? 3 : 2 })
  }
  if (posNews.length > 0) {
    rise.push({ title: '正面新闻催化', desc: `检测到 ${posNews.length} 条正面新闻，最新一条：${String(posNews[0].title ?? '').slice(0, 36)}...，形成事件催化，提升市场风险偏好。`, stars: 2 })
  }
  if (current !== null && resistance !== null && current > 0 && resistance > current && (resistance - current) / current < 0.03) {
    rise.push({ title: '临近压力位', desc: `现价 ¥${current.toFixed(2)} 已接近压力 ¥${resistance.toFixed(2)}（距突破仅 ${(((resistance - current) / current) * 100).toFixed(1)}%），突破后有望打开上行空间。`, stars: 2 })
  }
  if (short !== null && mid !== null && long !== null && short >= 65 && mid >= 55) {
    rise.push({ title: '短中期共振向上', desc: `短期 ${short.toFixed(0)} 分 / 中期 ${mid.toFixed(0)} 分 / 长期 ${long.toFixed(0)} 分，多周期信号共振，方向一致。`, stars: 3 })
  }
  if (r5 !== null && r20 !== null && r5 > 0 && r20 > 0) {
    rise.push({ title: '近期收益为正', desc: `5日 ${r5 >= 0 ? '+' : ''}${r5.toFixed(2)}% / 20日 ${r20 >= 0 ? '+' : ''}${r20.toFixed(2)}%，短期与中期收益均录得上涨，跑赢同期大盘基准概率较高。`, stars: r5 + r20 < 10 ? 2 : 3 })
  }
  if (deviation !== null && deviation < -5) {
    rise.push({ title: '乖离率偏低', desc: `现价相对 MA20 偏离 ${deviation > 0 ? '+' : ''}${deviation.toFixed(1)}%，短期超跌，存在技术性修复机会。`, stars: 2 })
  }
  if (pos52 !== null && pos52 < 20) {
    rise.push({ title: '处于52周低位', desc: `当前价处于近 52 周价格区间底部（${pos52.toFixed(0)}%），估值/价格安全边际较高。`, stars: 2 })
  }
  if (bullPatterns.length > 0) {
    rise.push({ title: `K线形态积极：${bullPatterns[0]}`, desc: `近期形成 ${bullPatterns.slice(0, 3).join('、')} 等偏多技术形态，短期结构改善。`, stars: 2 })
  }

  // ── 下跌因素 ──
  if (arrangement === '空头排列') {
    fall.push({ title: '均线空头排列', desc: '短期/中期/长期均线呈空头排列，5日/10日/20日MA向下发散，趋势方向向下。', stars: 3 })
  } else if (arrangement === '震荡偏空') {
    fall.push({ title: '均线震荡偏空', desc: '均线系统总体偏向空头，价格运行于主要均线下方，支撑尚不明显。', stars: 2 })
  }
  if (trendScore !== null && trendScore <= 40) {
    fall.push({ title: '趋势动能偏弱', desc: `趋势得分 ${trendScore.toFixed(0)}，价格运行在弱势区间，反弹受阻，重心下移。`, stars: trendScore <= 30 ? 3 : 2 })
  }
  if (volRatio !== null && volRatio <= 0.8) {
    fall.push({ title: '量能持续萎缩', desc: `量比 ${volRatio.toFixed(2)}，成交量低于近期平均水平 ${(100 - volRatio * 100).toFixed(0)}%，交投清淡，缺乏资金关注。`, stars: volRatio <= 0.5 ? 3 : 2 })
  }
  if (sectorScore !== null && sectorScore <= 40) {
    fall.push({ title: '所属板块弱势', desc: `板块强度得分 ${sectorScore.toFixed(0)}，行业热度靠后，板块内资金流出，龙头走弱。`, stars: sectorScore <= 30 ? 3 : 2 })
  }
  if (negNews.length > 0) {
    fall.push({ title: '负面新闻压制', desc: `检测到 ${negNews.length} 条负面新闻，最新一条：${String(negNews[0].title ?? '').slice(0, 36)}...，构成情绪压制与事件风险。`, stars: 2 })
  }
  if (current !== null && support !== null && current > 0 && support > 0 && current < support) {
    fall.push({ title: '跌破支撑位', desc: `现价 ¥${current.toFixed(2)} 已跌破支撑 ¥${support.toFixed(2)}，技术形态走弱，下方空间可能打开。`, stars: 3 })
  }
  if (short !== null && mid !== null && long !== null && short <= 40 && mid <= 50) {
    fall.push({ title: '短中期共振向下', desc: `短期 ${short.toFixed(0)} 分 / 中期 ${mid.toFixed(0)} 分 / 长期 ${long.toFixed(0)} 分，多周期信号偏空，方向一致。`, stars: 3 })
  }
  if (r5 !== null && r20 !== null && r5 < 0 && r20 < 0) {
    fall.push({ title: '近期收益为负', desc: `5日 ${r5.toFixed(2)}% / 20日 ${r20.toFixed(2)}%，短期与中期收益均录得下跌，弱于同期大盘基准。`, stars: Math.abs(r5 + r20) < 10 ? 2 : 3 })
  }
  if (deviation !== null && deviation > 5) {
    fall.push({ title: '乖离率偏高', desc: `现价相对 MA20 偏离 ${deviation > 0 ? '+' : ''}${deviation.toFixed(1)}%，短期超买，存在技术性回调压力。`, stars: 2 })
  }
  if (pos52 !== null && pos52 > 80) {
    fall.push({ title: '处于52周高位', desc: `当前价处于近 52 周价格区间顶部（${pos52.toFixed(0)}%），高位回调与获利回吐风险加大。`, stars: 2 })
  }
  if (bearPatterns.length > 0) {
    fall.push({ title: `K线形态偏空：${bearPatterns[0]}`, desc: `近期形成 ${bearPatterns.slice(0, 3).join('、')} 等偏空技术形态，短期结构转弱。`, stars: 2 })
  }

  if (rise.length === 0) {
    rise.push({ title: '暂无明显上涨驱动', desc: '当前未检测到强势的做多信号，建议结合大盘与板块综合判断。', stars: 1 })
  }
  if (fall.length === 0) {
    fall.push({ title: '暂无明显下跌风险', desc: '当前未检测到强势的做空信号，但需关注支撑与量能变化。', stars: 1 })
  }

  rise.sort((a, b) => b.stars - a.stars)
  fall.sort((a, b) => b.stars - a.stars)
  rise.forEach((f, i) => {
    f.tag = i < 2 ? '核心' : ''
  })
  fall.forEach((f, i) => {
    f.tag = i < 2 ? '核心' : ''
  })
  return { rise, fall }
}

/** v1 `_build_logic_lists` 的等价实现（缺失字段不参与判定）。 */
export function buildLogicLists(r: CompositeResult): {
  riseLogic: LogicItem[]
  fallLogic: LogicItem[]
  fatal: LogicItem[]
} {
  const riseLogic: LogicItem[] = []
  const fallLogic: LogicItem[] = []
  const fatal: LogicItem[] = []

  const verdict = r.verdict || '持有'
  const composite = num(r.composite)
  const arrangement = r.trend?.arrangement ?? ''
  const short = num(r.technical_profile?.short)
  const mid = num(r.technical_profile?.mid)
  const long = num(r.technical_profile?.long)
  const volRatio = num(r.volume_info?.vol_ratio)
  const sectorScore = num(r.sector_score)
  const newsScore = num(r.news_score)
  const r5 = num(r.momentum?.returns?.['5日'])
  const r20 = num(r.momentum?.returns?.['20日'])
  const deviation = num(r.deviation)
  const pos52 = num(r.pos52)
  const current = num(r.current_price)
  const support = num(r.support)
  const resistance = num(r.resistance)
  const news = r.news_rows ?? []
  const posNews = news.filter((n) => n.sentiment === '正面')
  const negNews = news.filter((n) => n.sentiment === '负面')
  const names = patternNames(r)
  const bullPatterns = names.filter((n) => hasWord(n, BULL_WORDS))
  const bearPatterns = names.filter((n) => hasWord(n, BEAR_WORDS))

  // ── 利好逻辑 ──
  if (verdict === '看多' && composite !== null) {
    riseLogic.push({ title: '综合研判看多', desc: `综合评分 ${composite.toFixed(0)} 分，系统判断当前处于偏多格局，建议以多头思路对待。`, core: true })
  }
  if (arrangement === '多头排列' || arrangement === '震荡偏多') {
    riseLogic.push({ title: '趋势结构完整', desc: `均线${arrangement}，价格运行在中长期均线上方，趋势方向向上，支撑逐级抬升。`, core: true })
  }
  if (short !== null && mid !== null && long !== null && short >= 65 && mid >= 55) {
    riseLogic.push({ title: '短中期共振向上', desc: `短期 ${short.toFixed(0)} 分 / 中期 ${mid.toFixed(0)} 分 / 长期 ${long.toFixed(0)} 分，多周期信号同向，方向一致性高。`, core: true })
  }
  if (volRatio !== null && volRatio >= 1.3) {
    riseLogic.push({ title: '资金放量推动', desc: `量比 ${volRatio.toFixed(2)}，成交量高于近期均值，资金关注度提升，量价配合健康。`, core: false })
  }
  if (sectorScore !== null && sectorScore >= 60) {
    riseLogic.push({ title: '板块景气向上', desc: `所属板块强度 ${sectorScore.toFixed(0)} 分，行业热度居前，龙头带动效应突出。`, core: true })
  }
  if (posNews.length > 0) {
    riseLogic.push({ title: '正面事件催化', desc: `检测到 ${posNews.length} 条正面新闻，事件驱动提升市场风险偏好。`, core: false })
  }
  if (bullPatterns.length > 0) {
    riseLogic.push({ title: `技术形态偏多：${bullPatterns[0]}`, desc: `近期出现 ${bullPatterns.slice(0, 3).join('、')} 等偏多信号，短期结构改善。`, core: false })
  }
  if (r5 !== null && r20 !== null && r5 > 0 && r20 > 0) {
    riseLogic.push({ title: '短期/中期收益为正', desc: `5日 +${r5.toFixed(2)}% / 20日 +${r20.toFixed(2)}%，价格重心上移，跑赢同期大盘概率较高。`, core: false })
  }
  if (current !== null && resistance !== null && current > 0 && resistance > current && (resistance - current) / current < 0.03) {
    riseLogic.push({ title: '临近压力位待突破', desc: `现价 ¥${current.toFixed(2)} 距压力 ¥${resistance.toFixed(2)} 仅 ${(((resistance - current) / current) * 100).toFixed(1)}%，突破后有望打开上行空间。`, core: false })
  }
  if (pos52 !== null && pos52 < 20) {
    riseLogic.push({ title: '价格处于低位区间', desc: `当前价处于近 52 周底部（${pos52.toFixed(0)}%），估值/价格安全边际较高。`, core: false })
  }
  if (riseLogic.length === 0) {
    riseLogic.push({ title: '暂无明确多头逻辑', desc: '当前未形成强一致性的做多叙事，建议等待更清晰的催化或支撑确认。', core: false })
  }

  // ── 利空逻辑 ──
  if (verdict === '看空' && composite !== null) {
    fallLogic.push({ title: '综合研判看空', desc: `综合评分 ${composite.toFixed(0)} 分，系统判断当前处于偏空格局，建议以防御思路对待。`, core: true })
  }
  if (arrangement === '空头排列' || arrangement === '震荡偏空') {
    fallLogic.push({ title: '趋势结构走弱', desc: `均线${arrangement}，价格运行在中长期均线下方，反弹受阻，重心下移。`, core: true })
  }
  if (short !== null && mid !== null && long !== null && short <= 40 && mid <= 50) {
    fallLogic.push({ title: '短中期共振向下', desc: `短期 ${short.toFixed(0)} 分 / 中期 ${mid.toFixed(0)} 分 / 长期 ${long.toFixed(0)} 分，多周期信号偏空，方向一致性高。`, core: true })
  }
  if (volRatio !== null && volRatio <= 0.8) {
    fallLogic.push({ title: '量能持续萎缩', desc: `量比 ${volRatio.toFixed(2)}，成交低于近期均值，交投清淡，缺乏资金承接。`, core: false })
  }
  if (sectorScore !== null && sectorScore <= 40) {
    fallLogic.push({ title: '板块景气向下', desc: `所属板块强度 ${sectorScore.toFixed(0)} 分，行业热度靠后，龙头走弱拖累个股。`, core: true })
  }
  if (negNews.length > 0) {
    fallLogic.push({ title: '负面事件压制', desc: `检测到 ${negNews.length} 条负面新闻，情绪面承压，构成事件风险。`, core: false })
  }
  if (bearPatterns.length > 0) {
    fallLogic.push({ title: `技术形态偏空：${bearPatterns[0]}`, desc: `近期出现 ${bearPatterns.slice(0, 3).join('、')} 等偏空信号，短期结构转弱。`, core: false })
  }
  if (r5 !== null && r20 !== null && r5 < 0 && r20 < 0) {
    fallLogic.push({ title: '短期/中期收益为负', desc: `5日 ${r5.toFixed(2)}% / 20日 ${r20.toFixed(2)}%，价格重心下移，弱于同期大盘。`, core: false })
  }
  if (current !== null && support !== null && current > 0 && support > 0 && current < support) {
    fallLogic.push({ title: '跌破关键支撑', desc: `现价 ¥${current.toFixed(2)} 已跌破支撑 ¥${support.toFixed(2)}，技术形态走弱，下方空间可能打开。`, core: true })
  }
  if (pos52 !== null && pos52 > 80) {
    fallLogic.push({ title: '价格处于高位区间', desc: `当前价处于近 52 周顶部（${pos52.toFixed(0)}%），获利回吐与高位回调风险加大。`, core: false })
  }
  if (fallLogic.length === 0) {
    fallLogic.push({ title: '暂无明确空头逻辑', desc: '当前未形成强一致性的做空叙事，但仍需关注支撑与量能变化。', core: false })
  }

  // ── 致命风险 ──
  if (current !== null && support !== null && volRatio !== null && current > 0 && support > 0 && current < support && volRatio >= 1.3) {
    fatal.push({ title: '破位放量杀跌', desc: `跌破支撑 ¥${support.toFixed(2)} 且量比 ${volRatio.toFixed(2)} 放大，空头主导，可能引发连锁止损。`, core: true })
  }
  if (short !== null && mid !== null && volRatio !== null && short <= 35 && mid <= 45 && volRatio <= 0.8) {
    fatal.push({ title: '空头共振+流动性枯竭', desc: '短中期趋势同步向下，且成交量萎缩，反弹无力，阴跌风险极高。', core: true })
  }
  if (pos52 !== null && volRatio !== null && deviation !== null && pos52 > 85 && (volRatio <= 0.8 || deviation > 5)) {
    fatal.push({ title: '高位滞涨/超买背离', desc: `处于 52 周高位（${pos52.toFixed(0)}%），量能不济或乖离过高，随时可能触发快速回调。`, core: true })
  }
  if (negNews.length > 0 && newsScore !== null && newsScore < 40) {
    fatal.push({ title: '负面新闻+情绪恶化', desc: `负面新闻叠加情绪得分低至 ${newsScore.toFixed(0)}，短期风险偏好骤降，易现恐慌抛售。`, core: true })
  }
  if (sectorScore !== null && sectorScore < 30) {
    fatal.push({ title: '板块系统性走弱', desc: `板块强度仅 ${sectorScore.toFixed(0)} 分，行业资金持续流出，个股难以独善其身。`, core: true })
  }
  if (fatal.length === 0) {
    fatal.push({ title: '暂未识别到致命风险', desc: '当前未触发高置信度的极端风险信号，但仍需遵守止损纪律与仓位管理。', core: false })
  }

  return { riseLogic: riseLogic.slice(0, 5), fallLogic: fallLogic.slice(0, 5), fatal: fatal.slice(0, 4) }
}

const UP = 'var(--color-doc-up)'
const DOWN = 'var(--color-doc-down)'

function stars(n: number): string {
  const k = Math.max(1, Math.min(3, n))
  return '★'.repeat(k) + '☆'.repeat(3 - k)
}

function FactorCard({ title, items, up }: { title: string; items: FactorItem[]; up: boolean }) {
  const accent = up ? UP : DOWN
  return (
    <div className="rounded-tile border border-sf-line bg-sf-surface p-3" style={{ borderLeft: `4px solid ${accent}` }}>
      <div className="mb-2 flex items-center gap-2">
        <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: accent }} />
        <h5 className="text-body font-semibold text-sf-ink">{title}</h5>
      </div>
      <div className="space-y-2">
        {items.slice(0, 8).map((f, i) => (
          <div key={`${f.title}-${i}`} className="flex gap-2">
            <span
              className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-label font-bold text-white"
              style={{ background: accent }}
            >
              {i + 1}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-body font-semibold text-sf-ink">
                  {f.tag ? (
                    <span className="mr-2 rounded px-1.5 py-0.5 text-label font-bold text-white" style={{ background: accent }}>
                      {f.tag}
                    </span>
                  ) : null}
                  {f.title}
                </span>
                <span className="whitespace-nowrap text-label font-semibold" style={{ color: accent }}>
                  {`强度 ${stars(f.stars)}`}
                </span>
              </div>
              <p className="mt-0.5 text-label text-sf-ink-2">{f.desc}</p>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function LogicCard({ title, items, danger }: { title: string; items: LogicItem[]; danger?: boolean }) {
  const accent = danger ? DOWN : title.includes('利好') ? UP : DOWN
  return (
    <div className="rounded-tile border border-sf-line bg-sf-surface p-3" style={{ borderLeft: `4px solid ${accent}` }}>
      <h5 className="mb-2 text-body font-semibold text-sf-ink">{title}</h5>
      <div className="space-y-2">
        {items.map((it, i) => (
          <div key={`${it.title}-${i}`} className="flex gap-2">
            <span
              className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-label font-bold text-white"
              style={{ background: accent }}
            >
              {i + 1}
            </span>
            <div className="min-w-0 flex-1">
              <div className="text-body font-semibold text-sf-ink">
                {it.core ? (
                  <span className="mr-2 rounded px-1.5 py-0.5 text-label font-bold text-white" style={{ background: accent }}>
                    核心
                  </span>
                ) : null}
                {it.title}
              </div>
              <p className="mt-0.5 text-label text-sf-ink-2">{it.desc}</p>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

export function FactorLists({ result }: { result: CompositeResult }) {
  const { rise, fall } = buildRiseFallFactors(result)
  const { riseLogic, fallLogic, fatal } = buildLogicLists(result)

  return (
    <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-body font-semibold text-sf-ink">🧩 情报面 · 多空归因</h4>
        <span className="text-label text-sf-ink-3">本地规则生成，非 AI 洞见</span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <FactorCard title="利好清单（全集）" items={rise} up />
        <FactorCard title="利空清单（全集）" items={fall} up={false} />
      </div>

      <div className="mt-3 grid grid-cols-1 lg:grid-cols-2 gap-3">
        <LogicCard title="利好逻辑" items={riseLogic} />
        <LogicCard title="利空逻辑" items={fallLogic} />
      </div>

      <div className="mt-3">
        <LogicCard title="致命风险（必须盯死）" items={fatal} danger />
      </div>

      <p className="mt-2 text-label text-sf-ink-3">
        多空归因由本地规则基于当日分析结果生成；缺失指标不参与判定，清单为空时如实给「暂无明显…」默认项，不编造理由。
      </p>
    </section>
  )
}
