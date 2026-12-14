import { useState } from 'react'
import { Card } from '@/shared/ui/Card'
import { QueryState } from '@/shared/ui/States'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { fmtNum } from '@/lib/format'
import type { KlinePeriod } from '@/api/stock'
import { useStockKline, useStockIntraday, useStockEvents } from '@/lib/queries'
import { KLineChart } from '../charts/KLineChart'
import { IntradayChart } from '../charts/IntradayChart'
import { ScoreZone } from './ScoreZone'
import { KlineTable } from './KlineTable'
import { QuantIndicatorPanel } from './QuantIndicatorPanel'
import { DEFAULT_MA, MaWindowControls } from './MaWindowControls'

/** K 线周期切换项：daily/weekly/monthly 为底层原生周期，yearly 由真实日线聚合（非伪造）。 */
const KLINE_PERIOD_OPTIONS: ReadonlyArray<{ value: KlinePeriod; label: string }> = [
  { value: 'daily', label: '日 K' },
  { value: 'weekly', label: '周 K' },
  { value: 'monthly', label: '月 K' },
  { value: 'yearly', label: '年 K' },
]

export function QuickView({
  kline,
  valid,
  code,
  period,
  start,
  end,
  dateInvalid,
  onPeriodChange,
  onStartChange,
  onEndChange,
}: {
  kline: ReturnType<typeof useStockKline>
  valid: boolean
  code: string
  period: KlinePeriod
  start: string
  end: string
  dateInvalid: boolean
  onPeriodChange: (p: KlinePeriod) => void
  onStartChange: (v: string) => void
  onEndChange: (v: string) => void
}) {
  const intraday = useStockIntraday(code)
  const [maPeriods, setMaPeriods] = useState<number[]>([...DEFAULT_MA])
  const [showEvents, setShowEvents] = useState(true)
  const eventsQ = useStockEvents(showEvents ? code : null, 50)
  if (!valid) {
    return (
      <div role="status" className="text-body text-sf-warn">
        请输入 6 位数字股票代码后再查询
      </div>
    )
  }
  // 折叠卡摘要：最新收盘取末行（后端 stock-kline rows 按 date 升序，旧→新）/ 权威数据日 / 根数；缺失如实「—」。
  // T-1312：rows 空不等于「没有这只票」——空态提示优先直出后端 note（源停更 / 限流 / 该市场无可用源），
  // 缺失才回落到通用口径，不再显示「rows 为空数组」这类用户看不懂的技术黑话。
  const rows = kline.data?.rows ?? []
  const lastRow = rows.length > 0 ? rows[rows.length - 1] : null
  const lastClose = lastRow !== null && typeof lastRow.close === 'number' ? fmtNum(lastRow.close) : '—'
  const dateTxt =
    kline.data === undefined ? '—' : kline.data.date === null ? '暂无权威数据日' : kline.data.date
  const tableSummary = `最新收盘 ${lastClose} · 权威数据日 ${dateTxt} · ${rows.length} 根`
  return (
    <>
      <Card title={`K 线图表（${period}）`}>
        {/* 蓝圈：周期 + 起止日期。控件与数据请求同源，切换即重新取数；
            values 来自真实用户输入，不发非法 query、不臆造边界日期。 */}
        <div className="flex flex-wrap items-center gap-2 mb-3" data-testid="kline-controls">
          <div role="radiogroup" aria-label="K 线周期" className="flex flex-wrap gap-1">
            {KLINE_PERIOD_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                role="radio"
                aria-checked={period === opt.value}
                onClick={() => onPeriodChange(opt.value)}
                className={`rounded-tile border px-3 py-1 text-label ${
                  period === opt.value
                    ? 'border-sf-line bg-sf-surface-2 text-sf-ink'
                    : 'border-sf-line bg-sf-surface text-sf-ink-3'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          <label htmlFor="kline-start" className="text-label text-sf-ink-3">起始</label>
          <input
            id="kline-start"
            type="date"
            value={start}
            onChange={(e) => onStartChange(e.target.value)}
            className="rounded-tile border border-sf-line bg-sf-surface px-2 py-1 text-label text-sf-ink"
          />
          <label htmlFor="kline-end" className="text-label text-sf-ink-3">终止</label>
          <input
            id="kline-end"
            type="date"
            value={end}
            onChange={(e) => onEndChange(e.target.value)}
            className="rounded-tile border border-sf-line bg-sf-surface px-2 py-1 text-label text-sf-ink"
          />
          {(start !== '' || end !== '') && (
            <button
              type="button"
              onClick={() => { onStartChange(''); onEndChange('') }}
              className="rounded-tile border border-sf-line bg-sf-surface px-2 py-1 text-label text-sf-ink-3 hover:text-sf-accent"
            >
              清除日期
            </button>
          )}
        </div>
        {/* 均线自定义叠加：预设周期 + 自定义逗号分隔正整数，合并去重后交给图表。 */}
        <div className="mb-3" data-testid="ma-controls-row">
          <MaWindowControls value={maPeriods} onChange={setMaPeriods} />
        </div>
        {/* 事件标注开关（v1 默认开启）：利好↑红 / 利空↓绿；中性事件不画。 */}
        <div className="mb-3 flex flex-wrap items-center gap-3 text-label text-sf-ink-2">
          <label className="flex items-center gap-1">
            <input
              type="checkbox"
              checked={showEvents}
              onChange={(e) => setShowEvents(e.target.checked)}
            />
            标注事件（利好↑ / 利空↓）
          </label>
          {showEvents && eventsQ.isLoading ? (
            <span className="text-sf-ink-3">事件加载中…</span>
          ) : null}
          {showEvents && eventsQ.isError ? (
            <span role="status" className="text-sf-warn">事件加载失败</span>
          ) : null}
          {showEvents && eventsQ.data && !eventsQ.data.available ? (
            <span className="text-sf-ink-3">暂无可用事件</span>
          ) : null}
        </div>
        {dateInvalid && (
          <p role="status" className="text-label text-sf-warn mb-3">
            {`日期范围无效（须为 YYYY-MM-DD 且起始≤终止），已按未指定日期取数`}
          </p>
        )}
        {/* date 为权威数据日：为 null 时如实显示，禁止今天日期兜底。 */}
        {kline.data && (
          <div className="flex flex-wrap items-center gap-3 text-body mb-3">
            <span className="text-label text-sf-ink-3">数据日</span>
            {kline.data.date === null ? (
              <span role="status" className="text-sf-warn">暂无权威数据日</span>
            ) : (
              <span className="text-sf-ink tabular-nums">{`权威数据日：${kline.data.date}`}</span>
            )}
          </div>
        )}
        {/* K 线主图（蜡烛 + MA + 成交量 + MACD），复用 KLineChart；报告体价格域（绿涨红跌）。 */}
        {kline.data && kline.data.rows.length > 0 && (
          <KLineChart
            rows={kline.data.rows}
            priceDomain="report"
            maPeriods={maPeriods}
            events={showEvents ? eventsQ.data?.events ?? [] : []}
          />
        )}
        {/* 分时主图（价格线 + 均价线 + 昨收基准 + 成交量），复用 IntradayChart；
            报告体价格域（绿涨红跌）；prev_close 取不到时组件内部诚实标注「暂无昨收基准」。
            诚实红线：分时是独立数据源，加载 / 失败 / 空数组都必须显式告知，
            不得像「页面本来就没有这块」一样静默省略（§30 DataExport 同族）。
            后端契约 read_routes.py::stock_intraday：无数据 = status ok + rows=[] + date=null，
            故 rows=[] 走空态；isError 走错误态，绝不把失败伪装成无数据。 */}
        <div className="mt-4" data-testid="intraday-section">
          <div className="text-label text-sf-ink-3 mb-2">分时走势</div>
          <QueryState
            isLoading={intraday.isLoading}
            isError={intraday.isError}
            error={intraday.error}
            isEmpty={!intraday.data || intraday.data.rows.length === 0}
            emptyLabel="暂无分时数据"
            emptyHint="分时 rows 为空数组，未做填充或补零"
          >
            {intraday.data && intraday.data.rows.length > 0 ? (
              <IntradayChart
                rows={intraday.data.rows}
                prevClose={intraday.data.prev_close}
                priceDomain="report"
              />
            ) : null}
          </QueryState>
        </div>
        <QueryState
        isLoading={kline.isLoading}
        isError={kline.isError}
        error={kline.error}
        isEmpty={!!kline.data && kline.data.rows.length === 0}
        emptyLabel="暂无 K 线数据"
        emptyHint={kline.data?.note ?? '该标的暂无日线数据'}
      >
        {kline.data && kline.data.rows.length > 0 ? (
          /* 超长 OHLC 表折叠：折叠态只留摘要行，children（整张表）不渲染；
             加载/错误/空态仍在折叠卡之外独立可见，不被折叠藏住。 */
          <CollapsibleCard
            title={`K 线 OHLC 数据表（${period}）`}
            summary={tableSummary}
            defaultOpen={false}
          >
            <KlineTable rows={kline.data.rows} />
          </CollapsibleCard>
        ) : null}
      </QueryState>
      {/* note 为后端原文，原样展示。 */}
      {kline.data && kline.data.note !== null && (
        <p className="text-body text-sf-ink-2 mt-3">{kline.data.note}</p>
      )}
    </Card>
      {/* 11 股票选取的原始指标明细：与 K 线图同一份 rows，缺失/样本不足如实「—」。 */}
      {kline.data && kline.data.rows.length > 0 ? (
        <QuantIndicatorPanel rows={kline.data.rows} period={period} />
      ) : null}
      {/* 多维度评分区：技术面打分 + 六维评分 + 五维综合（异步任务）。 */}
      <ScoreZone code={code} />
    </>
  )
}
