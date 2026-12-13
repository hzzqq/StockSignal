# 只读端点性能基线

> 生成时间：2026-12-13 13:43 · 由 `python scripts/bench_read_endpoints.py` 进程内实测产出。
> 口径：每端点热身 1 次 + 正式 5 次取 P50/P95；`app.test_client()` 进程内调用，
> 不含网络与网关开销；失败端点不编造耗时，单列在「不可测端点」。

| 端点 | 状态 | P50 (ms) | P95 (ms) | 最大 (ms) | 标记 |
|---|---|---|---|---|---|
| `/api/v2/read/diagnostics` | 200 | 55.4 | 67.4 | 67.4 |  |
| `/api/v2/read/breadth-history` | 200 | 33.9 | 41.9 | 41.9 |  |
| `/api/v2/read/p1-signals` | 200 | 1.7 | 2.0 | 2.0 |  |
| `/api/v2/read/decision-loop-health` | 200 | 0.8 | 1.2 | 1.2 |  |
| `/api/v2/read/daily-snapshot` | 200 | 0.9 | 1.1 | 1.1 |  |
| `/api/v2/read/backtest-runs` | 200 | 0.9 | 1.0 | 1.0 |  |
| `/api/v2/read/data-refresh-state` | 200 | 0.8 | 0.8 | 0.8 |  |

- 实测成功 7 个端点；偏慢（P95 ≥ 200 ms）0 个。
- 不可测端点（鉴权/5xx/异常）：无

## 首轮冷启动与稳态

- 表内是**稳态**值：每个端点先热身 1 次再计时，冷启动已剔除。
  首次请求本身仍有一次性的解析开销（P1 信号 11MB、fetcher 预热），属进程启动成本，不是每次都慢。
- 若某端点稳态仍明显偏慢，先排查是否又退回「每次新建 loader」——
  这类缺陷会让实例级 TTL 缓存彻底失效（T-1294 修过 `/diagnostics` 的这一处：1.8s → 约 60ms）。

## 回归判定（`--check`）

P95 超过基线 **2.0 倍**、且绝对增量 > **200 ms** 判为退化。
两个条件同时满足才算退化：纯毫秒级端点（如 2ms→4ms）不会因为倍数翻倍就误报。

## 守卫边界

- 基线反映的是「同一台机器、同一份数据」的相对变化，不是跨机器绝对值对比；
- 不覆盖写端点、需参端点（缺参会 400，测不出真实耗时）与依赖外网的个股类端点；
- 重新生成后需同步 `doc` 内数字与守卫清单（`tests/test_read_perf_baseline.py`）。

<!-- perf-json
{
  "generated_at": "2026-12-13 13:43",
  "rounds": 5,
  "degrade_factor": 2.0,
  "abs_slack_ms": 200.0,
  "slow_ms": 200.0,
  "endpoints": [
    {
      "path": "/api/v2/read/diagnostics",
      "status": 200,
      "ok": true,
      "p50_ms": 55.4,
      "p95_ms": 67.4,
      "max_ms": 67.4,
      "rounds": 5,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/decision-loop-health",
      "status": 200,
      "ok": true,
      "p50_ms": 0.8,
      "p95_ms": 1.2,
      "max_ms": 1.2,
      "rounds": 5,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/daily-snapshot",
      "status": 200,
      "ok": true,
      "p50_ms": 0.9,
      "p95_ms": 1.1,
      "max_ms": 1.1,
      "rounds": 5,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/p1-signals",
      "status": 200,
      "ok": true,
      "p50_ms": 1.7,
      "p95_ms": 2.0,
      "max_ms": 2.0,
      "rounds": 5,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/backtest-runs",
      "status": 200,
      "ok": true,
      "p50_ms": 0.9,
      "p95_ms": 1.0,
      "max_ms": 1.0,
      "rounds": 5,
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
      "rounds": 5,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/breadth-history",
      "status": 200,
      "ok": true,
      "p50_ms": 33.9,
      "p95_ms": 41.9,
      "max_ms": 41.9,
      "rounds": 5,
      "slow": false,
      "error": null
    }
  ],
  "measured": 7,
  "failed": []
}
-->
