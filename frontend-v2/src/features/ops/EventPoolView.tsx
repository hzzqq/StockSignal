import type { EChartsOption } from 'echarts'
import { useState } from 'react'
import {
  serializeAnnouncementsSearch,
  type AnnouncementsRouteSearch,
} from '@/lib/deeplink'
import { useQuery } from '@tanstack/react-query'
import type { EventPool, EventLongList, EventCompare, Announcements } from '@/api/schemas/read'
import { getAnnouncements } from '@/api/read'
import { useEventCompare, useEventPool, useEventLongList } from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { Select } from '@/shared/ui/Field'
import { EChart } from '@/shared/charts/EChart'
import { CHART, DOM_COLOR } from '@/shared/charts/palette'
import { fmtNum } from '@/lib/format'
import { SectionTitle } from '@/shared/ui/EmphasisText'

/**
 * W3 后续簇 · 事件因子池页（/events）。
 * 数据源：getEventPool → /api/v2/read/event-pool → data/event_pool_brief.json。
 *
 * 诚实红线：原始文件的 note 是「统计意义上的超额收益概率排序，非买卖指令」，
 * 必须原样带出；本页只展示既有排序结果，不产生买卖指令、不补目标价、不包装成荐股。
 * 字段缺失一律 fmtNum → '—'，禁止 `?? 0` 兜底。
 */
/** 60 事件对比分析：信号极性 × 当日市场广度截面对照 + 红盘率趋势背景。 */
function EventCompareSection() {
  const q = useEventCompare()
  const d: EventCompare | undefined = q.data
  const c = d?.compare
  const kindColor: Record<string, string> = {
    momentum: DOM_COLOR.up,
    contrarian: DOM_COLOR.accent,
    diverge_hot: DOM_COLOR.down,
    cautious: DOM_COLOR.warn,
    unknown: DOM_COLOR.ink3,
  }
  const color = kindColor[c?.alignment_kind ?? 'unknown'] ?? DOM_COLOR.ink3
  const trend = d?.trend
  const hasTrend = !!trend?.available && !!trend.dates && trend.dates.length > 0
  const trendOption: EChartsOption | null = hasTrend
    ? {
        backgroundColor: 'transparent',
        tooltip: { trigger: 'axis' },
        grid: { left: 44, right: 20, top: 20, bottom: 28 },
        xAxis: {
          type: 'category',
          data: trend?.dates ?? [],
          axisLabel: { color: CHART.ink2 },
          axisLine: { lineStyle: { color: CHART.line } },
        },
        yAxis: {
          type: 'value',
          min: 0,
          max: 100,
          axisLabel: { color: CHART.ink2 },
          splitLine: { lineStyle: { color: CHART.line } },
        },
        series: [
          {
            type: 'line',
            data: trend?.red_ratio ?? [],
            showSymbol: false,
            lineStyle: { color: CHART.accent, width: 1.5 },
            markLine: {
              silent: true,
              symbol: 'none',
              data: [{ yAxis: 50 }],
              lineStyle: { color: CHART.ink3, type: 'dashed' },
              label: { formatter: '50% 多空线', color: CHART.ink3 },
            },
          },
        ],
      }
    : null

  return (
    <Card title="🧭 信号 × 广度对照">
      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={!!d && !d.available && !c}
        emptyLabel="对照数据不可用"
        emptyHint={d?.reason ?? '事件池与广度均未取到'}
        onRetry={() => q.refetch()}
        retrying={q.isRefetching}
      >
        {c ? (
          <div className="space-y-3">
            <div
              className="rounded-tile border px-3 py-2 text-body"
              style={{ borderColor: color, color }}
            >
              <span className="font-semibold">{c.alignment ?? '未知（数据不足）'}</span>
              <span className="ml-2 text-label opacity-80">
                判定只基于「看多信号占比」与「当日红盘率」，不含未来预测。
              </span>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <Stat label="信号数" value={fmtNum(c.n)} sub={`数据日 ${c.pool_date ?? '—'}`} />
              <Stat label="看多 / 看空" value={`${fmtNum(c.bull)} / ${fmtNum(c.bear)}`} sub={`看多占比 ${fmtNum(c.bull_pct)}%`} />
              <Stat
                label="当日红盘率"
                value={c.red_ratio === null || c.red_ratio === undefined ? '—' : `${fmtNum(c.red_ratio)}%`}
                sub={`广度日 ${c.breadth_date ?? '—'}`}
              />
              <Stat
                label="信号强度均值"
                value={`${fmtNum(c.bull_score_avg)} / ${fmtNum(c.bear_score_avg)}`}
                sub="看多 / 看空"
              />
            </div>

            {d?.rows && d.rows.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-body border-collapse">
                  <caption className="sr-only">事件池信号明细：排名、代码、信号、强度、来源、当日红盘率</caption>
                  <thead>
                    <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                      <th className="text-left py-1 pr-2 font-medium">排名</th>
                      <th className="text-left py-1 pr-2 font-medium">代码</th>
                      <th className="text-left py-1 pr-2 font-medium">信号</th>
                      <th className="text-right py-1 pr-2 font-medium">强度</th>
                      <th className="text-left py-1 pr-2 font-medium">来源</th>
                      <th className="text-right py-1 pr-2 font-medium">当日红盘率</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.rows.map((r, i) => {
                      const sig = r.signal ?? '—'
                      const sigColor = sig === '看多' ? DOM_COLOR.up : sig === '看空' ? DOM_COLOR.down : DOM_COLOR.ink2
                      return (
                        <tr key={`${r.symbol ?? 'x'}-${i}`} className="border-b border-sf-line/60">
                          <td className="py-1 pr-2 text-sf-ink-3">{fmtNum(r.rank)}</td>
                          <td className="py-1 pr-2 font-mono">{r.symbol ?? '—'}</td>
                          <td className="py-1 pr-2" style={{ color: sigColor }}>{sig}</td>
                          <td className="py-1 pr-2 text-right tabular-nums">{fmtNum(r.score)}</td>
                          <td className="py-1 pr-2 text-sf-ink-3">{r.source ?? '—'}</td>
                          <td className="py-1 pr-2 text-right tabular-nums">
                            {r.market_red_ratio === null || r.market_red_ratio === undefined
                              ? '—'
                              : `${fmtNum(r.market_red_ratio)}%`}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="text-xs text-sf-ink-3">事件因子池为空或不可用，无可对照信号。</div>
            )}

            <div>
              <div className="text-label text-sf-ink-3 mb-1">全市场红盘率趋势（市场背景）</div>
              {trendOption ? (
                <EChart option={trendOption} height={260} />
              ) : (
                <div className="text-xs text-sf-ink-3">
                  {trend?.note || '暂无足够广度历史生成红盘率趋势。'}
                </div>
              )}
            </div>

            <p className="text-label text-sf-ink-3">
              {d?.note ?? '信号池为离线快照；仅做截面对照，不做事件→股价因果回测。'}
            </p>
          </div>
        ) : null}
      </QueryState>
    </Card>
  )
}

const ANNOUNCEMENT_TYPES = [
  '全部', '重大事项', '财务报告', '融资公告', '风险提示', '资产重组', '信息变更', '持股变动',
] as const

function isHttpUrl(url: string): boolean {
  return /^https?:\/\//i.test(url.trim())
}

/** 60 页公告速览：东方财富公告大全（日期 + 报告类型），失败诚实降级、空结果不报错。
 *  T-1345：日期与报告类型进 URL（?ann_date=&ann_type=），分享即同一天/同一类型。 */
function AnnouncementsSection({
  search,
  onSearchChange,
}: {
  search?: AnnouncementsRouteSearch
  onSearchChange?: (s: AnnouncementsRouteSearch) => void
} = {}) {
  const [date, setDate] = useState(search?.ann_date ?? '')
  const [symbol, setSymbol] = useState<string>(search?.ann_type ?? '重大事项')
  const q = useQuery({
    queryKey: ['read', 'announcements', date, symbol],
    queryFn: () => getAnnouncements({ date: date || undefined, type: symbol, limit: 50 }),
    staleTime: 10 * 60_000,
    retry: false,
  })
  const d: Announcements | undefined = q.data
  const types = d && d.types.length > 0 ? d.types : [...ANNOUNCEMENT_TYPES]
  const topTypes = d
    ? Object.entries(d.by_type).sort((a, b) => b[1] - a[1]).slice(0, 4)
    : []
  const unavailable = !!d && !d.available

  return (
    <Card title="📰 公告速览（东方财富公告大全）">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <label className="flex flex-col gap-1 text-label text-sf-ink-3">
          公告日期（留空 = 服务器当天）
          <input
            type="date"
            value={date}
            onChange={(e) => {
              const next = e.target.value
              setDate(next)
              onSearchChange?.(serializeAnnouncementsSearch(next, symbol))
            }}
            className="rounded-tile border border-sf-line bg-sf-surface px-2 py-1.5 text-body text-sf-ink"
          />
        </label>
        <Select
          label="报告类型"
          value={symbol}
          onChange={(e) => {
            const next = e.target.value
            setSymbol(next)
            onSearchChange?.(serializeAnnouncementsSearch(date, next))
          }}
        >
          {types.map((t) => (
            <option key={t} value={t}>{t}</option>
          ))}
        </Select>
      </div>

      {unavailable ? (
        <div role="alert" className="mt-3 rounded-tile border border-sf-warn bg-sf-surface px-3 py-2 text-body text-sf-warn">
          {`公告源不可用：${d?.reason ?? d?.note ?? '未知原因'}（不编造数据）`}
        </div>
      ) : (
        <QueryState
          isLoading={q.isLoading}
          isError={q.isError}
          error={q.error}
          isEmpty={!!d && d.available && d.total === 0}
          emptyLabel="该日期/类型下无公告"
          emptyHint="该日期/报告类型下没有数据（属真实情况，不是错误）"
          onRetry={() => q.refetch()}
          retrying={q.isRefetching}
        >
          {d ? (
            <div className="mt-3 space-y-3">
              {topTypes.length > 0 && (
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                  {topTypes.map(([label, count]) => (
                    <Stat key={label} label={label} value={`${fmtNum(count)} 条`} />
                  ))}
                </div>
              )}
              <div className="text-label text-sf-ink-3">
                {`共 ${fmtNum(d.total)} 条公告（${d.date} · ${d.symbol}）`}
              </div>

              {d.rows.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-body border-collapse">
                    <caption className="sr-only">公告速览：代码 / 名称 / 标题 / 类型 / 日期 / 网址</caption>
                    <thead>
                      <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                        <th scope="col" className="text-left py-2 pr-3 font-normal">代码</th>
                        <th scope="col" className="text-left py-2 pr-3 font-normal">名称</th>
                        <th scope="col" className="text-left py-2 pr-3 font-normal">公告标题</th>
                        <th scope="col" className="text-left py-2 pr-3 font-normal">类型</th>
                        <th scope="col" className="text-left py-2 pr-3 font-normal">日期</th>
                        <th scope="col" className="text-left py-2 pr-3 font-normal">网址</th>
                      </tr>
                    </thead>
                    <tbody className="text-sf-ink-2">
                      {d.rows.map((r, i) => (
                        <tr key={`${r.code ?? 'code'}-${i}`} className="border-b border-sf-line last:border-0">
                          <td className="py-1.5 pr-3 tabular-nums">{r.code || '—'}</td>
                          <td className="py-1.5 pr-3">{r.name || '—'}</td>
                          <td className="py-1.5 pr-3">{r.title || '—'}</td>
                          <td className="py-1.5 pr-3">{r.type || '—'}</td>
                          <td className="py-1.5 pr-3 tabular-nums">{r.date || '—'}</td>
                          <td className="py-1.5 pr-3">
                            {typeof r.url === 'string' && isHttpUrl(r.url) ? (
                              <a
                                href={r.url}
                                target="_blank"
                                rel="noreferrer noopener"
                                className="text-sf-accent underline underline-offset-4"
                              >
                                查看
                              </a>
                            ) : (
                              '—'
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}

              {d.total > d.shown && (
                <p className="text-label text-sf-ink-3">
                  {`仅展示前 ${fmtNum(d.shown)} 条（共 ${fmtNum(d.total)} 条）。`}
                </p>
              )}
              <p className="text-label text-sf-ink-3">
                {d.note || '公告为东方财富原始披露流，类型分布是真实统计，非预测信号。'}
              </p>
            </div>
          ) : null}
        </QueryState>
      )}
    </Card>
  )
}

export function EventPoolView({
  search,
  onSearchChange,
}: {
  /** 来自 validateSearch 的 ?ann_date=&ann_type=（T-1345，作用于公告速览）。 */
  search?: AnnouncementsRouteSearch
  /** 改日期/类型后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: AnnouncementsRouteSearch) => void
} = {}) {
  const pool = useEventPool()
  const longList = useEventLongList(20)
  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle as="h1">事件因子池</SectionTitle>
        <span className="text-label text-sf-ink-3">数据源 event_pool_brief</span>
        <a
          href="/breadth"
          className="ml-auto text-label text-sf-accent hover:text-sf-ink underline underline-offset-4"
        >
          ← 返回广度总览
        </a>
      </div>

      <EventCompareSection />

      <AnnouncementsSection search={search} onSearchChange={onSearchChange} />

      <QueryState
        isLoading={pool.isLoading}
        isError={pool.isError}
        error={pool.error}
        isEmpty={!pool.data?.pool?.length}
        emptyLabel="事件池为空"
        emptyHint="数据文件缺失或池内无标的，未做任何填充"
        onRetry={() => pool.refetch()}
        retrying={pool.isRefetching}
      >
        {pool.data ? <EventPoolBody data={pool.data} /> : null}
      </QueryState>

      <QueryState
        isLoading={longList.isLoading}
        isError={longList.isError}
        error={longList.error}
        isEmpty={!longList.data?.items?.length}
        emptyLabel="无信号"
        emptyHint="P1 榜单暂不可用（未做任何填充）"
        onRetry={() => longList.refetch()}
        retrying={longList.isRefetching}
      >
        {longList.data ? <EventLongListBody data={longList.data} /> : null}
      </QueryState>
    </div>
  )
}

/**
 * 事件驱动看多榜（I3）：GET /event-long-list 的 P1 EV top_long 真实来源。
 * 空榜由外层 QueryState 显示「无信号」；note 原样透出（含 MSW 演示标注），
 * 缺失字段 fmtNum → '—'，不补 0、不包装成荐股。
 */
function EventLongListBody({ data }: { data: EventLongList }) {
  const rows = data.items ?? []
  return (
    <Card title="事件驱动看多榜（P1 EV top_long）">
      <div className="overflow-x-auto">
        <table className="w-full text-body">
          <caption className="sr-only">事件驱动看多榜，含代码、评分、原始排名、信号与来源</caption>
          <thead>
            <tr className="text-label text-sf-ink-3 border-b border-sf-line">
              <th scope="col" className="text-left py-2 pr-3 font-normal">代码</th>
              <th scope="col" className="text-right py-2 pr-3 font-normal">评分</th>
              <th scope="col" className="text-right py-2 pr-3 font-normal">原始排名</th>
              <th scope="col" className="text-left py-2 pr-3 font-normal">信号</th>
              <th scope="col" className="text-left py-2 font-normal">来源</th>
            </tr>
          </thead>
          <tbody className="text-sf-ink-2">
            {rows.map((r, i) => (
              <tr key={`${r.symbol ?? 'none'}-${i}`} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                <td className="py-1.5 pr-3 font-mono">{fmtNum(r.symbol)}</td>
                <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(r.score)}</td>
                <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(r.raw_rank)}</td>
                <td className="py-1.5 pr-3">{fmtNum(r.signal)}</td>
                <td className="py-1.5 text-label text-sf-ink-3">{fmtNum(r.source)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-label text-sf-ink-3 mt-2">共 {fmtNum(data.count)} 条；{data.note ?? '未提供口径说明'}</p>
    </Card>
  )
}

function EventPoolBody({ data }: { data: EventPool }) {
  const rows = data.pool ?? []
  const top = rows.slice(0, 12)

  // 评分是 0~100 的既有量纲，固定刻度不属于「补零兜底」；
  // 单条 score 缺失仍传 null（图上留空），不补 0。
  const scoreOption: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    grid: { left: 92, right: 32, top: 10, bottom: 24 },
    xAxis: {
      type: 'value',
      min: 0,
      max: 100,
      axisLabel: { color: CHART.ink2 },
      splitLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'category',
      data: top.map((r) => r.symbol).reverse(),
      axisLabel: { color: CHART.ink2 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    series: [
      {
        type: 'bar',
        data: top.map((r) => (typeof r.score === 'number' ? r.score : null)).reverse(),
        itemStyle: { color: CHART.accent },
        label: { show: true, position: 'right', color: CHART.ink2 },
      },
    ],
  }

  return (
    <div className="flow">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="数据日" value={data.date} />
        <Stat label="模型" value={data.model ?? '—'} />
        <Stat label="池内标的" value={fmtNum(data.count ?? rows.length)} />
        <Stat label="来源" value={data.source ?? '—'} sub="P1 量化因子" />
      </div>

      <Card title="口径与免责">
        <p className="text-body text-sf-ink-2">{data.note ?? '原始文件未提供口径说明'}</p>
        <p className="text-label text-sf-ink-3 mt-2">
          本页仅展示既有排序结果，不构成投资建议；评分是相对排序量，不代表预期收益率。
        </p>
      </Card>

      <Card title="评分分布（前 12 名）">
        <EChart option={scoreOption} height={260} ariaLabel="事件因子池前 12 名标的的评分分布条形图" />
      </Card>

      <Card title="池内标的明细">
        <div className="overflow-x-auto">
          <table className="w-full text-body border-collapse">
            <caption className="sr-only">
              事件因子池标的排序明细，含排名、代码、评分、原始排名、原始预测值、信号与数据来源
            </caption>
            <thead>
              <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                <th scope="col" className="text-left py-2 pr-3 font-normal">排名</th>
                <th scope="col" className="text-left py-2 pr-3 font-normal">代码</th>
                <th scope="col" className="text-right py-2 pr-3 font-normal">评分</th>
                <th scope="col" className="text-right py-2 pr-3 font-normal">原始排名</th>
                <th scope="col" className="text-right py-2 pr-3 font-normal">原始预测</th>
                <th scope="col" className="text-left py-2 pr-3 font-normal">信号</th>
                <th scope="col" className="text-left py-2 font-normal">来源</th>
              </tr>
            </thead>
            <tbody className="text-sf-ink-2">
              {rows.map((r) => (
                <tr key={`${r.rank}-${r.symbol}`} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                  <td className="py-1.5 pr-3 tabular-nums">{fmtNum(r.rank)}</td>
                  <td className="py-1.5 pr-3 font-mono">{r.symbol}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(r.score)}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(r.raw_rank)}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(r.raw_pred)}</td>
                  <td className="py-1.5 pr-3">{r.signal ?? '—'}</td>
                  <td className="py-1.5 text-label text-sf-ink-3">{r.source ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-label text-sf-ink-3 mt-2">
          共 {rows.length} 条；数据来自 data/event_pool_brief.json，未做去重或重排。
        </p>
      </Card>
    </div>
  )
}
