"""backend/tests/test_client_log_routes.py
--------------------------------------------
前端异常上报端点 POST /api/client-log 的契约测试。

覆盖：
  1. 正常上报落 JSONL，字段齐全且带 IP；
  2. 非 JSON / 缺 message → 400 invalid_argument，且不落文件；
  3. 超长 message/stack 截断到上限（防磁盘被单条撑爆）；
  4. 非白名单字段（token/cookie）绝不写入；
  5. message 里的换行被 JSON 转义，不会造成日志注入（一行一条）；
  6. 同一 IP 超过 30 条/60s → 429 rate_limited。
"""
from __future__ import annotations

import json
import os
import sys

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from backend.api import client_log_routes  # noqa: E402
from backend.app import create_app  # noqa: E402
from backend.config import Config  # noqa: E402


class _TestConfig(Config):
    TESTING = True
    RATE_LIMIT_ENABLED = False


@pytest.fixture()
def client(tmp_path):
    app = create_app(_TestConfig)
    app.config["CLIENT_LOG_PATH"] = str(tmp_path / "client_errors.jsonl")
    client_log_routes._reset_state_for_test()
    with app.test_client() as c:
        yield c, tmp_path / "client_errors.jsonl"
    client_log_routes._reset_state_for_test()


def _rows(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_report_ok(client):
    c, path = client
    res = c.post(
        "/api/client-log",
        json={"message": "boom", "route": "/x", "userAgent": "ua", "source": "test"},
    )
    assert res.status_code == 200
    assert res.get_json()["status"] == "ok"

    rows = _rows(path)
    assert len(rows) == 1
    assert rows[0]["message"] == "boom"
    assert rows[0]["route"] == "/x"
    assert rows[0]["user_agent"] == "ua"
    assert rows[0]["source"] == "test"
    assert rows[0]["ip"]


def test_reject_non_json(client):
    """非 JSON 媒体类型由 app 全局 before_request 统一拦成 422（与 test_security 同口径）。"""
    c, path = client
    res = c.post("/api/client-log", data="not-json", content_type="text/plain")
    assert res.status_code == 422
    assert res.get_json()["code"] == "validation_error"
    assert not path.exists()


def test_reject_malformed_json_body(client):
    """content-type 是 JSON 但 body 解析失败 → 路由内返回 400。"""
    c, path = client
    res = c.post("/api/client-log", data='{"message":', content_type="application/json")
    assert res.status_code == 400
    assert res.get_json()["code"] == "invalid_argument"
    assert not path.exists()


def test_reject_missing_message(client):
    c, path = client
    res = c.post("/api/client-log", json={"route": "/x"})
    assert res.status_code == 400
    assert res.get_json()["code"] == "invalid_argument"
    assert not path.exists()


def test_truncates_long_fields(client):
    c, path = client
    c.post("/api/client-log", json={"message": "m" * 5000, "stack": "s" * 9000})
    row = _rows(path)[0]
    assert len(row["message"]) == 2000
    assert len(row["stack"]) == 6000


def test_ignores_non_whitelisted_fields(client):
    c, path = client
    c.post(
        "/api/client-log",
        json={"message": "boom", "token": "secret-token", "cookie": "sid=1"},
    )
    raw = path.read_text(encoding="utf-8")
    assert "secret-token" not in raw
    assert "sid=1" not in raw


def test_newline_is_escaped_not_log_injection(client):
    c, path = client
    c.post("/api/client-log", json={"message": "line1\nline2"})
    raw = path.read_text(encoding="utf-8")
    assert len([ln for ln in raw.splitlines() if ln.strip()]) == 1
    assert "line1\\nline2" in raw


def test_rate_limited(client):
    c, _ = client
    headers = {"X-Forwarded-For": "10.0.0.9"}
    last = None
    for _ in range(31):
        last = c.post("/api/client-log", json={"message": "x"}, headers=headers)
    assert last is not None
    assert last.status_code == 429
    assert last.get_json()["code"] == "rate_limited"
