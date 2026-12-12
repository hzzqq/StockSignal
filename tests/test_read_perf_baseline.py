"""只读端点性能基线守卫（T-1290）。

本守卫**不重跑测量**（否则每次 pytest 都要真打几十个端点），只校验三件事：
  1. `docs/backend/READ-PERF-BASELINE.md` 结构与机器可读块完整、数值自洽；
  2. 基线里的端点都真实存在于 Flask `url_map`（防止文档写死已下线端点）；
  3. 脚本里的核心端点清单与文档记录一致（改了清单却没刷新基线会立刻变红）。

真正的性能回归判定由 `python scripts/bench_read_endpoints.py --check` 完成
（与 `gen_frontend_v2_metrics.py --check` 同款：人工/流水线触发，不进 pytest）。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DOC = ROOT / "docs" / "backend" / "READ-PERF-BASELINE.md"


def _payload() -> dict:
    assert DOC.is_file(), f"缺少基线文档：{DOC.relative_to(ROOT)}（跑 scripts/bench_read_endpoints.py 生成）"
    text = DOC.read_text(encoding="utf-8")
    m = re.search(r"<!-- perf-json\n(.*?)\n-->", text, re.S)
    assert m, "文档缺少 perf-json 块"
    return json.loads(m.group(1))


def test_payload_shape():
    data = _payload()
    for key in ("generated_at", "rounds", "degrade_factor", "abs_slack_ms", "slow_ms", "endpoints"):
        assert key in data, f"基线缺字段 {key}"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", data["generated_at"]), data["generated_at"]
    assert data["rounds"] >= 1
    assert isinstance(data["endpoints"], list) and data["endpoints"], "端点清单为空"
    assert data["degrade_factor"] >= 1.0 and data["abs_slack_ms"] > 0


def test_each_endpoint_numbers_are_self_consistent():
    for r in _payload()["endpoints"]:
        assert r["path"].startswith("/api/v2/read/"), r
        assert isinstance(r["path"], str) and r["path"]
        if r["p95_ms"] is None:
            # 不可测端点必须带原因，绝不编造耗时
            assert r["error"], f"{r['path']} 无耗时却没写原因"
            assert r["p50_ms"] is None and r["max_ms"] is None, r["path"]
            continue
        assert r["error"] is None, f"{r['path']} 有耗时却又带错误：{r['error']}"
        assert 0 < r["p50_ms"] <= r["p95_ms"] <= r["max_ms"], r
        assert r["rounds"] >= 1
        assert r["slow"] == (r["p95_ms"] >= _payload()["slow_ms"]), f"{r['path']} 偏慢标记与阈值不一致"


def test_core_endpoint_list_matches_script():
    """脚本清单改了但没重跑基线 → 红（防止基线与代码脱钩）。"""
    from scripts.bench_read_endpoints import CORE_ENDPOINTS

    recorded = {r["path"] for r in _payload()["endpoints"]}
    assert set(CORE_ENDPOINTS) == recorded, (
        f"脚本核心端点 {sorted(CORE_ENDPOINTS)} != 基线记录 {sorted(recorded)}；"
        "改清单后请重跑 scripts/bench_read_endpoints.py"
    )


def _declared_read_routes() -> set[str]:
    """从 read_routes.py 源码静态提取已注册的只读 GET 路径（补回蓝图前缀）。

    刻意**不 create_app**：启动 Flask 应用在本仓要拉起调度线程与大量模块初始化，
    实测能让这一个守卫卡住数分钟。这里只需要「端点是否存在」这个静态事实。

    注：装饰器里写的是蓝图内相对路径（`@bp.get("/daily-snapshot")`），
    完整路径由注册时加的 `/api/v2/read` 前缀拼成。
    """
    src = (ROOT / "backend" / "api" / "read_routes.py").read_text(encoding="utf-8")
    rel = re.findall(r'@bp\.get\(\s*"([^"]+)"', src)
    return {"/api/v2/read" + p for p in rel}


def test_baseline_paths_exist_in_source():
    """基线里写死的端点必须真实存在；已下线端点留在文档里会误导排查。"""
    recorded = {r["path"] for r in _payload()["endpoints"]}
    declared = _declared_read_routes()
    assert len(declared) > 20, f"正则没抓到端点（{len(declared)} 条），守卫本身可能失效"
    missing = sorted(recorded - declared)
    assert not missing, f"基线记录了不存在的端点：{missing}"
