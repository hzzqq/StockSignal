"""自然语言选股「方案保存/清空」端点验收测试（A4-T3）。

覆盖 GET/POST/DELETE /api/v2/nl-screen/presets 三个端点：
  * 真 Flask test_client + 独立文件型 SQLite（DATABASE_URL=sqlite:///E:/tmp/ss_a4/t3.db）
    + 真 JWT 鉴权；无 pytest.skip、无仅断言 200 的空测试。
  * 全程 monkeypatch `nl_execute_routes.nl_screen.<fn>`，**绝不读写真实
    data/nl_presets.json**；对 save/clear 的 False / 0 / -1 / 异常均验证诚实语义。
  * 诚实红线：三个端点 data 均显式带 global=True 与 note="全局共享，非账号隔离"，
    绝不谎称按用户隔离；缺数绝不补 0 冒充真实方案数。
  * AST 守卫：仅检查末尾追加块（原文件既有代码不改、不在写集内），
    禁止 import streamlit / modules.session / modules.page_utils 与静默吞异常。
"""
from __future__ import annotations

import ast
import logging
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

TEST_DB_URL = "sqlite:///E:/tmp/ss_a4/t3.db"
os.makedirs("E:/tmp/ss_a4", exist_ok=True)
os.environ["DATABASE_URL"] = TEST_DB_URL

import pytest  # noqa: E402

import backend.api.nl_execute_routes as ner  # noqa: E402
from backend.app import create_app  # noqa: E402
from backend.config import Config  # noqa: E402
from backend.extensions import db  # noqa: E402
from backend.models import User  # noqa: E402

URL = "/api/v2/nl-screen/presets"
GLOBAL_NOTE = "全局共享，非账号隔离"
ROUTE_FILE = os.path.join(BACKEND_DIR, "api", "nl_execute_routes.py")
# T3 之前的原文件行数（只追加，不重构既有端点）；AST 守卫只检追加块
BASELINE_LINES = 412
FORBIDDEN_ROOTS = ("streamlit", "modules.session", "modules.page_utils")
NEW_ENDPOINTS = ("nl_screen_presets_list", "nl_screen_presets_save", "nl_screen_presets_clear")


@pytest.fixture(scope="module")
def app():
    class _TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = TEST_DB_URL
        RATE_LIMIT_ENABLED = False
        TESTING = True
        JWT_EXPIRES_SECONDS = 3600

    application = create_app(_TestConfig)
    assert "nl_execute" in application.blueprints
    with application.app_context():
        db.create_all()
        if User.query.filter_by(username="demo").first() is None:
            u = User(username="demo", role="user")
            u.set_password("Pass@123")
            db.session.add(u)
            db.session.commit()
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth(client):
    r = client.post("/api/auth/login", json={"username": "demo", "password": "Pass@123"})
    assert r.status_code == 200, f"登录失败: {r.status_code} {r.text[:300]}"
    token = r.get_json()["data"]["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def _isolate_presets_file(monkeypatch, tmp_path):
    """三重保险：即使漏 patch 也不碰真实 data/nl_presets.json。"""
    monkeypatch.setenv("SS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(ner.nl_screen, "load_query_presets", lambda limit=20: [])
    monkeypatch.setattr(ner.nl_screen, "save_query_preset", lambda query: True)
    monkeypatch.setattr(ner.nl_screen, "clear_query_presets", lambda: 0)


def _assert_global_honesty(data: dict):
    assert data["global"] is True
    assert data["note"] == GLOBAL_NOTE


# ── 鉴权 ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("method", ["get", "post", "delete"])
def test_no_token_401(client, method):
    r = getattr(client, method)(URL)
    assert r.status_code == 401
    assert r.get_json()["status"] == "error"


# ── GET ───────────────────────────────────────────────────────────
def test_get_empty_honest(client, auth):
    r = client.get(URL, headers=auth)
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["data"] == {"presets": [], "count": 0, "global": True, "note": GLOBAL_NOTE}


def test_get_default_limit_20(client, auth, monkeypatch):
    seen = {}

    def _load(limit=20):
        seen["limit"] = limit
        return []

    monkeypatch.setattr(ner.nl_screen, "load_query_presets", _load)
    assert client.get(URL, headers=auth).status_code == 200
    assert seen["limit"] == 20


@pytest.mark.parametrize("limit", [1, 20, 100])
def test_get_limit_valid_boundaries(client, auth, monkeypatch, limit):
    seen = {}

    def _load(limit=20):
        seen["limit"] = limit
        return []

    monkeypatch.setattr(ner.nl_screen, "load_query_presets", _load)
    r = client.get(f"{URL}?limit={limit}", headers=auth)
    assert r.status_code == 200
    assert seen["limit"] == limit


@pytest.mark.parametrize("raw", ["", "abc", "0", "-1", "101", "1.5", "999999"])
def test_get_limit_invalid_422(client, auth, raw):
    r = client.get(f"{URL}?limit={raw}", headers=auth)
    assert r.status_code == 422
    assert r.get_json()["code"] == "validation_error"


def test_get_presets_with_global_note(client, auth, monkeypatch):
    fixture = [{"query": "市盈率小于20", "ts": "2026-12-22 10:00:00"},
               {"query": "白酒且ROE大于15", "ts": "2026-12-21 09:00:00"}]
    monkeypatch.setattr(ner.nl_screen, "load_query_presets", lambda limit=20: fixture[:limit])
    r = client.get(URL + "?limit=1", headers=auth)
    assert r.status_code == 200
    data = r.get_json()["data"]
    _assert_global_honesty(data)
    assert data["presets"] == fixture[:1]
    assert data["count"] == 1


def test_get_load_exception_honest_empty(client, auth, monkeypatch, caplog):
    def _boom(limit=20):
        raise RuntimeError("file corrupted (simulated)")

    monkeypatch.setattr(ner.nl_screen, "load_query_presets", _boom)
    with caplog.at_level(logging.WARNING, logger=ner.__name__):
        r = client.get(URL, headers=auth)
    assert r.status_code == 200
    data = r.get_json()["data"]
    assert data["presets"] == [] and data["count"] == 0
    _assert_global_honesty(data)
    assert any("读取选股方案失败" in rec.message for rec in caplog.records)


# ── POST ──────────────────────────────────────────────────────────
def test_post_valid_stripped_query(client, auth, monkeypatch):
    seen = {}

    def _save(query):
        seen["query"] = query
        return True

    monkeypatch.setattr(ner.nl_screen, "save_query_preset", _save)
    r = client.post(URL, json={"query": "  市盈率小于20  "}, headers=auth)
    assert r.status_code == 200
    data = r.get_json()["data"]
    assert seen["query"] == "市盈率小于20"
    assert data["saved"] is True
    assert data["query"] == "市盈率小于20"
    _assert_global_honesty(data)


@pytest.mark.parametrize("body", [{}, {"query": ""}, {"query": "   "}, {"query": 123}, {"query": None}])
def test_post_empty_or_invalid_query_422(client, auth, body):
    r = client.post(URL, json=body, headers=auth)
    assert r.status_code == 422
    assert r.get_json()["code"] == "validation_error"


def test_post_non_object_json_422(client, auth):
    r = client.post(URL, json=[1, 2], headers=auth)
    assert r.status_code == 422
    assert r.get_json()["code"] == "validation_error"


def test_post_query_len_boundary(client, auth, monkeypatch):
    """200 字合法；201 字 422（与 _MAX_QUERY_LEN 同口径）。"""
    seen = {}

    def _save(query):
        seen["query"] = query
        return True

    monkeypatch.setattr(ner.nl_screen, "save_query_preset", _save)
    ok_r = client.post(URL, json={"query": "股" * 200}, headers=auth)
    assert ok_r.status_code == 200 and ok_r.get_json()["data"]["saved"] is True
    assert seen["query"] == "股" * 200
    bad_r = client.post(URL, json={"query": "股" * 201}, headers=auth)
    assert bad_r.status_code == 422 and bad_r.get_json()["code"] == "validation_error"


def test_post_save_false_honest(client, auth, monkeypatch):
    monkeypatch.setattr(ner.nl_screen, "save_query_preset", lambda query: False)
    r = client.post(URL, json={"query": "市盈率小于20"}, headers=auth)
    assert r.status_code == 200
    body = r.get_json()
    data = body["data"]
    assert data["saved"] is False
    assert data["query"] == "市盈率小于20"
    _assert_global_honesty(data)
    assert "失败" in body["message"]


def test_post_save_exception_honest_false(client, auth, monkeypatch, caplog):
    def _boom(query):
        raise PermissionError("disk full (simulated)")

    monkeypatch.setattr(ner.nl_screen, "save_query_preset", _boom)
    with caplog.at_level(logging.WARNING, logger=ner.__name__):
        r = client.post(URL, json={"query": "市盈率小于20"}, headers=auth)
    assert r.status_code == 200
    body = r.get_json()
    assert body["data"]["saved"] is False
    assert "失败" in body["message"]
    _assert_global_honesty(body["data"])
    assert any("保存选股方案失败" in rec.message for rec in caplog.records)


# ── DELETE ────────────────────────────────────────────────────────
@pytest.mark.parametrize("cleared", [0, 3, -1])
def test_delete_real_cleared_count_and_global_note(client, auth, monkeypatch, cleared):
    monkeypatch.setattr(ner.nl_screen, "clear_query_presets", lambda: cleared)
    r = client.delete(URL, headers=auth)
    assert r.status_code == 200
    body = r.get_json()
    data = body["data"]
    assert data["cleared"] == cleared
    _assert_global_honesty(data)
    assert ("失败" in body["message"]) is (cleared == -1)


def test_delete_exception_honest_minus_one(client, auth, monkeypatch, caplog):
    def _boom():
        raise OSError("remove failed (simulated)")

    monkeypatch.setattr(ner.nl_screen, "clear_query_presets", _boom)
    with caplog.at_level(logging.WARNING, logger=ner.__name__):
        r = client.delete(URL, headers=auth)
    assert r.status_code == 200
    body = r.get_json()
    assert body["data"]["cleared"] == -1
    assert "失败" in body["message"]
    _assert_global_honesty(body["data"])
    assert any("清空选股方案失败" in rec.message for rec in caplog.records)


# ── 契约 / AST 守卫 ───────────────────────────────────────────────
def test_blueprint_contract_same_bp(app):
    bp_rules = {r.rule for r in app.url_map.iter_rules() if r.endpoint.startswith("nl_execute.")}
    assert "/api/v2/nl-screen/presets" in bp_rules
    for name in NEW_ENDPOINTS:
        assert f"nl_execute.{name}" in app.view_functions


def test_ast_no_forbidden_imports_in_appended_block():
    """末尾追加块禁止 import streamlit / modules.session / modules.page_utils。"""
    src = open(ROUTE_FILE, encoding="utf-8").read()
    tree = ast.parse(src)
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and node.lineno > BASELINE_LINES:
            imports.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.lineno > BASELINE_LINES and node.module:
            imports.append(node.module)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in NEW_ENDPOINTS:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Import):
                    imports.extend(a.name for a in sub.names)
                elif isinstance(sub, ast.ImportFrom) and sub.module:
                    imports.append(sub.module)
    assert imports, "AST 扫描面为空，守卫失效"
    bad = [m for m in imports if any(m == root or m.startswith(root + ".") for root in FORBIDDEN_ROOTS)]
    assert not bad, f"追加块禁止依赖 {FORBIDDEN_ROOTS}: {bad}"


def test_ast_no_silent_swallow_in_appended_block():
    """宽泛 except（Exception/BaseException/裸 except）必须有 logger 留痕或 ui_audit_exempt 标注。"""
    src = open(ROUTE_FILE, encoding="utf-8").read()
    tree = ast.parse(src)
    handlers = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in NEW_ENDPOINTS:
            handlers.extend(h for h in ast.walk(node) if isinstance(h, ast.ExceptHandler))
        elif isinstance(node, ast.ExceptHandler) and node.lineno > BASELINE_LINES:
            handlers.append(node)
    broad = []
    for h in handlers:
        t = h.type
        is_broad = (t is None
                    or (isinstance(t, ast.Name) and t.id in ("Exception", "BaseException"))
                    or (isinstance(t, ast.Attribute) and t.attr in ("Exception", "BaseException")))
        if is_broad:
            broad.append(h)
    assert broad, "未扫到宽泛 except 分支，守卫空集恒真"
    for h in broad:
        body_src = ast.get_source_segment(src, h) or ""
        assert ("logger." in body_src or "ui_audit_exempt" in body_src), (
            f"L{h.lineno} 宽泛静默 except 无留痕/豁免标注: {body_src[:120]}"
        )
