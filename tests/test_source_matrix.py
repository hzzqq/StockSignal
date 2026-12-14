# -*- coding: utf-8 -*-  # noqa: UP009
"""T-1312 守卫：source_matrix（市场 × 数据类型源可用性）结构与结论。

为什么锁死：
  本表是「该市场有没有源」的**唯一真理源**，一旦写歪（把沪深也标成无源、证据留空、
  写「大概/可能」），调用方会把可用路径误判为不可用，或把定性结论说成临时故障。
"""
from __future__ import annotations

from datetime import date

import pytest

from modules.source_matrix import (
    SOURCE_MATRIX,
    _VALID_STATUS,
    explain_unavailable,
    matrix_entry,
)

_KNOWN_SOURCES = {"新浪", "腾讯", "BaoStock", "东方财富"}
_VALID_KINDS = {"daily", "realtime", "intraday"}
_VALID_MARKETS = {"sh", "sz", "bj"}


@pytest.mark.parametrize("key,entry", list(SOURCE_MATRIX.items()))
def test_matrix_entries_are_well_formed(key, entry):
    """每条登记都必须：市场/类型合法、status 合法、有可解析的实测日期、证据不为空。"""
    market, kind = key
    assert market in _VALID_MARKETS, f"{key}: 市场必须落在 {_VALID_MARKETS}"
    assert kind in _VALID_KINDS, f"{key}: 类型必须落在 {_VALID_KINDS}"
    assert entry["status"] in _VALID_STATUS, f"{key}: status 非法 {entry['status']!r}"
    date.fromisoformat(entry["verified_at"])  # 不可解析即抛 ValueError
    evidence = entry["evidence"]
    assert evidence, f"{key}: 必须写实测证据，不许空口结论"
    for src, why in evidence:
        assert src in _KNOWN_SOURCES, f"{key}: 未知源名 {src!r}"
        assert why and len(why) >= 6, f"{key}/{src}: 证据过短，等于没说"


def test_bj_daily_is_declared_no_source():
    """北交所日线：2026-12-14 实测四源全不可用，必须如实登记。"""
    entry = matrix_entry("bj", "daily")
    assert entry is not None and entry["status"] == "no_source"
    sources = {src for src, _ in entry["evidence"]}
    assert sources == _KNOWN_SOURCES, f"四源都要逐一给结论，实测 {sources}"


def test_explain_bj_daily_names_market_and_evidence():
    msg = explain_unavailable("830799", "daily")
    assert msg and "北交所日线" in msg
    assert "2025-04-30" in msg, "必须带出「新浪停更到哪天」这一可核实的事实"
    assert "不是代码问题" in msg
    assert "请重试" not in msg and "稍后再试" not in msg, "定性结论不得说成临时故障"


@pytest.mark.parametrize("code", ["600519", "000001", "300750", "688981", "000300"])
def test_explain_none_for_supported_markets(code):
    """沪深/指数：不得被无源结论误伤（否则可用路径会被显示成不可用）。"""
    assert explain_unavailable(code, "daily") is None


def test_matrix_only_declares_problem_cells():
    """只登记异常格子：「正常」不登记，否则源恢复后登记会过期并误伤可用路径。"""
    for (market, kind), entry in SOURCE_MATRIX.items():
        assert entry["status"] in {"no_source", "degraded"}, (
            f"{market}/{kind}: 只登记不可用/受限，正常格子必须留空"
        )


def test_explain_realtime_not_misapplied_to_daily():
    """kind 维度必须隔离：查实时不会拿到日线结论（反之亦然）。"""
    assert matrix_entry("bj", "realtime") is None or matrix_entry("bj", "realtime") is not SOURCE_MATRIX[("bj", "daily")]
    assert explain_unavailable("830799", "realtime") is None or "日线" not in (explain_unavailable("830799", "realtime") or "")
