import { useQuery } from '@tanstack/react-query'
import type { ResearchDeep } from '@/api/schemas/stock'
import { getResearchDeep } from '@/api/stock'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { fmtNum } from '@/lib/format'
import { inkForCell } from '@/lib/domainColor'
import { useCompositeTask } from '../scoreTask'
import { CompositeSection } from './CompositeSection'
import { StockVideos } from './StockVideos'

/**
 * deep 子视图：
 *  - 上：/read/research-deep 的轻量同步技术快照（价格/PE/均线/振幅等），快速可见；
 *  - 中：analysis 后台任务的 56 键深度结果（复用 scoreTask 模块级任务态与 CompositeSection），
 *    用户点「生成深度分析」才发起，和五维综合评分共用同一份结果，不重复跑任务；
 *  - 下：相关视频。
 *
 * 诚实边界：同步/异步两条链路独立；任一链路缺失只影响自身，不补 0、不伪造分数；
 * 任务进行中/失败/超时均如实提示。
 */
const DEEP_META = new Set(['code', 'name', 'industry', 'date', 'note', 'period', 'deep_analysis_available'])

/**
 * research-deep 技术字段的中文名 + 释义（hint）+ 具体使用场景（use）。
 *
 * 2026-12-13 老板反馈：这一栏全是 price / pe_ttm / ma5 这类英文 key，用户既不知道
 * 是什么、也不知道拿来干什么。这里只做展示层翻译，后端契约 key 保持不变（行上留
 * data-field 与 title 便于排查）；未登记的新键如实回退显示原 key 并标「暂无解读」，
 * 不臆造口径。数值口径见 backend/api/read_routes.py::_w4c_deep_tech / research_deep。
 *
 * use 一律写「拿来对比什么、看到什么算异常」的观察口径，不写买卖指令——本页是行情
 * 快照，不是投资建议（与「非未来收益保证」同一诚实红线）。
 */
const DEEP_FIELD_META: Record<string, { label: string; hint: string; use: string }> = {
  price: {
    label: '现价',
    hint: '最新成交价，下方收益与估值都按它折算',
    use: '和自己的买入成本比算浮盈浮亏；和 20/60 日均线比，判断现在是在追高还是回踩',
  },
  pe_ttm: {
    label: '市盈率（TTM）',
    hint: '股价 ÷ 最近 12 个月每股收益；越高越贵，亏损股为负不可比',
    use: '只在同行业内横着比（银行和白酒不可比）；再和它自己过去几年的估值区间比，看现在是偏贵还是偏便宜',
  },
  pb: {
    label: '市净率',
    hint: '股价 ÷ 每股净资产；小于 1 说明跌破净资产，金融/周期股常看',
    use: '银行/券商/地产/钢铁这类重资产行业做同行比较；破净（<1）先看是不是行业性错杀，破净本身不等于便宜',
  },
  market_cap: {
    label: '总市值（亿元）',
    hint: '股价 × 总股本；决定它在指数与行业里的权重档位',
    use: '判断资金风格：千亿以上多跟指数/机构资金走，几十亿更受游资影响；同一题材里市值最小的弹性大、波动也大',
  },
  ma5: {
    label: '5 日均线',
    hint: '近 5 个交易日均价；收盘价站上算短线偏强',
    use: '短线持仓的成本参考线；跌破且当天收不回去，短线结构通常算转弱',
  },
  ma10: {
    label: '10 日均线',
    hint: '近 10 个交易日均价；短线趋势的分水岭',
    use: '判断一波反弹有没有走完：反弹站不上 10 日线，多半只是弱反抽',
  },
  ma20: {
    label: '20 日均线',
    hint: '近 20 个交易日均价（约一个月）；最常用的多空分界',
    use: '跟踪主升段：回踩 20 日线不破多为正常回调；有效跌破常视为阶段趋势转弱',
  },
  ma60: {
    label: '60 日均线',
    hint: '近 60 个交易日均价（约一个季度）；中期趋势方向',
    use: '区分「中期上涨中的回调」和「中期下跌中的反抽」；跌穿且 60 日线走平或向下时，中期趋势多已转弱',
  },
  amplitude: {
    label: '振幅（%）',
    hint: '(当日最高 − 最低) ÷ 昨收；越大说明当天波动越剧烈',
    use: '找异动日：振幅突然放大（如 >7%）往往伴随多空分歧；低振幅横盘多是等方向，不适合追',
  },
  turnover: {
    label: '换手率（%）',
    hint: '成交量 ÷ 流通股本；越高说明筹码换手越活跃',
    use: '低位突然放量高换手，说明有新资金进场；高位高换手要留意派发；换手长期低于 1% 的票流动性差，进出成本高',
  },
}

function deepLabel(key: string): string {
  return DEEP_FIELD_META[key]?.label ?? key
}


export function DeepView({ code, name }: { code: string; name?: string | null }) {
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['read', 'research-deep', code],
    queryFn: () => getResearchDeep(code),
    enabled: /^\d{6}$/.test(code),
    staleTime: 5 * 60_000,
  })
  const techKeys = data ? Object.keys(data).filter((k) => !DEEP_META.has(k)) : []

  return (
    <>
      <Card title="深度分析 · 同步技术快照">
        <QueryState
          isLoading={isLoading}
          isError={isError}
          error={error}
          isEmpty={!!data && techKeys.length === 0}
          emptyLabel="暂无同步技术快照"
          emptyHint="research-deep 未返回技术字段；下方异步深度分析仍可独立运行"
        >
          {data && techKeys.length > 0 ? <DeepBody data={data} /> : null}
        </QueryState>
      </Card>
      <AnalysisMeta code={code} />
      <CompositeSection
        code={code}
        title="深度分析（56 键异步任务）"
        ctaLabel="生成深度分析（异步约 10-30 秒）"
        intro="由后台 analysis 引擎计算五维评分、作战计划、新闻情绪、板块分析与数据透视；本页不自动发起。"
      />
      {/* 2026-12-05 补：v1 深度分析页底部的相关视频（搜索链接 + 外链内联播放） */}
      <StockVideos key={code} code={code} name={name} />
    </>
  )
}

/** 异步深度结果的元信息 / 数据来源 / 行情补充 / 告警（全部可选，缺失不渲染或显「—」）。 */
function AnalysisMeta({ code }: { code: string }) {
  const st = useCompositeTask(code)
  if (st.phase !== 'done' || !st.result) return null
  const r = st.result
  const provenance = (
    [
      ['行业', r.industry],
      ['板块', r.board],
      ['数据源', r.data_src],
      ['行情源', r.quote_src],
    ] as Array<[string, string | null | undefined]>
  ).filter(([, v]) => typeof v === 'string' && v.trim() !== '') as Array<[string, string]>
  const quotes: Array<[string, number | null | undefined]> = [
    ['昨收', r.prev_close],
    ['行情昨收', r.q_prev],
    ['今开', r.q_open],
    ['今日最高', r.q_high],
    ['今日最低', r.q_low],
    ['昨日成交量', r.vol_prev],
  ]
  const hasQuote = quotes.some(([, v]) => typeof v === 'number')
  const warnings = r._warnings ?? []
  if (provenance.length === 0 && !hasQuote && warnings.length === 0) return null

  return (
    <Card title="分析元信息与数据来源">
      {provenance.length > 0 && (
        <div className="flex flex-wrap gap-x-6 gap-y-2 text-body text-sf-ink-2">
          {provenance.map(([k, v]) => (
            <span key={k}>
              <span className="text-sf-ink-3">{`${k}：`}</span>
              {v}
            </span>
          ))}
        </div>
      )}
      {hasQuote && (
        <div className="mt-3 grid grid-cols-2 md:grid-cols-4 gap-3">
          {quotes.map(([k, v]) => (
            <Stat key={k} label={k} value={typeof v === 'number' ? fmtNum(v) : '—'} />
          ))}
        </div>
      )}
      {warnings.length > 0 && (
        <div role="status" className="mt-3 text-label text-sf-warn">
          {`数据告警（${warnings.length}）：${warnings.join('；')}`}
        </div>
      )}
    </Card>
  )
}

export function DeepBody({ data }: { data: ResearchDeep }) {
  const techKeys = Object.keys(data).filter((k) => !DEEP_META.has(k))
  if (techKeys.length === 0) {
    return (
      <div role="status" className="py-10 text-center text-body text-sf-ink-2">
        暂无同步技术快照
      </div>
    )
  }

  return (
    <CollapsibleCard
      title="深度技术字段"
      summary={(() => {
        const rec = data as Record<string, unknown>
        const cell = (k: string) => (typeof rec[k] === 'number' ? fmtNum(rec[k]) : '—')
        return `${deepLabel('price')} ${cell('price')} · ${deepLabel('pe_ttm')} ${cell('pe_ttm')} · ${deepLabel('ma5')} ${cell('ma5')}`
      })()}
      defaultOpen={true}
    >
      <p className="mb-2 text-label text-sf-ink-3">
        同步快照取自最新行情与日线，不是买卖建议；每行先写这个数是什么，再写在什么场景下拿它做比较。
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-body border-collapse">
          <caption className="sr-only">
            {`个股同步技术指标（中文名对应后端字段：${techKeys.join(' / ')}）`}
          </caption>
          <thead>
            <tr className="text-label text-sf-ink-3 border-b border-sf-line">
              <th scope="col" className="text-left py-2 pr-3 font-normal whitespace-nowrap">指标</th>
              <th scope="col" className="text-left py-2 pr-3 font-normal tabular-nums">数值</th>
              <th scope="col" className="text-left py-2 pl-3 font-normal">怎么看</th>
            </tr>
          </thead>
          <tbody className="text-sf-ink-2">
            {techKeys.map((k) => {
              const v = (data as Record<string, unknown>)[k]
              return (
                <tr key={k} data-field={k} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                  <th
                    scope="row"
                    title={k}
                    className="text-left py-1.5 pr-3 font-normal text-sf-ink whitespace-nowrap"
                  >
                    {deepLabel(k)}
                  </th>
                  <td
                    className="py-1.5 pr-3 tabular-nums whitespace-nowrap"
                    style={typeof v === 'number' ? { color: inkForCell(k, v) } : undefined}
                  >
                    {fmtNum(v)}
                  </td>
                  <td className="py-1.5 pl-3 text-label">
                    <span className="block text-sf-ink-2">
                      {DEEP_FIELD_META[k]?.hint ?? '该字段暂无中文解读'}
                    </span>
                    {DEEP_FIELD_META[k] ? (
                      <span className="mt-0.5 block text-sf-ink-3">
                        {`用在：${DEEP_FIELD_META[k].use}`}
                      </span>
                    ) : null}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </CollapsibleCard>
  )
}
