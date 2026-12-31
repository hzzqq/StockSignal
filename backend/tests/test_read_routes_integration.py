"""
backend/tests/test_read_routes_integration.py
-------------------------------------------------
真实后端集成冒烟（补上此前 deferred 的「真数据链路」目检）：

  用真实 Flask app + 真实 JWT 打 read_routes 中「离线可达」端点（读本地真数据，
  不依赖联网），断言：
    1. 统一信封：HTTP 200 + JSON 含 status/code/message/data 四字段；
    2. 对象端点 data 为 dict、列表端点 data 为 list（或缺失时 data=None 仍合法信封）；
    3. 鉴权门：未带 token → 401 且 code=missing_token；
    4. 非法参数：breadth-analytics?window=999 → 400；six-dim?code=BAD → 400。

  为何必要：前端 MSW 夹具只能证明「前端↔夹具」自洽，不能证明真后端真能正确
  吐信封。本测试直接打真后端，是契约漂移守卫（tests/test_read_contract_drift.py）
  的离线对键之外的第二道防线——保证「真后端在真数据/真鉴权/真异常参数下不 500、
  信封合法」。network 类端点（market-sentiment/momentum-breadth/limit-up-review/
  earnings-calendar 等）在 sandbox 无网时会优雅降级为 200 ok，不在此处强校验内容。

设计约束：独立临时 SQLite + _TestConfig 隔离，绝不污染 backend/data/app.db；
不依赖联网，确定性可重复。
"""
from __future__ import annotations

import os
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

from backend.app import create_app  # noqa: E402
from backend.extensions import db  # noqa: E402
from backend.config import Config  # noqa: E402
from backend.models import User  # noqa: E402


# 离线可达端点（读本地真数据，不联网）。value 为期望 data 类型：
# "dict" = 对象端点；"list" = 列表端点。
OFFLINE_ENDPOINTS = {
    "/api/v2/read/daily-snapshot": "dict",
    "/api/v2/read/daily-recommendation": "dict",
    "/api/v2/read/event-pool": "dict",
    "/api/v2/read/prediction-log": "list",
    "/api/v2/read/p1-sync-status": "dict",
    "/api/v2/read/data-refresh-state": "dict",
    "/api/v2/read/backtest-runs": "dict",
    "/api/v2/read/ladder-detail": "list",
    "/api/v2/read/breadth-history": "list",
    "/api/v2/read/webapps": "list",
    "/api/v2/read/snapshot-dates": "list",
    "/api/v2/read/breadth-analytics?window=250": "dict",
    "/api/v2/read/six-dim?code=600519": "dict",
    "/api/v2/read/event-backtest?metric=limit_down_ratio&quantile=0.1&direction=high&horizon=1": "dict",
}


@pytest.fixture
def app():
    class _TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{os.path.join(tempfile.mkdtemp(), 't.db')}"
        RATE_LIMIT_ENABLED = False
        TESTING = True
        JWT_EXPIRES_SECONDS = 3600

    application = create_app(_TestConfig)
    with application.app_context():
        db.create_all()
        for uname, role in (("admin", "admin"), ("demo", "user")):
            if User.query.filter_by(username=uname).first() is None:
                u = User(username=uname, role=role)
                u.set_password("Pass@123")
                db.session.add(u)
        db.session.commit()
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def _token(client, username="demo", password="Pass@123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"login failed: {r.status_code} {r.text[:200]}"
    return r.get_json()["data"]["token"]


def _assert_envelope(j, expect_data_type=None):
    assert isinstance(j, dict), f"响应非 JSON dict: {j}"
    for k in ("status", "code", "message", "data"):
        assert k in j, f"信封缺字段 {k}: {j}"
    d = j["data"]
    if expect_data_type == "dict":
        assert d is None or isinstance(d, dict), f"期望 dict/None，实得 {type(d)}: {j}"
    elif expect_data_type == "list":
        assert d is None or isinstance(d, list), f"期望 list/None，实得 {type(d)}: {j}"


def test_offline_endpoints_serve_valid_envelope(client):
    tok = _token(client)
    hdr = {"Authorization": f"Bearer {tok}"}
    for ep, dt in OFFLINE_ENDPOINTS.items():
        r = client.get(ep, headers=hdr)
        assert r.status_code == 200, f"{ep} 非 200：{r.status_code} {r.text[:200]}"
        _assert_envelope(r.get_json(), dt)


def test_auth_gate_requires_token(client):
    r = client.get("/api/v2/read/daily-snapshot")
    assert r.status_code == 401, r.text[:200]
    assert r.get_json().get("code") == "missing_token", r.text[:200]


def test_invalid_param_rejected_not_500(client):
    tok = _token(client)
    hdr = {"Authorization": f"Bearer {tok}"}
    # window 白名单外 → 400（非 500）
    r1 = client.get("/api/v2/read/breadth-analytics?window=999", headers=hdr)
    assert r1.status_code == 400, f"window 非法应 400，实得 {r1.status_code} {r1.text[:200]}"
    # code 非法格式 → 400（非 500）
    r2 = client.get("/api/v2/read/six-dim?code=BAD", headers=hdr)
    assert r2.status_code == 400, f"code 非法应 400，实得 {r2.status_code} {r2.text[:200]}"
    # T-1357：财报日历的非法参数此前「静默回落」——market 擅自改成沪深京、
    # period 原样透传后被当成「这期没数据」，用户对不上数字还不自知。
    r3 = client.get("/api/v2/read/earnings-calendar?market=北交所", headers=hdr)
    assert r3.status_code == 400, f"market 非法应 400，实得 {r3.status_code} {r3.text[:200]}"
    assert r3.get_json().get("code") == "invalid_param", r3.text[:200]
    r4 = client.get("/api/v2/read/earnings-calendar?period=2026-03-31", headers=hdr)
    assert r4.status_code == 400, f"period 非法应 400，实得 {r4.status_code} {r4.text[:200]}"
    assert r4.get_json().get("code") == "invalid_param", r4.text[:200]
    # T-1358：days 超上限此前被静默截断（5000 悄悄按 1200 算），现在须 400
    r5 = client.get("/api/v2/read/market-sentiment?days=9999", headers=hdr)
    assert r5.status_code == 400, f"days 超上限应 400，实得 {r5.status_code} {r5.text[:200]}"
    assert "1200" in r5.get_json().get("message", ""), r5.text[:200]
    r6 = client.get("/api/v2/read/market-drivers?days=9999", headers=hdr)
    assert r6.status_code == 400, f"days 超上限应 400，实得 {r6.status_code} {r6.text[:200]}"
    assert "365" in r6.get_json().get("message", ""), r6.text[:200]
    # T-1359：自由文本日期/策略参数显式非法时 400，不再静默回落「最近交易日」或演示窗口
    r7 = client.get("/api/v2/read/limit-up-review?date=2026-13-01", headers=hdr)
    assert r7.status_code == 400, f"limit-up date 形状非法应 400，实得 {r7.status_code} {r7.text[:200]}"
    r8 = client.get("/api/v2/read/limit-up-review?date=20261332", headers=hdr)
    assert r8.status_code == 400, f"limit-up date 非真实日期应 400，实得 {r8.status_code} {r8.text[:200]}"
    r9 = client.get("/api/v2/read/backtest?ticker=600519&start=abc", headers=hdr)
    assert r9.status_code == 400, f"backtest start 非法应 400，实得 {r9.status_code} {r9.text[:200]}"
    r10 = client.get("/api/v2/read/backtest?ticker=600519&strategy=magic", headers=hdr)
    assert r10.status_code == 400, f"backtest strategy 非法应 400，实得 {r10.status_code} {r10.text[:200]}"
    # T-1361：多参数端点静默回落收口第二波——显式给错一律 400（非法值在取数前拦截，无网亦安全）。
    # A① backtest-daily-picker：start/end 畸形（abc）→ 400，不再静默换成「近 30 天~今天」
    r11 = client.get("/api/v2/read/backtest-daily-picker?start=abc&end=2026-12-01", headers=hdr)
    assert r11.status_code == 400, f"picker start 畸形应 400，实得 {r11.status_code} {r11.text[:200]}"
    # A① backtest-daily-picker：假日历（2026-02-30 形状合法但不存在）→ 400
    r12 = client.get("/api/v2/read/backtest-daily-picker?start=2026-02-30&end=2026-12-01", headers=hdr)
    assert r12.status_code == 400, f"picker start 假日期应 400，实得 {r12.status_code} {r12.text[:200]}"
    # A① backtest-daily-picker：两个都合法但反序 → 400 明说顺序
    r13 = client.get("/api/v2/read/backtest-daily-picker?start=2026-12-01&end=2026-11-01", headers=hdr)
    assert r13.status_code == 400, f"picker start>end 应 400，实得 {r13.status_code} {r13.text[:200]}"
    # B⑤ backtest：两个都合法但反序 → 400（此前被 Backtester 当「区间取数为空」）
    r14 = client.get("/api/v2/read/backtest?ticker=600519&start=2026-12-01&end=2026-11-01", headers=hdr)
    assert r14.status_code == 400, f"backtest start>end 应 400，实得 {r14.status_code} {r14.text[:200]}"
    # A② watchlist-avg：days 超上限（>365）→ 400，不再静默截断 min(days,365)
    r15 = client.get("/api/v2/read/watchlist-avg?days=500", headers=hdr)
    assert r15.status_code == 400, f"watchlist-avg days>365 应 400，实得 {r15.status_code} {r15.text[:200]}"
    # A③ dragon-tiger：date 畸形（abc）→ 400，不再当「那天没明细」返回 200 空表
    r16 = client.get("/api/v2/read/dragon-tiger?date=abc", headers=hdr)
    assert r16.status_code == 400, f"dragon-tiger date 畸形应 400，实得 {r16.status_code} {r16.text[:200]}"
    # A③ dragon-tiger：date 假日历（20260231）→ 400
    r17 = client.get("/api/v2/read/dragon-tiger?date=20260231", headers=hdr)
    assert r17.status_code == 400, f"dragon-tiger date 假日期应 400，实得 {r17.status_code} {r17.text[:200]}"
    # A④ factor-analysis：显式传了 codes 但一只都不匹配 → 400，不再静默换演示标的
    r18 = client.get("/api/v2/read/factor-analysis?codes=abc", headers=hdr)
    assert r18.status_code == 400, f"factor-analysis codes 全非法应 400，实得 {r18.status_code} {r18.text[:200]}"
    # A④ factor-analysis：days 越界（<20）→ 400，不再静默钳制回落 250
    r19 = client.get("/api/v2/read/factor-analysis?days=5", headers=hdr)
    assert r19.status_code == 400, f"factor-analysis days<20 应 400，实得 {r19.status_code} {r19.text[:200]}"
    # A④ factor-analysis：n_layers 越界（>10）→ 400
    r20 = client.get("/api/v2/read/factor-analysis?n_layers=99", headers=hdr)
    assert r20.status_code == 400, f"factor-analysis n_layers>10 应 400，实得 {r20.status_code} {r20.text[:200]}"
