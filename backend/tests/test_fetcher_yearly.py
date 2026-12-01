# -*- coding: utf-8 -*-
"""yearly 周期真聚合守卫：yearly 必须由真实日线 YE 聚合而来，禁止伪造/复制日线凑数。"""
from __future__ import annotations

import os
import sys
import types

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402


def _two_year_daily():
    """跨 2024/2025 两年的真实日线（6 根，非连续但每年首末齐全）。"""
    import pandas as pd
    return pd.DataFrame({
        "date": ["2024-01-02", "2024-06-15", "2024-12-31",
                 "2025-01-02", "2025-07-01", "2025-12-30"],
        "open": [10, 11, 12, 20, 21, 22],
        "high": [13, 14, 15, 23, 24, 25],
        "low": [9, 10, 11, 19, 20, 21],
        "close": [11, 12, 13, 21, 22, 23],
        "volume": [100, 200, 300, 400, 500, 600],
        "amount": [1e6] * 6,
    })


def test_resample_yearly_real_aggregation():
    """6 根跨 2 年日线 -> 2 根年线；open=首日、close=末日、volume=sum（真聚合非复制）。"""
    from modules.fetcher_core import _resample_kline

    daily = _two_year_daily()
    yr = _resample_kline(daily, "yearly")
    assert len(yr) == 2, yr
    y24, y25 = yr.iloc[0], yr.iloc[1]
    assert str(y24["date"])[:10] == "2024-12-31"
    assert y24["open"] == 10 and y24["close"] == 13      # 首日 open / 末日 close
    assert y24["high"] == 15 and y24["low"] == 9
    assert y24["volume"] == 600                          # 100+200+300
    assert str(y25["date"])[:10] == "2025-12-31"
    assert y25["open"] == 20 and y25["close"] == 23
    assert y25["volume"] == 1500                         # 400+500+600
    assert yr["volume"].sum() == daily["volume"].sum()   # 不丢量、不伪造


def test_resample_weekly_monthly_unchanged():
    """yearly 映射不得改变 weekly(W-FRI) / monthly(ME) 既有行为。"""
    from modules.fetcher_core import _resample_kline

    daily = _two_year_daily()
    wk = _resample_kline(daily, "weekly")
    mo = _resample_kline(daily, "monthly")
    assert wk["volume"].sum() == daily["volume"].sum()
    assert mo["volume"].sum() == daily["volume"].sum()
    assert len(mo) >= 2  # 跨 2 年至少 2 个自然月


def test_get_kline_yearly_skips_akshare_l1_and_uses_daily_aggregation(monkeypatch):
    """yearly 无 akshare 原生周期：必须跳过 L1，直接走 L2 真实日线聚合。"""
    import modules.fetcher as fetcher_mod
    import modules.fetcher_kline as fk

    calls = {"akshare": 0, "get_daily": 0}

    def _fake_hist(**kwargs):
        calls["akshare"] += 1
        return None

    fake_ak = types.SimpleNamespace(stock_zh_a_hist=_fake_hist)
    monkeypatch.setitem(sys.modules, "akshare", fake_ak)
    monkeypatch.setattr(fetcher_mod, "_AK_OK", True, raising=False)

    class _Conn:
        def close(self):
            pass

    def _fake_get_daily(symbol, start, end, adjust):
        calls["get_daily"] += 1
        return _two_year_daily()

    fake_self = types.SimpleNamespace(
        _get_conn=lambda: _Conn(),
        _read_cache=lambda *a, **k: None,
        _write_cache=lambda *a, **k: None,
        get_daily=_fake_get_daily,
        _resample_kline=fk._resample_kline,
        _code_to_name={},
    )
    out = fk.KlineMixin.get_kline(
        fake_self, "600519", "2024-01-01", "2025-12-31", "yearly", "qfq")
    assert calls["akshare"] == 0, "yearly 不得调用 akshare L1（无原生 period）"
    assert calls["get_daily"] == 1, "yearly 必须走一次真实日线 L2"
    assert len(out) == 2 and out["volume"].sum() == 2100


def test_get_kline_rejects_unknown_period():
    """白名单扩展后仍拒绝未知周期（错误文案同步）。"""
    from modules.fetcher_kline import KlineMixin

    with pytest.raises(ValueError, match=r"daily/weekly/monthly/yearly"):
        KlineMixin.get_kline(object(), "600519", period="tick")
