"""backend/tests/test_market_drivers_history.py — 15 页 180 天原始面板端点守卫。

覆盖 GET /api/v2/read/market-drivers：
  1. 正常结果：dates/series/ref/dims/temperature 完整，NaN → null；
  2. 空 df → available=false + reason（不编造序列）；
  3. 非法 days → 400；days 上限 365；
  4. 未登录 → 401。
"""
from __future__ import annotations

import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from backend.app import create_app  # noqa: E402
from backend.config import Config  # noqa: E402
from backend.extensions import db  # noqa: E402
from backend.models import User  # noqa: E402
from backend.auth.service import issue_token  # noqa: E402
from modules.market_drivers_core import DIMS, INDICATORS  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('mdhdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="mdhuser", role="user")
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
        u = User.query.filter_by(username="mdhuser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


K1 = INDICATORS[0]["key"]
K2 = INDICATORS[1]["key"]


@pytest.fixture()
def fake_drivers(monkeypatch):
    df = pd.DataFrame({
        "date": pd.to_datetime(["2026-03-01", "2026-03-02", "2026-03-03"]),
        K1: [1.0, 2.0, float("nan")],
        K2: [10.0, 11.0, 12.0],
        "ref": [3000.0, 3010.0, 3020.0],
    })
    meta = {d: {"available": [], "unavailable": []} for d in DIMS}
    meta.setdefault(INDICATORS[0]["dim"], {"available": [], "unavailable": []})
    meta[INDICATORS[0]["dim"]]["available"] = [K1]
    meta.setdefault(INDICATORS[1]["dim"], {"available": [], "unavailable": []})
    meta[INDICATORS[1]["dim"]]["available"] = [K2]
    meta["_swr_stale"] = True
    meta["_swr_age_s"] = 42
    meta["_swr_note"] = "进程缓存已过期，展示旧值"
    calls = {"n": 0}

    def _fake(days=180):
        calls["n"] += 1
        calls["days"] = days
        return df.copy(), meta

    import modules.market_drivers as md
    monkeypatch.setattr(md, "get_market_drivers", _fake)
    return calls


def test_ok_returns_full_history_and_ref(client, token, fake_drivers):
    resp = client.get("/api/v2/read/market-drivers", headers=_auth(token))
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["available"] is True
    assert data["days"] == 180
    assert data["dates"] == ["2026-03-01", "2026-03-02", "2026-03-03"]
    keys = {s["key"] for s in data["series"]}
    assert {K1, K2} <= keys
    s1 = next(s for s in data["series"] if s["key"] == K1)
    # NaN → null，绝不补 0
    assert s1["values"] == [1.0, 2.0, None]
    assert data["ref"] is not None
    assert data["ref"]["values"] == [3000.0, 3010.0, 3020.0]
    assert data["data_as_of"] == "2026-03-03"
    # SWR 旧值标记原样带出
    assert data["swr_stale"] is True
    assert data["swr_age_s"] == 42
    assert data["swr_note"] == "进程缓存已过期，展示旧值"


def test_empty_df_degrades_honestly(client, token, monkeypatch):
    import modules.market_drivers as md

    empty = pd.DataFrame(columns=["date"])
    meta = {d: {"available": [], "unavailable": [(INDICATORS[0]["key"], "抓取失败")]} for d in DIMS}
    monkeypatch.setattr(md, "get_market_drivers", lambda days=180: (empty, meta))
    resp = client.get("/api/v2/read/market-drivers", headers=_auth(token))
    body = resp.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["available"] is False
    assert "网络与缓存均不可用" in data["reason"]
    assert data["series"] == []
    assert data["ref"] is None


def test_days_validation_and_clamp(client, token, fake_drivers):
    bad = client.get("/api/v2/read/market-drivers?days=abc", headers=_auth(token))
    assert bad.status_code == 400
    zero = client.get("/api/v2/read/market-drivers?days=0", headers=_auth(token))
    assert zero.status_code == 400

    big = client.get("/api/v2/read/market-drivers?days=9999", headers=_auth(token))
    assert big.status_code == 200
    assert big.get_json()["data"]["days"] == 365
    assert fake_drivers["days"] == 365


def test_requires_auth(client):
    resp = client.get("/api/v2/read/market-drivers")
    assert resp.status_code == 401
