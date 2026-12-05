# -*- coding: utf-8 -*-  # noqa: UP009
"""
backend/tests/test_morning_endpoints.py — 51 每日晨报 v2 补全两端点守卫。

覆盖 GET /api/v2/read/morning-watchlist 与 GET /api/v2/read/news：
  1. 自选股快照：行情/PE/负债率逐字段透传，涨跌额/涨跌幅/振幅由行情计算；
  2. 缺失字段保持 None（不补 0），无自选股返回 items=[]；
  3. limit 非法 -> 400，缺省 30；
  4. 新闻：DataFrame -> items（date 取前 10 位），空结果 available=true + items=[]；
  5. 资讯源异常 -> 200 降级 available=false + reason（绝不 500、不编造）；
  6. keyword 缺失/过长、limit 非法 -> 400；
  7. 两端点未登录 -> 401。

诚实红线：适配器返回什么就透传什么，本层不编造 price/pe/alr/新闻标题。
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
from backend.models import User, Watchlist  # noqa: E402
from backend.auth.service import issue_token  # noqa: E402
import backend.api.read_routes as rr  # noqa: E402


@pytest.fixture(autouse=True)
def _clear_cache():
    from modules import cache_utils
    cache_utils._CACHE.clear()
    yield
    cache_utils._CACHE.clear()


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('morningdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="morninguser", role="user")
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
        u = User.query.filter_by(username="morninguser").first()
        return issue_token(u)


@pytest.fixture
def seeded_watchlist(app):
    with app.app_context():
        u = User.query.filter_by(username="morninguser").first()
        Watchlist.query.filter_by(user_id=u.id).delete()
        db.session.add_all([
            Watchlist(user_id=u.id, stock_code="600519", note="核心"),
            Watchlist(user_id=u.id, stock_code="000001", note=""),
        ])
        db.session.commit()
        yield
        Watchlist.query.filter_by(user_id=u.id).delete()
        db.session.commit()


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


# ── 1. 自选股快照全字段 + 派生计算 ─────────────────────────────────────
def test_morning_watchlist_ok(client, token, seeded_watchlist, monkeypatch):
    quotes = {
        "600519": {"current": 1500.0, "prev_close": 1480.0, "high": 1510.0,
                   "low": 1475.0, "volume": 12000, "amount": 1.8e9,
                   "datetime": "2026-12-04 15:00:00"},
        "000001": None,  # 行情缺失 -> 该行价格等字段全 null
    }
    basics = {"600519": {"pe_ttm": 28.5}, "000001": {"pe_ttm": None}}
    alrs = {"600519": 18.7, "000001": None}

    monkeypatch.setattr(rr, "_morning_quote", lambda code: quotes.get(code))
    monkeypatch.setattr(rr, "_morning_fund", lambda code: basics.get(code))
    monkeypatch.setattr(rr, "_morning_alr", lambda code: alrs.get(code))

    resp = client.get("/api/v2/read/morning-watchlist", headers=_auth(token))
    assert resp.status_code == 200
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok"
    d = obj["data"]
    assert d["count"] == 2
    by_code = {it["code"]: it for it in d["items"]}

    a = by_code["600519"]
    assert a["name"] == "600519"  # Stock 表无记录时名称回退代码，不编造
    assert a["price"] == 1500.0
    assert a["change_amt"] == 20.0
    assert a["change_pct"] == pytest.approx(1.35, abs=0.01)
    assert a["amplitude"] == pytest.approx(2.36, abs=0.01)
    assert a["volume"] == 12000
    assert a["amount"] == 1.8e9
    assert a["pe"] == 28.5
    assert a["alr"] == 18.7
    assert a["date"] == "2026-12-04"

    b = by_code["000001"]
    for k in ("price", "change_amt", "change_pct", "amplitude", "volume", "amount",
              "pe", "alr", "date"):
        assert b[k] is None, f"{k} 缺失应保持 None，不得补 0"


# ── 2. 无自选股 -> 空列表（不是错误）───────────────────────────────────
def test_morning_watchlist_empty(client, token, app, monkeypatch):
    with app.app_context():
        u = User.query.filter_by(username="morninguser").first()
        Watchlist.query.filter_by(user_id=u.id).delete()
        db.session.commit()
    called = {"n": 0}

    def _boom(code):
        called["n"] += 1
        raise AssertionError("无自选股不应发起逐只取数")

    monkeypatch.setattr(rr, "_morning_quote", _boom)
    resp = client.get("/api/v2/read/morning-watchlist", headers=_auth(token))
    assert resp.status_code == 200
    d = resp.get_json()["data"]
    assert d["items"] == [] and d["count"] == 0
    assert called["n"] == 0


# ── 3. limit 校验与缺省 ────────────────────────────────────────────────
@pytest.mark.parametrize("bad", ["0", "7", "abc", "1000", "-1"])
def test_morning_watchlist_invalid_limit(client, token, bad):
    resp = client.get(f"/api/v2/read/morning-watchlist?limit={bad}", headers=_auth(token))
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"


def test_morning_watchlist_default_limit(client, token, seeded_watchlist, monkeypatch):
    seen = {}

    def _q(code):
        seen.setdefault("codes", []).append(code)
        return None

    monkeypatch.setattr(rr, "_morning_quote", _q)
    monkeypatch.setattr(rr, "_morning_fund", lambda code: None)
    monkeypatch.setattr(rr, "_morning_alr", lambda code: None)
    resp = client.get("/api/v2/read/morning-watchlist", headers=_auth(token))
    assert resp.status_code == 200
    assert sorted(seen.get("codes", [])) == ["000001", "600519"]


# ── 4. 新闻成功：DataFrame -> items ────────────────────────────────────
def test_news_ok(client, token, monkeypatch):
    class _Fetcher:
        def fetch(self, keyword=None, source="auto", limit=50):
            return pd.DataFrame([
                {"date": pd.Timestamp("2026-12-04 09:30:00"), "title": "茅台发布公告",
                 "content": "", "source": "eastmoney_web", "url": "https://example.com/a"},
                {"date": pd.NaT, "title": "无日期新闻", "content": "",
                 "source": "caixin", "url": ""},
            ])

    monkeypatch.setattr("modules.news.NewsFetcher", _Fetcher)
    resp = client.get("/api/v2/read/news?keyword=贵州茅台&limit=15", headers=_auth(token))
    assert resp.status_code == 200
    d = resp.get_json()["data"]
    assert d["keyword"] == "贵州茅台"
    assert d["available"] is True and d["reason"] is None
    assert d["count"] == 2
    assert d["items"][0] == {
        "title": "茅台发布公告", "url": "https://example.com/a",
        "date": "2026-12-04", "source": "eastmoney_web",
    }
    assert d["items"][1]["date"] is None  # NaT 如实留空，不编日期
    assert d["items"][1]["url"] is None   # 空串 -> null


# ── 5. 新闻空结果 / 异常降级 ────────────────────────────────────────────
def test_news_empty_available(client, token, monkeypatch):
    class _Fetcher:
        def fetch(self, keyword=None, source="auto", limit=50):
            return pd.DataFrame(columns=["date", "title", "content", "source", "url"])

    monkeypatch.setattr("modules.news.NewsFetcher", _Fetcher)
    resp = client.get("/api/v2/read/news?keyword=不存在", headers=_auth(token))
    assert resp.status_code == 200
    d = resp.get_json()["data"]
    assert d["available"] is True and d["items"] == [] and d["count"] == 0


def test_news_exception_degrades(client, token, monkeypatch):
    class _Fetcher:
        def fetch(self, keyword=None, source="auto", limit=50):
            raise RuntimeError("news source down")

    monkeypatch.setattr("modules.news.NewsFetcher", _Fetcher)
    resp = client.get("/api/v2/read/news?keyword=贵州茅台", headers=_auth(token))
    assert resp.status_code == 200  # 绝不 500
    d = resp.get_json()["data"]
    assert d["available"] is False
    assert "news source down" in d["reason"]
    assert d["items"] == [] and d["count"] == 0


# ── 6. 新闻参数校验 ────────────────────────────────────────────────────
@pytest.mark.parametrize("url", [
    "/api/v2/read/news",
    "/api/v2/read/news?keyword=",
    "/api/v2/read/news?keyword=" + "长" * 31,
])
def test_news_invalid_keyword(client, token, url):
    resp = client.get(url, headers=_auth(token))
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"


@pytest.mark.parametrize("bad", ["0", "7", "abc", "100", "-1"])
def test_news_invalid_limit(client, token, bad):
    resp = client.get(f"/api/v2/read/news?keyword=茅台&limit={bad}", headers=_auth(token))
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"


# ── 7. 未登录 -> 401 ───────────────────────────────────────────────────
@pytest.mark.parametrize("ep", [
    "/api/v2/read/morning-watchlist",
    "/api/v2/read/news?keyword=茅台",
])
def test_morning_endpoints_require_token(client, ep):
    resp = client.get(ep)
    assert resp.status_code == 401
