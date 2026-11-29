"""
tests/test_cache_ttl_tiers.py
=============================
T-272③：页面层 TTL 分级契约——TTL_TIERS 单源常量 + 存量裸 TTL 快照守卫（增量守门）。

策略（诚实边界）：全仓 ~78 处存量裸 TTL 一律**维持现状**（改值即改行为、动静过大
且无行为收益），本守卫只拦「新增未登记裸 TTL」——新增 st.cache_data(ttl=<数字>)
而未登记快照即红，逼新代码引用 cache_utils.TTL_TIERS 或登记并说明理由。
快照：tests/fixtures/ttl_snapshot.json（AST 扫描 pages/ + modules/ + app.py）。
"""
import ast
import json
from collections import Counter
from pathlib import Path

from modules.cache_utils import TTL_TIERS

_PROJECT = Path(__file__).resolve().parents[1]
SNAPSHOT = _PROJECT / "tests" / "fixtures" / "ttl_snapshot.json"


def _scan() -> Counter:
    """扫描当前仓库的裸 ttl 装饰器多重集合 {(file, ttl): count}（与快照生成器同口径）。"""
    targets = []
    for d in ("pages", "modules"):
        targets.extend(sorted((_PROJECT / d).glob("*.py")))
    app = _PROJECT / "app.py"
    if app.exists():
        targets.append(app)

    counter: Counter = Counter()
    for p in targets:
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            for dec in getattr(node, "decorator_list", []):
                if not isinstance(dec, ast.Call):
                    continue
                func = dec.func
                if not (isinstance(func, ast.Attribute) and func.attr == "cache_data"):
                    continue
                for kw in dec.keywords:
                    if kw.arg == "ttl" and isinstance(kw.value, ast.Constant) \
                            and isinstance(kw.value.value, (int, float)):
                        rel = str(p.relative_to(_PROJECT)).replace("\\", "/")
                        counter[(rel, kw.value.value)] += 1
    return counter


def test_ttl_tiers_structure():
    """TTL_TIERS 四档常量：结构、数值、语义锚点（对齐 P1SignalLoader ttl=300）。"""
    assert set(TTL_TIERS) == {"realtime", "quote", "sentiment", "fundamental"}
    assert all(isinstance(v, (int, float)) and v > 0 for v in TTL_TIERS.values())
    assert TTL_TIERS["sentiment"] == 300, "sentiment 档应与 P1SignalLoader ttl 对齐"
    assert TTL_TIERS["realtime"] < TTL_TIERS["quote"] \
        < TTL_TIERS["sentiment"] < TTL_TIERS["fundamental"], "档位必须单调递增"


def test_snapshot_exists_and_nonempty():
    """快照文件存在且非空（防守卫自我静音：快照被删/清空时红）。"""
    assert SNAPSHOT.exists(), "裸 TTL 快照文件缺失——守卫失效，请用 E:/tmp 生成脚本重建"
    data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert data.get("entries"), "快照 entries 为空——守卫形同虚设"
    assert sum(e["count"] for e in data["entries"]) >= 50, \
        "快照规模骤降（全仓裸 TTL 应约 78 处）——疑似扫描口径被改窄"


def test_no_new_unregistered_bare_ttl():
    """增量守门：当前仓库裸 TTL 集合 ⊆ 快照（新增未登记即红，删除不拦）。"""
    snapshot = Counter()
    data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    for e in data["entries"]:
        snapshot[(e["file"], e["ttl"])] += e["count"]

    current = _scan()
    fresh = current - snapshot  # 新增部分
    assert not fresh, (
        "发现未登记的新增裸 TTL——请改用 cache_utils.TTL_TIERS 档位，"
        f"或更新 tests/fixtures/ttl_snapshot.json 并说明理由。新增项：{dict(fresh)}"
    )


# ── C1b（2026-11-29）：cached_ttl 裸数字守卫（增量守门第二口径）──────────
# 背景：快照守卫只扫 st.cache_data 装饰器，backend/ 的 cached_ttl 调用全部漏网，
# 曾新增 5 处裸数字（read_routes.py 300/1800/3*3600/3600/600），已于 2026-11-29
# 全部迁移为 modules/cache_utils.py 具名常量（PUBLIC_INDEX_TTL 等，行为零变化）。
# 迁移后全仓 cached_ttl 裸数字存量恰为 0（pages/ modules/ app.py backend/ 全扫），
# 故无需 LEGACY_RAW_TTL 存量快照集合——直接断言为空：新增裸数字即红。
# 守卫只拦首参为 int/float **字面量** 的 cached_ttl 调用；Name 引用常量、
# BinOp 算式（如 3 * 3600）、TTL_TIERS[...] 下标均不拦。
_CACHED_TTL_SCAN_ROOTS = ("pages", "modules")  # 非递归 *.py（与 _scan 同范式）


def _cached_ttl_scan_targets() -> list:
    """cached_ttl 守卫扫描目标：pages/ modules/ app.py + backend/ 顶层与 backend/api/。"""
    targets = []
    for d in _CACHED_TTL_SCAN_ROOTS:
        targets.extend(sorted((_PROJECT / d).glob("*.py")))
    app = _PROJECT / "app.py"
    if app.exists():
        targets.append(app)
    backend = _PROJECT / "backend"
    if backend.exists():
        targets.extend(sorted(backend.glob("*.py")))
        targets.extend(sorted((backend / "api").glob("*.py")))
    return targets


def _scan_cached_ttl(targets=None) -> list:
    """AST 收集 cached_ttl(<首参裸数字字面量>, ...) 调用，返回 [(rel_path, line, ttl)]。

    只拦 ast.Constant int/float 字面量；Name/BinOp/Subscript 等引用形式合法。
    """
    hits = []
    for p in (targets if targets is not None else _cached_ttl_scan_targets()):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Name) and func.id == "cached_ttl"):
                continue
            if not node.args:
                continue
            arg0 = node.args[0]
            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, (int, float)):
                try:
                    rel = str(p.relative_to(_PROJECT)).replace("\\", "/")
                except ValueError:  # 项目外路径（mutation 探针临时文件）：保留绝对路径
                    rel = str(p).replace("\\", "/")
                hits.append((rel, node.lineno, arg0.value))
    return hits


def test_no_bare_numeric_cached_ttl():
    """cached_ttl 裸数字守卫：迁移后存量为空，任何新增（含 backend/）即红。"""
    hits = _scan_cached_ttl()
    assert not hits, (
        "发现 cached_ttl(<裸数字>) 新增/回潮——请引用 modules/cache_utils.py 的"
        f"具名 TTL 常量（PUBLIC_INDEX_TTL / PUBLIC_TOP_SECTORS_TTL / W4B_FINANCIAL_TTL /"
        f" SP_CORE_TTL / FUNDFLOW_ENDPOINT_TTL / TTL_TIERS）。违规项：{hits}"
    )


def test_cached_ttl_guard_catches_new_literal(tmp_path):
    """mutation 反证（红）：临时文件加 cached_ttl(999, ...)，守卫必须精确命中。"""
    probe = tmp_path / "mutation_probe.py"
    probe.write_text(
        "from modules.cache_utils import cached_ttl\n\n\n"
        "def _probe():\n"
        "    return cached_ttl(999, 'mutation_probe', lambda: None)\n",
        encoding="utf-8",
    )
    hits = _scan_cached_ttl(targets=[probe])
    probe_rel = str(probe).replace("\\", "/")
    assert hits == [(probe_rel, 5, 999)], "守卫未命中新增裸数字——守卫失效"

    # 绿：同一文件改为具名常量引用后不再命中
    probe.write_text(
        "from modules.cache_utils import PUBLIC_INDEX_TTL, cached_ttl\n\n\n"
        "def _probe():\n"
        "    return cached_ttl(PUBLIC_INDEX_TTL, 'mutation_probe', lambda: None)\n",
        encoding="utf-8",
    )
    assert _scan_cached_ttl(targets=[probe]) == [], "常量引用被误拦——守卫口径过宽"

    # 绿：算式/下标引用（BinOp / Subscript）不拦
    probe.write_text(
        "from modules.cache_utils import TTL_TIERS, cached_ttl\n\n\n"
        "def _probe():\n"
        "    return cached_ttl(3 * 3600, 'a', lambda: None), "
        "cached_ttl(TTL_TIERS['sentiment'], 'b', lambda: None)\n",
        encoding="utf-8",
    )
    assert _scan_cached_ttl(targets=[probe]) == [], "算式/常量下标被误拦——守卫口径过宽"
