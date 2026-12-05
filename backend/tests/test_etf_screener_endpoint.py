"""backend/tests/test_etf_screener_endpoint.py — 33 ETF 筛选器端点守卫。

覆盖 GET /api/v2/read/etf-screener：
  1. 正常结果：代码/名称/价格/涨跌幅/成交额(亿)/换手率，NaN → null；
  2. 空 df → available=false + reason（不降级合成样本）；
  3. akshare 异常 → available=false + 异常原文；
  4. 未登录 → 401。
"""
from __future__ import annotations

import os
import sys
import types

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


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('etfdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="etfuser", role="user")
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
        u = User.query.filter_by(username="etfuser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def _fake_akshare(monkeypatch, fn):
    mod = types.ModuleType("akshare")
    mod.fund_etf_spot_em = fn
    monkeypatch.setitem(sys.modules, "akshare", mod)


def test_ok_maps_fields_and_nan_to_null(client, token, monkeypatch):
    df = pd.DataFrame({
        "代码": ["510300", "159915"],
        "名称": ["沪深300ETF", "创业板ETF"],
        "最新价": [3.92, float("nan")],
        "涨跌幅": [0.45, -1.12],
        "成交额": [2850e8, 980e8],
        "换手率": [0.15, float("nan")],
    })
    _fake_akshare(monkeypatch, lambda: df.copy())

    resp = client.get("/api/v2/read/etf-screener", headers=_auth(token))
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "ok"
    data = body["data"]
    assert data["available"] is True
    assert data["count"] == 2
    assert data["source"] == "akshare fund_etf_spot_em"
    first, second = data["rows"]
    assert first["code"] == "510300"
    assert first["name"] == "沪深300ETF"
    assert first["price"] == 3.92
    assert first["change_pct"] == 0.45
    # 成交额 元 → 亿元
    assert first["amount_yi"] == 2850.0
    assert first["turnover_rate"] == 0.15
    # NaN → null，不补 0
    assert second["price"] is None
    assert second["turnover_rate"] is None


def test_empty_df_is_honest(client, token, monkeypatch):
    _fake_akshare(monkeypatch, lambda: pd.DataFrame())
    resp = client.get("/api/v2/read/etf-screener", headers=_auth(token))
    data = resp.get_json()["data"]
    assert data["available"] is False
    assert data["rows"] == []
    assert "未使用任何合成/示例数据" in data["note"]


def test_akshare_exception_is_honest(client, token, monkeypatch):
    def _boom():
        raise RuntimeError("network down")

    _fake_akshare(monkeypatch, _boom)
    resp = client.get("/api/v2/read/etf-screener", headers=_auth(token))
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["available"] is False
    assert "network down" in data["reason"]
    assert data["rows"] == []


def test_requires_auth(client):
    assert client.get("/api/v2/read/etf-screener").status_code == 401
