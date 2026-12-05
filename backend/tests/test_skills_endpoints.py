"""backend/tests/test_skills_endpoints.py — 83 分析规则库读写端点守卫。

覆盖：
  GET    /api/v2/read/skills
  GET    /api/v2/read/skills-preview?scope=
  POST   /api/v2/read/skills
  PUT    /api/v2/read/skills/<id>        （仅启停）
  DELETE /api/v2/read/skills/<id>
  POST   /api/v2/read/skills-reset

红线：写操作只落在临时规则库（monkeypatch _default_path），绝不碰真实 data/；
规则内容不被接口改写（PUT 仅 enabled）；非法输入 422；未登录 401。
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


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('skdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="skuser", role="user")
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
        u = User.query.filter_by(username="skuser").first()
        return issue_token(u)


@pytest.fixture(autouse=True)
def isolate_skills(monkeypatch, tmp_path):
    import modules.ai_skills as ak

    monkeypatch.setattr(ak, "_default_path", lambda: str(tmp_path / "ai_skills.json"))


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def _create(client, token, **over):
    body = {
        "name": "我的复盘口径",
        "desc": "仅示例",
        "instruction": "先看数据日期，再给结论。",
        "scopes": ["review", "decision"],
    }
    body.update(over)
    return client.post("/api/v2/read/skills", json=body, headers=_auth(token))


def test_list_defaults(client, token):
    resp = client.get("/api/v2/read/skills", headers=_auth(token))
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert [s["key"] for s in data["scopes"]] == [
        "review", "premarket", "stock", "report", "decision",
    ]
    # 文件不存在 → 内置默认规则（不静默返回空）
    assert data["count"] == 2
    assert all(s["builtin"] for s in data["skills"])


def test_create_update_delete_cycle(client, token):
    created = _create(client, token)
    assert created.status_code == 200
    skills = created.get_json()["data"]["skills"]
    custom = next(s for s in skills if not s["builtin"])
    sid = custom["id"]
    assert custom["name"] == "我的复盘口径"
    assert custom["enabled"] is True
    assert custom["scopes"] == ["review", "decision"]

    # PUT 仅切换启停，内容保持不变
    toggled = client.put(
        f"/api/v2/read/skills/{sid}", json={"enabled": False}, headers=_auth(token)
    )
    assert toggled.status_code == 200
    row = next(s for s in toggled.get_json()["data"]["skills"] if s["id"] == sid)
    assert row["enabled"] is False
    assert row["instruction"] == "先看数据日期，再给结论。"

    # 预览：禁用后该场景不注入自定义规则
    prev = client.get("/api/v2/read/skills-preview?scope=review", headers=_auth(token))
    assert prev.status_code == 200
    data = prev.get_json()["data"]
    assert "我的复盘口径" not in data["prompt"]
    assert data["count"] >= 1  # 内置规则仍启用

    deleted = client.delete(f"/api/v2/read/skills/{sid}", headers=_auth(token))
    assert deleted.status_code == 200
    assert all(s["id"] != sid for s in deleted.get_json()["data"]["skills"])


def test_preview_uses_compose_prompt(client, token):
    resp = client.get("/api/v2/read/skills-preview?scope=review", headers=_auth(token))
    data = resp.get_json()["data"]
    assert data["count"] == 2
    assert "诚实口径" in data["prompt"]
    assert data["prompt"].startswith("# 分析规则")

    bad = client.get("/api/v2/read/skills-preview?scope=nope", headers=_auth(token))
    assert bad.status_code == 422


def test_reset_restores_defaults(client, token):
    _create(client, token)
    resp = client.post("/api/v2/read/skills-reset", headers=_auth(token))
    assert resp.status_code == 200
    skills = resp.get_json()["data"]["skills"]
    assert len(skills) == 2
    assert {s["id"] for s in skills} == {"builtin-honest", "builtin-emotion"}


def test_validation_and_not_found(client, token):
    assert _create(client, token, name="").status_code == 422
    assert _create(client, token, instruction="   ").status_code == 422
    assert _create(client, token, scopes=[]).status_code == 422
    assert _create(client, token, scopes=["bogus"]).status_code == 422
    assert _create(client, token, desc="x" * 201).status_code == 422

    # 超长/非法 id 命中路由后由 id 白名单拦下 → 422
    bad_id = client.put("/api/v2/read/skills/" + "a" * 81, json={"enabled": True},
                        headers=_auth(token))
    assert bad_id.status_code == 422
    # 含路径分隔符的 id 在 Flask 路由层就匹配不到（单段 <sid>），如实 404
    slash_id = client.put("/api/v2/read/skills/..%2Fetc", json={"enabled": True},
                          headers=_auth(token))
    assert slash_id.status_code == 404
    not_bool = client.put("/api/v2/read/skills/builtin-honest", json={"enabled": "yes"},
                          headers=_auth(token))
    assert not_bool.status_code == 422
    missing = client.put("/api/v2/read/skills/no-such-id", json={"enabled": True},
                         headers=_auth(token))
    assert missing.status_code == 404
    missing_del = client.delete("/api/v2/read/skills/no-such-id", headers=_auth(token))
    assert missing_del.status_code == 404


def test_requires_auth(client):
    assert client.get("/api/v2/read/skills").status_code == 401
    assert client.post("/api/v2/read/skills", json={}).status_code == 401
    assert client.delete("/api/v2/read/skills/builtin-honest").status_code == 401
