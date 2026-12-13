# 只读端点性能基线

> 生成时间：2026-12-13 14:42 · 由 `python scripts/bench_read_endpoints.py` 进程内实测产出。
> 口径：每端点热身 1 次 + 正式 5 次取 P50/P95；`app.test_client()` 进程内调用，
> 不含网络与网关开销；失败端点不编造耗时，单列在「不可测端点」。

| 端点 | 状态 | P50 (ms) | P95 (ms) | 最大 (ms) | 标记 |
|---|---|---|---|---|---|
| `/api/v2/read/diagnostics` | 200 | 54.6 | 65.4 | 65.4 |  |
| `/api/v2/read/breadth-history` | 200 | 32.7 | 40.0 | 40.0 |  |
| `/api/v2/read/p1-signals` | 200 | 1.7 | 2.4 | 2.4 |  |
| `/api/v2/read/event-long-list` | 200 | 0.9 | 1.5 | 1.5 |  |
| `/api/v2/read/backtest-runs` | 200 | 0.9 | 1.3 | 1.3 |  |
| `/api/v2/read/decision-loop-health` | 200 | 0.9 | 1.1 | 1.1 |  |
| `/api/v2/read/daily-snapshot` | 200 | 0.9 | 1.0 | 1.0 |  |
| `/api/v2/read/data-refresh-state` | 200 | 0.9 | 1.0 | 1.0 |  |

- 实测成功 8 个端点；偏慢（P95 ≥ 200 ms）0 个。
- 不可测端点（鉴权/5xx/异常）：无

## 首轮冷启动与稳态

- 表内是**稳态**值：每个端点先热身 1 次再计时，冷启动已剔除。
  首次请求本身仍有一次性的解析开销（P1 信号 11MB、fetcher 预热），属进程启动成本，不是每次都慢。
- 若某端点稳态仍明显偏慢，先排查是否又退回「每次新建 loader」——
  这类缺陷会让实例级 TTL 缓存彻底失效（T-1294 修过 `/diagnostics` 的这一处：1.8s → 约 60ms；
  T-1296 修过同一根因的 `/event-long-list`：1.5s → 约 1ms，现已纳入核心基线守着）。

## 回归判定（`--check`）

P95 超过基线 **2.0 倍**、且绝对增量 > **200 ms** 判为退化。
两个条件同时满足才算退化：纯毫秒级端点（如 2ms→4ms）不会因为倍数翻倍就误报。

## 守卫边界

- 基线反映的是「同一台机器、同一份数据」的相对变化，不是跨机器绝对值对比；
- 不覆盖写端点、需参端点（缺参会 400，测不出真实耗时）；
- 重新生成后需同步 `doc` 内数字与守卫清单（`tests/test_read_perf_baseline.py`）。

<!-- perf-json
{
  "generated_at": "2026-12-13 14:42",
  "rounds": 5,
  "degrade_factor": 2.0,
  "abs_slack_ms": 200.0,
  "slow_ms": 200.0,
  "endpoints": [
    {
      "path": "/api/v2/read/diagnostics",
      "status": 200,
      "ok": true,
      "p50_ms": 54.6,
      "p95_ms": 65.4,
      "max_ms": 65.4,
      "rounds": 5,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/decision-loop-health",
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
      "path": "/api/v2/read/daily-snapshot",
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
      "path": "/api/v2/read/p1-signals",
      "status": 200,
      "ok": true,
      "p50_ms": 1.7,
      "p95_ms": 2.4,
      "max_ms": 2.4,
      "rounds": 5,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/backtest-runs",
      "status": 200,
      "ok": true,
      "p50_ms": 0.9,
      "p95_ms": 1.3,
      "max_ms": 1.3,
      "rounds": 5,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/data-refresh-state",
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
      "path": "/api/v2/read/breadth-history",
      "status": 200,
      "ok": true,
      "p50_ms": 32.7,
      "p95_ms": 40.0,
      "max_ms": 40.0,
      "rounds": 5,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/event-long-list",
      "status": 200,
      "ok": true,
      "p50_ms": 0.9,
      "p95_ms": 1.5,
      "max_ms": 1.5,
      "rounds": 5,
      "slow": false,
      "error": null
    }
  ],
  "measured": 8,
  "failed": []
}
-->
