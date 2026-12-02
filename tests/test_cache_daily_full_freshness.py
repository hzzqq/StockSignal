# -*- coding: utf-8 -*-
"""tests/test_cache_daily_full_freshness.py — F 批次 D1：daily_full qfq 基准漂移修复守卫。

背景（审计取证）：daily_full 整行 updated_at 在每次合并时都被刷新，快路径按整行
TTL 判新鲜 → 前复权(qfq)除权后，新抓窗口内是新基准、窗口外是旧基准混在一条序列
里且永不重取（fetcher_core TTL 注释自认过的风险）。

修复（方案①）：全量数据行逐行打 ``fetched_at``；快路径按**请求区间内最老行年龄**
判新鲜（末端含当日 6h / 纯历史 cache_days），超龄回源重取、合并自然替换旧行；
切片行数 < 3（D2 附带）一律回源，绝不拿碎片冒充完整区间。

场景覆盖：
  ① 首次抓取建全量行：fetched_at 逐行落盘、roundtrip 可解析、对外输出列不变；
  ② 除权后旧行超龄 → 请求旧窗口触发回源重取、旧行被替换为新基准、is_stale=False；
  ③ 未除权且行龄新鲜 → 仍走快路径不重复抓（不因修复引入性能回退）；
  ④ 存量无 fetched_at 的旧行：整行 updated_at 兜底命中（旧行为兼容），
     且下一次合并把 fetched_at 回填齐（之后逐行年龄真实）；
  ⑤ cov 覆盖但切片行数 < 3 → 回源重取（D2：边界覆盖证明不了行连续性）。

全部 tmp SQLite + stub 四源竞速，零网络；**绝不写真实 data/ 缓存库**。
"""
import os
import sqlite3
from datetime import timedelta

import pandas as pd
import pytest

import modules.fetcher as fetcher_mod
from modules.fetcher import StockFetcher
from modules.fetcher_core import _build_cache_key
from modules.time_utils import now_cst_naive


# ── 基建（同 test_cache_key_normalization / test_fetcher_t250_wiring 范式）──
@pytest.fixture(autouse=True)
def _clean_l0():
    fetcher_mod._L0_CACHE.clear()
    yield
    fetcher_mod._L0_CACHE.clear()


def _dates(d1, d2):
    return [d.strftime("%Y-%m-%d") for d in pd.date_range(d1, d2, freq="D")]


def _df(dates, close):
    n = len(dates)
    return pd.DataFrame({"date": pd.to_datetime(dates),
                         "open": close, "high": [c * 1.02 for c in close],
                         "low": [c * 0.98 for c in close], "close": close,
                         "volume": [1e6] * n, "amount": [2e7] * n})


def _instance(db):
    """最小 StockFetcher 实例：tmp 库 + stub 四源竞速（close 值可动态改，模拟除权）。"""
    f = StockFetcher.__new__(StockFetcher)
    f._code_to_name = {}
    f.cache_days = 7
    f._get_conn = lambda: sqlite3.connect(db)  # type: ignore[method-assign]
    price = {"v": 10.5}  # 源端 close 基准（测试中途改值 = 模拟除权回溯调整）
    calls = {"n": 0}

    def _levels(self, level, symbol, start, end, adjust):
        calls["n"] += 1
        return _df(_dates(start, end), [price["v"]] * len(_dates(start, end))), None

    f._fetch_level = _levels.__get__(f, StockFetcher)  # type: ignore[method-assign]
    f._calls = calls
    f._price = price
    return f


def _full_key(symbol="600519", adjust="qfq"):
    return _build_cache_key("daily_full", symbol=symbol, adjust=adjust)


def _cov_key(symbol="600519", adjust="qfq"):
    return _build_cache_key("daily_fullcov", symbol=symbol, adjust=adjust)


def _read_full(f, conn):
    return f._read_cache(conn, "daily_cache", _full_key(),
                         max_age_seconds=10 ** 9)


# ── ① 首次抓取建全量行：fetched_at 逐行落盘 ─────────────────────────────
def test_first_fetch_stamps_fetched_at_per_row(tmp_path):
    db = os.path.join(str(tmp_path), "cache.db")
    f = _instance(db)
    out = f.get_daily("600519", start="2026-01-01", end="2026-03-31", adjust="qfq")
    assert out is not None and not out.empty
    assert f._calls["n"] > 0, "首次必然回源"

    conn = f._get_conn()
    try:
        full = _read_full(f, conn)
    finally:
        conn.close()
    assert full is not None and len(full) == 90, "2026-01-01..2026-03-31 共 90 个日历日"
    assert "fetched_at" in full.columns, "全量行必须逐行带 fetched_at"
    assert full["fetched_at"].notna().all()

    # roundtrip：fetched_at 必须可解析且年龄 ≈ 0（刚抓的）
    ages = pd.to_datetime(full["fetched_at"], errors="coerce")
    assert ages.notna().all(), "fetched_at 写库 roundtrip 后必须仍可解析"
    age_s = (now_cst_naive() - ages.min().to_pydatetime()).total_seconds()
    assert 0 <= age_s < 600, f"刚抓的行年龄应≈0，实测 {age_s}s"

    # 对外输出 schema 零变化：get_daily 返回列不含 fetched_at
    assert "fetched_at" not in out.columns


# ── ② 除权后旧行超龄 → 回源重取、旧行被替换为新基准 ─────────────────────
def test_stale_window_refetches_and_replaces_old_qfq_baseline(tmp_path):
    db = os.path.join(str(tmp_path), "cache.db")
    f = _instance(db)
    # 旧基准首次抓取（LIVE 建全量行 + cov）
    f.get_daily("600519", start="2026-01-01", end="2026-06-30", adjust="qfq")

    # 把全量行 fetched_at 全部改老到 8 天前（cache_days=7 之外）——
    # 模拟「上次抓取发生在 cache_days 之前，此后发生除权」
    conn = f._get_conn()
    try:
        full = _read_full(f, conn)
        old_ts = pd.Timestamp(now_cst_naive() - timedelta(days=8))
        full["fetched_at"] = old_ts
        f._write_cache(conn, "daily_cache", _full_key(), full)
    finally:
        conn.close()

    # 除权发生：源端返回新基准（qfq 全序列回溯调整）；请求一个**首次未请求过的
    # 旧窗口**（避免旧形态区间键短路，专测 daily_full 快路径的逐行判龄）
    f._price["v"] = 88.0
    n0 = f._calls["n"]
    meta = {}
    out = f.get_daily("600519", start="2026-02-10", end="2026-03-10",
                      adjust="qfq", meta_out=meta)

    assert f._calls["n"] > n0, "窗口内最老行超龄（>cache_days）必须回源重取，不得拿旧基准冒充新鲜"
    assert meta["source"] == "live"
    assert meta["is_stale"] is False
    assert (out["close"] == 88.0).all(), "返回值必须是除权后新基准"

    # 旧行被替换为新基准：缓存内请求区间行已重写为新 close + 新 fetched_at
    conn = f._get_conn()
    try:
        full2 = _read_full(f, conn)
    finally:
        conn.close()
    dts = pd.to_datetime(full2["date"])
    in_win = full2[(dts >= pd.Timestamp("2026-02-10"))
                   & (dts <= pd.Timestamp("2026-03-10"))]
    assert (in_win["close"] == 88.0).all(), "重取合并必须把请求区间内旧行替换为新基准"
    in_win_fetched = pd.to_datetime(in_win["fetched_at"], errors="coerce")
    assert (in_win_fetched > old_ts).all(), "替换行必须拿到新 fetched_at（重新计时）"
    # 窗口外旧行保留（并集合并红线不回退）
    outside = full2[dts < pd.Timestamp("2026-02-10")]
    assert not outside.empty and (outside["close"] == 10.5).all()


# ── ③ 未除权且行龄新鲜 → 仍走快路径不重复抓 ─────────────────────────────
def test_fresh_rows_still_served_from_full_row(tmp_path):
    db = os.path.join(str(tmp_path), "cache.db")
    f = _instance(db)
    f.get_daily("600519", start="2026-01-01", end="2026-06-30", adjust="qfq")
    n0 = f._calls["n"]

    meta = {}
    out = f.get_daily("600519", start="2026-02-10", end="2026-03-10",
                      adjust="qfq", meta_out=meta)
    assert f._calls["n"] == n0, "行龄新鲜（≤cache_days）必须仍走快路径，不得重复抓"
    assert meta["source"] == "cache" and meta["is_stale"] is False
    assert (out["close"] == 10.5).all()
    dts = pd.to_datetime(out["date"])
    assert (dts >= pd.Timestamp("2026-02-10")).all()
    assert (dts <= pd.Timestamp("2026-03-10")).all()


# ── ④ 存量无 fetched_at 的旧行：整行兜底 + 合并回填 ─────────────────────
def test_legacy_rows_without_fetched_at_use_whole_row_fallback(tmp_path):
    """修复前落盘的旧格式行（无 fetched_at 列）必须能读：按旧行为整行 updated_at 兜底。"""
    db = os.path.join(str(tmp_path), "cache.db")
    f = _instance(db)
    conn = f._get_conn()
    try:
        f._write_cache(conn, "daily_cache", _full_key(),
                       _df(_dates("2026-01-01", "2026-06-30"), [10.5] * 181))
        f._write_cache(conn, "daily_cache", _cov_key(),
                       {"start": "2026-01-01", "end": "2026-06-30"})
    finally:
        conn.close()

    meta = {}
    out = f.get_daily("600519", start="2026-02-10", end="2026-03-10",
                      adjust="qfq", meta_out=meta)
    assert f._calls["n"] == 0, "旧格式行整行 updated_at 新鲜 → 兜底命中（旧行为兼容）"
    assert meta["source"] == "cache" and meta["is_stale"] is False
    assert (out["close"] == 10.5).all()


def test_merge_backfills_fetched_at_for_legacy_rows(tmp_path):
    """存量行无 fetched_at → 合并时统一回填为本次合并时刻（「从本次起重新计时」）。"""
    db = os.path.join(str(tmp_path), "cache.db")
    f = _instance(db)
    conn = f._get_conn()
    try:
        f._write_cache(conn, "daily_cache", _full_key(),
                       _df(_dates("2026-01-01", "2026-06-30"), [10.5] * 181))
        f._write_daily_full(conn, "600519", "qfq",
                            _df(_dates("2026-07-01", "2026-07-31"), [12.0] * 31))
        full = _read_full(f, conn)
    finally:
        conn.close()

    assert len(full) == 181 + 31, "并集合并不丢行（旧行为红线不回退）"
    assert "fetched_at" in full.columns
    assert full["fetched_at"].notna().all(), "回填后逐行 fetched_at 必须齐备"
    ages = pd.to_datetime(full["fetched_at"], errors="coerce")
    assert ages.notna().all(), "回填值必须可解析（之后逐行年龄真实）"


# ── ⑤ cov 覆盖但切片行数 < 3 → 回源重取（D2）────────────────────────────
def test_sparse_slice_below_min_rows_refetches(tmp_path):
    """cov 只记 min/max 边界，证明不了行连续性：切片碎片必须回源重取并合并。"""
    db = os.path.join(str(tmp_path), "cache.db")
    f = _instance(db)
    conn = f._get_conn()
    try:
        # cov 声称覆盖半年，全量行在请求窗口内只有 2 行（残缺）
        f._write_cache(conn, "daily_cache", _full_key(),
                       _df(_dates("2026-01-01", "2026-01-02"), [10.5] * 2))
        f._write_cache(conn, "daily_cache", _cov_key(),
                       {"start": "2026-01-01", "end": "2026-06-30"})
    finally:
        conn.close()

    n0 = f._calls["n"]
    meta = {}
    out = f.get_daily("600519", start="2026-01-01", end="2026-05-31",
                      adjust="qfq", meta_out=meta)
    assert f._calls["n"] > n0, "切片行数 < 3 不得快路径直返，必须回源重取"
    assert meta["source"] == "live" and meta["is_stale"] is False
    assert len(out) == len(_dates("2026-01-01", "2026-05-31"))
