"""backend/tests/test_voice_events_endpoints.py — 87 语音事件端点守卫。

覆盖：
  GET    /api/v2/read/voice-events?limit=
  POST   /api/v2/read/voice-events（multipart 上传 → ASR → 标注 → 落盘）
  DELETE /api/v2/read/voice-events
  POST   /api/v2/read/voice-events/to-events

红线：转写失败绝不落盘；空文本/非法 ticker 422；清空失败如实 500；未登录 401。
"""
from __future__ import annotations

import io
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
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('vedb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="veuser", role="user")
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
        u = User.query.filter_by(username="veuser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_list_and_limit_validation(client, token, monkeypatch):
    import modules.voice_event as ve

    seen = {}

    def _load(limit=20, username=None):
        seen["limit"] = limit
        seen["username"] = username
        return [{"ts": "2026-03-01 10:00:00", "text": "某公司中标"}]

    monkeypatch.setattr(ve, "load_voice_events", _load)
    resp = client.get("/api/v2/read/voice-events?limit=5", headers=_auth(token))
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["count"] == 1
    assert seen["limit"] == 5
    assert seen["username"] == "veuser"

    assert client.get("/api/v2/read/voice-events?limit=0", headers=_auth(token)).status_code == 400
    assert client.get("/api/v2/read/voice-events?limit=x", headers=_auth(token)).status_code == 400


@pytest.fixture()
def fake_voice(monkeypatch):
    import modules.voice_event as ve

    calls = {"saved": 0}

    monkeypatch.setattr(
        ve, "transcribe_audio_result",
        lambda b, filename="audio.webm", model="whisper-1": {
            "ok": True, "text": "某公司突发中标大单，利好", "status": "ok", "message": "转写成功",
        },
    )
    monkeypatch.setattr(
        ve, "build_voice_event_card",
        lambda text: {
            "text": text,
            "factors": {"available": True, "text": text, "hard_logic": {"status": "ok", "hard_logic": "硬逻辑", "evidence": ["中标"]}},
            "urgency": {"level": "urgent", "keywords": ["突发"], "label": "已发生/突发"},
            "sentiment": {"lean": "positive", "keywords": ["中标"], "label": "利好"},
        },
    )

    def _save(entry, username=None):
        calls["saved"] += 1
        calls["entry"] = entry
        calls["username"] = username
        return True

    monkeypatch.setattr(ve, "save_voice_event", _save)
    return calls


def test_upload_success_persists_annotated_entry(client, token, fake_voice):
    resp = client.post(
        "/api/v2/read/voice-events",
        data={"file": (io.BytesIO(b"fake-audio"), "note.webm")},
        headers=_auth(token),
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    data = resp.get_json()["data"]
    assert data["ok"] is True
    assert data["saved"] is True
    assert data["text"] == "某公司突发中标大单，利好"
    assert data["entry"]["event"] == "硬逻辑"
    assert data["entry"]["urgency"] == "已发生/突发"
    assert data["entry"]["sentiment"] == "利好"
    assert fake_voice["saved"] == 1
    assert fake_voice["username"] == "veuser"


def test_upload_failure_never_persists(client, token, monkeypatch):
    import modules.voice_event as ve

    saved = {"n": 0}
    monkeypatch.setattr(
        ve, "transcribe_audio_result",
        lambda b, filename="audio.webm", model="whisper-1": {
            "ok": False, "text": None, "status": "no_key", "message": "未配置 STARFIELD_LLM_API_KEY",
        },
    )
    monkeypatch.setattr(ve, "save_voice_event", lambda *a, **k: saved.__setitem__("n", saved["n"] + 1))

    resp = client.post(
        "/api/v2/read/voice-events",
        data={"file": (io.BytesIO(b"x"), "a.webm")},
        headers=_auth(token),
    )
    data = resp.get_json()["data"]
    assert data["ok"] is False
    assert data["saved"] is False
    assert "STARFIELD_LLM_API_KEY" in data["message"]
    assert saved["n"] == 0

    missing = client.post("/api/v2/read/voice-events", data={}, headers=_auth(token))
    assert missing.status_code == 422


def test_clear_returns_real_count_or_500(client, token, monkeypatch):
    import modules.voice_event as ve

    monkeypatch.setattr(ve, "clear_voice_events", lambda username=None: 3)
    resp = client.delete("/api/v2/read/voice-events", headers=_auth(token))
    assert resp.get_json()["data"]["cleared"] == 3

    monkeypatch.setattr(ve, "clear_voice_events", lambda username=None: -1)
    bad = client.delete("/api/v2/read/voice-events", headers=_auth(token))
    assert bad.status_code == 500


def test_to_events_validates_and_delegates(client, token, monkeypatch):
    import modules.voice_event as ve

    seen = {}

    def _save(entry):
        seen.update(entry)
        return {"ok": True, "message": "已写入事件追踪主表"}

    monkeypatch.setattr(ve, "save_voice_event_to_db", _save)
    resp = client.post("/api/v2/read/voice-events/to-events", json={
        "text": "某公司中标", "ticker": "601088", "ts": "2026-03-01 10:00:00",
        "sentiment_lean": "positive",
    }, headers=_auth(token))
    assert resp.status_code == 200
    assert resp.get_json()["data"]["ok"] is True
    assert seen["ticker"] == "601088"
    assert seen["text"] == "某公司中标"

    assert client.post("/api/v2/read/voice-events/to-events", json={"text": ""},
                       headers=_auth(token)).status_code == 422
    assert client.post("/api/v2/read/voice-events/to-events",
                       json={"text": "x", "ticker": "abc"}, headers=_auth(token)).status_code == 422


def test_requires_auth(client):
    assert client.get("/api/v2/read/voice-events").status_code == 401
    assert client.post("/api/v2/read/voice-events").status_code == 401
    assert client.delete("/api/v2/read/voice-events").status_code == 401
