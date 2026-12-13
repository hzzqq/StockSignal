# -*- coding: utf-8 -*-  # noqa: UP009
"""T-1306 守卫：个股上下文的实时行情调用必须显式 ``as_index=False``。

背景（真实网络体检 2026-12-13）：``get_realtime_quote`` 默认走「指数映射优先」，
``000001`` 被解析成 sh000001（上证指数），于是平安银行的行情卡/研究页/条件单/
模拟盘下单价都可能拿到指数点位。修法是给方法加 ``as_index`` 参数，并让所有
**个股上下文**的调用显式传 ``False``。

本守卫做静态扫描：``backend/ modules/ pages/ mcp_server/`` 下任何
``*.get_realtime_quote(...)`` 调用，只要没写 ``as_index=``，就判红——
新增调用点必须自己决定标的语义，不允许「不写就用默认（指数优先）」。
方法定义处（``fetcher_realtime.py``）与测试目录不参与扫描。
"""
from __future__ import annotations

import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCAN_DIRS = ("backend", "modules", "pages", "mcp_server")
# 方法定义所在文件（自身不调用自己）
ALLOW_FILES = {"modules/fetcher_realtime.py"}


def _iter_calls(path: pathlib.Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if isinstance(fn, ast.Attribute) and fn.attr == "get_realtime_quote":
            yield node


def _missing_as_index() -> list[str]:
    bad: list[str] = []
    for d in SCAN_DIRS:
        for path in sorted((ROOT / d).rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if rel in ALLOW_FILES or "/tests/" in f"/{rel}":
                continue
            for call in _iter_calls(path):
                if not any(kw.arg == "as_index" for kw in call.keywords):
                    bad.append(f"{rel}:{call.lineno}")
    return bad


def test_all_stock_quote_calls_pass_as_index():
    bad = _missing_as_index()
    assert not bad, (
        "以下 get_realtime_quote 调用未显式传 as_index=（个股传 False，指数传 True）：\n  "
        + "\n  ".join(bad)
    )
