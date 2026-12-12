# StockSignal v2 · 前端实测指标

> 生成时间：2026-12-12 21:28 · 由 `python scripts/gen_frontend_v2_metrics.py` 实跑产出。
> 数据来源：`vite build` 产物体积（原始 / gzip）+ `vitest run` JSON 报告 + `v2Mapping.statusCounts()`。
>
> 改前端代码或新增测试后**必须重跑本脚本**；`tests/test_frontend_v2_docs_metrics.py`
> 会校验各文档引用与本文一致，并对磁盘上的测试文件数做实时核对。

| 指标 | 实测值 |
|---|---|
| 测试文件 | 203 |
| 测试用例 | 1594 passed / 2 skipped（failed 0） |
| vitest 整轮耗时 | 15.6 s |
| 四档覆盖 | 74 native + 0 data + 0 v1-only + 0 v1-pinned = 74 |
| 主包（index） | 121.64 kB / gzip 40.96 kB |
| echarts 分包 | 681.05 kB / gzip 223.48 kB |
| tanstack 分包 | 118.65 kB / gzip 38.66 kB |
| 构建耗时 | 0.83 s |

<!-- metrics-json
{
  "generated_at": "2026-12-12 21:28",
  "bundle": {
    "build_seconds": 0.83,
    "groups": {
      "index": {
        "file_count": 1,
        "raw_kb": 121.64,
        "gzip_kb": 40.96
      },
      "echarts": {
        "file_count": 1,
        "raw_kb": 681.05,
        "gzip_kb": 223.48
      },
      "tanstack": {
        "file_count": 1,
        "raw_kb": 118.65,
        "gzip_kb": 38.66
      },
      "other": {
        "file_count": 101,
        "raw_kb": 1337.57,
        "gzip_kb": 433.03
      }
    }
  },
  "tests": {
    "files": 203,
    "passed": 1594,
    "skipped": 2,
    "failed": 0,
    "wall_seconds": 15.6
  },
  "status": {
    "native": 74,
    "data": 0,
    "v1-only": 0,
    "v1-pinned": 0
  },
  "claims": {
    "four_tier": "74 native + 0 data + 0 v1-only + 0 v1-pinned = 74",
    "tests": "1594 passed / 2 skipped",
    "files": "203 文件",
    "main_bundle": "121.64 kB / gzip 40.96 kB",
    "echarts_bundle": "681.05 kB / gzip 223.48 kB"
  }
}
-->
