"""backend/tests/test_announcements_endpoint.py — 60 页公告速览端点守卫。

覆盖 GET /api/v2/read/announcements：
  1. 正常结果：total/by_type/rows 截断/类型白名单回显；
  2. 当日无公告 → available=true + total=0（空是真数据）；
  3. 公告源失败 → available=false + reason（不编造）；
  4. 非法 date/type/limit → 400；缺省 date 用服务器当天；
  5. 未登录 → 401。
"""
from __future__ import annotations

import os
import re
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
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('anncdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="anncuser", role="user")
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
        u = User.query.filter_by(username="anncuser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


ROWS = [
    {"code": "600519", "name": "贵州茅台", "title": "年度报告", "type": "财务报告",
     "date": "2026-03-01", "url": "https://example.com/a"},
    {"code": "000001", "name": "平安银行", "title": "业绩快报", "type": "财务报告",
     "date": "2026-03-01", "url": "https://example.com/b"},
    {"code": "300750", "name": "宁德时代", "title": "重大合同", "type": "重大事项",
     "date": "2026-03-01", "url": ""},
]


def _fake_ok(date, symbol):
    return {"available": True, "date": date, "symbol": symbol, "total": len(ROWS),
            "by_type": {"财务报告": 2, "重大事项": 1}, "rows": list(ROWS), "note": ""}


def test_ok_with_limit_and_type(client, token, monkeypatch):
    import modules.event_announcements as ea
    calls = {}

    def _fake(date, symbol):
        calls["args"] = (date, symbol)
        return _fake_ok(date, symbol)

    monkeypatch.setattr(ea, "fetch_notice_events", _fake)
    resp = client.get(
        "/api/v2/read/announcements?date=2026-03-01&type=财务报告&limit=2",
        headers=_auth(token),
    )
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["available"] is True
    assert data["date"] == "2026-03-01"
    assert data["symbol"] == "财务报告"
    assert data["total"] == 3
    assert data["shown"] == 2
    assert len(data["rows"]) == 2
    assert data["by_type"] == {"财务报告": 2, "重大事项": 1}
    assert "重大事项" in data["types"]
    assert calls["args"] == ("20260301", "财务报告")


def test_default_date_is_server_today(client, token, monkeypatch):
    import modules.event_announcements as ea
    monkeypatch.setattr(ea, "fetch_notice_events", lambda d, s: _fake_ok(d, s))
    resp = client.get("/api/v2/read/announcements", headers=_auth(token))
    data = resp.get_json()["data"]
    assert resp.status_code == 200
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", data["date"])
    assert data["symbol"] == "重大事项"


def test_empty_is_real_data_not_error(client, token, monkeypatch):
    import modules.event_announcements as ea
    monkeypatch.setattr(ea, "fetch_notice_events", lambda d, s: {
        "available": True, "date": d, "symbol": s, "total": 0,
        "by_type": {}, "rows": [], "note": "",
    })
    data = client.get("/api/v2/read/announcements", headers=_auth(token)).get_json()["data"]
    assert data["available"] is True
    assert data["total"] == 0
    assert data["rows"] == []
    assert data["reason"] is None


def test_source_unavailable_degrades_honestly(client, token, monkeypatch):
    import modules.event_announcements as ea
    monkeypatch.setattr(ea, "fetch_notice_events", lambda d, s: {
        "available": False, "date": d, "symbol": s, "total": 0,
        "by_type": {}, "rows": [], "note": "公告源不可用（TimeoutError），不编造数据",
    })
    data = client.get("/api/v2/read/announcements", headers=_auth(token)).get_json()["data"]
    assert data["available"] is False
    assert "不编造数据" in data["reason"]
    assert data["rows"] == []


def test_invalid_params_400(client, token):
    headers = _auth(token)
    assert client.get("/api/v2/read/announcements?date=2026-13-01", headers=headers).status_code == 400
    assert client.get("/api/v2/read/announcements?date=abc", headers=headers).status_code == 400
    assert client.get("/api/v2/read/announcements?type=不存在的类型", headers=headers).status_code == 400
    assert client.get("/api/v2/read/announcements?limit=0", headers=headers).status_code == 400
    assert client.get("/api/v2/read/announcements?limit=201", headers=headers).status_code == 400
    assert client.get("/api/v2/read/announcements?limit=abc", headers=headers).status_code == 400


def test_requires_auth(client):
    assert client.get("/api/v2/read/announcements").status_code == 401
