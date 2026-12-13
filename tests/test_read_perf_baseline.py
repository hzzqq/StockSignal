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
    """静态提取 `/api/v2/read/*` 的 GET 端点（按各蓝图 url_prefix 拼接）。

    刻意**不 create_app**：启动 Flask 应用在本仓要拉起调度线程与大量模块初始化，
    实测能让这个守卫卡住数分钟。这里只需要「端点是否存在」这个静态事实。

    注意：只读端点不止 `read_routes.py` 一个文件——`export_routes.py`
    （prefix=/api/v2/read）与 `earnings_routes.py`（prefix=/api/v2，路径含 /read/）
    也挂在同一命名空间下，所以必须逐文件解析自己的前缀再拼接。
    """
    out: set[str] = set()
    api_dir = ROOT / "backend" / "api"
    for f in sorted(api_dir.glob("*.py")):
        src = f.read_text(encoding="utf-8")
        m = re.search(r'Blueprint\([^)]*url_prefix\s*=\s*"([^"]+)"', src)
        if not m:
            continue
        prefix = m.group(1)
        rels = re.findall(r'@bp\.get\(\s*"([^"]+)"', src)
        rels += re.findall(r'@bp\.route\(\s*"([^"]+)"[^)]*methods\s*=\s*\[[^\]]*"GET"', src)
        out |= {prefix + rel for rel in rels}
    return {p for p in out if p.startswith("/api/v2/read")}


def test_baseline_paths_exist_in_source():
    """基线里写死的端点必须真实存在；已下线端点留在文档里会误导排查。"""
    recorded = {r["path"] for r in _payload()["endpoints"]}
    declared = _declared_read_routes()
    assert len(declared) > 20, f"正则没抓到端点（{len(declared)} 条），守卫本身可能失效"
    missing = sorted(recorded - declared)
    assert not missing, f"基线记录了不存在的端点：{missing}"


AUDIT = ROOT / "docs" / "backend" / "READ-ENDPOINTS-AUDIT.md"


def test_audit_is_separate_doc_and_not_used_for_regression():
    """`--all` 全量体检必须单独落盘：混进基线会让联网端点的耗时污染 --check 阈值。"""
    assert _payload()["endpoints"], "核心基线不能为空"
    if not AUDIT.is_file():
        return  # 还没跑过全量体检，不算错
    text = AUDIT.read_text(encoding="utf-8")
    m = re.search(r"<!-- perf-json\n(.*?)\n-->", text, re.S)
    assert m, "全量体检文档缺少 perf-json 块"
    data = json.loads(m.group(1))
    paths = {r["path"] for r in data["endpoints"]}
    assert paths, "全量体检没有任何端点记录"
    # 必须真实存在，不允许写死已下线的端点
    missing = sorted(paths - _declared_read_routes())
    assert not missing, f"体检报告记录了不存在的端点：{missing}"
    # 必须真的比核心基线更全，否则说明 --all 退化成核心清单
    core_paths = {r["path"] for r in _payload()["endpoints"]}
    assert paths - core_paths, "全量体检与核心基线端点集合相同，--all 疑似失效"
    # 明确写明不参与回归判定
    assert "不参与" in text, "全量体检文档必须声明不进 --check"
