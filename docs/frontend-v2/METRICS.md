# StockSignal v2 · 前端实测指标

> 生成时间：2026-12-20 22:02 · 由 `python scripts/gen_frontend_v2_metrics.py` 实跑产出。
> 数据来源：`vite build` 产物体积（原始 / gzip）+ `vitest run` JSON 报告 + `v2Mapping.statusCounts()`。
>
> 改前端代码或新增测试后**必须重跑本脚本**；`tests/test_frontend_v2_docs_metrics.py`
> 会校验各文档引用与本文一致，并对磁盘上的测试文件数做实时核对。

| 指标 | 实测值 |
|---|---|
| 测试文件 | 216 |
| 测试用例 | 1763 passed / 2 skipped（failed 0） |
| vitest 整轮耗时 | 23.3 s |
| 四档覆盖 | 74 native + 0 data + 0 v1-only + 0 v1-pinned = 74 |
| 主包（index） | 128.24 kB / gzip 42.69 kB |
| echarts 分包 | 681.05 kB / gzip 223.48 kB |
| tanstack 分包 | 118.65 kB / gzip 38.66 kB |
| 构建耗时 | 1.16 s |

<!-- metrics-json
{
  "generated_at": "2026-12-20 22:02",
  "bundle": {
    "build_seconds": 1.16,
    "groups": {
      "index": {
        "file_count": 1,
        "raw_kb": 128.24,
        "gzip_kb": 42.69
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
        "file_count": 104,
        "raw_kb": 1368.18,
        "gzip_kb": 443.52
      }
    }
  },
  "tests": {
    "files": 216,
    "passed": 1763,
    "skipped": 2,
    "failed": 0,
    "wall_seconds": 23.3
  },
  "status": {
    "native": 74,
    "data": 0,
    "v1-only": 0,
    "v1-pinned": 0
  },
  "claims": {
    "four_tier": "74 native + 0 data + 0 v1-only + 0 v1-pinned = 74",
    "tests": "1763 passed / 2 skipped",
    "files": "216 文件",
    "main_bundle": "128.24 kB / gzip 42.69 kB",
    "echarts_bundle": "681.05 kB / gzip 223.48 kB"
  }
}
-->
