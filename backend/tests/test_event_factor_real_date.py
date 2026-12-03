# -*- coding: utf-8 -*-
"""I4 后端守卫：事件因子五源「数据日」必须来自真实数据，缺失保持 None。

诚实红线：date 只取各源自带真实数据日；
- 绝不 now()/today() 兜底；
- available=True 时 date 键必须存在（哪怕值为 None）；
- gen_event_pool_brief 用 P1 real latest_date，取不到写 None + note 明示「数据日未知」。

全部用例离线：P1 loader / 新闻 / 龙虎榜 / 事件主表 / 语音均 monkeypatch，
零网络、不写真实 data/（脚本测试 ROOT 改指 tmp_path）。
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import sys
import types
from datetime import datetime, timedelta

import pandas as pd
import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND_DIR)
for _p in (ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import modules.news as news_mod  # noqa: E402
import modules.event_factor as ef  # noqa: E402
from modules.p1_signal import P1SignalLoader  # noqa: E402

# 直接按文件路径加载脚本（避开 pytest 整目录收集时 scripts 包的解析歧义）
_BRIEF_PATH = os.path.join(ROOT, "scripts", "gen_event_pool_brief.py")
_spec = importlib.util.spec_from_file_location("_guard_gen_event_pool_brief", _BRIEF_PATH)
brief = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(brief)

LONG = "sh600001"
SHORT = "sh600002"
DAILY = "sh600003"
LHB = "600077"


# ── P1 stub loader ────────────────────────────────────────────────────────
class _P1Base:
    source_dirs = ["<stub>"]

    def available_models(self):
        return ["ev"]

    def top_long(self, model, top_n=None):
        return [{"symbol": LONG, "pred": 0.02, "rank": 1.0}]

    def top_short(self, model, top_n=None):
        return [{"symbol": SHORT, "pred": -0.02, "rank": 0.01}]

    def daily_df(self, model):
        return None

    def load(self, model):
        return {"horizon": 10}


class _P1WithDate(_P1Base):
    def __init__(self, raw):
        self.raw = raw

    def latest_date(self, model):
        return self.raw


class _P1WithoutDate(_P1Base):
    """老 loader：无 latest_date 方法 → date 必须 None。"""


class _P1Daily(_P1Base):
    def top_long(self, model, top_n=None):
        return []

    def top_short(self, model, top_n=None):
        return []

    def daily_df(self, model):
        return pd.DataFrame([{"symbol": DAILY, "date": "2026-11-28",
                              "score": 0.01, "signal": "看多"}])


# ── 其余四源 stub ─────────────────────────────────────────────────────────
def _news_ok(monkeypatch, with_date=True):
    cols = {"title": ["中标公告", "减持公告"]}
    if with_date:
        cols["date"] = ["2026-11-27 09:00:00", "2026-11-29 18:30:00"]
    df = pd.DataFrame(cols)
    monkeypatch.setattr(news_mod, "NewsFetcher",
                        lambda: types.SimpleNamespace(fetch=lambda **kw: df))
    monkeypatch.setattr(news_mod, "SentimentAnalyzer",
                        lambda: types.SimpleNamespace(
                            sentiment_distribution=lambda _: {
                                "正面": 60.0, "负面": 40.0, "中性": 0.0}))
    return ef.news_event_signal("600001")


def _lhb_ok(monkeypatch):
    df = pd.DataFrame({
        "代码": [LHB, LHB],
        "上榜日": pd.to_datetime(["2026-11-01", "2026-11-02"]).date,
        "龙虎榜净买额": [-1.0, 250.0],
        "上榜原因": ["振幅达15%", "连续三日涨幅偏离"],
    })
    monkeypatch.setitem(sys.modules, "akshare", types.SimpleNamespace(
        stock_lhb_detail_em=lambda **kw: df))
    return ef.lhb_event_signal(LHB)


def _tracked_ok(monkeypatch, tmp_path):
    def recent(days_ago):
        return str((pd.Timestamp.now() - pd.Timedelta(days=days_ago)).date())

    df = pd.DataFrame({
        "date": [recent(3), recent(1)],
        "ticker": ["600077", "600077"],
        "title": ["中标公告", "签署订单"],
        "type": ["大利好", "利好"],
    })
    p = tmp_path / "events.csv"
    df.to_csv(p, index=False)
    monkeypatch.setattr("modules.signal.events_db_path", lambda *a, **k: str(p))
    return ef.tracked_event_signal("600077")


def _voice_ok(monkeypatch):
    def ts(days_ago):
        return (datetime.now() - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")

    items = [
        {"ts": ts(2), "text": "公司中标", "sentiment": "利好"},
        {"ts": ts(1), "text": "大额订单", "sentiment": "利好"},
    ]
    monkeypatch.setattr("modules.voice_event.load_voice_events", lambda *a, **k: items)
    return ef.voice_event_signal("601088", username="alice")


# ── 1. P1 榜单主路径：真实 latest_date 透出 ────────────────────────────────
@pytest.mark.parametrize("symbol,want_signal", [(LONG, "看多"), (SHORT, "看空")])
def test_p1_rank_paths_carry_real_latest_date(symbol, want_signal):
    r = ef.get_event_factor(symbol, loader=_P1WithDate("2026-11-30T21:32:26"))
    assert r["available"] is True
    assert r["signal"] == want_signal
    assert "date" in r
    assert r["date"] == "2026-11-30", "必须取真实信号日（截前 10 位）"


@pytest.mark.parametrize("symbol,want_signal", [(LONG, "看多"), (SHORT, "看空")])
def test_p1_rank_paths_date_none_without_latest_date(symbol, want_signal):
    r = ef.get_event_factor(symbol, loader=_P1WithoutDate())
    assert r["available"] is True
    assert r["signal"] == want_signal
    assert "date" in r and r["date"] is None, "取不到数据日必须 None，不得 today 兜底"


def test_p1_rank_paths_date_none_when_latest_date_is_none():
    r = ef.get_event_factor(LONG, loader=_P1WithDate(None))
    assert r["available"] is True
    assert "date" in r and r["date"] is None


def test_real_loader_reads_stub_signal_latest_date(tmp_path):
    """真实 P1SignalLoader 能读出信号文件的 latest_date，并透传到榜单分支。"""
    d = tmp_path / "sig"
    d.mkdir()
    (d / "signal_ev_h10.json").write_text(json.dumps({
        "model": "ev", "latest_date": "2026-11-30", "horizon": 10,
        "top_long": [{"symbol": LONG, "pred": 0.02, "rank": 1.0}],
        "top_short": [], "daily": [],
    }), encoding="utf-8")
    loader = P1SignalLoader(source_dirs=[str(d)], ttl=10_000)
    assert loader.latest_date("ev") == "2026-11-30"
    r = ef.get_event_factor(LONG, loader=loader)
    assert r["available"] is True
    assert r["date"] == "2026-11-30"


# ── 2. 每源 date 真实来源 ─────────────────────────────────────────────────
def test_p1_daily_date_from_latest_row():
    r = ef.get_event_factor(DAILY, loader=_P1Daily())
    assert r["available"] is True
    assert r["source"] == "P1-ev-daily"
    assert r["date"] == "2026-11-28"


def test_news_date_is_latest_publish_date(monkeypatch):
    r = _news_ok(monkeypatch)
    assert r["available"] is True
    assert r["date"] == "2026-11-29"


def test_news_date_none_when_no_date_column(monkeypatch):
    r = _news_ok(monkeypatch, with_date=False)
    assert r["available"] is True
    assert "date" in r and r["date"] is None


def test_lhb_date_is_last_upboard_day(monkeypatch):
    r = _lhb_ok(monkeypatch)
    assert r["available"] is True
    assert "date" in r
    assert r["date"] == "2026-11-02"
    assert r["date"] == r["lhb"]["last_date"][:10]


def test_tracked_date_is_latest_event_date(monkeypatch, tmp_path):
    r = _tracked_ok(monkeypatch, tmp_path)
    assert r["available"] is True
    assert "date" in r
    assert r["date"] == str((pd.Timestamp.now() - pd.Timedelta(days=1)).date())


def test_voice_date_is_latest_ts(monkeypatch):
    r = _voice_ok(monkeypatch)
    assert r["available"] is True
    assert "date" in r
    assert r["date"] == (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")


# ── 3. 防止新增分支漏带 date 键 ───────────────────────────────────────────
def test_every_available_source_carries_date_key(monkeypatch, tmp_path):
    results = [
        ("P1-top_long", ef.get_event_factor(LONG, loader=_P1WithDate("2026-11-30"))),
        ("P1-top_short", ef.get_event_factor(SHORT, loader=_P1WithDate("2026-11-30"))),
        ("P1-daily", ef.get_event_factor(DAILY, loader=_P1Daily())),
        ("news", _news_ok(monkeypatch)),
        ("lhb", _lhb_ok(monkeypatch)),
        ("tracked", _tracked_ok(monkeypatch, tmp_path)),
        ("voice", _voice_ok(monkeypatch)),
    ]
    for name, r in results:
        assert r["available"] is True, f"{name} 未命中（stub 失效）"
        assert "date" in r, f"{name} available=True 却缺 date 键"


# ── 4. gen_event_pool_brief：数据日 = 真实信号日 ───────────────────────────
class _FakeLoader:
    def __init__(self, latest):
        self.latest = latest

    def latest_date(self, model):
        return self.latest


def _run_brief(monkeypatch, tmp_path, latest):
    monkeypatch.setattr(brief, "ROOT", str(tmp_path))
    monkeypatch.setattr(brief, "P1SignalLoader", lambda *a, **k: _FakeLoader(latest))
    rows = [{"symbol": "600001", "score": 80.0, "raw_rank": 0.8,
             "raw_pred": None, "signal": "看多", "source": "P1-ev-top_long"}]
    monkeypatch.setattr(brief, "event_driven_long_list", lambda **kw: rows)
    rc = brief.main(["--json-only", "--quiet"])
    js = json.loads((tmp_path / "data" / "event_pool_brief.json").read_text(encoding="utf-8"))
    return rc, js


def test_brief_json_date_equals_real_signal_date(monkeypatch, tmp_path):
    rc, js = _run_brief(monkeypatch, tmp_path, "2026-11-30T21:32:26")
    assert rc == 0
    assert js["date"] == "2026-11-30"
    assert js["count"] == 1
    assert "未知" not in js["note"]


def test_brief_json_unknown_date_is_honest(monkeypatch, tmp_path):
    rc, js = _run_brief(monkeypatch, tmp_path, None)
    assert rc == 0
    assert js["date"] is None
    assert "未知" in js["note"]


def test_brief_markdown_unknown_date_is_honest(monkeypatch, tmp_path):
    monkeypatch.setattr(brief, "ROOT", str(tmp_path))
    monkeypatch.setattr(brief, "P1SignalLoader", lambda *a, **k: _FakeLoader(None))
    monkeypatch.setattr(brief, "event_driven_long_list", lambda **kw: [])
    assert brief.main(["--md-only", "--quiet"]) == 0
    md = (tmp_path / "data" / "event_pool_brief.md").read_text(encoding="utf-8")
    assert "数据日未知" in md


def test_brief_script_has_no_today_fallback():
    """AST 守卫：脚本源码不得存在 date.today() 调用（生成日冒充数据日）。"""
    path = os.path.join(ROOT, "scripts", "gen_event_pool_brief.py")
    with open(path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    bad = [n.lineno for n in ast.walk(tree)
           if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
           and n.func.attr == "today"]
    assert not bad, f"禁止 date.today() 兜底，出现行号：{bad}"
