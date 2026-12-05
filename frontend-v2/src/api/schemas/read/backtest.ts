import { z } from 'zod'

/** P2-6：从 api/schemas/read.ts 按领域拆出，定义原样搬运。 */

// ───────── 回测运行记录（backtest-runs / data/backtest_runs.json）─────────
// 真扫：DICT {runs: 4}，元素 {run_id, created_at, status, params{...}, summary{...}}。
// ⚠️ 诚实红线：total_return_pct / sharpe_ratio 可以为负，不得取绝对值、
// 不得把负向结果包装成「策略领先」；缺失字段一律 undefined，不补零。
export const BacktestRunSummarySchema = z
  .object({
    ticker: z.string().optional(),
    strategy: z.string().optional(),
    initial_capital: z.number().nullable().optional(),
    final_value: z.number().nullable().optional(),
    total_return_pct: z.number().nullable().optional(),
    max_drawdown_pct: z.number().nullable().optional(),
    sharpe_ratio: z.number().nullable().optional(),
    win_rate_pct: z.number().nullable().optional(),
    profit_factor: z.number().nullable().optional(),
    avg_trade_return_pct: z.number().nullable().optional(),
    trade_count: z.number().nullable().optional(),
    start_date: z.string().optional(),
    end_date: z.string().optional(),
  })
  .catchall(z.unknown())

export const BacktestRunSchema = z
  .object({
    run_id: z.string(),
    created_at: z.string().optional(),
    status: z.string().optional(),
    params: z.record(z.string(), z.unknown()).optional(),
    summary: BacktestRunSummarySchema.optional(),
  })
  .catchall(z.unknown())
export type BacktestRun = z.infer<typeof BacktestRunSchema>

export const BacktestRunsSchema = z
  .object({ runs: z.array(BacktestRunSchema) })
  .catchall(z.unknown())
export type BacktestRuns = z.infer<typeof BacktestRunsSchema>

// ───────── 因子分析（factor-analysis / modules.factor_analysis 纯函数）─────────
// 字段名严格对齐 backend/api/read_routes.py:1497 factor_analysis() 的 data 字典：
// codes/days/factor/forward/n_layers 为请求回显；ic_series[{date,ic}] 为逐期 IC；
// ic_summary 为 IC 汇总（n/ic_mean/ic_std/ir/positive_ratio/t_stat，数值可 NaN→null）；
// layered_cum[{date,"0"..层}] 为分层累计收益（列名为层号字符串，含 date 键）；
// long_short_cum[{date,ic}] 为多空累计净值（(1+ls).cumprod()-1）；
// errs 为取数错误清单 [[code,reason]]；date 为 IC 序列末根权威数据日（null 表示无）。
// ⚠️ 诚实红线：NaN/Inf 后端已清洗为 null，严禁 `?? 0` 兜底；有效标的<3 时后端返回
// status=error（前端判空渲染「数据不足」），本 schema 只覆盖 200+status=ok 的成功态。
export const FactorIcPointSchema = z.object({
  date: z.string(),
  ic: z.number().nullable().optional(),
})
export type FactorIcPoint = z.infer<typeof FactorIcPointSchema>

export const FactorAnalysisSchema = z
  .object({
    codes: z.array(z.string()),
    days: z.number(),
    factor: z.string(),
    forward: z.number(),
    n_layers: z.number(),
    // 实际分层数（qcut duplicates=drop 可能少于请求层数）与收敛说明；旧后端无此字段时为可选。
    n_layers_used: z.number().optional(),
    layer_note: z.string().optional(),
    ic_series: z.array(FactorIcPointSchema),
    ic_summary: z
      .object({
        n: z.number().nullable().optional(),
        ic_mean: z.number().nullable().optional(),
        ic_std: z.number().nullable().optional(),
        ir: z.number().nullable().optional(),
        positive_ratio: z.number().nullable().optional(),
        t_stat: z.number().nullable().optional(),
      })
      .catchall(z.unknown()),
    layered_cum: z.array(z.record(z.string(), z.unknown())),
    long_short_cum: z.array(FactorIcPointSchema),
    errs: z.array(z.array(z.unknown())),
    date: z.string().nullable().optional(),
    note: z.string().optional(),
  })
  .catchall(z.unknown())
export type FactorAnalysis = z.infer<typeof FactorAnalysisSchema>

// ───────── 事件因子回测（event-backtest / modules.event_backtest 离线 walk-forward）─────────
// 严格对齐 backend/api/read_routes.py event_backtest() 的 data 字典：
// available 恒有；n_event/n_base 整数；base_rate/event_rate/edge_pp/z 为数值或 null
// （小样本/退化序列时 z=null，缺失诚实空态，前端严禁 `?? 0` 兜底）；distribution 为分箱计数；
// example_dates 为触发示例；available=false 时可能仅含 reason（无 distribution）。
export const EventBacktestBinSchema = z.object({
  bucket: z.string(),
  event_count: z.number(),
  base_count: z.number(),
})
export type EventBacktestBin = z.infer<typeof EventBacktestBinSchema>

export const EventBacktestExampleSchema = z.object({
  date: z.string(),
  metric_value: z.number().nullable().optional(),
  forward_red_day_frac: z.number().nullable().optional(),
})
export type EventBacktestExample = z.infer<typeof EventBacktestExampleSchema>

export const EventBacktestSchema = z
  .object({
    available: z.boolean(),
    metric: z.string().optional(),
    tail: z.number().nullable().optional(),
    direction: z.string().optional(),
    horizon: z.number().nullable().optional(),
    n_event: z.number().nullable().optional(),
    n_base: z.number().nullable().optional(),
    base_rate: z.number().nullable().optional(),
    event_rate: z.number().nullable().optional(),
    edge_pp: z.number().nullable().optional(),
    z: z.number().nullable().optional(),
    distribution: z.array(EventBacktestBinSchema).optional(),
    example_dates: z.array(EventBacktestExampleSchema).optional(),
    method: z.string().optional(),
    honesty_notes: z.array(z.string()).optional(),
    reason: z.string().optional(),
  })
  .catchall(z.unknown())
export type EventBacktest = z.infer<typeof EventBacktestSchema>

// ───────── 策略回测（backtest）─────────
export const BacktestTradeSchema = z.object({
  entry_date: z.string().nullable().optional(),
  exit_date: z.string().nullable().optional(),
  entry_price: z.number().nullable().optional(),
  exit_price: z.number().nullable().optional(),
  profit_pct: z.number().nullable().optional(),
  exit_reason: z.string().nullable().optional(),
  bars_held: z.number().nullable().optional(),
})
export type BacktestTrade = z.infer<typeof BacktestTradeSchema>

export const BacktestEquityPointSchema = z.object({
  date: z.string(),
  cumulative_return: z.number().nullable().optional(),
  total_asset: z.number().nullable().optional(),
  drawdown: z.number().nullable().optional(),
})
export type BacktestEquityPoint = z.infer<typeof BacktestEquityPointSchema>

export const BacktestSchema = z
  .object({
    ticker: z.string(),
    strategy: z.string(),
    start: z.string(),
    end: z.string(),
    initial_capital: z.number().nullable().optional(),
    final_value: z.number().nullable().optional(),
    total_return_pct: z.number().nullable().optional(),
    annualized_return_pct: z.number().nullable().optional(),
    max_drawdown_pct: z.number().nullable().optional(),
    sharpe_ratio: z.number().nullable().optional(),
    win_rate_pct: z.number().nullable().optional(),
    profit_factor: z.number().nullable().optional(),
    avg_trade_return_pct: z.number().nullable().optional(),
    trade_count: z.number().nullable().optional(),
    exposure_pct: z.number().nullable().optional(),
    start_date: z.string().nullable().optional(),
    end_date: z.string().nullable().optional(),
    equity_curve: z.array(BacktestEquityPointSchema),
    trades: z.array(BacktestTradeSchema),
    date: z.string().nullable().optional(),
    note: z.string().optional(),
  })
  .catchall(z.unknown())
export type Backtest = z.infer<typeof BacktestSchema>

// ───────── 每日选股批量回测（backtest-daily-picker / 30 页 v2 补全）─────────
export const DailyPickerRowSchema = z
  .object({
    date: z.string().nullable().optional(),
    code: z.string().nullable().optional(),
    name: z.string().nullable().optional(),
    score: z.number().nullable().optional(),
    buy_price: z.number().nullable().optional(),
    sell_price: z.number().nullable().optional(),
    hold_return_pct: z.number().nullable().optional(),
    rsi2: z.number().nullable().optional(),
    rsi14: z.number().nullable().optional(),
    reasons: z.unknown().optional(),
  })
  .catchall(z.unknown())
export type DailyPickerRow = z.infer<typeof DailyPickerRowSchema>

export const DailyPickerReturnSchema = z
  .object({
    date: z.string().nullable().optional(),
    cumulative_return_pct: z.number().nullable().optional(),
    avg_return_pct: z.number().nullable().optional(),
  })
  .catchall(z.unknown())
export type DailyPickerReturn = z.infer<typeof DailyPickerReturnSchema>

export const DailyPickerSummarySchema = z
  .object({
    total_days: z.number().nullable().optional(),
    avg_daily_return_pct: z.number().nullable().optional(),
    total_return_pct: z.number().nullable().optional(),
    win_day_pct: z.number().nullable().optional(),
    total_picks: z.number().nullable().optional(),
    win_pick_pct: z.number().nullable().optional(),
  })
  .catchall(z.unknown())
export type DailyPickerSummary = z.infer<typeof DailyPickerSummarySchema>

export const DailyPickerResultSchema = z
  .object({
    available: z.boolean(),
    reason: z.string().nullable().optional(),
    params: z.record(z.string(), z.unknown()).optional(),
    summary: DailyPickerSummarySchema.nullable().optional(),
    latest_picks: z.array(DailyPickerRowSchema).optional(),
    prev_picks: z.array(DailyPickerRowSchema).optional(),
    returns: z.array(DailyPickerReturnSchema).optional(),
    picks: z.array(DailyPickerRowSchema).optional(),
    date: z.string().nullable().optional(),
    note: z.string().nullable().optional(),
  })
  .catchall(z.unknown())
export type DailyPickerResult = z.infer<typeof DailyPickerResultSchema>

