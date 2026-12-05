"""backend/tests/test_screener_qa_endpoints.py — 32 智能选股 / 99 决策问答端点守卫。"""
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
from backend.models import User, Watchlist  # noqa: E402
from backend.auth.service import issue_token  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('sqdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="squser", role="user")
        u.set_password("Pass@123")
        u2 = User(username="sqempty", role="user")
        u2.set_password("Pass@123")
        db.session.add_all([u, u2])
        db.session.commit()
        db.session.add_all([
            Watchlist(user_id=u.id, stock_code="600519"),
            Watchlist(user_id=u.id, stock_code="000001"),
        ])
        db.session.commit()
    return application


@pytest.fixture(scope="module")
def client(app):
    return app.test_client()


@pytest.fixture(scope="module")
def token(app):
    with app.app_context():
        u = User.query.filter_by(username="squser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture()
def fake_screener(monkeypatch):
    import modules.stock_screener as ss
    import modules.risk_gate as rg

    calls = {}

    def _run(self, **kwargs):
        calls.update(kwargs)
        return {
            "success": True,
            "message": "AND 模式命中 2 只",
            "count": 2,
            "results": [
                {"code": "000001", "name": "平安银行", "industry": "银行", "score": 88.5},
                {"code": "000002", "name": "万科A", "industry": "地产", "score": 70.0},
            ],
            "metadata": {"strategies_used": kwargs["strategy_names"], "mode": kwargs["mode"]},
        }

    monkeypatch.setattr(ss.StockScreener, "run", _run)

    def _gate(candidates, top_k, **kwargs):
        return candidates, {"kicked": [{"code": "000002", "name": "万科A", "reasons": ["六维红旗"]}],
                            "keep": ["000001"], "scanned": 2}

    monkeypatch.setattr(rg, "scan_and_gate", _gate)
    return calls


def test_watchlist_source_uses_db_and_gate_filters(client, token, fake_screener):
    resp = client.post("/api/v2/read/screener-run", json={
        "source": "watchlist",
        "strategies": ["trend", "roe"],
        "mode": "and",
        "top_n": 50,
        "workers": 4,
        "params": {"roe.roe_threshold": 18.0, "unknown.key": 1},
    }, headers=_auth(token))
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["success"] is True
    assert data["count"] == 1
    assert [r["code"] for r in data["results"]] == ["000001"]
    assert data["gated"]["kicked"][0]["code"] == "000002"
    # 自选股来自数据库（按用户隔离），不信任客户端传码
    assert set(fake_screener["watchlist"]) == {"600519", "000001"}
    # 未知参数被过滤，只保留策略默认参数键
    assert fake_screener["params"] == {"roe.roe_threshold": 18.0}


def test_sector_and_market_sources(client, token, fake_screener):
    sector = client.post("/api/v2/read/screener-run", json={
        "source": "sector", "sector": "半导体", "strategies": ["trend"], "mode": "or",
    }, headers=_auth(token))
    assert sector.status_code == 200
    assert fake_screener["sector"] == "半导体"

    market = client.post("/api/v2/read/screener-run", json={
        "source": "market", "limit": 99999, "strategies": ["trend"], "mode": "score",
    }, headers=_auth(token))
    assert market.status_code == 200
    assert fake_screener["limit"] == 1500


def test_validation(client, token, fake_screener):
    bad = [
        {},
        {"source": "bogus", "strategies": ["trend"]},
        {"source": "market", "strategies": []},
        {"source": "market", "strategies": ["nope"]},
        {"source": "market", "strategies": ["trend"], "mode": "xor"},
        {"source": "sector", "sector": "", "strategies": ["trend"]},
        {"source": "market", "strategies": ["trend"], "workers": "x"},
        {"source": "market", "strategies": ["trend"], "params": "x"},
    ]
    for body in bad:
        assert client.post("/api/v2/read/screener-run", json=body,
                           headers=_auth(token)).status_code == 422


def test_empty_watchlist_is_honest(client, app, monkeypatch):
    import modules.stock_screener as ss

    # 无自选用户 -> success=false + 原因，不调用 run
    with app.app_context():
        tok = issue_token(User.query.filter_by(username="sqempty").first())
    called = {"n": 0}
    monkeypatch.setattr(ss.StockScreener, "run", lambda *a, **k: called.__setitem__("n", 1))
    resp = client.post("/api/v2/read/screener-run", json={
        "source": "watchlist", "strategies": ["trend"], "mode": "and",
    }, headers=_auth(tok))
    data = resp.get_json()["data"]
    assert data["success"] is False
    assert "自选股为空" in data["message"]
    assert called["n"] == 0


def test_sector_list_endpoint(client, token, monkeypatch):
    import modules.page_utils as pu
    import pandas as pd

    class _F:
        def get_sector_list(self):
            return pd.DataFrame({"name": ["半导体", "银行"]})

    monkeypatch.setattr(pu, "get_fetcher", lambda: _F())
    data = client.get("/api/v2/read/sector-list", headers=_auth(token)).get_json()["data"]
    assert data["available"] is True
    assert data["names"] == ["半导体", "银行"]


def test_decision_qa_ok_and_validation(client, token, monkeypatch):
    import modules.decision_qa as qa

    monkeypatch.setattr(qa, "answer", lambda q: {
        "status": "ok", "intent": "position",
        "answer": "今日建议仓位 50%。", "sources": ["快照 data/daily_snapshot.json"], "data": {},
    })
    resp = client.get("/api/v2/read/decision-qa?q=%E4%BB%8A%E5%A4%A9%E4%BB%93%E4%BD%8D",
                      headers=_auth(token))
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["status"] == "ok"
    assert data["intent"] == "position"
    assert data["sources"]

    assert client.get("/api/v2/read/decision-qa", headers=_auth(token)).status_code == 422
    assert client.get("/api/v2/read/decision-qa?q=" + "x" * 501,
                      headers=_auth(token)).status_code == 422


def test_requires_auth(client):
    assert client.post("/api/v2/read/screener-run", json={}).status_code == 401
    assert client.get("/api/v2/read/decision-qa?q=x").status_code == 401
    assert client.get("/api/v2/read/sector-list").status_code == 401
