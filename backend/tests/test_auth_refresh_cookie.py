# -*- coding: utf-8 -*-
"""P2-8 守卫：刷新凭证走 HttpOnly Cookie，access token 只走后端响应体。

背景（评审 P2-8）：access/refresh 原先都存 localStorage，任意 XSS 都能把
7 天窗口的续期凭证原样偷走。新契约：

1. login / refresh 通过 Set-Cookie 下发 ss_refresh：HttpOnly + SameSite=Lax，
   Path 收窄到 /api/auth；
2. refresh 只凭 Cookie 即可续期（typ=refresh），Authorization Bearer 与
   body.refresh_token 作为历史通道保留；
3. Cookie 通道必须拒绝非 typ=refresh 的 token（防拿 access token 换新）；
4. typ=refresh 的 token 也不能被当作访问凭证（/api/auth/me 必须 401）；
5. logout 不要求有效 access token，且必须清掉 Cookie。
"""
from __future__ import annotations

import os
import sys
import time

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import jwt as pyjwt                          # noqa: E402
import pytest                                # noqa: E402

from backend.app import create_app           # noqa: E402
from backend.auth.service import issue_refresh_token, issue_token  # noqa: E402
from backend.config import Config            # noqa: E402
from backend.extensions import db            # noqa: E402
from backend.models import User              # noqa: E402

COOKIE = "ss_refresh"


@pytest.fixture
def app(tmp_path):
    class _TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'cookie.db'}"
        RATE_LIMIT_ENABLED = False
        TESTING = True
        JWT_EXPIRES_SECONDS = 3600
        JWT_REFRESH_SECONDS = 604800

    application = create_app(_TestConfig)
    with application.app_context():
        db.create_all()
        u = User(username="alice", role="user")
        u.set_password("Pass@123")
        db.session.add(u)
        db.session.commit()
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def _login(client):
    resp = client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "Pass@123"},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return resp


def _set_cookie_header(resp) -> str:
    return " | ".join(resp.headers.getlist("Set-Cookie"))


def _mint(app, *, typ: str | None = None, iat: int | None = None, exp: int | None = None) -> str:
    now = int(time.time())
    payload = {
        "sub": "alice",
        "uid": 1,
        "role": "user",
        "iat": now if iat is None else iat,
        "exp": now + 3600 if exp is None else exp,
    }
    if typ is not None:
        payload["typ"] = typ
    with app.app_context():
        return pyjwt.encode(payload, app.config["SECRET_KEY"], algorithm="HS256")


class TestLoginSetsCookie:
    def test_login_sets_httponly_lax_cookie(self, client):
        resp = _login(client)
        header = _set_cookie_header(resp)
        assert f"{COOKIE}=" in header, header
        assert "HttpOnly" in header
        assert "SameSite=Lax" in header.replace("same_site", "SameSite").replace("samesite", "SameSite")
        assert "Path=/api/auth" in header
        # Secure 未开（本地 http 调试默认），生产用 STOCKSIGNAL_COOKIE_SECURE=1 打开
        assert "Secure" not in header

    def test_login_body_no_long_lived_refresh_token(self, client):
        """响应体只给 1 小时的 access token；7 天凭证只在 Cookie 里。"""
        data = _login(client).get_json()["data"]
        assert data["token"]
        assert "refresh_token" not in data


class TestRefreshViaCookie:
    def test_refresh_with_cookie_only(self, client):
        _login(client)  # 测试 client 自动保存 Cookie
        resp = client.post("/api/auth/refresh")
        assert resp.status_code == 200, resp.get_data(as_text=True)
        body = resp.get_json()
        assert body["data"]["token"]
        assert body["data"]["user"]["username"] == "alice"
        # 续期成功也要轮换 Cookie
        assert f"{COOKIE}=" in _set_cookie_header(resp)

    def test_refresh_cookie_after_access_expiry_within_window(self, client, app):
        """Cookie 里的刷新凭证 exp 已过、iat 仍在窗口内 → 仍可续期。"""
        now = int(time.time())
        token = _mint(app, typ="refresh", iat=now - 3700, exp=now - 100)
        client.set_cookie(COOKIE, token)
        resp = client.post("/api/auth/refresh")
        assert resp.status_code == 200, resp.get_data(as_text=True)

    def test_cookie_with_access_token_rejected(self, client, app):
        """Cookie 通道必须只认 typ=refresh，拿 access token 换新直接 401。"""
        access = _mint(app)  # 无 typ，等同 access token
        client.set_cookie(COOKIE, access)
        resp = client.post("/api/auth/refresh")
        assert resp.status_code == 401
        assert resp.get_json()["code"] == "invalid_token"

    def test_beyond_window_cookie_rejected(self, client, app):
        now = int(time.time())
        old = _mint(app, typ="refresh", iat=now - 604800 - 3600, exp=now - 604700)
        client.set_cookie(COOKIE, old)
        resp = client.post("/api/auth/refresh")
        assert resp.status_code == 401
        assert resp.get_json()["code"] == "token_expired"

    def test_legacy_bearer_channel_still_works(self, client, app):
        """历史 Authorization 通道不能因 Cookie 改造而断（v1 之外的消费方）。"""
        with app.app_context():
            user = User.query.filter_by(username="alice").first()
            access = issue_token(user)
        resp = client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {access}"})
        assert resp.status_code == 200


class TestRefreshTokenIsNotAccessToken:
    def test_refresh_token_rejected_by_me(self, client, app):
        with app.app_context():
            user = User.query.filter_by(username="alice").first()
            refresh = issue_refresh_token(user)
        resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {refresh}"})
        assert resp.status_code == 401
        assert resp.get_json()["code"] == "invalid_token"


class TestLogout:
    def test_logout_clears_cookie_without_access_token(self, client):
        _login(client)
        resp = client.post("/api/auth/logout")  # 不带 Authorization
        assert resp.status_code == 200
        header = _set_cookie_header(resp)
        assert f"{COOKIE}=" in header, header
        # 删除 Cookie 的标准形态：立即过期
        assert "Expires=Thu, 01 Jan 1970" in header or "Max-Age=0" in header

    def test_after_logout_cookie_no_longer_refreshes(self, client):
        _login(client)
        client.post("/api/auth/logout")
        resp = client.post("/api/auth/refresh")
        assert resp.status_code == 401
