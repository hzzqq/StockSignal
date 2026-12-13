# -*- coding: utf-8 -*-  # noqa: UP009
"""backend/tests/test_daily_picker_backtest.py — 30 页每日选股批量回测端点守卫。

覆盖 GET /api/v2/read/backtest-daily-picker：
  1. 正常结果：summary / latest_picks / prev_picks / returns / picks / date；
  2. dual_trend 策略透传到 Backtester；
  3. 空 returns → available=false + reason（不编造）；
  4. 执行异常 → 200 降级；
  5. 非法 strategy / top_k → 400；
  6. 未登录 → 401。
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
import modules.backtest as bt_mod  # noqa: E402
import modules.cache_utils as cache_utils  # noqa: E402
import backend.api.read_routes as rr  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('dpdb') / 'a.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="dpuser", role="user")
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
        u = User.query.filter_by(username="dpuser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture(autouse=True)
def _isolated_read_cache():
    """进程内 TTL 缓存跨用例共享，前后各清一次，避免缓存键串味导致假绿/假红。"""
    cache_utils.clear_cache()
    yield
    cache_utils.clear_cache()



PICKS = pd.DataFrame([
    {"date": pd.Timestamp("2026-03-01"), "code": "600000", "name": "浦发银行", "score": 80,
     "buy_price": 10.0, "sell_price": 10.5, "hold_return_pct": 5.0, "rsi2": 20, "rsi14": 50,
     "reasons": "趋势"},
    {"date": pd.Timestamp("2026-03-02"), "code": "600519", "name": "贵州茅台", "score": 90,
     "buy_price": 1500.0, "sell_price": 1510.0, "hold_return_pct": 0.67, "rsi2": 30, "rsi14": 60,
     "reasons": "GMMA"},
])
RETURNS = pd.DataFrame([
    {"date": pd.Timestamp("2026-03-01"), "cumulative_return_pct": 1.0, "avg_return_pct": 1.0},
    {"date": pd.Timestamp("2026-03-02"), "cumulative_return_pct": 2.5, "avg_return_pct": 1.5},
])


class _FakeRes:
    def __init__(self, empty_returns=False):
        self.picks_df = PICKS.copy()
        self.returns_df = pd.DataFrame(columns=RETURNS.columns) if empty_returns else RETURNS.copy()

    def summary(self):
        return {
            "total_days": 2, "avg_daily_return_pct": 1.25, "total_return_pct": 2.5,
            "win_day_pct": 100.0, "total_picks": 2, "win_pick_pct": 100.0,
        }

    def latest_picks(self, n=10):
        return self.picks_df[self.picks_df["code"] == "600519"]

    def prev_picks(self, n=10):
        return self.picks_df[self.picks_df["code"] == "600000"]


def _install(monkeypatch, empty_returns=False, error=None):
    seen = {}

    class _FakeBT:
        def daily_picker_backtest(self, **kw):
            seen.update(kw)
            if error:
                raise error
            return _FakeRes(empty_returns=empty_returns)

    monkeypatch.setattr(bt_mod, "Backtester", _FakeBT)
    return seen


def test_daily_picker_ok(client, token, monkeypatch):
    seen = _install(monkeypatch)
    resp = client.get(
        "/api/v2/read/backtest-daily-picker?start=2026-03-01&end=2026-03-02"
        "&stock_pool_size=100&top_k=5&hold_days=1&strategy=dual_trend",
        headers=_auth(token),
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    obj = resp.get_json()
    assert obj["status"] == "ok"
    d = obj["data"]
    assert d["available"] is True
    assert d["summary"]["total_return_pct"] == 2.5
    assert d["date"] == "2026-03-02"
    assert d["returns"][0]["date"] == "2026-03-01"
    assert d["latest_picks"][0]["code"] == "600519"
    assert d["prev_picks"][0]["code"] == "600000"
    assert len(d["picks"]) == 2
    assert seen["strategy"] == "dual_trend"
    assert seen["stock_pool_size"] == 100


def test_daily_picker_empty_returns_degrades(client, token, monkeypatch):
    _install(monkeypatch, empty_returns=True)
    resp = client.get("/api/v2/read/backtest-daily-picker", headers=_auth(token))
    assert resp.status_code == 200
    d = resp.get_json()["data"]
    assert d["available"] is False
    assert "未产生有效数据" in d["reason"]
    assert d["returns"] == [] and d["picks"] == []


def test_daily_picker_exception_degrades(client, token, monkeypatch):
    _install(monkeypatch, error=RuntimeError("picker exploded"))
    resp = client.get("/api/v2/read/backtest-daily-picker", headers=_auth(token))
    assert resp.status_code == 200
    d = resp.get_json()["data"]
    assert d["available"] is False
    # run_with_timeout 内部捕获异常并返回 None；端点如实提示「执行失败或超时」，不伪造结果
    assert "执行失败或超时" in d["reason"]


@pytest.mark.parametrize("qs", ["strategy=unknown", "top_k=0", "top_k=99", "stock_pool_size=abc"])
def test_daily_picker_invalid_params_400(client, token, monkeypatch, qs):
    _install(monkeypatch)
    resp = client.get(f"/api/v2/read/backtest-daily-picker?{qs}", headers=_auth(token))
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"


def test_daily_picker_requires_token(client):
    resp = client.get("/api/v2/read/backtest-daily-picker")
    assert resp.status_code == 401


# ── T-1302：结果缓存 / 失败不缓存 ──────────────────────────────────────────

_FAKE_PAYLOAD_RETURNS = [{"date": "2026-03-02", "cumulative_return_pct": 1.0,
                          "avg_return_pct": 1.0}]


def _fake_payload(params):
    return {
        "available": True, "reason": None, "params": params,
        "summary": {"total_picks": 0}, "latest_picks": [], "prev_picks": [],
        "returns": list(_FAKE_PAYLOAD_RETURNS), "picks": [], "date": "2026-03-02",
        "note": "fake",
    }


def test_daily_picker_result_cached_by_params(client, token, monkeypatch):
    """同参数第二次请求命中缓存（秒开）；参数变化必须走独立缓存键重算。"""
    calls = []

    def _build(params):
        calls.append(params)
        return _fake_payload(params)

    monkeypatch.setattr(rr, "_build_daily_picker_payload", _build)
    qs = "start=2026-03-01&end=2026-03-02&stock_pool_size=100&top_k=5"
    for _ in range(2):
        resp = client.get(f"/api/v2/read/backtest-daily-picker?{qs}", headers=_auth(token))
        assert resp.status_code == 200
        assert resp.get_json()["data"]["available"] is True
    assert len(calls) == 1, "同参数重复请求应命中缓存，不得重算"

    client.get(
        "/api/v2/read/backtest-daily-picker?start=2026-03-01&end=2026-03-02"
        "&stock_pool_size=100&top_k=9",
        headers=_auth(token),
    )
    assert len(calls) == 2, "参数变化必须走独立缓存键"


def test_daily_picker_failure_not_cached(client, token, monkeypatch):
    """失败不写缓存：每次都诚实重算，并把原因透给前端（不编造结果）。"""
    calls = []

    def _boom(params):
        calls.append(params)
        raise rr._PickerUnavailable("网络限流 boom")

    monkeypatch.setattr(rr, "_build_daily_picker_payload", _boom)
    for _ in range(2):
        resp = client.get(
            "/api/v2/read/backtest-daily-picker?start=2026-04-01&end=2026-04-02",
            headers=_auth(token),
        )
        assert resp.status_code == 200
        d = resp.get_json()["data"]
        assert d["available"] is False
        assert "boom" in d["reason"]
        assert d["returns"] == [] and d["picks"] == []
    assert len(calls) == 2, "失败结果不得进缓存"
