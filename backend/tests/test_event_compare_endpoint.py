# -*- coding: utf-8 -*-  # noqa: UP009
"""backend/tests/test_event_compare_endpoint.py — 60 事件对比分析 v2 端点守卫。

覆盖 GET /api/v2/read/event-compare：
  1. 正常对照（信号极性 × 红盘率）→ alignment/rows/trend 全字段；
  2. 广度缺失 → alignment 未知（数据不足），不编造；
  3. 取数异常 → 200 + available=false + reason；
  4. 趋势异常 → 对照仍可用、trend.available=false；
  5. 未登录 → 401。
"""
from __future__ import annotations

import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

from backend.app import create_app  # noqa: E402
from backend.config import Config  # noqa: E402
from backend.extensions import db  # noqa: E402
from backend.models import User  # noqa: E402
from backend.auth.service import issue_token  # noqa: E402
import modules.event_compare as ec  # noqa: E402
import modules.breadth_divergence as bd  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('ecdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="ecuser", role="user")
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
        u = User.query.filter_by(username="ecuser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


POOL = {
    "available": True,
    "date": "2026-03-01",
    "pool": [
        {"rank": 1, "symbol": "600000", "score": 88.5, "signal": "看多", "source": "P1"},
        {"rank": 2, "symbol": "600519", "score": 72.0, "signal": "看多", "source": "P1"},
        {"rank": 3, "symbol": "000001", "score": 40.0, "signal": "看空", "source": "P1"},
    ],
    "stale": False,
    "live": True,
    "note": "",
}
BREADTH = {
    "available": True,
    "date": "2026-03-01",
    "red_ratio": 60.0,
    "up_count": 3000,
    "down_count": 2000,
    "limit_up": 50,
    "limit_down": 10,
    "note": "",
}
TREND = {
    "available": True,
    "dates": ["2026-02-27", "2026-02-28", "2026-03-01"],
    "red_ratio": [45.0, 52.0, 60.0],
    "limit_down": [20, 15, 10],
}


def test_event_compare_ok(client, token, monkeypatch):
    monkeypatch.setattr(ec, "load_event_pool", lambda path=None: dict(POOL))
    monkeypatch.setattr(ec, "current_breadth", lambda days=250: dict(BREADTH))
    monkeypatch.setattr(bd, "breadth_trend", lambda df=None, window_days=750: dict(TREND))

    resp = client.get("/api/v2/read/event-compare", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok"
    d = obj["data"]
    assert d["available"] is True and d["reason"] is None
    c = d["compare"]
    assert c["n"] == 3 and c["bull"] == 2 and c["bear"] == 1
    assert abs(c["bull_pct"] - 66.666) < 0.01
    assert c["alignment_kind"] == "momentum"
    assert "动量共振" in c["alignment"]
    assert c["pool_date"] == "2026-03-01"
    assert c["breadth_date"] == "2026-03-01"
    # rows 按 score 降序
    assert [r["symbol"] for r in d["rows"]] == ["600000", "600519", "000001"]
    assert d["rows"][0]["market_red_ratio"] == 60.0
    # 趋势背景
    assert d["trend"]["available"] is True
    assert d["trend"]["dates"] == TREND["dates"]
    assert d["trend"]["red_ratio"] == TREND["red_ratio"]


def test_event_compare_breadth_missing_is_unknown(client, token, monkeypatch):
    monkeypatch.setattr(ec, "load_event_pool", lambda path=None: dict(POOL))
    monkeypatch.setattr(ec, "current_breadth", lambda days=250: {
        "available": False, "date": None, "red_ratio": None,
        "up_count": None, "down_count": None, "limit_up": None,
        "limit_down": None, "note": "无广度历史数据",
    })
    monkeypatch.setattr(bd, "breadth_trend", lambda df=None, window_days=750: dict(TREND))

    resp = client.get("/api/v2/read/event-compare", headers=_auth(token))
    assert resp.status_code == 200
    d = resp.get_json()["data"]
    # 信号池可用 → available 仍为 true；广度缺失时 alignment 必须诚实标未知
    assert d["available"] is True
    assert d["compare"]["alignment_kind"] == "unknown"
    assert "数据不足" in d["compare"]["alignment"]
    assert d["compare"]["red_ratio"] is None
    # 行仍保留，market_red_ratio 为 None（不补 0）
    assert d["rows"][0]["market_red_ratio"] is None


def test_event_compare_exception_degrades(client, token, monkeypatch):
    def _boom(path=None):
        raise RuntimeError("pool exploded")

    monkeypatch.setattr(ec, "load_event_pool", _boom)
    monkeypatch.setattr(ec, "current_breadth", lambda days=250: dict(BREADTH))
    monkeypatch.setattr(bd, "breadth_trend", lambda df=None, window_days=750: dict(TREND))

    resp = client.get("/api/v2/read/event-compare", headers=_auth(token))
    assert resp.status_code == 200  # 绝不 500
    d = resp.get_json()["data"]
    assert d["available"] is False
    assert "pool exploded" in d["reason"]
    assert d["compare"] is None
    assert d["rows"] == []


def test_event_compare_trend_exception_keeps_compare(client, token, monkeypatch):
    monkeypatch.setattr(ec, "load_event_pool", lambda path=None: dict(POOL))
    monkeypatch.setattr(ec, "current_breadth", lambda days=250: dict(BREADTH))

    def _boom(df=None, window_days=750):
        raise RuntimeError("trend exploded")

    monkeypatch.setattr(bd, "breadth_trend", _boom)

    resp = client.get("/api/v2/read/event-compare", headers=_auth(token))
    assert resp.status_code == 200
    d = resp.get_json()["data"]
    assert d["available"] is True
    assert d["compare"]["alignment_kind"] == "momentum"
    assert d["trend"]["available"] is False
    assert d["trend"]["dates"] == []
    assert "trend exploded" not in d["trend"]["note"]  # 只带类型，不带内部堆栈/消息


def test_event_compare_requires_token(client):
    resp = client.get("/api/v2/read/event-compare")
    assert resp.status_code == 401
