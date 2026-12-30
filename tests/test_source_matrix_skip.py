# -*- coding: utf-8 -*-  # noqa: UP009
"""T-1314 守卫：已知无源市场不再白等四源竞速，但必须留有逃生阀与过期回落。

背景：北交所日线四源全不可用（新浪停更 / 腾讯不支持 / BaoStock 黑名单 / 东财限流），
T-1312 只在错误文案上解释了原因，用户每次查 K 线仍要跑满两轮 10s 竞速约 20 秒。
本守卫锁死四件事：
  1. 已证实无源且结论新鲜 → 跳过竞速（_fetch_level 零调用），错误文案说明原因；
  2. 沪深等未登记市场 → 照常四源竞速，绝不被误伤；
  3. 逃生阀 SS_FORCE_SOURCE_PROBE=1 → 强制全量探测（防止矩阵把关掉的源永久封死）；
  4. 旧缓存仍优先返回（跳过竞速不等于丢数据），is_stale 如实标注。
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pandas as pd
import pytest

from modules.fetcher import StockFetcher
import modules.fetcher as fetcher_mod
import modules.source_matrix as sm

_FRESH = sm.SOURCE_MATRIX[("bj", "daily")]


@pytest.fixture
def bt(monkeypatch):
    """隔离缓存的 StockFetcher + 一个记录 _fetch_level 调用次数的盒子。"""
    monkeypatch.setattr(fetcher_mod, "_L0_TTL", 0)  # 关 L0，避免历史内存缓存串味
    calls = {"n": 0}

    def _fake_fetch_level(self, level, symbol, start, end, adjust):
        calls["n"] += 1
        return None, f"{level}: stub 无数据"

    monkeypatch.setattr(StockFetcher, "_fetch_level", _fake_fetch_level)
    monkeypatch.setattr(StockFetcher, "_get_conn",
                        lambda self: sqlite3.connect(":memory:"))
    monkeypatch.setattr(StockFetcher, "_read_cache", lambda self, *a, **k: None)
    monkeypatch.setattr(StockFetcher, "_read_stale_cache", lambda self, *a, **k: None)
    monkeypatch.setattr(StockFetcher, "_write_cache", lambda self, *a, **k: None)
    monkeypatch.setattr(StockFetcher, "_write_daily_full", lambda self, *a, **k: None)
    monkeypatch.delenv(sm.FORCE_PROBE_ENV, raising=False)
    # 时间炸弹纠偏（2026-12-30）：本文件断言的是「结论新鲜时跳过竞速」这条逻辑，
    # 而 shipped 的 verified_at 是写死的实测日期——一旦超过 MATRIX_STALE_DAYS，
    # 跳过自动失效、三个「应跳过」用例集体变红，与代码是否被改无关。
    # 这里把结论新鲜度钉到「今天」，让本文件只测逻辑、不测日历；
    # 「过期必须回到完整竞速」由 test_matrix_expired_races_again 用显式旧日期覆盖。
    monkeypatch.setitem(
        sm.SOURCE_MATRIX, ("bj", "daily"),
        {**_FRESH, "verified_at": date.today().isoformat()},
    )
    return StockFetcher(), calls


def _stale_df(n=60):
    return pd.DataFrame([
        {"date": pd.Timestamp("2026-01-01") + pd.Timedelta(days=i),
         "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 100}
        for i in range(n)
    ])


def test_bj_daily_skips_race(bt):
    """北交所日线（已证实无源且结论新鲜）→ 一个源都不去试，直接报原因。"""
    fetcher, calls = bt
    with pytest.raises(RuntimeError) as ei:
        fetcher.get_daily("830799", start="2026-10-01", end="2026-12-13")
    assert calls["n"] == 0, f"不该调用任何源，实测 {calls['n']} 次"
    msg = str(ei.value)
    # T-1315 后抛错给的是市场结论（比「跳过竞速」这句内部实现更能解释给用户）
    assert "北交所日线" in msg, msg


def test_sh_daily_still_races(bt):
    """沪深未登记 → 四源照常竞速，绝不被无源结论误伤。"""
    fetcher, calls = bt
    with pytest.raises(RuntimeError):
        fetcher.get_daily("600519", start="2026-10-01", end="2026-12-13")
    assert calls["n"] == 4, f"四源都要试，实测 {calls['n']} 次"


def test_force_probe_env_bypasses_skip(bt, monkeypatch):
    """逃生阀：SS_FORCE_SOURCE_PROBE=1 时即使矩阵说无源也要全量探测。"""
    fetcher, calls = bt
    monkeypatch.setenv(sm.FORCE_PROBE_ENV, "1")
    with pytest.raises(RuntimeError):
        fetcher.get_daily("830799", start="2026-10-01", end="2026-12-13")
    assert calls["n"] == 4, f"逃生阀未生效，实测 {calls['n']} 次"


def test_expired_matrix_returns_to_full_race(bt, monkeypatch):
    """结论过期（超 MATRIX_STALE_DAYS）→ 不再短路，回到完整竞速。"""
    fetcher, calls = bt
    old = dict(_FRESH)
    old["verified_at"] = (date.today() - timedelta(days=sm.MATRIX_STALE_DAYS + 1)).isoformat()
    monkeypatch.setitem(sm.SOURCE_MATRIX, ("bj", "daily"), old)
    with pytest.raises(RuntimeError):
        fetcher.get_daily("830799", start="2026-10-01", end="2026-12-13")
    assert calls["n"] == 4, f"过期结论不该短路，实测 {calls['n']} 次"


def test_stale_cache_still_returned_when_skipped(bt, monkeypatch):
    """跳过竞速不等于丢数据：L5 旧缓存命中时必须照常返回并标 is_stale。"""
    fetcher, calls = bt
    monkeypatch.setattr(StockFetcher, "_read_stale_cache",
                        lambda self, *a, **k: _stale_df())
    meta = {}
    df = fetcher.get_daily("830799", start="2026-10-01", end="2026-12-13", meta_out=meta)
    assert len(df) == 60
    assert meta["source"] == "cache_fallback" and meta["is_stale"] is True
    assert calls["n"] == 0, "旧缓存已够用，不该再跑竞速"


def test_blocked_reason_is_actionable():
    """短路理由必须告诉运维怎么强制重试，否则等于把源悄悄封死。"""
    # 显式传 today（verified_at 次日）→ 与真实日历无关，避免结论过期后本用例假红
    fresh_day = date.fromisoformat(str(_FRESH["verified_at"])) + timedelta(days=1)
    why = sm.blocked_reason("830799", "daily", today=fresh_day)
    assert why and "跳过四源竞速" in why
    assert sm.FORCE_PROBE_ENV in why, "必须写明逃生阀的环境变量名"


@pytest.mark.parametrize("code", ["600519", "000001", "300750", "688981"])
def test_blocked_reason_none_for_supported_markets(code):
    assert sm.blocked_reason(code, "daily") is None


def test_explain_unavailable_survives_expiry():
    """展示事实与改变行为分开：结论过期后仍可解释原因（文案自带实测日期）。"""
    old = dict(_FRESH)
    old["verified_at"] = "2025-01-01"
    sm.SOURCE_MATRIX[("bj", "daily")] = old
    try:
        assert sm.blocked_reason("830799", "daily") is None, "过期必须回到完整竞速"
        assert "北交所日线" in (sm.explain_unavailable("830799", "daily") or ""), \
            "展示层不该因过期而失去解释能力"
    finally:
        sm.SOURCE_MATRIX[("bj", "daily")] = _FRESH


# ── T-1315：抛错文案里的「换 600519 验证」对北交所是死循环 ──

def test_get_daily_error_drops_misleading_advice_for_bj(bt):
    """北交所失败文案必须给市场结论，不得再建议换茅台验证网络。"""
    fetcher, _ = bt
    with pytest.raises(RuntimeError) as ei:
        fetcher.get_daily("830799", start="2026-10-01", end="2026-12-13")
    msg = str(ei.value)
    assert "北交所日线" in msg, msg
    assert "600519" not in msg, f"误导建议未去掉：{msg}"


def test_get_daily_keeps_advice_for_supported_market(bt):
    """沪深失败仍保留「换大盘股验证网络」建议——对沪深这个建议是对的。"""
    fetcher, _ = bt
    with pytest.raises(RuntimeError) as ei:
        fetcher.get_daily("600519", start="2026-10-01", end="2026-12-13")
    assert "建议用 600519" in str(ei.value)


def test_get_kline_weekly_keeps_daily_layer_reason(bt, monkeypatch):
    """沪深周线失败时，日线层的真实原因要出现在 detail 里，不能只剩「RuntimeError」。"""
    monkeypatch.setattr(fetcher_mod, "_AK_OK", False)
    fetcher, _ = bt
    with pytest.raises(RuntimeError) as ei:
        fetcher.get_kline("600519", start="2026-10-01", end="2026-12-13", period="weekly")
    msg = str(ei.value)
    assert "日线聚合: 无法获取" in msg, f"日线层原因被吞成类型名：{msg}"
    assert "L1: stub 无数据" in msg, msg
    # detail 会被拼进单行错误信息，日线层的换行必须压平（否则 UI/日志里出现突兀的多行）
    seg = msg.split("日线聚合:", 1)[1].split("。建议", 1)[0]
    assert "\n" not in seg, f"日线层原因带入换行：{seg!r}"


def test_get_kline_weekly_reports_market_reason(bt, monkeypatch):
    """周/月/年线也要能说清原因：此前 except 只记异常类型名，日线层原因被整段吞掉。"""
    monkeypatch.setattr(fetcher_mod, "_AK_OK", False)  # 跳过 L1 原生周期，直接走日线聚合
    fetcher, _ = bt
    with pytest.raises(RuntimeError) as ei:
        fetcher.get_kline("830799", start="2026-10-01", end="2026-12-13", period="weekly")
    msg = str(ei.value)
    assert "北交所日线" in msg, msg
    assert "600519" not in msg, f"周线仍给误导建议：{msg}"
