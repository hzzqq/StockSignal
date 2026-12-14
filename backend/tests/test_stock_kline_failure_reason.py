# -*- coding: utf-8 -*-  # noqa: UP009
"""T-1312 守卫：K 线取数失败必须能说清「为什么」，不得洗成「暂无数据」。

缺陷链（2026-12-14 实证）：
  ``get_daily`` 四源全失败抛 RuntimeError（含「源停更 / 限流」等真实原因）
  → ``_w4b_kline`` 吞异常返回 None
  → 端点 rows=[] + 固定 note「逐字段独立取数…缺失为 null 且不补 0」
  → 前端只显示「暂无 K 线数据」，用户分不清 代码错 / 源停更 / 限流 / 网络故障。
北交所更糟：该市场根本没有可用源，却仍给「建议用 600519 验证网络」的死循环建议。

本守卫锁死三件事：
  1. 取数抛异常 → error=fetch_failed 且 note 带出真实原因（不吞）；
  2. 北交所（已登记 no_source 的市场）→ error=source_unavailable 且 note 优先给市场结论；
  3. 正常返回 → error=null、note 保持原通用口径（不误伤主路径）。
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
from backend.models import User  # noqa: E402
from backend.auth.service import issue_token  # noqa: E402
import backend.api.read_routes as rr  # noqa: E402
import backend.api.market_routes as mm  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = (
            f"sqlite:///{tmp_path_factory.mktemp('db') / 'a.db'}"
        )

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="k1312user", role="user")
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
        u = User.query.filter_by(username="k1312user").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


class _BoomFetcher:
    """get_kline 抛异常：模拟四源全挂（fetcher 真实抛 RuntimeError）。"""

    def get_kline(self, *a, **k):
        raise RuntimeError("新浪: 源停更（该标的最近数据 2025-04-30），非网络故障")


class _EmptyFetcher:
    """get_kline 返回空表：模拟源正常响应但窗口内无数据。"""

    def get_kline(self, *a, **k):
        return None


class _OkFetcher:
    def get_kline(self, *a, **k):
        return pd.DataFrame([
            {"date": "2026-12-10", "open": 1.0, "high": 2.0,
             "low": 0.5, "close": 1.5, "volume": 100},
        ])


def _kline(client, token, code, **qs):
    from urllib.parse import urlencode
    url = "/api/v2/read/stock-kline?" + urlencode({"code": code, "period": "daily", **qs})
    r = client.get(url, headers=_auth(token))
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == "ok", body
    return body["data"]


def test_fetch_error_exposes_real_reason(client, token, monkeypatch):
    """沪深标的取数抛异常 → 必须带出真实原因，不能只报「暂无数据」。"""
    monkeypatch.setattr(mm, "get_fetcher", lambda: _BoomFetcher())
    d = _kline(client, token, "600519")

    assert d["rows"] == [] and d["date"] is None
    assert d["error"] == "fetch_failed", f"失败必须与「无数据」区分，实测 {d['error']!r}"
    assert "K 线取数失败" in d["note"], d["note"]
    assert "源停更" in d["note"], f"真实原因被吞，实测 note={d['note']!r}"


def test_empty_source_reports_not_network(client, token, monkeypatch):
    """源返回空表（无异常）→ 归为 empty，并明确说「非网络故障」。"""
    monkeypatch.setattr(mm, "get_fetcher", lambda: _EmptyFetcher())
    d = _kline(client, token, "600519")

    assert d["rows"] == []
    assert d["error"] == "empty", d["error"]
    assert "非网络故障" in d["note"], d["note"]


def test_bj_market_note_wins_without_misleading_advice(client, token, monkeypatch):
    """北交所（已登记无可用源）→ 市场结论优先，且不得再给「用 600519 验证网络」。"""
    monkeypatch.setattr(mm, "get_fetcher", lambda: _BoomFetcher())
    d = _kline(client, token, "830799")

    assert d["rows"] == []
    assert d["error"] == "source_unavailable", d["error"]
    assert "北交所" in d["note"], d["note"]
    assert "2025-04-30" in d["note"], "市场结论必须带实测证据日"
    assert "600519" not in d["note"], "北交所无源与网络无关，不得再建议换股市标的验证"


def test_success_keeps_generic_note(client, token, monkeypatch):
    """正常取到数据 → error=null、note 保持通用口径（不误伤主路径）。"""
    monkeypatch.setattr(mm, "get_fetcher", lambda: _OkFetcher())
    d = _kline(client, token, "600519")

    assert len(d["rows"]) == 1 and d["date"] == "2026-12-10"
    assert d["error"] is None
    assert d["note"] == rr._W4B_NOTE


def test_failure_record_is_consumed_once(client, token, monkeypatch):
    """失败记录取用后即清：第二次请求不得复用上一次的原因（防陈旧归因）。"""
    monkeypatch.setattr(mm, "get_fetcher", lambda: _OkFetcher())
    rr._w4b_kline_note_failure("600519", "daily", None, None, "fetch_failed", "陈旧原因")
    d = _kline(client, token, "600519")
    assert d["error"] is None and "陈旧原因" not in d["note"], d["note"]
    assert rr._w4b_kline_take_failure("600519", "daily", None, None) is None
