# -*- coding: utf-8 -*-  # noqa: UP009
"""T-1310 守卫：日线源「停更」要能一眼看出来，不能混成「日期范围外/无数据」。

排查背景（2026-12-14，北交所 830799）：
  - 新浪日线返回真实数据，但**最新只到 2025-04-30**（源整体停更）；
  - 腾讯 fqkline/kline 对 bj 返回 code=0 但 day 为空（不支持北交所日线）；
  - 东财 push2his 被 IP 限流（RemoteDisconnected），BaoStock 黑名单且不支持北交所。
  `get_daily` 只报「新浪: 日期范围外/无数据」，运维无法区分「源停更」与「网络故障」。
本守卫锁死：源最新数据早于请求起点超过 _SOURCE_STALE_DAYS 时，错误信息必须点明「源停更」。
"""
from __future__ import annotations

import pandas as pd
import pytest

from modules.fetcher import StockFetcher
import modules.fetcher_kline as fk


def _df(rows):
    return pd.DataFrame(rows)


@pytest.fixture
def bt():
    return StockFetcher()


def _patch_sina(monkeypatch, df):
    class _FakeSina:
        @classmethod
        def fetch_kline(cls, symbol, _s=None, _e=None, error_out=None):
            return df

    monkeypatch.setattr(fk, "_SinaFetcher", _FakeSina)


def test_stale_sina_source_reports_stopped(bt, monkeypatch):
    """源最新 2025-03-19、请求 2026-10~12 → 必须报「源停更」并带出最新日期。"""
    stale = _df([
        {"date": pd.Timestamp("2025-03-18"), "open": 1.0, "high": 1.0,
         "low": 1.0, "close": 1.0, "volume": 100},
        {"date": pd.Timestamp("2025-03-19"), "open": 1.0, "high": 1.0,
         "low": 1.0, "close": 1.0, "volume": 100},
    ])
    _patch_sina(monkeypatch, stale)

    df, err = bt._fetch_level("L3", "830799", "2026-10-01", "2026-12-13", "qfq")
    assert df is None
    assert err is not None and "源停更" in err, f"停更应该被点明，实测 {err!r}"
    assert "2025-03-19" in err, "必须带出源的最新数据日，便于判断停更多久"
    assert "日期范围外/无数据" not in err, "不得再用笼统文案掩盖源停更"


def test_fresh_window_still_returns_rows(bt, monkeypatch):
    """源数据覆盖请求窗口 → 正常返回（不能因停更判定误伤）。"""
    fresh = _df([
        {"date": pd.Timestamp("2026-12-10"), "open": 1.0, "high": 2.0,
         "low": 0.5, "close": 1.5, "volume": 100},
    ])
    _patch_sina(monkeypatch, fresh)

    df, err = bt._fetch_level("L3", "600519", "2026-10-01", "2026-12-13", "qfq")
    assert err is None and df is not None and len(df) == 1


def test_old_window_still_returns_history(bt, monkeypatch):
    """查历史窗口（窗口覆盖源数据）时必须照常返回，停更判定只针对「窗口晚于源」。"""
    hist = _df([
        {"date": pd.Timestamp("2025-03-19"), "open": 1.0, "high": 2.0,
         "low": 0.5, "close": 1.5, "volume": 100},
    ])
    _patch_sina(monkeypatch, hist)

    df, err = bt._fetch_level("L3", "830799", "2025-01-01", "2025-06-30", "qfq")
    assert err is None and df is not None and len(df) == 1
