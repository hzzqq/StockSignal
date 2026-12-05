"""backend/tests/test_market_cube_endpoint.py — 17 市场魔方端点守卫。"""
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


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('mcdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="mcuser", role="user")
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
        u = User.query.filter_by(username="mcuser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_global_tab_returns_sections_and_honest_statuses(client, token, monkeypatch):
    import modules.market_cube as mc

    def _fake(tab):
        assert tab == "global"
        return [
            ("全球经济数据", [
                {"label": "黄金盎司", "value": "2,100.00", "delta": "▲ 1.20%", "delta_dir": "up",
                 "meta": "COMEX", "status": "ok"},
                {"label": "恐慌指数", "value": "—", "delta": "暂无数据", "delta_dir": "flat",
                 "meta": "VIX 源不可用", "status": "unavailable"},
            ]),
        ]

    monkeypatch.setattr(mc, "build_tab", _fake)
    resp = client.get("/api/v2/read/market-cube", headers=_auth(token))
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["tab"] == "global"
    assert data["available"] is True
    assert data["sections"][0]["title"] == "全球经济数据"
    cards = data["sections"][0]["cards"]
    assert cards[0]["status"] == "ok"
    assert cards[1]["status"] == "unavailable"
    assert cards[1]["value"] == "—"


def test_all_unavailable_degrades_honestly(client, token, monkeypatch):
    import modules.market_cube as mc

    monkeypatch.setattr(mc, "build_tab", lambda tab: [
        ("有色", [{"label": "铜", "value": "—", "delta": "暂无数据",
                  "delta_dir": "flat", "status": "unavailable", "meta": "源不可用"}]),
    ])
    data = client.get("/api/v2/read/market-cube?tab=metals",
                      headers=_auth(token)).get_json()["data"]
    assert data["available"] is False
    assert "均不可用" in data["reason"]


def test_tab_validation_and_exception(client, token, monkeypatch):
    import modules.market_cube as mc

    assert client.get("/api/v2/read/market-cube?tab=bogus",
                      headers=_auth(token)).status_code == 400

    def _boom(tab):
        raise RuntimeError("source down")

    monkeypatch.setattr(mc, "build_tab", _boom)
    resp = client.get("/api/v2/read/market-cube?tab=korea", headers=_auth(token))
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["available"] is False
    assert "source down" in data["reason"]
    assert data["sections"] == []


def test_requires_auth(client):
    assert client.get("/api/v2/read/market-cube").status_code == 401
