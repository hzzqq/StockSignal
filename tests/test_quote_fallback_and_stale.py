# -*- coding: utf-8 -*-  # noqa: UP009
"""T-1309 守卫：实时行情腾讯兜底 + 分时陈旧判废。

实跑背景（2026-12-14，830799 艾融软件）：
  - 新浪 hq 对北交所只回名称、价格全 0（T-1308 已按不可用处理），但腾讯 qt.gtimg.cn
    同代码返回真实价 34.28 —— 补腾讯作第二实时源，新浪挂/给 0 价时兜底；
  - 新浪分钟接口对北交所停更，仍返回 2025-04-30 的 239 行「陈旧但非空」数据，
    比空态更误导 -> 超过 INTRADAY_STALE_DAYS(15) 天判为不可用。

零网络：stub 掉 urllib / requests，只验证「取哪个源、怎么判、写不写缓存」。
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from datetime import datetime

import pytest

from modules.fetcher import StockFetcher
import modules.fetcher_realtime as rt_mod


def _sina_text(name: str, prev: float, cur: float) -> str:
    fields = [name, "11.90", f"{prev}", f"{cur}", "12.20", "11.80", "0", "0",
              "1000", "12000"]
    fields += ["0"] * 20
    fields += ["2026-12-13", "15:00:00"]
    return f'var hq_str_sz000001="{",".join(fields)}";'


def _qq_text(name="艾融软件", cur=34.28, prev=34.28, high=35.0, low=33.5,
             amount_wan=1234.5, vol_shou="12345", dt="20261213150001") -> str:
    f = [""] * 87
    f[1], f[2], f[3], f[4], f[5] = name, "830799", f"{cur}", f"{prev}", "34.00"
    for i in range(5):
        f[9 + 2 * i], f[10 + 2 * i] = "34.20", "100"
        f[19 + 2 * i], f[20 + 2 * i] = "34.30", "200"
    f[30], f[33], f[34], f[36], f[37] = dt, f"{high}", f"{low}", vol_shou, f"{amount_wan}"
    return f'v_bj830799="{"~".join(f)}";'


class _Resp:
    def __init__(self, text: str, encoding: str = "gbk"):
        self._body = text.encode(encoding)

    def read(self):
        return self._body

    @property
    def content(self):
        return self._body

    def raise_for_status(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def env(monkeypatch):
    """隔离 cache.db；返回 (fetcher, state)，state 记录新浪/腾讯各请求了几次。"""
    db = os.path.join(tempfile.mkdtemp(), "cache.db")
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS rt_quote_cache "
        "(cache_key TEXT PRIMARY KEY, data_json TEXT, updated_at TEXT)"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(StockFetcher, "_get_conn", lambda self: sqlite3.connect(db))

    state = {"sina": 0, "qq": 0}

    def _sina(req, timeout=None):
        state["sina"] += 1
        raise OSError("sina down")

    monkeypatch.setattr(rt_mod, "_safe_urlopen", _sina)
    return StockFetcher(), state


def _patch_qq(monkeypatch, state, text):
    import requests

    def _get(url, headers=None, timeout=None):
        state["qq"] += 1
        return _Resp(text)

    monkeypatch.setattr(requests, "get", _get)


def test_sina_down_falls_back_to_qq(env, monkeypatch):
    fetcher, state = env
    _patch_qq(monkeypatch, state, _qq_text())

    q = fetcher.get_realtime_quote("830799", as_index=False)
    assert q is not None and q["current"] == 34.28
    assert q["source"] == "qq", "兜底结果必须标明来源，便于排查"
    assert q["datetime"] == "2026-12-13 15:00:01"
    assert q["amount"] == round(1234.5 * 10000, 2), "腾讯成交额单位是万元，需换算成元"


def test_zero_sina_price_falls_back_to_qq(env, monkeypatch):
    fetcher, state = env
    monkeypatch.setattr(
        rt_mod, "_safe_urlopen",
        lambda req, timeout=None: _Resp(_sina_text("艾融软件", 0.0, 0.0)),
    )
    _patch_qq(monkeypatch, state, _qq_text())

    q = fetcher.get_realtime_quote("830799", as_index=False)
    assert q is not None and q["current"] == 34.28
    assert q["source"] == "qq"


def test_qq_zero_fields_become_none(env, monkeypatch):
    """实测腾讯对北交所只给现价/昨收，最高/最低/成交额/量为 0 → 必须输出 None。"""
    fetcher, state = env
    _patch_qq(monkeypatch, state, _qq_text(high=0.0, low=0.0, amount_wan=0.0, vol_shou="0"))

    q = fetcher.get_realtime_quote("830799", as_index=False)
    assert q is not None and q["current"] == 34.28
    for k in ("high", "low", "amount", "volume"):
        assert q[k] is None, f"{k} 为 0 时必须判缺失（否则前端显示 0 冒充真实值），实测 {q[k]!r}"


def test_both_sources_dead_returns_none(env, monkeypatch):
    fetcher, state = env
    monkeypatch.setattr(
        rt_mod, "_safe_urlopen",
        lambda req, timeout=None: _Resp(_sina_text("艾融软件", 0.0, 0.0)),
    )
    _patch_qq(monkeypatch, state, "v_bj830799=\"\";")  # 腾讯也没有有效字段

    assert fetcher.get_realtime_quote("830799", as_index=False) is None


def test_fallback_result_is_cached(env, monkeypatch):
    """兜底结果要写缓存：第二次调用不再重复打腾讯。"""
    fetcher, state = env
    _patch_qq(monkeypatch, state, _qq_text())

    fetcher.get_realtime_quote("830799", as_index=False)
    first_qq = state["qq"]
    fetcher.get_realtime_quote("830799", as_index=False)
    assert state["qq"] == first_qq, "兜底结果未进缓存，第二次又打了腾讯"


def _intraday_body(day: str) -> str:
    return json.dumps([
        {"day": f"{day} 09:31:00", "open": "10.0", "high": "10.2", "low": "9.9",
         "close": "10.1", "volume": "1000", "amount": "10100"},
        {"day": f"{day} 09:32:00", "open": "10.1", "high": "10.3", "low": "10.0",
         "close": "10.2", "volume": "1200", "amount": "12240"},
    ])


def test_intraday_stale_data_is_rejected(monkeypatch):
    """源停更后返回的旧分时（如北交所 2025 年数据）必须判为不可用。"""
    monkeypatch.setattr(
        rt_mod, "_safe_urlopen",
        lambda req, timeout=None: _Resp(_intraday_body("2025-04-30")),
    )
    df, prev_close, trade_date = StockFetcher().get_stock_intraday_sina("830799")
    assert df is None and prev_close is None and trade_date is None


def test_intraday_fresh_data_still_returned(monkeypatch):
    today = datetime.now().strftime("%Y-%m-%d")
    monkeypatch.setattr(
        rt_mod, "_safe_urlopen",
        lambda req, timeout=None: _Resp(_intraday_body(today)),
    )
    df, prev_close, trade_date = StockFetcher().get_stock_intraday_sina("600519")
    assert df is not None and len(df) == 2
    assert trade_date == today
