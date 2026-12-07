"""backend/tests/test_market_strength_endpoint.py — 13 市场强弱一览端点守卫。

覆盖 GET /api/v2/read/market-strength：
  1. 正常结果：dates/series/data_as_of 完整，NaN → null（不补 0）；
  2. 空 df → available=false + reason（不编造序列）；
  3. 单路缺失 → 该序列缺省，其余照常返回；
  4. 非法 days → 400；days 上限 365；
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

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from backend.app import create_app  # noqa: E402
from backend.auth.service import issue_token  # noqa: E402
from backend.config import Config  # noqa: E402
from backend.extensions import db  # noqa: E402
from backend.models import User, Watchlist  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('msdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="msuser", role="user")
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
        u = User.query.filter_by(username="msuser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture()
def fake_strength(monkeypatch):
    df = pd.DataFrame({
        "date": ["2026-03-01", "2026-03-02", "2026-03-03"],
        "sh000001": [3000.0, 3030.0, float("nan")],
        "sz399001": [10000.0, 10050.0, 10100.0],
        "margin_balance": [18000.0, 18050.0, 18100.0],
    })
    calls = {"n": 0}

    def _fake(days=180):
        calls["n"] += 1
        calls["days"] = days
        return df.copy()

    import modules.market_strength as ms
    monkeypatch.setattr(ms, "build_strength_df", _fake)
    return calls


def test_ok_returns_series_and_nan_as_null(client, token, fake_strength):
    resp = client.get("/api/v2/read/market-strength", headers=_auth(token))
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["available"] is True
    assert data["days"] == 180
    assert data["dates"] == ["2026-03-01", "2026-03-02", "2026-03-03"]
    keys = {s["key"] for s in data["series"]}
    assert keys == {"sh000001", "sz399001", "margin_balance"}
    sh = next(s for s in data["series"] if s["key"] == "sh000001")
    # NaN → null，绝不补 0
    assert sh["values"] == [3000.0, 3030.0, None]
    assert sh["name"] == "上证指数"
    assert data["data_as_of"] == "2026-03-03"


def test_empty_df_degrades_honestly(client, token, monkeypatch):
    import modules.market_strength as ms

    monkeypatch.setattr(ms, "build_strength_df", lambda days=180: pd.DataFrame())
    resp = client.get("/api/v2/read/market-strength", headers=_auth(token))
    body = resp.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["available"] is False
    assert "均不可用" in data["reason"]
    assert data["series"] == []
    assert data["dates"] == []


def test_missing_one_source_keeps_others(client, token, monkeypatch):
    import modules.market_strength as ms

    df = pd.DataFrame({
        "date": ["2026-03-01", "2026-03-02"],
        "sz399001": [10000.0, 10100.0],
    })
    monkeypatch.setattr(ms, "build_strength_df", lambda days=180: df)
    resp = client.get("/api/v2/read/market-strength", headers=_auth(token))
    data = resp.get_json()["data"]
    assert data["available"] is True
    assert [s["key"] for s in data["series"]] == ["sz399001"]


def test_days_validation_and_clamp(client, token, fake_strength):
    bad = client.get("/api/v2/read/market-strength?days=abc", headers=_auth(token))
    assert bad.status_code == 400
    zero = client.get("/api/v2/read/market-strength?days=0", headers=_auth(token))
    assert zero.status_code == 400

    big = client.get("/api/v2/read/market-strength?days=9999", headers=_auth(token))
    assert big.status_code == 200
    assert big.get_json()["data"]["days"] == 365
    assert fake_strength["days"] == 365


def test_requires_auth(client):
    resp = client.get("/api/v2/read/market-strength")
    assert resp.status_code == 401


# =====================================================================
# GET /watchlist-avg —— 自选股区间归一化均值叠加
# =====================================================================
@pytest.fixture()
def watchlist_rows(app):
    with app.app_context():
        uid = User.query.filter_by(username="msuser").first().id

    def _add(codes):
        with app.app_context():
            for c in codes:
                db.session.add(Watchlist(user_id=uid, stock_code=c))
            db.session.commit()

    yield _add
    with app.app_context():
        db.session.query(Watchlist).filter_by(user_id=uid).delete()
        db.session.commit()


def _fake_fetch_many(monkeypatch, frames):
    import modules.fetch_parallel as fp

    monkeypatch.setattr(fp, "fetch_many", lambda tasks: dict(frames))
    monkeypatch.setattr("backend.api.market_routes.get_fetcher", lambda: object())


def test_watchlist_avg_empty_is_honest(client, token):
    resp = client.get("/api/v2/read/watchlist-avg", headers=_auth(token))
    body = resp.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["available"] is False
    assert "自选股为空" in data["reason"]
    assert data["values"] == [] and data["dates"] == []


def test_watchlist_avg_normalizes_and_aligns(client, token, watchlist_rows, monkeypatch):
    watchlist_rows(["600519", "000001"])
    frames = {
        "600519": pd.DataFrame({
            "date": ["2026-03-01", "2026-03-02", "2026-03-03"],
            "close": [10.0, 11.0, 12.0],
        }),
        "000001": pd.DataFrame({
            "date": ["2026-03-01", "2026-03-02"],
            "close": [20.0, 20.0],
        }),
    }
    _fake_fetch_many(monkeypatch, frames)
    resp = client.get(
        "/api/v2/read/watchlist-avg?start=2026-03-01&end=2026-03-03",
        headers=_auth(token),
    )
    data = resp.get_json()["data"]
    assert data["available"] is True
    assert data["dates"] == ["2026-03-01", "2026-03-02", "2026-03-03"]
    # d1: (100+100)/2；d2: (110+100)/2；d3 只有一只股票 → 120（不补 0）
    assert data["values"] == [100.0, 105.0, 120.0]
    assert data["requested"] == 2 and data["covered"] == 2
    assert data["missing"] == []


def test_watchlist_avg_skips_failed_stock_honestly(client, token, watchlist_rows, monkeypatch):
    watchlist_rows(["600519", "000001"])
    frames = {
        "600519": pd.DataFrame({
            "date": ["2026-03-01", "2026-03-02"],
            "close": [10.0, 10.5],
        }),
    }
    _fake_fetch_many(monkeypatch, frames)
    resp = client.get("/api/v2/read/watchlist-avg", headers=_auth(token))
    data = resp.get_json()["data"]
    assert data["available"] is True
    assert data["covered"] == 1
    assert data["missing"] == ["000001"]
    assert data["values"] == [100.0, 105.0]


def test_watchlist_avg_all_failed_reports_reason(client, token, watchlist_rows, monkeypatch):
    watchlist_rows(["600519"])
    _fake_fetch_many(monkeypatch, {})
    resp = client.get("/api/v2/read/watchlist-avg", headers=_auth(token))
    data = resp.get_json()["data"]
    assert data["available"] is False
    assert "全部不可用" in data["reason"]
    assert data["values"] == []


def test_watchlist_avg_requires_auth(client):
    assert client.get("/api/v2/read/watchlist-avg").status_code == 401
