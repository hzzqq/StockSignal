# -*- coding: utf-8 -*-
"""modules/health_score.py 守卫与行为测试（v1 四维健康评分纯函数化）。

覆盖：四维齐全、单维缺失（禁止补 0 / 50 冒充）、分类边界、依赖注入、AST 依赖红线。
"""
from __future__ import annotations

import ast
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

from modules import health_score as hs  # noqa: E402

MODULE_PATH = os.path.join(PROJECT_ROOT, "modules", "health_score.py")
V1_PATH = os.path.join(PROJECT_ROOT, "pages", "34_体检扫描.py")

EXPECTED_KEYS = {
    "code", "name", "patterns", "main_net", "dims", "composite",
    "pe", "roe", "rev_yoy", "priority", "names", "unavailable_dims",
    "complete", "error",
}


class _FakeFetcher:
    """最小依赖注入 fetcher：所有数据均来自构造参数，绝不触网。"""

    def __init__(self, *, daily=None, analysis=None, fundamentals=None,
                 valuation=None, fund_flow=None, financial=None, name=None,
                 fail=None):
        self.daily = daily
        self.analysis = analysis
        self.fundamentals = fundamentals
        self.valuation = valuation
        self.fund_flow = fund_flow
        self.financial = financial
        self.name = name
        self.fail = fail
        self.calls = []

    def get_daily(self, code, start=None, end=None):
        self.calls.append(("get_daily", code, start, end))
        if self.fail == "daily":
            raise RuntimeError("daily boom")
        return self.daily

    def get_analysis(self, code):
        self.calls.append(("get_analysis", code))
        return self.analysis

    def get_fundamentals(self, code):
        self.calls.append(("get_fundamentals", code))
        if self.fail == "fundamentals":
            raise RuntimeError("fundamentals boom")
        return self.fundamentals

    def get_valuation(self, code):
        self.calls.append(("get_valuation", code))
        return self.valuation

    def get_fund_flow(self, code):
        self.calls.append(("get_fund_flow", code))
        return self.fund_flow

    def get_financial_indicators(self, code):
        self.calls.append(("get_financial_indicators", code))
        return self.financial

    def get_name_only(self, code):
        self.calls.append(("get_name_only", code))
        return self.name


def _full_data():
    """四维齐全的输入；分数按 v1 公式手算得出。"""
    return {
        "name": "测试股份",
        "patterns": [{"name": "金叉", "bias": "看涨"}],
        "analysis": {
            "trend": {"trend_score": 80},
            "momentum": {"momentum_score": 70},
            "volume": {"volume_price_score": 60},
        },
        "main_net": 2e8,          # 2 亿 -> 78.0
        "roe": 18, "rev_yoy": 20, "profit_yoy": 35,   # 84.4
        "pe": 12, "pb": 2, "dv": 2,                   # 80.5
    }


def _real_imports(source: str) -> list[str]:
    """解析真实 import 语句（而非子串匹配），避免 docstring 误报。"""
    tree = ast.parse(source)
    mods = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level == 0 and base:
                mods.append(base)
            if base:
                for a in node.names:
                    mods.append(f"{base}.{a.name}")
            elif node.level == 0:
                mods.extend(a.name for a in node.names)
    return mods


FORBIDDEN_ROOTS = ("streamlit", "modules.session", "modules.page_utils")


def _forbidden_in(source: str) -> list[str]:
    imports = _real_imports(source)
    return [
        m for m in imports
        if any(m == root or m.startswith(root + ".") for root in FORBIDDEN_ROOTS)
    ]


# ─────────────────────── 四维齐全 ───────────────────────
def test_full_dimensions_exact_scores():
    r = hs.health_score("000001", data=_full_data())
    assert set(r) == EXPECTED_KEYS
    assert r["code"] == "000001"
    assert r["name"] == "测试股份"
    assert r["dims"] == {
        "技术面": 71.0,
        "资金面": 78.0,
        "财务健康": 84.4,
        "估值": 80.5,
    }
    assert r["composite"] == 78.0
    assert r["priority"] == "HIGH"
    assert r["names"] == ["金叉"]
    assert r["main_net"] == 2e8
    assert r["unavailable_dims"] == []
    assert r["complete"] is True
    assert r["error"] is None


def test_fake_fetcher_di_all_dimensions():
    d = _full_data()
    f = _FakeFetcher(
        analysis=d["analysis"],
        fund_flow={"main_net": d["main_net"]},
        fundamentals={"pe_ttm": 12, "pb": 2, "dv": 2, "roe": 18,
                      "rev_yoy": 20, "profit_yoy": 35},
        name="测试股份",
    )
    r = hs.health_score("1", fetcher=f)
    assert r["code"] == "000001"
    assert r["dims"] == {
        "技术面": 71.0, "资金面": 78.0, "财务健康": 84.4, "估值": 80.5,
    }
    assert r["composite"] == 78.0
    assert r["priority"] == "HIGH"
    assert ("get_daily", "000001") not in [(c[0], c[1]) for c in f.calls]
    assert r["error"] is None


@pytest.mark.parametrize("missing_key,expected_dim,expected_composite", [
    ("analysis", "技术面", 81.0),
    ("main_net", "资金面", 78.0),
    ("roe", "财务健康", 75.9),
    ("pe", "估值", 77.4),
])
def test_single_dimension_missing_is_none_not_zero_or_50(missing_key, expected_dim, expected_composite):
    d = _full_data()
    if missing_key == "roe":
        d.update({"rev_yoy": None, "profit_yoy": None})
    if missing_key == "pe":
        d.update({"pb": None, "dv": None})
    d.pop(missing_key, None)

    r = hs.health_score("600000", data=d)
    assert r["dims"][expected_dim] is None
    assert r["unavailable_dims"] == [expected_dim]
    assert r["complete"] is False
    assert r["composite"] == expected_composite


def test_all_dimensions_missing_never_fakes_a_score():
    r = hs.health_score("600001", data={"name": "空数据"})
    assert r["composite"] is None
    assert all(v is None for v in r["dims"].values())
    assert set(r["unavailable_dims"]) == {"技术面", "资金面", "财务健康", "估值"}
    assert r["complete"] is False
    assert r["priority"] == "WATCH"


def test_fetcher_failure_is_recorded_and_dim_stays_none():
    f = _FakeFetcher(fail="fundamentals", analysis={"trend": {"trend_score": 70}})
    r = hs.health_score("000002", fetcher=f)
    assert r["dims"]["技术面"] == 70.0
    assert r["dims"]["估值"] is None
    assert "估值" in r["unavailable_dims"]
    assert "fundamentals boom" in r["error"]


def test_invalid_code_returns_none():
    assert hs.health_score("") is None
    assert hs.health_score(None) is None


# ─────────────────────── 分类边界（逐字保留 v1 阈值） ───────────────────────
@pytest.mark.parametrize("score,expected", [
    (68.0, "HIGH"),
    (67.9, "WATCH"),
    (45.0, "WATCH"),
    (44.9, "ATTENTION"),
])
def test_classify_composite_boundaries_via_health_score(score, expected):
    # 仅技术面有值且设为 score，_composite 归一化后恰等于 score（其余维度诚实为 None）
    r = hs.health_score("000003", data={"analysis": {"trend": {"trend_score": score}}})
    assert r["composite"] == score
    assert r["priority"] == expected
    assert r["dims"]["资金面"] is None


@pytest.mark.parametrize("patterns,main_net,expected", [
    ([], None, "WATCH"),
    ([{"name": "金叉", "bias": ""}], 0, "HIGH"),
    ([{"name": "死叉", "bias": ""}], 0, "ATTENTION"),
    ([], 1.0, "HIGH"),
    ([], -1.0, "ATTENTION"),
    ([{"name": "均线转折", "bias": "看涨"}], -1e8, "HIGH"),
    ([{"name": "均线转折", "bias": "看跌"}], 0, "ATTENTION"),
])
def test_classify_fallback_without_composite(patterns, main_net, expected):
    prio, names, mn = hs.classify(patterns, main_net, None)
    assert prio == expected
    assert isinstance(names, list)
    assert (mn is None) == (main_net is None)


def test_v1_classify_bullish_and_money_precedence():
    # v1 原文顺序：has_bull or main_net > 0 先判 HIGH，再判 has_bear / main_net < 0
    prio, _, _ = hs.classify([{"name": "均线转折", "bias": "看跌"}], 1e8, None)
    assert prio == "HIGH"


def test_composite_overrides_bearish_pattern():
    # v1：有综合分时以其为主（composite >= 68 直接 HIGH，即使有看跌形态）
    prio, _, _ = hs.classify([{"name": "死叉", "bias": "看跌"}], -5e8, 68.0)
    assert prio == "HIGH"


# ─────────────────────── 权重 / 批量 / 排序 ───────────────────────
def test_weights_and_priority_rank_match_v1():
    assert hs._DIM_WEIGHTS == {"技术面": 0.30, "资金面": 0.25, "财务健康": 0.25, "估值": 0.20}
    assert hs.PRIORITY_RANK == {"HIGH": 0, "WATCH": 1, "ATTENTION": 2}
    assert hs.PRIORITY_LABEL == {"HIGH": "高优先级", "WATCH": "关注", "ATTENTION": "警惕"}


def test_run_health_scan_batch_isolation_and_sort():
    data = {
        "000001": _full_data(),
        "000002": {"analysis": {"trend": {"trend_score": 45.0}}},
        "000003": {},
    }
    results = hs.run_health_scan(["000001", "000002", "000003"], data=data)
    assert [r["code"] for r in results] == ["000001", "000002", "000003"]
    assert [r["priority"] for r in results] == ["HIGH", "WATCH", "WATCH"]
    assert results[2]["composite"] is None
    assert results[1]["dims"]["资金面"] is None


def test_daily_dataframe_di_uses_v1_cleaner_and_full_analysis():
    """注入真实形态的 DataFrame，验证 DataCleaner.full_pipeline → full_analysis 链路。"""
    import pandas as pd

    n = 80
    dates = pd.date_range("2026-01-01", periods=n, freq="B")
    rows = []
    for i in range(n):
        close = 10.0 + i * 0.05
        rows.append({
            "date": dates[i],
            "open": close - 0.02,
            "high": close + 0.08,
            "low": close - 0.08,
            "close": close,
            "volume": 100000 + i * 500,
        })
    df = pd.DataFrame(rows)
    f = _FakeFetcher(daily=df)
    r = hs.health_score("000004", fetcher=f)
    assert ("get_daily", "000004") in [(c[0], c[1]) for c in f.calls]
    assert isinstance(r["dims"]["技术面"], float)
    assert r["dims"]["估值"] is None and r["dims"]["资金面"] is None
    assert r["composite"] == r["dims"]["技术面"]


# ─────────────────────── AST 依赖红线 ───────────────────────
def test_no_streamlit_session_or_page_utils_imports():
    with open(MODULE_PATH, encoding="utf-8") as f:
        source = f.read()
    assert _real_imports(source), "未解析到任何 import，守卫空集恒真"
    bad = _forbidden_in(source)
    assert not bad, f"health_score.py 禁止 import streamlit / modules.session / modules.page_utils: {bad}"


def test_ast_guard_ignores_docstring_and_catches_real_imports():
    docstring_only = (
        '"""禁止 import streamlit / modules.session / modules.page_utils"""\n'
        "x = 1\n"
    )
    assert _forbidden_in(docstring_only) == []
    for stmt in (
        "import streamlit as st\n",
        "from modules import session\n",
        "from modules.page_utils import get_fetcher\n",
        "import modules.session.something\n",
    ):
        assert _forbidden_in(stmt), f"守卫漏检真实 import: {stmt.strip()}"


def test_v1_weights_source_unchanged():
    """确认 v1 源码里的权重与分类阈值仍是本模块迁移的真理源。"""
    with open(V1_PATH, encoding="utf-8") as f:
        v1 = f.read()
    assert '_DIM_WEIGHTS = {"技术面": 0.30, "资金面": 0.25, "财务健康": 0.25, "估值": 0.20}' in v1
    assert "if composite >= 68 or has_bull:" in v1
    assert "if composite < 45 or has_bear:" in v1
