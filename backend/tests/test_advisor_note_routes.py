# -*- coding: utf-8 -*-
"""backend/tests/test_advisor_note_routes.py —— A4-T1 情绪笔记写端点契约守卫。

真实 Flask test_client + 独立文件型 SQLite DB；所有笔记 IO 指向 tmp_path，
不污染真实 data/shepherd_notes.json；回填真源 CSV 注入临时文件。
"""
from __future__ import annotations

import ast
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

import backend.api.advisor_note_routes as anr  # noqa: E402
from backend.app import create_app  # noqa: E402
from backend.auth.service import issue_token  # noqa: E402
from backend.config import Config  # noqa: E402
from backend.extensions import db  # noqa: E402
from backend.models import User  # noqa: E402
from modules import shepherd_note  # noqa: E402

DB_PATH = os.environ.get("DATABASE_URL", "sqlite:///E:/tmp/ss_a4/t1.db")


@pytest.fixture(scope="module")
def app():
    os.makedirs("E:/tmp/ss_a4", exist_ok=True)
    if DB_PATH.startswith("sqlite:///") and not DB_PATH.startswith("sqlite:///:memory:"):
        os.makedirs(os.path.dirname(DB_PATH[len("sqlite:///"):]), exist_ok=True)

    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = DB_PATH

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User.query.filter_by(username="a4t1_user").first()
        if u is None:
            u = User(username="a4t1_user", role="user")
            u.set_password("Pass@123")
            db.session.add(u)
            db.session.commit()
    return application


@pytest.fixture(scope="module")
def client(app):
    return app.test_client()


@pytest.fixture(scope="module")
def token(app):
    with app.app_context():
        return issue_token(User.query.filter_by(username="a4t1_user").first())


@pytest.fixture(autouse=True)
def isolated_note_file(tmp_path, monkeypatch):
    """隔离笔记落盘路径，避免任何用例污染真实 data/shepherd_notes.json。"""
    monkeypatch.setattr(shepherd_note, "NOTE_FILE", str(tmp_path / "shepherd_notes.json"))


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _write_csv(path, rows):
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")


# ───────────── 注册 / 鉴权 ─────────────
def test_blueprint_registered(app):
    assert "advisor_note" in app.blueprints


@pytest.mark.parametrize("method,qs", [
    ("get", "/api/v2/read/advisor-notes"),
    ("put", "/api/v2/read/advisor-notes"),
    ("delete", "/api/v2/read/advisor-notes?date=2026-12-22"),
    ("post", "/api/v2/read/advisor-notes/backfill"),
    ("get", "/api/v2/read/advisor-notes/backtest?days=60"),
])
def test_endpoints_require_jwt(client, method, qs):
    assert getattr(client, method)(qs).status_code == 401


# ───────────── GET 笔记 ─────────────
def test_get_notes_empty_when_file_missing(client, token):
    r = client.get("/api/v2/read/advisor-notes", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    j = r.get_json()
    assert j["status"] == "ok" and j["data"] == {"notes": {}, "count": 0}


def test_get_notes_corrupt_file_honest_empty(client, token, tmp_path):
    p = tmp_path / "shepherd_notes.json"
    p.write_text("{broken json", encoding="utf-8")
    r = client.get("/api/v2/read/advisor-notes", headers=_h(token))
    assert r.status_code == 200
    assert r.get_json()["data"] == {"notes": {}, "count": 0}


def test_get_notes_returns_real_file_content(client, token, tmp_path):
    p = tmp_path / "shepherd_notes.json"
    p.write_text('{"2026-12-20": {"date": "2026-12-20", "user_note": "真实手记"}}', encoding="utf-8")
    r = client.get("/api/v2/read/advisor-notes", headers=_h(token))
    d = r.get_json()["data"]
    assert d["count"] == 1 and d["notes"]["2026-12-20"]["user_note"] == "真实手记"


# ───────────── PUT 笔记 ─────────────
def test_put_valid_saves_and_normalizes_date(client, token):
    body = {
        "date": "2026-12-22T09:30:00",
        "indicators": {"limit_up": 62, "zt_prev_ret": 1.8},
        "forecast": {"cycle": {"id": "warm", "name": "回暖", "emoji": "🌤"},
                     "score": 65, "bias": "偏多", "signals": [{"name": "溢价走强"}],
                     "summary": "偏强"},
        "user_note": "核验手记",
    }
    r = client.put("/api/v2/read/advisor-notes", json=body, headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    assert r.get_json()["data"] == {"saved": True, "date": "2026-12-22"}

    got = client.get("/api/v2/read/advisor-notes", headers=_h(token)).get_json()["data"]
    assert got["count"] == 1
    rec = got["notes"]["2026-12-22"]
    assert rec["indicators"]["limit_up"] == 62
    assert rec["forecast"]["cycle_id"] == "warm"
    assert rec["forecast"]["signals"] == ["溢价走强"]
    assert rec["user_note"] == "核验手记"


@pytest.mark.parametrize("body", [
    {},
    {"date": "", "indicators": {"a": 1}},
    {"date": "2026-12-22"},
    {"date": "2026-12-22", "indicators": {}},
    {"date": "2026-12-22", "indicators": [1, 2]},
    {"date": "2026-13-45", "indicators": {"a": 1}},
    {"date": "not-a-date", "indicators": {"a": 1}},
    {"date": 20261222, "indicators": {"a": 1}},
    {"date": "2026-12-22", "indicators": {"a": 1}, "forecast": "bad"},
    {"date": "2026-12-22", "indicators": {"a": 1}, "user_note": 123},
])
def test_put_invalid_payload_422(client, token, body):
    r = client.put("/api/v2/read/advisor-notes", json=body, headers=_h(token))
    assert r.status_code == 422, r.text[:300]
    assert r.get_json()["status"] == "error"


def test_put_save_false_is_honest(client, token, monkeypatch):
    monkeypatch.setattr(shepherd_note, "save_note", lambda *a, **kw: False)
    r = client.put("/api/v2/read/advisor-notes",
                   json={"date": "2026-12-22", "indicators": {"limit_up": 10}},
                   headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    j = r.get_json()
    assert j["data"] == {"saved": False, "date": "2026-12-22"}
    assert "失败" in j["message"]


def test_put_save_exception_is_honest(client, token, monkeypatch):
    def _boom(*a, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(shepherd_note, "save_note", _boom)
    r = client.put("/api/v2/read/advisor-notes",
                   json={"date": "2026-12-22", "indicators": {"limit_up": 10}},
                   headers=_h(token))
    assert r.status_code == 200
    j = r.get_json()
    assert j["data"]["saved"] is False and "disk full" in j["message"]


# ───────────── DELETE 笔记 ─────────────
def test_delete_missing_note_idempotent(client, token):
    r = client.delete("/api/v2/read/advisor-notes?date=2026-12-22", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    assert r.get_json()["data"] == {"deleted": False, "date": "2026-12-22"}


def test_delete_existing_note(client, token):
    client.put("/api/v2/read/advisor-notes",
               json={"date": "2026-12-21", "indicators": {"limit_up": 5}}, headers=_h(token))
    r = client.delete("/api/v2/read/advisor-notes?date=2026-12-21", headers=_h(token))
    assert r.status_code == 200
    assert r.get_json()["data"] == {"deleted": True, "date": "2026-12-21"}
    assert client.get("/api/v2/read/advisor-notes", headers=_h(token)).get_json()["data"]["count"] == 0


@pytest.mark.parametrize("qs", [
    "/api/v2/read/advisor-notes",
    "/api/v2/read/advisor-notes?date=",
    "/api/v2/read/advisor-notes?date=20261222",
    "/api/v2/read/advisor-notes?date=2026-02-30",
])
def test_delete_invalid_date_422(client, token, qs):
    assert client.delete(qs, headers=_h(token)).status_code == 422


# ───────────── POST backfill ─────────────
def test_backfill_real_source_true_count(client, token, tmp_path, monkeypatch):
    csv = tmp_path / "shepherd_history.csv"
    _write_csv(csv, [
        {"date": "2026-12-18", "zt_prev_ret": 2.0},
        {"date": "2026-12-19", "zt_prev_ret": -2.0},
        {"date": "2026-12-20", "zt_prev_ret": 0.2},
        {"date": "2026-12-21", "zt_prev_ret": 1.5},
    ])
    monkeypatch.setattr(anr, "HISTORY_CSV", str(csv))
    for d in ("2026-12-18", "2026-12-19"):
        client.put("/api/v2/read/advisor-notes",
                   json={"date": d, "indicators": {"limit_up": 50}}, headers=_h(token))

    r = client.post("/api/v2/read/advisor-notes/backfill", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    j = r.get_json()
    assert j["data"] == {"available": True, "backfilled": 2, "reason": None}
    notes = client.get("/api/v2/read/advisor-notes", headers=_h(token)).get_json()["data"]["notes"]
    assert notes["2026-12-18"]["actual_next"]["verdict"] == "偏弱"
    assert notes["2026-12-19"]["actual_next"]["verdict"] == "震荡"


def test_backfill_days_filters_to_recent(client, token, tmp_path, monkeypatch):
    csv = tmp_path / "shepherd_history.csv"
    _write_csv(csv, [
        {"date": "2026-12-18", "zt_prev_ret": 2.0},
        {"date": "2026-12-19", "zt_prev_ret": -2.0},
        {"date": "2026-12-20", "zt_prev_ret": 0.2},
        {"date": "2026-12-21", "zt_prev_ret": 1.5},
    ])
    monkeypatch.setattr(anr, "HISTORY_CSV", str(csv))
    for d in ("2026-12-18", "2026-12-19"):
        client.put("/api/v2/read/advisor-notes",
                   json={"date": d, "indicators": {"limit_up": 50}}, headers=_h(token))

    # 最近 2 天（12-20 / 12-21）里没有对应笔记 → 0 条，而全量为 2 条
    r = client.post("/api/v2/read/advisor-notes/backfill?days=2", headers=_h(token))
    assert r.status_code == 200
    assert r.get_json()["data"] == {"available": True, "backfilled": 0, "reason": None}

    r2 = client.post("/api/v2/read/advisor-notes/backfill?days=4", headers=_h(token))
    assert r2.get_json()["data"]["backfilled"] == 2


def test_backfill_missing_csv_honest(client, token, tmp_path, monkeypatch):
    monkeypatch.setattr(anr, "HISTORY_CSV", str(tmp_path / "no_such_history.csv"))
    r = client.post("/api/v2/read/advisor-notes/backfill", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert d["available"] is False and d["backfilled"] is None
    assert d["reason"] and "no_such_history.csv" in d["reason"]


def test_backfill_missing_column_honest(client, token, tmp_path, monkeypatch):
    csv = tmp_path / "shepherd_history.csv"
    _write_csv(csv, [{"date": "2026-12-18", "up_count": 100}])
    monkeypatch.setattr(anr, "HISTORY_CSV", str(csv))
    r = client.post("/api/v2/read/advisor-notes/backfill", headers=_h(token))
    d = r.get_json()["data"]
    assert d["available"] is False and d["backfilled"] is None
    assert "zt_prev_ret" in d["reason"]


def test_backfill_read_csv_failure_reason_verbatim(client, token, monkeypatch):
    def _boom(*a, **kw):
        raise ValueError("CSV 解码异常")

    monkeypatch.setattr(anr.pd, "read_csv", _boom)
    r = client.post("/api/v2/read/advisor-notes/backfill", headers=_h(token))
    d = r.get_json()["data"]
    assert d["available"] is False and d["backfilled"] is None
    assert d["reason"] == "CSV 解码异常"


@pytest.mark.parametrize("qs", [
    "/api/v2/read/advisor-notes/backfill?days=-1",
    "/api/v2/read/advisor-notes/backfill?days=abc",
    "/api/v2/read/advisor-notes/backfill?days=1.5",
    "/api/v2/read/advisor-notes/backfill?days=true",
])
def test_backfill_invalid_days_422(client, token, qs):
    assert client.post(qs, headers=_h(token)).status_code == 422


# ───────────── GET backtest ─────────────
def test_backtest_success_passthrough(client, token, monkeypatch):
    analysis = {
        "rows": [{"date": "2026-12-18", "cycle": "warm", "bias": "偏多",
                  "next_verdict": "偏强", "hit": True}],
        "by_cycle": [{"cycle_id": "warm", "name": "回暖", "emoji": "🌤",
                      "count": 1, "valid": 1, "avg_next": 2.0, "win_rate": 100.0,
                      "up": 1, "flat": 0, "down": 0}],
        "accuracy": {"total": 1, "valid": 1, "hit": 1, "rate": 100.0},
        "verdict_dist": {"偏强": 1},
    }
    seen = {}

    def _fake(days):
        seen["days"] = days
        return analysis, {"as_of": "2026-12-21"}

    monkeypatch.setattr(shepherd_note, "backtest_real", _fake)
    r = client.get("/api/v2/read/advisor-notes/backtest?days=30", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert seen["days"] == 30
    assert d["analysis"] == analysis
    assert d["summary"] == shepherd_note.summary_of(analysis)
    assert d["available"] is True and d["reason"] is None


def test_backtest_default_days_60(client, token, monkeypatch):
    seen = {}

    def _fake(days):
        seen["days"] = days
        return {"rows": [], "by_cycle": [], "accuracy": {"total": 0, "hit": 0, "rate": None},
                "verdict_dist": {}}, {}

    monkeypatch.setattr(shepherd_note, "backtest_real", _fake)
    assert client.get("/api/v2/read/advisor-notes/backtest", headers=_h(token)).status_code == 200
    assert seen["days"] == 60


def test_backtest_failure_honest_no_fabricated_rate(client, token, monkeypatch):
    empty = {"rows": [], "by_cycle": [], "accuracy": {"total": 0, "hit": 0, "rate": None},
             "verdict_dist": {}}
    monkeypatch.setattr(shepherd_note, "backtest_real",
                        lambda days: (empty, {"error": "所选区间暂无数据（未开始统计或数据源未覆盖）"}))
    r = client.get("/api/v2/read/advisor-notes/backtest?days=60", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert d["available"] is False
    assert d["reason"] == "所选区间暂无数据（未开始统计或数据源未覆盖）"
    assert d["analysis"] == empty
    assert d["analysis"]["accuracy"]["rate"] is None
    assert "历史样本不足" in d["summary"]


@pytest.mark.parametrize("qs", [
    "/api/v2/read/advisor-notes/backtest?days=0",
    "/api/v2/read/advisor-notes/backtest?days=-5",
    "/api/v2/read/advisor-notes/backtest?days=366",
    "/api/v2/read/advisor-notes/backtest?days=abc",
    "/api/v2/read/advisor-notes/backtest?days=1.5",
])
def test_backtest_days_whitelist_422(client, token, qs):
    assert client.get(qs, headers=_h(token)).status_code == 422


# ───────────── 依赖红线 AST 守卫 ─────────────
def test_advisor_note_routes_no_streamlit_dependency():
    src = open(anr.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    forbidden = ("streamlit", "modules.session", "modules.page_utils")
    bad = []
    for node in ast.walk(tree):
        mod = None
        if isinstance(node, ast.Import):
            mod = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            mod = [node.module]
        for m in mod or []:
            if any(m == f or m.startswith(f + ".") for f in forbidden):
                bad.append(m)
    assert not bad, f"禁止 import streamlit / modules.session / modules.page_utils: {bad}"
