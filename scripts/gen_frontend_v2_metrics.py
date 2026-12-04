"""生成/校验 v2 前端实测指标（P2-1）。

背景：前端文档（DESIGN.md、V1-RETIREMENT-PLAN.md、V1-V2-PARITY.md、
V2-STATUS-PLAN.md）里的包体积 / 测试数 / 四档统计曾大面积与代码脱钩，
且互相矛盾。本脚本是这些数字的唯一生成源：

  1. 实跑 `vite build`，读 dist/assets/*.js 的原始与 gzip 体积；
  2. 实跑 `vitest run --reporter=json`，取测试文件数 / 通过 / 跳过；
  3. 实跑 v2Mapping.test.ts，抓 statusCounts() 打印的四档统计；
  4. 写出 docs/frontend-v2/METRICS.md（含机器可读 metrics-json 块）。

用法：
    python scripts/gen_frontend_v2_metrics.py --node <node22路径>
    python scripts/gen_frontend_v2_metrics.py --check   # 不写文件，比对漂移即 exit 1

注意：vitest 5 要求 Node >= 22.12；PATH 里的 Node 20 会直接报错，请显式传
--node（本机：C:/Users/Administrator/.workbuddy/binaries/node/versions/22.22.2-6/node.exe）。
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend-v2"
METRICS_MD = ROOT / "docs" / "frontend-v2" / "METRICS.md"


def _run(cmd: list[str], *, timeout: int = 900) -> str:
    proc = subprocess.run(
        cmd,
        cwd=str(FRONTEND),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        tail = "\n".join(out.splitlines()[-25:])
        raise SystemExit(f"[metrics] 命令失败（exit {proc.returncode}）：{' '.join(cmd)}\n{tail}")
    return out


def _node_bin(cli: str | None) -> str:
    node = cli or os.environ.get("NODE_BIN") or shutil.which("node")
    if not node:
        raise SystemExit("[metrics] 找不到 node，请用 --node 指定 Node 22+ 路径")
    ver = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    major = int(re.sub(r"^v(\d+).*", r"\1", ver) or 0)
    if major < 22:
        raise SystemExit(f"[metrics] 当前 node {ver} 低于 22，vitest 5 无法运行；请用 --node 指定")
    return node


def _kb(n: int) -> float:
    return round(n / 1024.0, 2)


def _bundle_stats() -> dict:
    started = time.time()
    out = _run([NODE, "node_modules/vite/bin/vite.js", "build"])
    m = re.search(r"built in ([\d.]+)s", out)
    build_s = float(m.group(1)) if m else round(time.time() - started, 2)
    files = sorted((FRONTEND / "dist" / "assets").glob("*.js"))
    if not files:
        raise SystemExit("[metrics] dist/assets 下没有 js 产物，构建疑似失败")
    groups = {"index": [], "echarts": [], "tanstack": [], "other": []}
    for f in files:
        name = f.name
        key = next((k for k in ("index", "echarts", "tanstack") if name.startswith(k + "-")), "other")
        data = f.read_bytes()
        groups[key].append({"file": name, "raw": _kb(len(data)), "gzip": _kb(len(gzip.compress(data, 9)))})
    merged = {}
    for key, items in groups.items():
        merged[key] = {
            "file_count": len(items),
            "raw_kb": round(sum(i["raw"] for i in items), 2),
            "gzip_kb": round(sum(i["gzip"] for i in items), 2),
        }
    return {"build_seconds": round(build_s, 2), "groups": merged}


def _vitest_stats() -> dict:
    report = FRONTEND / ".metrics-vitest.json"
    started = time.time()
    _run([NODE, "node_modules/vitest/vitest.mjs", "run", "--reporter=json", f"--outputFile={report}"])
    wall = round(time.time() - started, 1)
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    finally:
        report.unlink(missing_ok=True)
    return {
        "files": len(data.get("testResults") or []),
        "passed": int(data.get("numPassedTests") or 0),
        "skipped": int(data.get("numPendingTests") or 0),
        "failed": int(data.get("numFailedTests") or 0),
        "wall_seconds": wall,
    }


def _status_counts() -> dict:
    out = _run(
        [NODE, "node_modules/vitest/vitest.mjs", "run",
         "src/features/catalog/v2Mapping.test.ts", "--reporter=verbose"]
    )
    m = re.search(r"statusCounts = (\{[^{}]*\})", out)
    if not m:
        raise SystemExit("[metrics] 未抓到 v2Mapping statusCounts 输出，检查该测试是否仍打印统计")
    return json.loads(m.group(1))


def _render(metrics: dict) -> str:
    b = metrics["bundle"]["groups"]
    t = metrics["tests"]
    s = metrics["status"]
    claims = {
        "four_tier": (
            f"{s['native']} native + {s['data']} data + {s['v1-only']} v1-only "
            f"+ {s['v1-pinned']} v1-pinned = {sum(s.values())}"
        ),
        "tests": f"{t['passed']} passed / {t['skipped']} skipped",
        "files": f"{t['files']} 文件",
        "main_bundle": f"{b['index']['raw_kb']:.2f} kB / gzip {b['index']['gzip_kb']:.2f} kB",
        "echarts_bundle": f"{b['echarts']['raw_kb']:.2f} kB / gzip {b['echarts']['gzip_kb']:.2f} kB",
    }
    metrics["claims"] = claims
    payload = json.dumps(metrics, ensure_ascii=False, indent=2)
    return f"""# StockSignal v2 · 前端实测指标

> 生成时间：{metrics['generated_at']} · 由 `python scripts/gen_frontend_v2_metrics.py` 实跑产出。
> 数据来源：`vite build` 产物体积（原始 / gzip）+ `vitest run` JSON 报告 + `v2Mapping.statusCounts()`。
>
> 改前端代码或新增测试后**必须重跑本脚本**；`tests/test_frontend_v2_docs_metrics.py`
> 会校验各文档引用与本文一致，并对磁盘上的测试文件数做实时核对。

| 指标 | 实测值 |
|---|---|
| 测试文件 | {t['files']} |
| 测试用例 | {t['passed']} passed / {t['skipped']} skipped（failed {t['failed']}） |
| vitest 整轮耗时 | {t['wall_seconds']} s |
| 四档覆盖 | {claims['four_tier']} |
| 主包（index） | {b['index']['raw_kb']:.2f} kB / gzip {b['index']['gzip_kb']:.2f} kB |
| echarts 分包 | {b['echarts']['raw_kb']:.2f} kB / gzip {b['echarts']['gzip_kb']:.2f} kB |
| tanstack 分包 | {b['tanstack']['raw_kb']:.2f} kB / gzip {b['tanstack']['gzip_kb']:.2f} kB |
| 构建耗时 | {metrics['bundle']['build_seconds']} s |

<!-- metrics-json
{payload}
-->
"""


def main() -> int:
    global NODE
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default=None, help="Node 22+ 可执行文件路径")
    ap.add_argument("--check", action="store_true", help="只比对不写文件，漂移即 exit 1")
    args = ap.parse_args()
    NODE = _node_bin(args.node)

    metrics = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "bundle": _bundle_stats(),
        "tests": _vitest_stats(),
        "status": _status_counts(),
    }
    rendered = _render(metrics)

    if args.check:
        if not METRICS_MD.is_file():
            print("[metrics] 缺少 docs/frontend-v2/METRICS.md，请先不带 --check 跑一次")
            return 1
        old_json = _stable(_extract_json(METRICS_MD.read_text(encoding="utf-8")))
        new_json = _stable(metrics)
        if old_json != new_json:
            print("[metrics] 实测指标与文档不一致：")
            for key in sorted(new_json):
                if old_json.get(key) != new_json[key]:
                    print(f"  - {key}: 文档 {old_json.get(key)} → 实测 {new_json[key]}")
            return 1
        print("[metrics] 一致")
        return 0

    METRICS_MD.parent.mkdir(parents=True, exist_ok=True)
    METRICS_MD.write_text(rendered, encoding="utf-8")
    print(f"[metrics] 已写 {METRICS_MD.relative_to(ROOT)}")
    print(f"  测试 {metrics['tests']['files']} 文件 / {metrics['tests']['passed']} passed"
          f" / {metrics['tests']['skipped']} skipped")
    print(f"  四档 {metrics['claims']['four_tier']}")
    print(f"  主包 {metrics['claims']['main_bundle']}；echarts {metrics['claims']['echarts_bundle']}")
    return 0


def _stable(payload: dict) -> dict:
    """比对时剔除易漂移的观测项（生成时间 / 构建耗时 / 测试墙钟）。"""
    data = json.loads(json.dumps(payload, ensure_ascii=False))
    data.pop("generated_at", None)
    (data.get("bundle") or {}).pop("build_seconds", None)
    (data.get("tests") or {}).pop("wall_seconds", None)
    return data


def _extract_json(text: str) -> dict:
    m = re.search(r"<!-- metrics-json\n(.*?)\n-->", text, re.S)
    if not m:
        raise SystemExit("[metrics] METRICS.md 缺少 metrics-json 块")
    return json.loads(m.group(1))


if __name__ == "__main__":
    sys.exit(main())
