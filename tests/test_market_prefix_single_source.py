# -*- coding: utf-8 -*-  # noqa: UP009
"""T-1307 守卫：市场前缀判定单一真理源。

缺陷实证（2026-12-13，T-1306 修复时顺藤摸瓜）：
全仓曾有 **5 套**手写前缀规则，互相对不上——
  - ``_feed_io._symbol_to_sina`` / ``fetcher_realtime.get_stock_intraday_sina`` /
    新浪主路径：``"6" 开头 sh、其余 sz`` → 北交所 8/4/92 开头全被拼成 ``sz8xxxxx``；
  - ``spot_rank._qq_prefix`` / ``stock_risk._sina_symbol``：北交所判成 ``bj``（对）；
  - ``_market_data_io.fetch_financial`` 与 v1 基本面页：三大报表写死 ``sh{code}``
    → 深市 000/300 开头的利润表/资产负债表/现金流量表全部取不到。

修法：``modules.fetcher_core.market_of`` 作唯一判定，各源只派生输出格式。
本文件锁三件事：
  1. ``market_of`` 的代码段口径表；
  2. 四个派生函数确实走同一口径（北交所不再落 sz）；
  3. AST 扫描禁止白名单外再出现「手写 sh/sz/bj 前缀拼接」。
"""
from __future__ import annotations

import ast
import pathlib

import pytest

from modules.fetcher_core import market_of
from modules._feed_io import _symbol_to_bs, _symbol_to_sina
from modules.spot_rank import _qq_prefix
from modules.stock_risk import _sina_symbol
from backend.services.stock_service import normalize_symbol

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCAN_DIRS = ("backend", "modules", "pages", "mcp_server")

# 允许保留手写前缀的文件及理由：
ALLOW_FILES = {
    # 真理源本身（market_of 返回常量，不拼前缀；保留以便后续派生函数内联）
    "modules/fetcher_core/__init__.py",
    # 指数代码是 sh/sz 的另一套口径（000001 指数=sh，个股=sz），不能套 market_of
    "modules/_market_data_io.py",
    # 离线股票库导入脚本，不进取数链路
    "backend/scripts/import_stocks.py",
}

PREFIXES = {"sh", "sz", "bj"}


def _is_prefix_const(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value in PREFIXES


def _is_startswith_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "startswith"
    )


def _hardcoded_prefix_sites() -> list[str]:
    """扫描手写前缀：``f"sh{code}"`` / ``"sz" + code`` / ``f"{'sh' if x.startswith('6') else 'sz'}{x}"``。"""
    bad: list[str] = []
    for d in SCAN_DIRS:
        for path in sorted((ROOT / d).rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if rel in ALLOW_FILES or "/tests/" in f"/{rel}":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.JoinedStr):
                    # ① f-string 首位就是字面前缀：f"sh{code}"
                    first = node.values[0] if node.values else None
                    if _is_prefix_const(first):
                        bad.append(f"{rel}:{first.lineno} f-string 字面前缀 {first.value!r}")  # type: ignore[union-attr]
                    # ② 内部三元：f"{'sh' if x.startswith('6') else 'sz'}{x}"
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.IfExp) and _is_startswith_call(sub.test):
                            if _is_prefix_const(sub.body) or _is_prefix_const(sub.orelse):
                                bad.append(
                                    f"{rel}:{sub.lineno} f-string 内 startswith 三元前缀 "
                                    f"{getattr(sub.body, 'value', '?')!r}/{getattr(sub.orelse, 'value', '?')!r}"
                                )
                elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                    left = node.left
                    if _is_prefix_const(left):
                        bad.append(f"{rel}:{left.lineno} 字符串拼接前缀 {left.value!r}")  # type: ignore[union-attr]
    return bad


@pytest.mark.parametrize("code,expected", [
    ("600519", "sh"), ("688001", "sh"), ("510300", "sh"), ("900901", "sh"),
    ("000001", "sz"), ("002594", "sz"), ("300750", "sz"), ("200011", "sz"),
    ("159915", "sz"), ("399001", "sz"),
    ("830799", "bj"), ("430047", "bj"), ("872925", "bj"), ("920001", "bj"),
    ("", ""), ("abc", ""), ("12345", ""), (None, ""),
])
def test_market_of_code_segments(code, expected):
    assert market_of(code) == expected


@pytest.mark.parametrize("code", ["830799", "430047", "920001"])
def test_derived_prefixes_agree_on_bse(code):
    """北交所代码：新浪/腾讯/BaoStock/服务层必须同判 bj（旧实现新浪侧落 sz 取不到数）。"""
    assert _symbol_to_sina(code) == f"bj{code}"
    assert _symbol_to_bs(code) == f"bj.{code}"
    assert _qq_prefix(code) == f"bj{code}"
    assert _sina_symbol(code) == f"bj{code}"
    assert normalize_symbol(code) == f"bj{code}"


def test_derived_prefixes_agree_on_sh_sz():
    for code, mkt in (("600519", "sh"), ("000001", "sz"), ("300750", "sz"), ("688001", "sh")):
        assert _symbol_to_sina(code) == f"{mkt}{code}"
        assert _qq_prefix(code) == f"{mkt}{code}"
        assert _sina_symbol(code) == f"{mkt}{code}"
        assert normalize_symbol(code) == f"{mkt}{code}"


def test_no_hardcoded_prefix_outside_single_source():
    bad = _hardcoded_prefix_sites()
    assert not bad, (
        "以下位置手写了 sh/sz/bj 前缀，请改用 modules.fetcher_core.market_of：\n  "
        + "\n  ".join(bad)
    )


def test_financial_report_symbol_uses_market_not_hardcoded_sh(monkeypatch):
    """三大报表取数：深市必须 sz 前缀（旧实现写死 sh，000/300 开头全取不到）。"""
    import pandas as pd
    import akshare as ak
    import modules._market_data_io as mdi

    seen = {}

    def _fake_report(symbol=None, indicator=None):
        seen["symbol"], seen["indicator"] = symbol, indicator
        return pd.DataFrame({"报告期": ["2026-09-30"]})

    monkeypatch.setattr(mdi, "_ak_available", lambda: True)
    monkeypatch.setattr(ak, "stock_financial_report_sina", _fake_report)

    mdi.fetch_financial(None, symbol="000001", report_type="income")
    assert seen["symbol"] == "sz000001", f"深市报表前缀错误：{seen.get('symbol')}"

    mdi.fetch_financial(None, symbol="600519", report_type="balance")
    assert seen["symbol"] == "sh600519"
