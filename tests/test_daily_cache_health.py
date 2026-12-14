# -*- coding: utf-8 -*-  # noqa: UP009
"""T-1317 守卫：本地日线缓存体检器 + 落盘前脏行剔除 + 存量修复脚本。

真实缺陷（2026-12-14 实测 data/cache.db）：
  ``daily_688143_2024-01-01_2026-09-30_qfq`` 的 2024-11-06 一行是
  ``O=0 H=0 L=0 C=27.58``。``_safe_kline_df`` 当时只校验「列存在 + 日期可解析」，
  0 价行于是落盘，被 ATR / 支撑阻力 / 回测成交价直接使用。
本守卫锁死四件事：
  1. 体检器能抓住 7 类硬错误，且不误报（停牌 volume=0、除权跳空、fullcov 元数据）；
  2. ``_safe_kline_df`` 落盘前丢掉脏行，全脏则整条判废（触发降级换源）；
  3. 体检器与修复脚本用同一套判定（口径漂移会让修复漏行或误删）；
  4. 修复脚本默认 dry-run 不写库，--apply 才写且先备份。
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

_ROOT = Path(__file__).resolve().parents[1]
for p in (_ROOT, _ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from modules.fetcher_core import _safe_kline_df  # noqa: E402
import healthcheck_daily_cache as hc  # noqa: E402
import repair_daily_cache as rc  # noqa: E402


def _row(date, o, h, l, c, v=100):
    return {"date": f"{date}T00:00:00.000", "open": o, "high": h, "low": l,
            "close": c, "volume": v, "amount": None, "change_pct": None}


# ── 1. 体检器：抓得住 ──

def test_detects_zero_price():
    issues = hc.check_records([_row("2024-11-06", 0, 0, 0, 27.58)])
    assert "non_positive_price" in issues
    assert "ohlc_inconsistent" in issues


def test_detects_high_below_body():
    issues = hc.check_records([_row("2026-01-05", 10, 9, 8, 10.5)])
    assert "ohlc_inconsistent" in issues


def test_detects_low_above_body():
    issues = hc.check_records([_row("2026-01-05", 10, 12, 11, 10.5)])
    assert "ohlc_inconsistent" in issues


def test_detects_duplicate_and_unordered_dates():
    dup = hc.check_records([
        _row("2026-01-05", 10, 11, 9, 10.5),
        _row("2026-01-05", 10, 11, 9, 10.6),
    ])
    assert "duplicate_date" in dup
    unordered = hc.check_records([
        _row("2026-01-06", 10, 11, 9, 10.5),
        _row("2026-01-05", 10, 11, 9, 10.5),
    ])
    assert "date_not_ascending" in unordered


def test_detects_bad_date_and_empty():
    assert "date_unparsable" in hc.check_records([_row("not-a-date", 1, 1, 1, 1)])
    assert "empty_series" in hc.check_records([])
    assert "json_broken" in hc.check_records({"not": "a list"})


# ── 2. 体检器：不误报 ──

def test_clean_series_is_silent():
    clean = [
        _row("2026-01-05", 10, 11, 9, 10.5),
        _row("2026-01-06", 10.5, 11.2, 10, 11),
    ]
    assert hc.check_records(clean) == {}


def test_halted_day_zero_volume_is_not_an_issue():
    """停牌日 volume=0 是真实情况，不是脏数据，不许报。"""
    assert hc.check_records([_row("2026-01-05", 10, 10, 10, 10, v=0)]) == {}


def test_cov_meta_dict_is_not_treated_as_kline_array():
    """fullcov_* 是覆盖区间元数据（dict），首轮实测被当数组扫出 366 条假阳性。"""
    assert hc.check_cov_meta({"start": "2024-01-01", "end": "2026-12-14"}) == {}
    assert "json_broken" in hc.check_cov_meta([1, 2, 3])


# ── 3. 落盘前剔除（_safe_kline_df）──

def _df(rows):
    return pd.DataFrame(rows)


def test_safe_kline_df_drops_zero_price_row():
    df = _df([
        {"date": "2026-01-05", "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 100},
        {"date": "2026-01-06", "open": 0, "high": 0, "low": 0, "close": 11, "volume": 100},
    ])
    out = _safe_kline_df(df)
    assert out is not None and len(out) == 1
    assert str(out["date"].iloc[0])[:10] == "2026-01-05"


def test_safe_kline_df_returns_none_when_all_rows_bad():
    df = _df([{"date": "2026-01-06", "open": 0, "high": 0, "low": 0, "close": 11, "volume": 100}])
    assert _safe_kline_df(df) is None, "全脏应整条判废，让降级链换源"


def test_safe_kline_df_keeps_halted_day():
    df = _df([{"date": "2026-01-05", "open": 10, "high": 10, "low": 10, "close": 10, "volume": 0}])
    out = _safe_kline_df(df)
    assert out is not None and len(out) == 1, "停牌日（volume=0）不得被当作脏数据丢掉"


# ── 4. 口径一致 + 修复脚本 ──

def test_bad_row_indices_matches_check_records():
    rows = [_row("2026-01-05", 10, 11, 9, 10.5), _row("2026-01-06", 0, 0, 0, 11)]
    assert hc.bad_row_indices(rows) == {1}
    assert hc.check_records(rows), "两边必须同时识别出问题"


def _mk_db(path: Path):
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE daily_cache (cache_key TEXT PRIMARY KEY, data_json TEXT, updated_at TEXT)")
    good = [_row("2026-01-05", 10, 11, 9, 10.5), _row("2026-01-06", 0, 0, 0, 11)]
    conn.execute("INSERT INTO daily_cache VALUES (?,?,?)",
                 ("daily_600519_qfq", json.dumps(good, ensure_ascii=False), "2026-12-14"))
    conn.execute("INSERT INTO daily_cache VALUES (?,?,?)",
                 ("daily_fullcov_600519_qfq", json.dumps({"start": "2024-01-01"}), "2026-12-14"))
    conn.commit()
    conn.close()


def test_repair_dry_run_does_not_touch_db(tmp_path):
    db = tmp_path / "c.db"
    _mk_db(db)
    before = db.read_bytes()
    assert rc.main(["--db", str(db)]) == 0
    assert db.read_bytes() == before, "dry-run 不得改库"


def test_repair_apply_removes_only_bad_rows(tmp_path, monkeypatch):
    db = tmp_path / "c.db"
    _mk_db(db)
    monkeypatch.setattr(rc, "_BACKUP_ROOT", tmp_path / "bak")
    assert rc.main(["--db", str(db), "--apply"]) == 0

    conn = sqlite3.connect(str(db))
    kept = json.loads(conn.execute(
        "SELECT data_json FROM daily_cache WHERE cache_key='daily_600519_qfq'").fetchone()[0])
    cov = conn.execute(
        "SELECT data_json FROM daily_cache WHERE cache_key='daily_fullcov_600519_qfq'").fetchone()[0]
    conn.close()
    assert len(kept) == 1 and kept[0]["date"].startswith("2026-01-05"), "只应剔除脏行，保留真实数据"
    assert json.loads(cov) == {"start": "2024-01-01"}, "元数据键不得被改写"
    assert list((tmp_path / "bak").rglob("*.json")), "写库前必须备份原数据"


def test_cli_end_to_end(tmp_path):
    """CLI 层端到端：体检报问题 → dry-run 不改库 → apply 只剔脏行 → 幂等。

    函数级用例已覆盖判定逻辑，这条锁的是 argparse 参数、退出码与脚本间接力
    （改脚本时最容易把「dry-run 偷偷写库」或「apply 不备份」放回来）。
    """
    db = tmp_path / "c.db"
    _mk_db(db)
    health = _ROOT / "scripts" / "healthcheck_daily_cache.py"
    repair = _ROOT / "scripts" / "repair_daily_cache.py"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}

    def run(*args):
        return subprocess.run([sys.executable, *map(str, args)], cwd=str(_ROOT),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)

    r = run(health, "--db", db)
    assert r.returncode == 0, r.stderr
    assert "价格非正：3" in r.stdout and "合计问题条目：4" in r.stdout, r.stdout

    before = db.read_bytes()
    r = run(repair, "--db", db)
    assert r.returncode == 0 and "dry-run" in r.stdout, r.stdout
    assert db.read_bytes() == before, "CLI dry-run 不得改库"

    r = run(repair, "--db", db, "--apply", "--backup-dir", tmp_path / "bak")
    assert r.returncode == 0 and "已剔除 1 行" in r.stdout, r.stdout
    assert list((tmp_path / "bak").rglob("*.json")), "CLI apply 必须先备份"

    r = run(health, "--db", db)
    assert "价格非正：0" in r.stdout and "OHLC 关系违反" in r.stdout, r.stdout
    assert "价格非正：0" in r.stdout and "合计问题条目：0" in r.stdout, r.stdout

    r = run(repair, "--db", db)
    assert "未发现价格硬错误行" in r.stdout, "二次执行必须幂等"
