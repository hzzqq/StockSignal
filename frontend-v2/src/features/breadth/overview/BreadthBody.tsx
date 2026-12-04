import type { DailySnapshot } from '@/api/schemas/read'
import type { EChartsOption } from 'echarts'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { FreshnessBadge } from '@/shared/ui/FreshnessBadge'
import { EChart } from '@/shared/charts/EChart'
import { ScenarioChart } from '@/shared/charts/ScenarioChart'
import { CHART } from '@/shared/charts/palette'
import { freshnessOfSnapshot, type FreshnessLevel } from '@/lib/freshness'
import { fmtNum } from '@/lib/format'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'
import { num, v1BandOf, V1_TEMP_BANDS } from './shared'

export function BreadthBody({ snapshot }: { snapshot: DailySnapshot }) {
  const ind = snapshot.indicators ?? {}
  const level: FreshnessLevel = freshnessOfSnapshot(snapshot)

  const breadthOption: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    grid: { left: 44, right: 16, top: 16, bottom: 28 },
    xAxis: {
      type: 'category',
      data: ['上涨', '下跌', '涨停', '跌停'],
      axisLabel: { color: CHART.ink2 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: CHART.ink2 },
      splitLine: { lineStyle: { color: CHART.line } },
    },
    series: [
      {
        type: 'bar',
        barWidth: '52%',
        data: [
          // 缺失送 null：ECharts 不画该柱，绝不把「无数据」渲染成 0 家
          { value: num(ind.up_count), itemStyle: { color: CHART.up } },
          { value: num(ind.down_count), itemStyle: { color: CHART.down } },
          { value: num(ind.limit_up), itemStyle: { color: CHART.up } },
          { value: num(ind.limit_down), itemStyle: { color: CHART.down } },
        ],
      },
    ],
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle as="h2">市场广度·温度总览</SectionTitle>
        <FreshnessBadge level={level} />
        <span className="text-label text-sf-ink-3">权威数据日 {snapshot.date}</span>
        <a
          href="/ladder"
          className="ml-auto text-label text-sf-accent hover:text-sf-ink underline underline-offset-4"
        >
          连板共振页 →
        </a>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="市场温度" value={fmtNum(snapshot.temperature)} sub={snapshot.cycle} />
        <Stat label="红盘比" value={fmtNum(ind.red_ratio)} />
        <Stat label="中位涨跌幅" value={fmtNum(ind.median_chg)} />
        <Stat label="成交额(亿)" value={fmtNum(ind.turnover_amt)} />
      </div>

      <Card title="温度档位（按 v1 阈值派生）">
        <div className="text-body text-sf-ink-2">
          当前快照温度 <span className="tabular-nums font-semibold">{fmtNum(snapshot.temperature)}</span>
          {' → 档位 '}
          <span className="font-semibold">
            {v1BandOf(snapshot.temperature)?.label ?? '—'}
          </span>
          <span className="text-label text-sf-ink-3">
            （{v1BandOf(snapshot.temperature)?.range ?? '温度不可得，不派生档位'}）
          </span>
        </div>
        <div className="flex flex-wrap gap-3 mt-2 text-label text-sf-ink-3">
          {V1_TEMP_BANDS.map((b) => (
            <span key={b.label}>{b.label} {b.lo}–{b.hi - 1}°</span>
          ))}
        </div>
        <p className="text-label text-sf-ink-3 mt-2">
          档位由快照温度按 v1 五档阈值派生（非 v1 八指标合成口径）。v1《市场温度计》的牧羊人 8 指标贡献分解、
          极端区信号（sentiment_edge）、历史情境类比与基准窗口切换<strong>已迁移至本页下方三卡</strong>
          {`（实时取数走后端聚合端点 /market-temperature，`}
          <LeadText>缺失指标诚实显「—」不补 0</LeadText>
          {`）； 五档历史回测见 `}
          <a href="/temperature-backtest" className="text-sf-accent underline underline-offset-4">温度档回测</a>，
          历史相似日延伸见 <a href="/similar-days" className="text-sf-accent underline underline-offset-4">历史相似日</a>，
          指标级情绪五维见 <a href="/market-sentiment" className="text-sf-accent underline underline-offset-4">市场情绪温度计</a>（对应 v1 50 页）。
        </p>
      </Card>

      <Card title="涨跌家数分布">
        <EChart option={breadthOption} height={240} ariaLabel="当日涨跌家数分布柱状图：上涨、下跌、涨停、跌停四类" />
      </Card>

      {snapshot.scenario && snapshot.scenario.length > 0 && (
        <Card title="情景概率">
          <ScenarioChart items={snapshot.scenario} />
        </Card>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card title="连板梯队（今日摘要）">
          <div className="text-sm text-sf-ink-2">
            最高板{' '}
            <span className="text-sf-ink font-semibold">
              {snapshot.ladder?.max_boards ?? '—'}
            </span>
            {' · '}连板总数{' '}
            <span className="text-sf-ink font-semibold">
              {snapshot.ladder?.total_connect ?? '—'}
            </span>
          </div>
          <div className="text-xs text-sf-ink-3 mt-1">
            下方「连板梯队明细」为历史逐日分布（含板位家数）
          </div>
        </Card>
        <Card title="事件因子">
          {snapshot.event_factor?.available ? (
            <div className="text-sm text-sf-ink-2">
              多头 {snapshot.event_factor.long_count ?? '—'} 只
              {snapshot.event_factor.adj != null && (
                <span className="ml-2">调节 {snapshot.event_factor.adj}</span>
              )}
            </div>
          ) : (
            <div className="text-sm text-sf-ink-3">事件因子不可用</div>
          )}
        </Card>
        <Card title="综合评分">
          <Stat
            label="评分"
            value={fmtNum(snapshot.score)}
            sub={`偏向 ${snapshot.bias ?? '—'}`}
          />
        </Card>
      </div>
    </>
  )
}
