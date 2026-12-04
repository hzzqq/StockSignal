import { useState } from 'react'
import type { MarketTemperatureWindow } from '@/api/schemas/read'
import { useDailySnapshot, useBreadthTimeseries, useLadderDetail, useBreadthHistory, useMarketTemperature } from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { QueryState } from '@/shared/ui/States'
import { SectionTitle } from '@/shared/ui/EmphasisText'
import { Select } from '@/shared/ui/Field'
import { BreadthBody } from './overview/BreadthBody'
import { BreadthTrend } from './overview/BreadthTrend'
import { BreadthHistoryTrend } from './overview/BreadthHistoryTrend'
import { LadderDetailView } from './overview/LadderDetailView'
import { TempContributionView } from './overview/TempContributionView'
import { ExtremeSignalView } from './overview/ExtremeSignalView'
import { AnalogsView } from './overview/AnalogsView'
import { HIST_WINDOWS } from './overview/shared'

export { v1BandOf } from './overview/shared'
export { histRangeValid, filterBreadthHistoryByRange, histCaption } from './overview/BreadthHistoryTrend'

/**
 * W3 广度·温度首簇落地页（对应 IA-MIGRATION.md §4 W3）。
 * 数据来源：
 *  - getDailySnapshot（12 只读端点之一）：温度/红盘比/连板摘要/情景/事件因子
 *  - getBreadthTimeseries（新增）：snapshots 聚合的广度时序
 *  - getLadderDetail（新增）：shepherd_ladder_history 连板梯队明细
 * 缺失字段诚实留空，不编造。
 */
export function BreadthOverview() {
  const daily = useDailySnapshot()
  const breadth = useBreadthTimeseries()
  const ladder = useLadderDetail()
  const history = useBreadthHistory()
  const [histDays, setHistDays] = useState<MarketTemperatureWindow>(2000)
  const temperature = useMarketTemperature(histDays)

  return (
    <div className="flow">
      <QueryState
        isLoading={daily.isLoading}
        isError={daily.isError}
        error={daily.error}
      >
        {daily.data ? <BreadthBody snapshot={daily.data} /> : null}
      </QueryState>

      <Card title="广度时序（涨跌家数 · 近期）">
        <QueryState
          isLoading={breadth.isLoading}
          isError={breadth.isError}
          error={breadth.error}
          isEmpty={!!breadth.data && breadth.data.length === 0}
        >
          {breadth.data ? <BreadthTrend series={breadth.data} /> : null}
        </QueryState>
      </Card>

      <Card title="长周期广度（涨跌家数 · 全历史）">
        <QueryState
          isLoading={history.isLoading}
          isError={history.isError}
          error={history.error}
          isEmpty={!!history.data && history.data.length === 0}
        >
          {history.data ? <BreadthHistoryTrend series={history.data} /> : null}
        </QueryState>
      </Card>

      <Card title="连板梯队明细">
        <QueryState
          isLoading={ladder.isLoading}
          isError={ladder.isError}
          error={ladder.error}
          isEmpty={!!ladder.data && ladder.data.length === 0}
        >
          {ladder.data ? <LadderDetailView history={ladder.data} /> : null}
        </QueryState>
      </Card>

      {/* ───── v1 59「市场温度计」四块迁移：基准窗口 + 三卡（牧羊人贡献 / 极端区信号 / 历史情境类比）───── */}
      <div className="flex flex-wrap items-center gap-3 mt-2">
        <SectionTitle as="h2">市场温度计（v1 59 页四块）</SectionTitle>
        <Select
          label="基准窗口"
          aria-label="温度基准窗口"
          className="w-56"
          value={histDays}
          onChange={(e) => setHistDays(Number(e.target.value) as MarketTemperatureWindow)}
        >
          {HIST_WINDOWS.map((w) => (
            <option key={w.value} value={w.value}>
              {w.label}
            </option>
          ))}
        </Select>
      </div>

      <Card title="牧羊人指标热度贡献分解">
        <QueryState
          isLoading={temperature.isLoading}
          isError={temperature.isError}
          error={temperature.error}
        >
          {temperature.data ? <TempContributionView t={temperature.data.temperature} /> : null}
        </QueryState>
      </Card>

      <Card title="极端区信号（sentiment_edge）">
        <QueryState
          isLoading={temperature.isLoading}
          isError={temperature.isError}
          error={temperature.error}
        >
          {temperature.data ? <ExtremeSignalView s={temperature.data.extreme_signal} /> : null}
        </QueryState>
      </Card>

      <Card title="历史情境类比">
        <QueryState
          isLoading={temperature.isLoading}
          isError={temperature.isError}
          error={temperature.error}
        >
          {temperature.data ? <AnalogsView a={temperature.data.analogs} /> : null}
        </QueryState>
      </Card>
    </div>
  )
}
