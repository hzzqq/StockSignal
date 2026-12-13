# 只读端点全量体检

> 生成时间：2026-12-13 14:05 · 由 `python scripts/bench_read_endpoints.py --all` 进程内实测产出。
> 口径：每端点热身 1 次 + 正式 2 次取 P50/P95；`app.test_client()` 进程内调用，
> 全量可自动探测端点（含依赖上游抓取的个股/研报类）。本报告只用于找慢点，**不参与** `--check` 的回归判定——联网端点的耗时取决于外部源，不能当代码退化。

> ⚠️ 本表是 2026-12-13 14:05 的**历史快照**，之后几轮修复未回填：`/event-long-list` 1.5s→约 1ms（T-1296，已进核心基线）、`/theme-transmission` 1.4s→约 150ms/1ms（T-1297，新闻与概念两段加 5 分钟档缓存）、`/portfolio` 1.77s→约 52ms（T-1298，基准沪深300 改走指数接口 + 曲线日期轴/归一化修正）、`/macro-data` 1.52s→约 60ms（T-1299，22 指标并发取数 + 评分不再重复回源 + 源返回更旧数据时保留库内较新值）、`/market-strength` 1.27s→约 20ms（T-1300，北向/指数/融资余额三处「`_run_with_timeout` 写在 `_cached` 外层导致 TTL 形同虚设」）、`/strong` 12.5s→约 3.3s（T-1301，六维排雷逐股取数加 1 小时缓存 + 熔断 + 单次 3s 时间预算；未扫完的候选如实标 `risk_gate_partial`）、`/backtest-daily-picker` 180s 全废→首次约 93s 出真结果、重复 1~2ms（T-1302，整批取数预算由单次调用上限 12s 放宽到 90s[外层仍 180s 封顶]，并把「超时」误报「没有股票能通过评分过滤」改为如实报取数失败；成功结果按 30 分钟缓存、失败不缓存）。重跑 `--all` 会整段覆盖本表。

| 端点 | 状态 | P50 (ms) | P95 (ms) | 最大 (ms) | 标记 |
|---|---|---|---|---|---|
| `/api/v2/read/backtest-daily-picker` | 200 | 180020.5 | 180020.9 | 180020.9 | 偏慢 |
| `/api/v2/read/strong` | 200 | 12360.8 | 12455.1 | 12455.1 | 偏慢 |
| `/api/v2/read/theme-transmission` | 200 | 1798.2 | 2185.5 | 2185.5 | 偏慢 |
| `/api/v2/read/portfolio` | 200 | 2063.8 | 2070.4 | 2070.4 | 偏慢 |
| `/api/v2/read/factor-analysis` | 200 | 1905.5 | 1919.2 | 1919.2 | 偏慢 |
| `/api/v2/read/macro-data` | 200 | 1514.2 | 1520.3 | 1520.3 | 偏慢 |
| `/api/v2/read/event-long-list` | 200 | 1507.3 | 1517.3 | 1517.3 | 偏慢 |
| `/api/v2/read/market-strength` | 200 | 1255.8 | 1269.8 | 1269.8 | 偏慢 |
| `/api/v2/read/dragon-tiger` | 200 | 376.7 | 391.1 | 391.1 | 偏慢 |
| `/api/v2/read/announcements` | 200 | 269.0 | 323.3 | 323.3 | 偏慢 |
| `/api/v2/read/limit-up-review` | 200 | 202.2 | 221.8 | 221.8 | 偏慢 |
| `/api/v2/read/market-temperature` | 200 | 202.9 | 208.7 | 208.7 | 偏慢 |
| `/api/v2/read/breadth-analytics` | 200 | 163.9 | 170.6 | 170.6 |  |
| `/api/v2/read/breadth-divergence` | 200 | 112.0 | 114.0 | 114.0 |  |
| `/api/v2/read/market-panorama` | 200 | 110.9 | 111.6 | 111.6 |  |
| `/api/v2/read/momentum-breadth` | 200 | 72.3 | 72.8 | 72.8 |  |
| `/api/v2/read/earnings-calendar` | 200 | 58.1 | 60.0 | 60.0 |  |
| `/api/v2/read/diagnostics` | 200 | 54.2 | 56.6 | 56.6 |  |
| `/api/v2/read/temperature-backtest` | 200 | 52.3 | 54.6 | 54.6 |  |
| `/api/v2/read/market-drivers` | 200 | 49.8 | 51.1 | 51.1 |  |
| `/api/v2/read/etf-screener` | 200 | 40.8 | 42.2 | 42.2 |  |
| `/api/v2/read/market-sentiment` | 200 | 41.4 | 41.6 | 41.6 |  |
| `/api/v2/read/breadth-history` | 200 | 38.5 | 39.7 | 39.7 |  |
| `/api/v2/read/event-compare` | 200 | 29.8 | 30.4 | 30.4 |  |
| `/api/v2/read/market-cube` | 200 | 28.0 | 28.3 | 28.3 |  |
| `/api/v2/read/policy-documents` | 200 | 27.4 | 27.5 | 27.5 |  |
| `/api/v2/read/theme` | 200 | 16.3 | 16.8 | 16.8 |  |
| `/api/v2/read/event-backtest` | 200 | 13.1 | 13.3 | 13.3 |  |
| `/api/v2/read/earnings-hunter` | 200 | 11.6 | 11.8 | 11.8 |  |
| `/api/v2/read/fund-flow` | 200 | 10.6 | 11.4 | 11.4 |  |
| `/api/v2/read/breadth-timeseries` | 200 | 9.3 | 9.7 | 9.7 |  |
| `/api/v2/read/user-dashboard` | 200 | 5.1 | 9.0 | 9.0 |  |
| `/api/v2/read/quote-board` | 200 | 5.0 | 5.2 | 5.2 |  |
| `/api/v2/read/sector-list` | 200 | 4.8 | 4.8 | 4.8 |  |
| `/api/v2/read/sector-map` | 200 | 4.3 | 4.3 | 4.3 |  |
| `/api/v2/read/watch` | 200 | 3.5 | 3.6 | 3.6 |  |
| `/api/v2/read/sector-rotation` | 200 | 3.4 | 3.5 | 3.5 |  |
| `/api/v2/read/index-quotes` | 200 | 2.7 | 2.9 | 2.9 |  |
| `/api/v2/read/snapshot-dates` | 200 | 1.9 | 2.5 | 2.5 |  |
| `/api/v2/read/thesis-evidence` | 200 | 2.2 | 2.4 | 2.4 |  |
| `/api/v2/read/event-pool` | 200 | 2.0 | 2.0 | 2.0 |  |
| `/api/v2/read/p1-signals` | 200 | 1.8 | 2.0 | 2.0 |  |
| `/api/v2/read/daily-recommendation` | 200 | 1.7 | 1.8 | 1.8 |  |
| `/api/v2/read/export-bundle` | 422 | 1.6 | 1.8 | 1.8 |  |
| `/api/v2/read/ladder-detail` | 200 | 1.6 | 1.7 | 1.7 |  |
| `/api/v2/read/roundtable-report` | 200 | 1.5 | 1.7 | 1.7 |  |
| `/api/v2/read/virtual-users-sim` | 200 | 1.4 | 1.7 | 1.7 |  |
| `/api/v2/read/backtest-runs` | 200 | 1.4 | 1.6 | 1.6 |  |
| `/api/v2/read/position-allocation` | 200 | 1.4 | 1.5 | 1.5 |  |
| `/api/v2/read/prediction-log` | 200 | 1.4 | 1.5 | 1.5 |  |
| `/api/v2/read/trading-account` | 200 | 1.3 | 1.5 | 1.5 |  |
| `/api/v2/read/daily-snapshot` | 200 | 1.3 | 1.4 | 1.4 |  |
| `/api/v2/read/p1-sync-status` | 200 | 1.3 | 1.4 | 1.4 |  |
| `/api/v2/read/paper-trades` | 200 | 1.3 | 1.4 | 1.4 |  |
| `/api/v2/read/quantagent-flow` | 200 | 1.3 | 1.3 | 1.3 |  |
| `/api/v2/read/voice-events` | 200 | 1.1 | 1.3 | 1.3 |  |
| `/api/v2/read/alert-rules` | 200 | 1.0 | 1.2 | 1.2 |  |
| `/api/v2/read/morning-watchlist` | 200 | 1.1 | 1.2 | 1.2 |  |
| `/api/v2/read/decision-loop-health` | 200 | 1.0 | 1.1 | 1.1 |  |
| `/api/v2/read/watchlist-avg` | 200 | 1.1 | 1.1 | 1.1 |  |
| `/api/v2/read/skills` | 200 | 1.0 | 1.0 | 1.0 |  |
| `/api/v2/read/webapps` | 200 | 1.0 | 1.0 | 1.0 |  |
| `/api/v2/read/data-refresh-state` | 200 | 0.8 | 0.8 | 0.8 |  |
| `/api/v2/read/decision-qa` | 422 | 0.7 | 0.8 | 0.8 |  |
| `/api/v2/read/alert-log` | 200 | 0.7 | 0.7 | 0.7 |  |
| `/api/v2/read/stock-report` | 422 | 0.6 | 0.7 | 0.7 |  |
| `/api/v2/read/public-picks` | 200 | 0.5 | 0.6 | 0.6 |  |
| `/api/v2/read/skills-preview` | 422 | 0.6 | 0.6 | 0.6 |  |
| `/api/v2/read/public-index-intraday` | 200 | 0.5 | 0.5 | 0.5 |  |
| `/api/v2/read/public-overview` | 200 | 0.4 | 0.5 | 0.5 |  |

- 实测成功 70 个端点；偏慢（P95 ≥ 200 ms）12 个。
- 不可测端点（鉴权/5xx/异常）：无

## 首轮冷启动与稳态

- 表内是**稳态**值：每个端点先热身 1 次再计时，冷启动已剔除。
  首次请求本身仍有一次性的解析开销（P1 信号 11MB、fetcher 预热），属进程启动成本，不是每次都慢。
- 若某端点稳态仍明显偏慢，先排查是否又退回「每次新建 loader」——
  这类缺陷会让实例级 TTL 缓存彻底失效（T-1294 修过 `/diagnostics` 的这一处：1.8s → 约 60ms）。

## 回归判定（`--check`）

P95 超过基线 **2.0 倍**、且绝对增量 > **200 ms** 判为退化。
两个条件同时满足才算退化：纯毫秒级端点（如 2ms→4ms）不会因为倍数翻倍就误报。

## 怎么读这份报告

- **60 秒以上**：重计算（如每日选股回测本身有 180 秒硬边界）或联网抓全市场快照，
  先确认是否本该命中缓存，再谈优化；不要直接当代码退化。
- **1~10 秒**：多数是多路取数或重算，对照核心基线（全部 ≤70ms）判断是否重复读了同一份数据。
- **100 毫秒~1 秒**：可接受，但要观察是否随数据量线性增长。
- **100 毫秒以内**：正常，不需要动。

本报告**不参与**回归判定；防倒退请看 \READ-PERF-BASELINE.md\ 的 \--check\。

## 守卫边界

- 基线反映的是「同一台机器、同一份数据」的相对变化，不是跨机器绝对值对比；
- 不覆盖写端点、需参端点（缺参会 400，测不出真实耗时）；
- 重新生成后需同步 `doc` 内数字与守卫清单（`tests/test_read_perf_baseline.py`）。

<!-- perf-json
{
  "generated_at": "2026-12-13 14:05",
  "rounds": 2,
  "degrade_factor": 2.0,
  "abs_slack_ms": 200.0,
  "slow_ms": 200.0,
  "endpoints": [
    {
      "path": "/api/v2/read/alert-log",
      "status": 200,
      "ok": true,
      "p50_ms": 0.7,
      "p95_ms": 0.7,
      "max_ms": 0.7,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/alert-rules",
      "status": 200,
      "ok": true,
      "p50_ms": 1.0,
      "p95_ms": 1.2,
      "max_ms": 1.2,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/announcements",
      "status": 200,
      "ok": true,
      "p50_ms": 269.0,
      "p95_ms": 323.3,
      "max_ms": 323.3,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/backtest-daily-picker",
      "status": 200,
      "ok": true,
      "p50_ms": 180020.5,
      "p95_ms": 180020.9,
      "max_ms": 180020.9,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/backtest-runs",
      "status": 200,
      "ok": true,
      "p50_ms": 1.4,
      "p95_ms": 1.6,
      "max_ms": 1.6,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/breadth-analytics",
      "status": 200,
      "ok": true,
      "p50_ms": 163.9,
      "p95_ms": 170.6,
      "max_ms": 170.6,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/breadth-divergence",
      "status": 200,
      "ok": true,
      "p50_ms": 112.0,
      "p95_ms": 114.0,
      "max_ms": 114.0,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/breadth-history",
      "status": 200,
      "ok": true,
      "p50_ms": 38.5,
      "p95_ms": 39.7,
      "max_ms": 39.7,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/breadth-timeseries",
      "status": 200,
      "ok": true,
      "p50_ms": 9.3,
      "p95_ms": 9.7,
      "max_ms": 9.7,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/daily-recommendation",
      "status": 200,
      "ok": true,
      "p50_ms": 1.7,
      "p95_ms": 1.8,
      "max_ms": 1.8,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/daily-snapshot",
      "status": 200,
      "ok": true,
      "p50_ms": 1.3,
      "p95_ms": 1.4,
      "max_ms": 1.4,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/data-refresh-state",
      "status": 200,
      "ok": true,
      "p50_ms": 0.8,
      "p95_ms": 0.8,
      "max_ms": 0.8,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/decision-loop-health",
      "status": 200,
      "ok": true,
      "p50_ms": 1.0,
      "p95_ms": 1.1,
      "max_ms": 1.1,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/decision-qa",
      "status": 422,
      "ok": true,
      "p50_ms": 0.7,
      "p95_ms": 0.8,
      "max_ms": 0.8,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/diagnostics",
      "status": 200,
      "ok": true,
      "p50_ms": 54.2,
      "p95_ms": 56.6,
      "max_ms": 56.6,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/dragon-tiger",
      "status": 200,
      "ok": true,
      "p50_ms": 376.7,
      "p95_ms": 391.1,
      "max_ms": 391.1,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/earnings-calendar",
      "status": 200,
      "ok": true,
      "p50_ms": 58.1,
      "p95_ms": 60.0,
      "max_ms": 60.0,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/earnings-hunter",
      "status": 200,
      "ok": true,
      "p50_ms": 11.6,
      "p95_ms": 11.8,
      "max_ms": 11.8,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/etf-screener",
      "status": 200,
      "ok": true,
      "p50_ms": 40.8,
      "p95_ms": 42.2,
      "max_ms": 42.2,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/event-backtest",
      "status": 200,
      "ok": true,
      "p50_ms": 13.1,
      "p95_ms": 13.3,
      "max_ms": 13.3,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/event-compare",
      "status": 200,
      "ok": true,
      "p50_ms": 29.8,
      "p95_ms": 30.4,
      "max_ms": 30.4,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/event-long-list",
      "status": 200,
      "ok": true,
      "p50_ms": 1507.3,
      "p95_ms": 1517.3,
      "max_ms": 1517.3,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/event-pool",
      "status": 200,
      "ok": true,
      "p50_ms": 2.0,
      "p95_ms": 2.0,
      "max_ms": 2.0,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/export-bundle",
      "status": 422,
      "ok": true,
      "p50_ms": 1.6,
      "p95_ms": 1.8,
      "max_ms": 1.8,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/factor-analysis",
      "status": 200,
      "ok": true,
      "p50_ms": 1905.5,
      "p95_ms": 1919.2,
      "max_ms": 1919.2,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/fund-flow",
      "status": 200,
      "ok": true,
      "p50_ms": 10.6,
      "p95_ms": 11.4,
      "max_ms": 11.4,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/index-quotes",
      "status": 200,
      "ok": true,
      "p50_ms": 2.7,
      "p95_ms": 2.9,
      "max_ms": 2.9,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/ladder-detail",
      "status": 200,
      "ok": true,
      "p50_ms": 1.6,
      "p95_ms": 1.7,
      "max_ms": 1.7,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/limit-up-review",
      "status": 200,
      "ok": true,
      "p50_ms": 202.2,
      "p95_ms": 221.8,
      "max_ms": 221.8,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/macro-data",
      "status": 200,
      "ok": true,
      "p50_ms": 1514.2,
      "p95_ms": 1520.3,
      "max_ms": 1520.3,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/market-cube",
      "status": 200,
      "ok": true,
      "p50_ms": 28.0,
      "p95_ms": 28.3,
      "max_ms": 28.3,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/market-drivers",
      "status": 200,
      "ok": true,
      "p50_ms": 49.8,
      "p95_ms": 51.1,
      "max_ms": 51.1,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/market-panorama",
      "status": 200,
      "ok": true,
      "p50_ms": 110.9,
      "p95_ms": 111.6,
      "max_ms": 111.6,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/market-sentiment",
      "status": 200,
      "ok": true,
      "p50_ms": 41.4,
      "p95_ms": 41.6,
      "max_ms": 41.6,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/market-strength",
      "status": 200,
      "ok": true,
      "p50_ms": 1255.8,
      "p95_ms": 1269.8,
      "max_ms": 1269.8,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/market-temperature",
      "status": 200,
      "ok": true,
      "p50_ms": 202.9,
      "p95_ms": 208.7,
      "max_ms": 208.7,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/momentum-breadth",
      "status": 200,
      "ok": true,
      "p50_ms": 72.3,
      "p95_ms": 72.8,
      "max_ms": 72.8,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/morning-watchlist",
      "status": 200,
      "ok": true,
      "p50_ms": 1.1,
      "p95_ms": 1.2,
      "max_ms": 1.2,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/p1-signals",
      "status": 200,
      "ok": true,
      "p50_ms": 1.8,
      "p95_ms": 2.0,
      "max_ms": 2.0,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/p1-sync-status",
      "status": 200,
      "ok": true,
      "p50_ms": 1.3,
      "p95_ms": 1.4,
      "max_ms": 1.4,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/paper-trades",
      "status": 200,
      "ok": true,
      "p50_ms": 1.3,
      "p95_ms": 1.4,
      "max_ms": 1.4,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/policy-documents",
      "status": 200,
      "ok": true,
      "p50_ms": 27.4,
      "p95_ms": 27.5,
      "max_ms": 27.5,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/portfolio",
      "status": 200,
      "ok": true,
      "p50_ms": 2063.8,
      "p95_ms": 2070.4,
      "max_ms": 2070.4,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/position-allocation",
      "status": 200,
      "ok": true,
      "p50_ms": 1.4,
      "p95_ms": 1.5,
      "max_ms": 1.5,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/prediction-log",
      "status": 200,
      "ok": true,
      "p50_ms": 1.4,
      "p95_ms": 1.5,
      "max_ms": 1.5,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/public-index-intraday",
      "status": 200,
      "ok": true,
      "p50_ms": 0.5,
      "p95_ms": 0.5,
      "max_ms": 0.5,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/public-overview",
      "status": 200,
      "ok": true,
      "p50_ms": 0.4,
      "p95_ms": 0.5,
      "max_ms": 0.5,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/public-picks",
      "status": 200,
      "ok": true,
      "p50_ms": 0.5,
      "p95_ms": 0.6,
      "max_ms": 0.6,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/quantagent-flow",
      "status": 200,
      "ok": true,
      "p50_ms": 1.3,
      "p95_ms": 1.3,
      "max_ms": 1.3,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/quote-board",
      "status": 200,
      "ok": true,
      "p50_ms": 5.0,
      "p95_ms": 5.2,
      "max_ms": 5.2,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/roundtable-report",
      "status": 200,
      "ok": true,
      "p50_ms": 1.5,
      "p95_ms": 1.7,
      "max_ms": 1.7,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/sector-list",
      "status": 200,
      "ok": true,
      "p50_ms": 4.8,
      "p95_ms": 4.8,
      "max_ms": 4.8,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/sector-map",
      "status": 200,
      "ok": true,
      "p50_ms": 4.3,
      "p95_ms": 4.3,
      "max_ms": 4.3,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/sector-rotation",
      "status": 200,
      "ok": true,
      "p50_ms": 3.4,
      "p95_ms": 3.5,
      "max_ms": 3.5,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/skills",
      "status": 200,
      "ok": true,
      "p50_ms": 1.0,
      "p95_ms": 1.0,
      "max_ms": 1.0,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/skills-preview",
      "status": 422,
      "ok": true,
      "p50_ms": 0.6,
      "p95_ms": 0.6,
      "max_ms": 0.6,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/snapshot-dates",
      "status": 200,
      "ok": true,
      "p50_ms": 1.9,
      "p95_ms": 2.5,
      "max_ms": 2.5,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/stock-report",
      "status": 422,
      "ok": true,
      "p50_ms": 0.6,
      "p95_ms": 0.7,
      "max_ms": 0.7,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/strong",
      "status": 200,
      "ok": true,
      "p50_ms": 12360.8,
      "p95_ms": 12455.1,
      "max_ms": 12455.1,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/temperature-backtest",
      "status": 200,
      "ok": true,
      "p50_ms": 52.3,
      "p95_ms": 54.6,
      "max_ms": 54.6,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/theme",
      "status": 200,
      "ok": true,
      "p50_ms": 16.3,
      "p95_ms": 16.8,
      "max_ms": 16.8,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/theme-transmission",
      "status": 200,
      "ok": true,
      "p50_ms": 1798.2,
      "p95_ms": 2185.5,
      "max_ms": 2185.5,
      "rounds": 2,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/thesis-evidence",
      "status": 200,
      "ok": true,
      "p50_ms": 2.2,
      "p95_ms": 2.4,
      "max_ms": 2.4,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/trading-account",
      "status": 200,
      "ok": true,
      "p50_ms": 1.3,
      "p95_ms": 1.5,
      "max_ms": 1.5,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/user-dashboard",
      "status": 200,
      "ok": true,
      "p50_ms": 5.1,
      "p95_ms": 9.0,
      "max_ms": 9.0,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/virtual-users-sim",
      "status": 200,
      "ok": true,
      "p50_ms": 1.4,
      "p95_ms": 1.7,
      "max_ms": 1.7,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/voice-events",
      "status": 200,
      "ok": true,
      "p50_ms": 1.1,
      "p95_ms": 1.3,
      "max_ms": 1.3,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/watch",
      "status": 200,
      "ok": true,
      "p50_ms": 3.5,
      "p95_ms": 3.6,
      "max_ms": 3.6,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/watchlist-avg",
      "status": 200,
      "ok": true,
      "p50_ms": 1.1,
      "p95_ms": 1.1,
      "max_ms": 1.1,
      "rounds": 2,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/webapps",
      "status": 200,
      "ok": true,
      "p50_ms": 1.0,
      "p95_ms": 1.0,
      "max_ms": 1.0,
      "rounds": 2,
      "slow": false,
      "error": null
    }
  ],
  "measured": 70,
  "failed": []
}
-->
