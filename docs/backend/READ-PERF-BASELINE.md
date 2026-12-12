# 只读端点性能基线

> 生成时间：2026-12-12 22:56 · 由 `python scripts/bench_read_endpoints.py` 进程内实测产出。
> 口径：每端点热身 1 次 + 正式 5 次取 P50/P95；`app.test_client()` 进程内调用，
> 不含网络与网关开销；失败端点不编造耗时，单列在「不可测端点」。

| 端点 | 状态 | P50 (ms) | P95 (ms) | 最大 (ms) | 标记 |
|---|---|---|---|---|---|
| `/api/v2/read/diagnostics` | 200 | 2816.8 | 3301.4 | 3301.4 | 偏慢 |
| `/api/v2/read/p1-signals` | 200 | 1.6 | 862.0 | 862.0 | 偏慢 |
| `/api/v2/read/breadth-history` | 200 | 36.2 | 37.4 | 37.4 |  |
| `/api/v2/read/daily-snapshot` | 200 | 1.0 | 1.8 | 1.8 |  |
| `/api/v2/read/decision-loop-health` | 200 | 0.9 | 1.6 | 1.6 |  |
| `/api/v2/read/backtest-runs` | 200 | 0.9 | 1.0 | 1.0 |  |
| `/api/v2/read/data-refresh-state` | 200 | 0.8 | 0.8 | 0.8 |  |

- 实测成功 7 个端点；偏慢（P95 ≥ 200 ms）2 个。
- 不可测端点（鉴权/5xx/异常）：无

## 已知慢端点（实测记录，未在本轮修复）

- `/api/v2/read/diagnostics` 稳定在秒级：它每次都会经 `get_fetcher()` 取依赖健康，
  实例预热（登录/数据源握手）本身有固定成本。属真实开销，不是测量噪声；
  后续若要优化，方向是让体检复用常驻 fetcher 而不是每次新建。
- `/api/v2/read/p1-signals` 的 P50 与 P95 差距大（毫秒 vs 数百毫秒），是首次读盘的冷启动，
  不是每次都慢；`--check` 用「倍数 + 绝对增量」双阈值正是为了避免这类抖动误报。

## 回归判定（`--check`）

P95 超过基线 **2.0 倍**、且绝对增量 > **200 ms** 判为退化。
两个条件同时满足才算退化：纯毫秒级端点（如 2ms→4ms）不会因为倍数翻倍就误报。

## 守卫边界

- 基线反映的是「同一台机器、同一份数据」的相对变化，不是跨机器绝对值对比；
- 不覆盖写端点、需参端点（缺参会 400，测不出真实耗时）与依赖外网的个股类端点；
- 重新生成后需同步 `doc` 内数字与守卫清单（`tests/test_read_perf_baseline.py`）。

<!-- perf-json
{
  "generated_at": "2026-12-12 22:56",
  "rounds": 5,
  "degrade_factor": 2.0,
  "abs_slack_ms": 200.0,
  "slow_ms": 200.0,
  "endpoints": [
    {
      "path": "/api/v2/read/diagnostics",
      "status": 200,
      "ok": true,
      "p50_ms": 2816.8,
      "p95_ms": 3301.4,
      "max_ms": 3301.4,
      "rounds": 6,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/decision-loop-health",
      "status": 200,
      "ok": true,
      "p50_ms": 0.9,
      "p95_ms": 1.6,
      "max_ms": 1.6,
      "rounds": 6,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/daily-snapshot",
      "status": 200,
      "ok": true,
      "p50_ms": 1.0,
      "p95_ms": 1.8,
      "max_ms": 1.8,
      "rounds": 6,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/p1-signals",
      "status": 200,
      "ok": true,
      "p50_ms": 1.6,
      "p95_ms": 862.0,
      "max_ms": 862.0,
      "rounds": 6,
      "slow": true,
      "error": null
    },
    {
      "path": "/api/v2/read/backtest-runs",
      "status": 200,
      "ok": true,
      "p50_ms": 0.9,
      "p95_ms": 1.0,
      "max_ms": 1.0,
      "rounds": 6,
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
      "rounds": 6,
      "slow": false,
      "error": null
    },
    {
      "path": "/api/v2/read/breadth-history",
      "status": 200,
      "ok": true,
      "p50_ms": 36.2,
      "p95_ms": 37.4,
      "max_ms": 37.4,
      "rounds": 6,
      "slow": false,
      "error": null
    }
  ],
  "measured": 7,
  "failed": []
}
-->
