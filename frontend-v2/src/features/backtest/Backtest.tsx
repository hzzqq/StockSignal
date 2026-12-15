import { StockSearchInput } from '@/shared/ui/StockSearchInput'
import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import type { EChartsOption } from 'echarts'
import type { Backtest as BacktestData, DailyPickerResult, DailyPickerRow } from '@/api/schemas/read'
import { getDailyPickerBacktest, type BacktestParams } from '@/api/read'
import { useBacktest } from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { EChart } from '@/shared/charts/EChart'
import { CHART, DOM_COLOR } from '@/shared/charts/palette'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'
import { Select } from '@/shared/ui/Field'
import { serializeBacktestSearch, type BacktestRouteSearch } from '@/lib/deeplink'
import { BacktestRunHistory } from './BacktestRunHistory'

/**
 * 30 页「策略回测」V2 化落地（对应 IA-MIGRATION.md W4 后续簇）。
 * 数据来源：useBacktest → GET /api/v2/read/backtest（backend 复用
 * modules.backtest.Backtester.run 一体取数+信号+模拟）。
 *
 * 三态：加载中 / 取数失败（error）/ 无数据（empty）。
 * 展示：摘要指标卡（累计收益/年化/最大回撤/夏普/胜率/盈亏比/单笔均值/交易次数/持仓占比）
 *      + 资金曲线（累计收益 + 回撤双轴）+ 逐笔交易明细表。
 *
 * ⚠️ 诚实红线（DESIGN.md / modules.backtest.BacktestResult）：
 *  - 取数为空 → 后端 status=error（insufficient_data），前端判空渲染「数据不足」，不补零曲线；
 *  - NaN/Inf 后端已清洗为 null，页面显示「—」（盈亏比全胜/无交易时为 null，不显示 0）；
 *  - 回测是历史模拟，非未来收益保证，页脚原样带出后端 note。
 */
const STRATEGIES: Record<string, string> = {
  multi_factor: '多因子',
  ma_cross: '均线交叉',
  event_driven: '事件驱动',
  dual_trend: '双趋势共振（GMMA+一目+ADX）',
}

function fmtPct(v: unknown, p = 2): string {
  return typeof v === 'number' && Number.isFinite(v) ? `${v.toFixed(p)}%` : '—'
}
function fmt(v: unknown, p = 2): string {
  return typeof v === 'number' && Number.isFinite(v) ? v.toFixed(p) : '—'
}
function chgColor(v: unknown): string {
  // DOM 文本色走 CSS 令牌：亮色主题下深红/深绿才达 AA（CHART.* 是暗色画布常量）。
  if (typeof v === 'number' && Number.isFinite(v)) {
    return v > 0 ? 'var(--ss-up-ink)' : v < 0 ? 'var(--ss-down-ink)' : 'var(--color-sf-ink-2)'
  }
  return 'var(--color-sf-ink-2)'
}

/** 回测默认参数（URL 缺省某字段时逐个回落，不做整体丢弃）。 */
const DEFAULT_FORM: BacktestParams = {
  ticker: '600519',
  start: '2024-01-01',
  end: '2024-12-31',
  strategy: 'multi_factor',
}

/** 深链 → 表单初值；非法值在 resolveBacktestSearch 阶段已被丢掉，这里只补默认。 */
function initialForm(search?: BacktestRouteSearch): BacktestParams {
  return {
    ticker: search?.ticker ?? DEFAULT_FORM.ticker,
    start: search?.start ?? DEFAULT_FORM.start,
    end: search?.end ?? DEFAULT_FORM.end,
    strategy: search?.strategy ?? DEFAULT_FORM.strategy,
  }
}

export function Backtest({
  search,
  onSearchChange,
}: {
  /** 来自 validateSearch 的 ?ticker=&start=&end=&strategy=（T-1336）。 */
  search?: BacktestRouteSearch
  /** 点「运行回测」后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: BacktestRouteSearch) => void
} = {}) {
  // form = 正在编辑的草稿；params = 已运行出结果的那次参数。URL 只跟 params 走。
  const [form, setForm] = useState<BacktestParams>(() => initialForm(search))
  const [params, setParams] = useState<BacktestParams>(() => initialForm(search))
  const q = useBacktest(params)
  const data = q.data

  return (
    <div className="flow">
      <SectionTitle as="h1">策略回测</SectionTitle>

      {/* 控制区 */}
      <Card title="回测参数">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          <label className="text-xs text-sf-ink-3 flex flex-col gap-1">
            起始日期
            <input
              type="date"
              className="rounded-tile bg-sf-surface-2 border border-sf-line px-2 py-1.5 text-sm text-sf-ink"
              value={form.start}
              onChange={(e) => setForm((f) => ({ ...f, start: e.target.value }))}
            />
          </label>
          <label className="text-xs text-sf-ink-3 flex flex-col gap-1">
            结束日期
            <input
              type="date"
              className="rounded-tile bg-sf-surface-2 border border-sf-line px-2 py-1.5 text-sm text-sf-ink"
              value={form.end}
              onChange={(e) => setForm((f) => ({ ...f, end: e.target.value }))}
            />
          </label>
          <Select
            label="策略"
            value={form.strategy}
            onChange={(e) => setForm((f) => ({ ...f, strategy: e.target.value }))}
          >
            {Object.entries(STRATEGIES).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </Select>
        </div>
        <div className="mt-3 w-full sm:w-72">
          <StockSearchInput
            value={form.ticker}
            label="标的代码 / 搜索（代码 / 名称 / 首字母）"
            onTextChange={(text) => setForm((f) => ({ ...f, ticker: text.trim() }))}
            onSelect={(code) => setForm((f) => ({ ...f, ticker: code }))}
          />
        </div>
        <button
          type="button"
          onClick={() => {
            setParams(form)
            // 只把「已运行」的参数写进地址栏；表单草稿改动不触发导航。
            onSearchChange?.(serializeBacktestSearch(form))
          }}
          className="mt-3 rounded-tile bg-[var(--color-btn-bg)] px-4 py-1.5 text-sm font-medium text-[var(--color-btn-ink)] hover:opacity-90"
        >
          运行回测
        </button>
      </Card>

      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={!!data && (!data.equity_curve || data.equity_curve.length === 0)}
        emptyLabel="暂无回测数据"
        emptyHint="该标的在所选区间取数为空，无法回测（后端 honest 降级）"
      >
        {data ? <BacktestBody data={data} /> : null}
      </QueryState>

      <BacktestRunHistory />

      <DailyPickerPanel />
    </div>
  )
}

/** 30 页 v2 补全：每日选股批量回测（multi_factor / dual_trend）。 */
function DailyPickerPanel() {
  const [form, setForm] = useState({
    start: '',
    end: '',
    pool: '100',
    topK: '5',
    hold: '1',
    strategy: 'multi_factor' as 'multi_factor' | 'dual_trend',
  })
  const mut = useMutation({ mutationFn: getDailyPickerBacktest })
  const d = mut.data
  const num = (v: string): number | undefined => {
    const n = Number(v)
    return v.trim() !== '' && Number.isFinite(n) ? n : undefined
  }

  function run() {
    mut.mutate({
      start: form.start || undefined,
      end: form.end || undefined,
      stock_pool_size: num(form.pool),
      top_k: num(form.topK),
      hold_days: num(form.hold),
      strategy: form.strategy,
    })
  }

  return (
    <Card title="📊 每日选股批量回测（跨股）">
      <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-3">
        <label className="text-xs text-sf-ink-3 flex flex-col gap-1">
          起始日期
          <input type="date" value={form.start} onChange={(e) => setForm((f) => ({ ...f, start: e.target.value }))}
            className="rounded-tile bg-sf-surface-2 border border-sf-line px-2 py-1.5 text-sm text-sf-ink" />
        </label>
        <label className="text-xs text-sf-ink-3 flex flex-col gap-1">
          结束日期
          <input type="date" value={form.end} onChange={(e) => setForm((f) => ({ ...f, end: e.target.value }))}
            className="rounded-tile bg-sf-surface-2 border border-sf-line px-2 py-1.5 text-sm text-sf-ink" />
        </label>
        <label className="text-xs text-sf-ink-3 flex flex-col gap-1">
          股票池大小（50-1000）
          <input type="number" min={50} max={1000} step={50} value={form.pool}
            onChange={(e) => setForm((f) => ({ ...f, pool: e.target.value }))}
            className="rounded-tile bg-sf-surface-2 border border-sf-line px-2 py-1.5 text-sm text-sf-ink" />
        </label>
        <label className="text-xs text-sf-ink-3 flex flex-col gap-1">
          每日选股数（1-20）
          <input type="number" min={1} max={20} value={form.topK}
            onChange={(e) => setForm((f) => ({ ...f, topK: e.target.value }))}
            className="rounded-tile bg-sf-surface-2 border border-sf-line px-2 py-1.5 text-sm text-sf-ink" />
        </label>
        <label className="text-xs text-sf-ink-3 flex flex-col gap-1">
          持有天数（1-10）
          <input type="number" min={1} max={10} value={form.hold}
            onChange={(e) => setForm((f) => ({ ...f, hold: e.target.value }))}
            className="rounded-tile bg-sf-surface-2 border border-sf-line px-2 py-1.5 text-sm text-sf-ink" />
        </label>
        <Select label="选股策略" value={form.strategy}
          onChange={(e) => setForm((f) => ({ ...f, strategy: e.target.value as 'multi_factor' | 'dual_trend' }))}>
          <option value="multi_factor">趋势动量多因子（超跌反弹）</option>
          <option value="dual_trend">双趋势共振（纯趋势，专攻强势股）</option>
        </Select>
      </div>
      <button type="button" onClick={run} disabled={mut.isPending}
        className="mt-3 rounded-tile bg-[var(--color-btn-bg)] px-4 py-1.5 text-sm font-medium text-[var(--color-btn-ink)] hover:opacity-90 disabled:opacity-50">
        {mut.isPending ? '回测中…（可能 1-3 分钟）' : '🚀 开始选股回测'}
      </button>

      <QueryState
        isLoading={mut.isPending}
        isError={mut.isError}
        error={mut.error}
        isEmpty={!!d && !d.available}
        emptyLabel={d?.available === false ? '本次未产生有效结果' : undefined}
        emptyHint={d?.reason ?? undefined}
      >
        {d?.available ? <DailyPickerBody data={d} /> : null}
      </QueryState>
      <div className="mt-2 text-[11px] opacity-70">
        逐日从股票池评分取 top_k；`dual_trend` 为纯趋势策略（GMMA+一目+ADX），不依赖 RSI 低位。
        历史模拟，非未来收益保证；无数据如实空态，不补 0。
      </div>
    </Card>
  )
}

function DailyPickerBody({ data }: { data: DailyPickerResult }) {
  const s = data.summary ?? {}
  const returns = data.returns ?? []
  const option: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 20, top: 20, bottom: 28 },
    xAxis: {
      type: 'category',
      data: returns.map((r) => r.date ?? '—'),
      axisLabel: { color: CHART.ink2 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: CHART.ink2, formatter: '{value}%' },
      splitLine: { lineStyle: { color: CHART.line } },
    },
    series: [{
      type: 'line',
      data: returns.map((r) => r.cumulative_return_pct ?? null),
      showSymbol: false,
      lineStyle: { color: CHART.up, width: 2 },
      areaStyle: { color: 'rgba(255,77,79,0.10)' },
    }],
  }

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
        <Stat label="个股胜率" value={pctOf(s.win_pick_pct)} sub="持有收益 > 0 占比" />
        <Stat label="上涨日占比" value={pctOf(s.win_day_pct)} sub="日均为正的天数" />
        <Stat label="累计收益" value={signedPct(s.total_return_pct)} sub={data.date ?? '—'} />
        <Stat label="日均收益" value={signedPct(s.avg_daily_return_pct)} sub="逐日平均" />
        <Stat label="回测天数" value={numOf(s.total_days)} sub="有效交易日" />
        <Stat label="总选股数" value={numOf(s.total_picks)} sub="全部选股记录" />
      </div>

      <PickerPicks title="📌 今日推荐买入（上一交易日选股）" rows={data.prev_picks ?? []} priceLabel="买入价" />
      <PickerPicks title="📌 明日推荐买入（最新交易日选股）" rows={data.latest_picks ?? []} priceLabel="参考价" />

      <div>
        <div className="text-label text-sf-ink-3 mb-1">每日选股组合累计收益</div>
        {returns.length > 0 ? (
          <EChart option={option} height={280} ariaLabel="每日选股组合累计收益折线图" />
        ) : (
          <div className="text-xs text-sf-ink-3">暂无收益曲线（本次无有效数据）。</div>
        )}
      </div>

      <PickerPicks title="全部选股记录（最近 100 条）" rows={(data.picks ?? []).slice(0, 100)} priceLabel="买入价" showSell />
      <p className="text-label text-sf-ink-3">{data.note ?? '每日选股回测为历史模拟，非未来收益保证。'}</p>
    </div>
  )
}

function pctOf(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? `${v.toFixed(2)}%` : '—'
}
function signedPct(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? `${v > 0 ? '+' : ''}${v.toFixed(2)}%` : '—'
}
function numOf(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? String(Math.trunc(v)) : '—'
}

function PickerPicks({
  title,
  rows,
  priceLabel,
  showSell = false,
}: {
  title: string
  rows: DailyPickerRow[]
  priceLabel: string
  showSell?: boolean
}) {
  return (
    <div>
      <div className="text-label text-sf-ink-3 mb-1">{title}</div>
      {rows.length === 0 ? (
        <div className="text-xs text-sf-ink-3">暂无数据（昨日/今日无满足条件的标的）。</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-body border-collapse">
            <thead>
              <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                <th className="text-left py-1 pr-2 font-medium">日期</th>
                <th className="text-left py-1 pr-2 font-medium">代码</th>
                <th className="text-left py-1 pr-2 font-medium">名称</th>
                <th className="text-right py-1 pr-2 font-medium">评分</th>
                <th className="text-right py-1 pr-2 font-medium">{priceLabel}</th>
                {showSell && <th className="text-right py-1 pr-2 font-medium">卖出价</th>}
                <th className="text-right py-1 pr-2 font-medium">持有收益</th>
                <th className="text-right py-1 pr-2 font-medium">RSI(2)</th>
                <th className="text-right py-1 pr-2 font-medium">RSI(14)</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={`${r.code ?? 'x'}-${r.date ?? i}`} className="border-b border-sf-line/60">
                  <td className="py-1 pr-2 text-sf-ink-3">{r.date ?? '—'}</td>
                  <td className="py-1 pr-2 font-mono">{r.code ?? '—'}</td>
                  <td className="py-1 pr-2">{r.name ?? '—'}</td>
                  <td className="py-1 pr-2 text-right tabular-nums">{fmt(r.score)}</td>
                  <td className="py-1 pr-2 text-right tabular-nums">{fmt(r.buy_price)}</td>
                  {showSell && <td className="py-1 pr-2 text-right tabular-nums">{fmt(r.sell_price)}</td>}
                  <td className="py-1 pr-2 text-right tabular-nums" style={{ color: chgColor(r.hold_return_pct) }}>
                    {signedPct(r.hold_return_pct)}
                  </td>
                  <td className="py-1 pr-2 text-right tabular-nums">{fmt(r.rsi2)}</td>
                  <td className="py-1 pr-2 text-right tabular-nums">{fmt(r.rsi14)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function BacktestBody({ data }: { data: BacktestData }) {
  const curve = data.equity_curve ?? []
  const dates = curve.map((r) => r.date)
  const cumVals = curve.map((r) =>
    typeof r.cumulative_return === 'number' && Number.isFinite(r.cumulative_return) ? r.cumulative_return : null,
  )
  const ddVals = curve.map((r) =>
    typeof r.drawdown === 'number' && Number.isFinite(r.drawdown) ? r.drawdown : null,
  )
  const lastCum = cumVals.filter((v): v is number => v != null).at(-1)
  const cumColor = lastCum == null ? CHART.accent : lastCum >= 0 ? CHART.up : CHART.down

  const curveOption: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: { data: ['累计收益', '回撤'], textStyle: { color: CHART.ink2 }, top: 0 },
    grid: { left: 48, right: 48, top: 28, bottom: 28 },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { color: CHART.ink2, hideOverlap: true },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: [
      {
        type: 'value',
        name: '累计%',
        axisLabel: { color: CHART.ink2, formatter: (v: number) => `${v.toFixed(0)}%` },
        splitLine: { lineStyle: { color: CHART.line } },
      },
      {
        type: 'value',
        name: '回撤%',
        axisLabel: { color: CHART.ink2, formatter: (v: number) => `${v.toFixed(0)}%` },
        splitLine: { show: false },
      },
    ],
    // 资金曲线动辄一年 200+ 交易日：内置缩放 + 滑块，便于长区间拖拽查看。
    dataZoom: [
      { type: 'inside', xAxisIndex: 0 },
      { type: 'slider', xAxisIndex: 0, height: 18, bottom: 4 },
    ],
    series: [
      {
        name: '累计收益',
        type: 'line',
        smooth: true,
        showSymbol: false,
        yAxisIndex: 0,
        data: cumVals,
        itemStyle: { color: cumColor },
        lineStyle: { color: cumColor, width: 1.5 },
        areaStyle: { color: cumColor, opacity: 0.08 },
      },
      {
        name: '回撤',
        type: 'line',
        smooth: true,
        showSymbol: false,
        yAxisIndex: 1,
        data: ddVals,
        itemStyle: { color: CHART.down },
        lineStyle: { color: CHART.down, width: 1, type: 'dashed' },
      },
    ],
  }

  const trades = data.trades ?? []
  const meta = data
  const totalRet = meta.total_return_pct
  const annRet = meta.annualized_return_pct
  const sharpe = meta.sharpe_ratio
  const winRet = meta.avg_trade_return_pct

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-label text-sf-ink-3">
          标的 {data.ticker} · 策略 {STRATEGIES[data.strategy] ?? data.strategy} · {data.start} ~ {data.end}
        </span>
        <span className="text-label text-sf-ink-3">权威数据日 {data.date ?? '—'}</span>
      </div>

      {/* 摘要指标 Stat 卡 */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
        <Stat label="累计收益" value={fmtPct(totalRet)} color={typeof totalRet === 'number' ? (totalRet >= 0 ? DOM_COLOR.up : DOM_COLOR.down) : undefined} />
        <Stat label="年化收益" value={fmtPct(annRet)} color={typeof annRet === 'number' ? (annRet >= 0 ? DOM_COLOR.up : DOM_COLOR.down) : undefined} />
        <Stat label="最大回撤" value={fmtPct(meta.max_drawdown_pct)} color={DOM_COLOR.down} />
        <Stat label="夏普比率" value={fmt(sharpe)} color={typeof sharpe === 'number' ? (sharpe >= 0 ? DOM_COLOR.up : DOM_COLOR.down) : undefined} />
        <Stat label="胜率" value={fmtPct(meta.win_rate_pct, 1)} sub="%" />
        <Stat label="盈亏比" value={fmt(meta.profit_factor)} sub={meta.profit_factor == null ? '（全胜/无交易）' : ''} />
        <Stat label="单笔均值" value={fmtPct(winRet)} color={typeof winRet === 'number' ? (winRet >= 0 ? DOM_COLOR.up : DOM_COLOR.down) : undefined} />
        <Stat label="交易次数" value={fmt(meta.trade_count, 0)} />
        <Stat label="持仓占比" value={fmtPct(meta.exposure_pct, 1)} sub="%" />
        <Stat label="初始资金" value={typeof meta.initial_capital === 'number' ? `¥${meta.initial_capital.toLocaleString('zh-CN')}` : '—'} />
      </div>

      <Card title="资金曲线（累计收益 + 回撤）">
        <EChart option={curveOption} height={320} ariaLabel="策略回测资金曲线图，展示累计收益与回撤" />
      </Card>

      {trades.length === 0 ? (
        <div className="text-xs text-sf-ink-3">该区间无完整交易（信号未触发或持仓未了结）。</div>
      ) : (
        /* 逐笔明细默认折叠为一行摘要（笔数 + 累计收益，真实可算）；
           无交易的诚实空态留在折叠卡外，不被藏匿。 */
        <CollapsibleCard
          title="逐笔交易明细"
          summary={`${trades.length} 笔 · 累计收益 ${fmtPct(meta.total_return_pct)}`}
          defaultOpen={false}
        >
          <div className="overflow-x-auto">
            <table className="w-full text-body text-sf-ink">
              <thead>
                <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                  <th className="text-left py-1.5 pr-3">买入日</th>
                  <th className="text-left py-1.5 pr-3">卖出日</th>
                  <th className="text-right py-1.5 pr-3">买入价</th>
                  <th className="text-right py-1.5 pr-3">卖出价</th>
                  <th className="text-right py-1.5 pr-3">收益率</th>
                  <th className="text-left py-1.5 pr-3">离场原因</th>
                  <th className="text-right py-1.5">持有(日)</th>
                </tr>
              </thead>
              <tbody>
                {trades.map((t, i) => {
                  const p = t.profit_pct
                  const color = typeof p === 'number' ? (p >= 0 ? DOM_COLOR.up : DOM_COLOR.down) : DOM_COLOR.ink2
                  return (
                    <tr key={i} className="border-b border-sf-line/60 hover:bg-sf-surface-2">
                      <td className="py-1.5 pr-3">{t.entry_date ?? '—'}</td>
                      <td className="py-1.5 pr-3">{t.exit_date ?? '—'}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums">{typeof t.entry_price === 'number' ? t.entry_price.toFixed(2) : '—'}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums">{typeof t.exit_price === 'number' ? t.exit_price.toFixed(2) : '—'}</td>
                      <td className="py-1.5 pr-3 text-right tabular-nums" style={{ color }}>
                        {typeof p === 'number' ? `${p >= 0 ? '+' : ''}${p.toFixed(2)}%` : '—'}
                      </td>
                      <td className="py-1.5 pr-3">{t.exit_reason ?? '—'}</td>
                      <td className="py-1.5 text-right tabular-nums">{typeof t.bars_held === 'number' ? t.bars_held : '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </CollapsibleCard>
      )}

      {data.note && (
        <div className="text-xs text-sf-ink-3">
          {data.note}{' '}
          <LeadText>回测为历史模拟，不代表未来收益</LeadText>
          {`。`}
        </div>
      )}
    </div>
  )
}
