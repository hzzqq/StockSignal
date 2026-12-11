# StockSignal v2 · 前端实测指标

> 生成时间：2026-12-11 18:29 · 由 `python scripts/gen_frontend_v2_metrics.py` 实跑产出。
> 数据来源：`vite build` 产物体积（原始 / gzip）+ `vitest run` JSON 报告 + `v2Mapping.statusCounts()`。
>
> 改前端代码或新增测试后**必须重跑本脚本**；`tests/test_frontend_v2_docs_metrics.py`
> 会校验各文档引用与本文一致，并对磁盘上的测试文件数做实时核对。

| 指标 | 实测值 |
|---|---|
| 测试文件 | 199 |
| 测试用例 | 1559 passed / 2 skipped（failed 0） |
| vitest 整轮耗时 | 13.9 s |
| 四档覆盖 | 74 native + 0 data + 0 v1-only + 0 v1-pinned = 74 |
| 主包（index） | 119.92 kB / gzip 40.31 kB |
| echarts 分包 | 681.05 kB / gzip 223.48 kB |
| tanstack 分包 | 118.65 kB / gzip 38.66 kB |
| 构建耗时 | 0.83 s |

<!-- metrics-json
{
  "generated_at": "2026-12-11 18:29",
  "bundle": {
    "build_seconds": 0.83,
    "groups": {
      "index": {
        "file_count": 1,
        "raw_kb": 119.92,
        "gzip_kb": 40.31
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
        "raw_kb": 1326.01,
        "gzip_kb": 429.31
      }
    }
  },
  "tests": {
    "files": 199,
    "passed": 1559,
    "skipped": 2,
    "failed": 0,
    "wall_seconds": 13.9
  },
  "status": {
    "native": 74,
    "data": 0,
    "v1-only": 0,
    "v1-pinned": 0
  },
  "claims": {
    "four_tier": "74 native + 0 data + 0 v1-only + 0 v1-pinned = 74",
    "tests": "1559 passed / 2 skipped",
    "files": "199 文件",
    "main_bundle": "119.92 kB / gzip 40.31 kB",
    "echarts_bundle": "681.05 kB / gzip 223.48 kB"
  }
}
-->
