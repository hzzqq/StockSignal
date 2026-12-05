"""backend/tests/test_quantagent_flow_endpoint.py — 25 页阶段元信息端点守卫。"""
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
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('qadb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="qauser", role="user")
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
        u = User.query.filter_by(username="qauser").first()
        return issue_token(u)


def test_ok_returns_agent_and_debate_flow(client, token):
    from modules.quantagent.progress import AGENT_FLOW, DEBATE_STAGES

    resp = client.get("/api/v2/read/quantagent-flow",
                      headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    # 与 modules.quantagent.progress 单一真理源逐项一致（不写死易漂移的阶段清单）
    assert [a["key"] for a in data["agents"]] == [x[0] for x in AGENT_FLOW]
    assert [d["key"] for d in data["debate"]] == [x[0] for x in DEBATE_STAGES]
    assert all(a["name"] and a["icon"] for a in data["agents"])


def test_requires_auth(client):
    assert client.get("/api/v2/read/quantagent-flow").status_code == 401
