"""前端文档实测指标一致性守卫（评审 P2-1）。

背景：DESIGN.md / V1-RETIREMENT-PLAN / V1-V2-PARITY / V2-STATUS-PLAN 曾把
包体积、测试数、四档统计写死在正文里，互相矛盾且与代码脱钩——同一时期存在
64+10、65+9、66+8 三种四档口径，测试数停在 672 passed / 98 文件。

单一真理源：docs/frontend-v2/METRICS.md，由 scripts/gen_frontend_v2_metrics.py
实跑 vite build + vitest + v2Mapping.statusCounts() 生成。

本守卫不重跑构建（避免 Python 测试依赖 node_modules），只做三件事：
  1. METRICS.md 结构完整、机器可读块可解析、记录的是全绿结果；
  2. 各文档的「当前口径」必须与 METRICS.md 逐字一致；
  3. 磁盘上的 vitest 测试文件数必须等于 METRICS.md 记录值——这是实时核对，
     新增/删除测试文件却不刷新 METRICS.md 会立刻变红。

改前端规模后的动作：重跑
`python scripts/gen_frontend_v2_metrics.py --node <node22路径>`，
再按守卫报错同步对应文档。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
METRICS = ROOT / "docs" / "frontend-v2" / "METRICS.md"
DESIGN = ROOT / "frontend-v2" / "DESIGN.md"
RETIRE = ROOT / "docs" / "frontend-v2" / "V1-RETIREMENT-PLAN.md"
PARITY = ROOT / "docs" / "frontend-v2" / "V1-V2-PARITY.md"
STATUS = ROOT / "docs" / "frontend-v2" / "V2-STATUS-PLAN.md"
# v1 退役冻结基线（C1 守卫收口）：页数不再硬编码，改从冻结清单解析。
# 依据 docs/frontend-v2/V1-RETIREMENT-EXECUTION-PLAN.md §2.3；D1 删除 pages/ 后
# 四档之和仍须等于冻结清单页数（74），公开数字不得漂移。
V1_PAGES_TS = ROOT / "frontend-v2" / "src" / "features" / "catalog" / "v1Pages.ts"

_TEST_SUFFIXES = (".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx")
# 冻结清单里的文件名：`'20_个股研究.py',` 或 `"20_个股研究.py",`
_PAGE_IN_TS = re.compile(r"['\"](\d+_[^'\"]+\.py)['\"]")


def _frozen_v1_pages_total() -> int:
    """v1 页面总数取自退役冻结基线 v1Pages.ts（手维护清单，不再实扫磁盘）。"""
    assert V1_PAGES_TS.is_file(), f"退役冻结清单缺失：{V1_PAGES_TS}"
    total = len(set(_PAGE_IN_TS.findall(V1_PAGES_TS.read_text(encoding="utf-8"))))
    assert total >= 70, f"冻结清单解析异常，仅 {total} 页（v1Pages.ts 改格式？）"
    return total


def _read(p: Path) -> str:
    assert p.is_file(), f"缺少文件：{p.relative_to(ROOT)}"
    return p.read_text(encoding="utf-8")


def _metrics() -> dict:
    m = re.search(r"<!-- metrics-json\n(.*?)\n-->", _read(METRICS), re.S)
    assert m, "METRICS.md 缺少 metrics-json 块（应由 scripts/gen_frontend_v2_metrics.py 写入）"
    data = json.loads(m.group(1))
    for key in ("generated_at", "bundle", "tests", "status", "claims"):
        assert key in data, f"METRICS.md 缺字段 {key}"
    return data


def test_metrics_json_shape_and_green():
    data = _metrics()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", data["generated_at"]), data["generated_at"]
    status = data["status"]
    frozen_total = _frozen_v1_pages_total()
    assert sum(status.values()) == frozen_total, (
        f"四档之和必须等于退役冻结清单页数 {frozen_total}，实际 {status}"
    )
    tests = data["tests"]
    assert tests["files"] >= 100 and tests["passed"] >= 1000
    assert tests["failed"] == 0, f"METRICS 记录 failed={tests['failed']}，当前测试不是全绿"


def test_disk_test_files_match_metrics():
    actual = sum(
        1
        for base in (ROOT / "frontend-v2" / "src", ROOT / "frontend-v2" / "tests")
        for p in base.rglob("*")
        if p.is_file() and p.name.endswith(_TEST_SUFFIXES)
    )
    expected = _metrics()["tests"]["files"]
    assert actual == expected, (
        f"磁盘 vitest 测试文件数 {actual} != METRICS.md {expected}；"
        "改测试后请重跑 scripts/gen_frontend_v2_metrics.py"
    )


def test_design_bundle_numbers_match_metrics():
    claims = _metrics()["claims"]
    design = _read(DESIGN)
    assert claims["main_bundle"] in design, (
        f"DESIGN.md 未同步主包体积（应含 {claims['main_bundle']}）"
    )
    assert claims["echarts_bundle"] in design, (
        f"DESIGN.md 未同步 echarts 体积（应含 {claims['echarts_bundle']}）"
    )


def test_retirement_plan_current_claims_match_metrics():
    claims = _metrics()["claims"]
    text = _read(RETIRE)
    assert claims["four_tier"] in text, f"V1-RETIREMENT-PLAN.md 四档口径未同步：{claims['four_tier']}"
    assert claims["tests"] in text, f"V1-RETIREMENT-PLAN.md 测试数未同步：{claims['tests']}"
    assert claims["files"] in text, f"V1-RETIREMENT-PLAN.md 测试文件数未同步：{claims['files']}"


def test_parity_four_tier_matches_metrics():
    claim = _metrics()["claims"]["four_tier"]
    assert claim in _read(PARITY), f"V1-V2-PARITY.md 四档统计未同步：{claim}"


def test_status_plan_real_browser_correction_present():
    text = _read(STATUS)
    assert "2026-12-04 复核" in text, "V2-STATUS-PLAN.md 缺少真浏览器审计的纠偏记录"
    assert "shoot_frontend_v2.py" in text
    assert "c0824f3e" in text
