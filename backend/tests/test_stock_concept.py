"""E7：modules.stock_concept.get_stock_concept 离线单测与依赖红线守卫。

覆盖：正常解析（行业/概念）、概念源优先与序列拼接、缺字段、取数失败诚实 None、
以及 AST 解析真实 import 语句的依赖红线（禁 streamlit / modules.session /
modules.page_utils）。
"""
import ast
from pathlib import Path

import pandas as pd
import pytest

from modules.stock_concept import get_stock_concept

MODULE_PATH = Path(__file__).resolve().parents[2] / "modules" / "stock_concept.py"


def _info_df(rows):
    """模拟 ak.stock_individual_info_em 的 item/value 两列 DataFrame。"""
    return pd.DataFrame(rows, columns=["item", "value"])


def test_normal_industry_parsed_and_concept_falls_back_to_industry():
    df = _info_df([
        ("股票代码", "600519"),
        ("股票简称", "贵州茅台"),
        ("行业", "白酒"),
        ("最新价", 1500.0),
    ])
    got = get_stock_concept("600519", fetcher=lambda symbol: df)
    assert got == {"industry": "白酒", "concept": "白酒"}


def test_fetcher_get_stock_concept_takes_priority_and_joins_sequence():
    df = _info_df([("行业", "白酒")])

    class _Fetcher:
        def get_stock_concept(self, code):
            assert code == "600519"
            return ["酱香型", "消费", ""]

        def __call__(self, symbol):
            assert symbol == "600519"
            return df

    got = get_stock_concept("600519", fetcher=_Fetcher())
    assert got == {"industry": "白酒", "concept": "酱香型、消费"}


def test_explicit_concept_row_wins_over_industry_fallback():
    df = _info_df([("行业", "白酒"), ("概念", "MSCI中国")])
    got = get_stock_concept("600519", fetcher=lambda symbol: df)
    assert got == {"industry": "白酒", "concept": "MSCI中国"}


def test_dict_info_supported():
    got = get_stock_concept(600519, fetcher=lambda symbol: {"行业": "银行"})
    assert got == {"industry": "银行", "concept": "银行"}


def test_module_like_fetcher_supported():
    class _AkLike:
        @staticmethod
        def stock_individual_info_em(symbol):
            return _info_df([("行业", "半导体")])

    assert get_stock_concept("688981", fetcher=_AkLike()) == {
        "industry": "半导体", "concept": "半导体",
    }


def test_missing_industry_row_returns_none():
    df = _info_df([("股票简称", "贵州茅台"), ("最新价", 1500.0)])
    assert get_stock_concept("600519", fetcher=lambda symbol: df) is None


def test_missing_columns_returns_none():
    df = pd.DataFrame([{"name": "贵州茅台", "industry": "白酒"}])
    assert get_stock_concept("600519", fetcher=lambda symbol: df) is None


@pytest.mark.parametrize("df", [
    pd.DataFrame(columns=["item", "value"]),
    _info_df([("行业", None)]),
    _info_df([("行业", float("nan"))]),
    _info_df([("行业", "   ")]),
])
def test_empty_or_blank_industry_value_returns_none(df):
    assert get_stock_concept("600519", fetcher=lambda symbol: df) is None


def test_info_fetch_failure_returns_honest_none():
    def _boom(symbol):
        raise ConnectionError("akshare timeout")

    assert get_stock_concept("600519", fetcher=_boom) is None


def test_primary_concept_failure_falls_back_to_industry():
    df = _info_df([("行业", "银行")])

    class _Fetcher:
        def get_stock_concept(self, code):
            raise RuntimeError("concept source down")

        def __call__(self, symbol):
            return df

    assert get_stock_concept("601398", fetcher=_Fetcher()) == {
        "industry": "银行", "concept": "银行",
    }


def test_primary_concept_empty_and_info_failure_returns_none():
    class _Fetcher:
        def get_stock_concept(self, code):
            return []

        def __call__(self, symbol):
            raise TimeoutError("timeout")

    assert get_stock_concept("601398", fetcher=_Fetcher()) is None


@pytest.mark.parametrize("code", [None, "", "   "])
def test_invalid_code_returns_none(code):
    assert get_stock_concept(code, fetcher=lambda symbol: _info_df([("行业", "银行")])) is None


def test_default_fetcher_failure_returns_none(monkeypatch):
    """fetcher=None 懒加载 akshare；网络失败时诚实返回 None。"""
    import sys
    import types

    fake_ak = types.ModuleType("akshare")

    def _boom(symbol):
        raise RuntimeError("network down")

    fake_ak.stock_individual_info_em = _boom
    monkeypatch.setitem(sys.modules, "akshare", fake_ak)
    assert get_stock_concept("600519") is None


def test_ast_dependency_redline():
    """AST 解析真实 import 语句：禁 streamlit / modules.session / modules.page_utils。"""
    tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"), filename=str(MODULE_PATH))
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            imported.extend(f"{mod}.{alias.name}" if mod else alias.name for alias in node.names)
    forbidden = ("streamlit", "modules.session", "modules.page_utils")
    for name in imported:
        for bad in forbidden:
            assert name != bad and not name.startswith(bad + "."), f"违规依赖: {name}"


def test_no_fabricated_placeholder_in_source():
    """诚实红线：不返回补 0 / '—' 占位。"""
    src = MODULE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(MODULE_PATH))
    literals = [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    assert "—" not in literals
