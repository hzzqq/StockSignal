# -*- coding: utf-8 -*-  # noqa: UP009
"""T-1306 守卫：个股实时行情不得被「指数代码」劫持。

缺陷实证（2026-12-13 真实网络体检）：
    ``get_realtime_quote("000001")`` 走 ``_INDEX_SINA_PREFIX`` 特判 → 请求 **sh000001
    （上证指数）**，于是平安银行的行情卡/研究页/条件单可能拿到「今日最高 3634.02」
    「成交额 8518 亿」这种指数点位冒充股价（实测 ``_w4b_spot("000001")`` 的 high/low/amount
    全部是上证指数值）。

修法与口径：
  - ``as_index=None``（默认）：保持历史行为（指数映射优先），既有调用零变化；
  - ``as_index=False``：强制个股前缀（000001 → sz000001 平安银行）；
  - ``as_index=True``：显式指数语义；
  - 个股与默认两条缓存键不同（个股加 ``_stock`` 后缀），同代码互不串值。

零网络：stub 掉 urllib 层，断言「请求到了哪个新浪代码」，不依赖真实行情。
"""
from __future__ import annotations

import os
import sqlite3
import tempfile

import pytest

from modules.fetcher import StockFetcher  # 先导入聚合层，避免 fetcher_realtime 半初始化
import modules.fetcher_realtime as rt_mod


def _sina_text(sina_code: str, name: str, prev: float, cur: float) -> str:
    """拼一条新浪 hq 响应（32 字段，索引与 fetcher 解析口径一致）。"""
    fields = [
        name, "11.90", f"{prev}", f"{cur}", "12.20", "11.80", "0", "0",
        "1000", "12000",
    ]
    fields += ["0"] * 20
    fields += ["2026-12-12", "15:00:00"]
    return f'var hq_str_{sina_code}="{",".join(fields)}";'


@pytest.fixture
def feed(monkeypatch):
    """隔离 cache.db + 假新浪响应，返回 (fetcher, 请求过的 sina code 列表)。"""
    db = os.path.join(tempfile.mkdtemp(), "cache.db")
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS rt_quote_cache "
        "(cache_key TEXT PRIMARY KEY, data_json TEXT, updated_at TEXT)"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(StockFetcher, "_get_conn", lambda self: sqlite3.connect(db))

    calls: list[str] = []

    class _Resp:
        def __init__(self, text: str):
            self._body = text.encode("gbk")

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def _fake_urlopen(req, timeout=None):
        url = getattr(req, "full_url", None) or str(req)
        code = url.rsplit("=", 1)[-1]  # ...list=sh000001
        calls.append(code)
        if code.endswith("sh000001"):
            return _Resp(_sina_text(code, "上证指数", 3500.0, 3634.0))
        return _Resp(_sina_text(code, "平安银行", 11.9, 12.1))

    monkeypatch.setattr(rt_mod, "_safe_urlopen", _fake_urlopen)
    return StockFetcher(), calls


@pytest.fixture
def zero_feed(monkeypatch):
    """新浪对北交所的实测形态：能识别名称，但价格字段全 0（T-1308）。"""
    db = os.path.join(tempfile.mkdtemp(), "cache.db")
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS rt_quote_cache "
        "(cache_key TEXT PRIMARY KEY, data_json TEXT, updated_at TEXT)"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(StockFetcher, "_get_conn", lambda self: sqlite3.connect(db))

    calls: list[str] = []

    class _Resp:
        def __init__(self, text: str):
            self._body = text.encode("gbk")

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def _fake_urlopen(req, timeout=None):
        url = getattr(req, "full_url", None) or str(req)
        code = url.rsplit("=", 1)[-1]
        calls.append(code)
        return _Resp(_sina_text(code, "艾融软件", 0.0, 0.0))

    monkeypatch.setattr(rt_mod, "_safe_urlopen", _fake_urlopen)
    return StockFetcher(), calls


def test_zero_price_quote_is_unavailable(zero_feed):
    """价格全 0 视为「该源无行情」→ None，绝不把 0 元当价格展示或写缓存。"""
    fetcher, calls = zero_feed
    assert fetcher.get_realtime_quote("830799", as_index=False) is None
    assert calls == ["bj830799"], f"北交所应请求 bj 前缀，实测 {calls}"

    # 0 价行情不得进缓存：第二次仍要触网（若写了缓存，这里会直接命中 0 元报价）
    fetcher.get_realtime_quote("830799", as_index=False)
    assert len(calls) == 2, f"0 价结果被写进缓存了：{calls}"


def test_stock_mode_uses_sz_prefix_not_index(feed):
    """as_index=False → 请求 sz000001（平安银行），返回股价而非指数点位。"""
    fetcher, calls = feed
    q = fetcher.get_realtime_quote("000001", as_index=False)
    assert calls == ["sz000001"], f"个股上下文必须请求 sz000001，实测 {calls}"
    assert q is not None and q["name"] == "平安银行"
    assert q["current"] == 12.1, f"拿到指数点位冒充股价：{q}"


def test_default_keeps_index_semantics(feed):
    """默认行为不变：000001 仍解析为 sh000001（上证指数），既有调用零破坏。"""
    fetcher, calls = feed
    q = fetcher.get_realtime_quote("000001")
    assert calls == ["sh000001"], f"默认路径应保持指数语义，实测 {calls}"
    assert q is not None and q["name"] == "上证指数"


def test_stock_and_index_cache_do_not_cross(feed):
    """同一代码的个股/指数两条缓存互不串值（否则先查指数会污染个股）。"""
    fetcher, calls = feed
    idx = fetcher.get_realtime_quote("000001")            # 指数 → rt_quote_000001
    stk = fetcher.get_realtime_quote("000001", as_index=False)  # 个股 → ..._stock
    assert idx["current"] == 3634.0 and stk["current"] == 12.1
    assert len(calls) == 2, f"个股缓存键被指数缓存命中（串值）：{calls}"

    # 个股二次调取走缓存，不再触网；且仍是个股价
    again = fetcher.get_realtime_quote("000001", as_index=False)
    assert len(calls) == 2, f"个股第二次应命中自己的缓存，实测又请求 {calls}"
    assert again["current"] == 12.1
