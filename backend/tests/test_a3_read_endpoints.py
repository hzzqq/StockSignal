# -*- coding: utf-8 -*-
"""backend/tests/test_a3_read_endpoints.py —— A3 批次只读端点契约守卫。

覆盖 E3 /health-scan、E4 /industry-pe、E5 /valuation-drill 的鉴权、参数校验、
真值透传、异常诚实降级；以及 E7 stock-profile.concept 字段的 null 诚实语义。
零网络：所有取数函数经 monkeypatch 注入假值。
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

import backend.api.market_routes as market_routes  # noqa: E402
import backend.api.read_routes as rr  # noqa: E402
import modules.health_score as health_score  # noqa: E402
import modules.valuation as valuation  # noqa: E402
from backend.app import create_app  # noqa: E402
from backend.auth.service import issue_token  # noqa: E402
from backend.config import Config  # noqa: E402
from backend.extensions import db  # noqa: E402
from backend.models import User  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path_factory.mktemp('db') / 'a3.db'}"

    application = create_app(_C)
    with application.app_context():
        db.create_all()
        u = User(username="a3user", role="user")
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
        return issue_token(User.query.filter_by(username="a3user").first())


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """所有端点默认注入空 fetcher；具体测试再按需打桩取数函数。"""
    monkeypatch.setattr(market_routes, "get_fetcher", lambda: object())


def _h(token):
    return {"Authorization": f"Bearer {token}"}


# ───────────── 鉴权 / 参数校验 ─────────────
@pytest.mark.parametrize("qs", [
    "/api/v2/read/health-scan?codes=600519",
    "/api/v2/read/industry-pe?industry=白酒",
    "/api/v2/read/valuation-drill?code=600519",
])
def test_endpoints_require_jwt(client, qs):
    assert client.get(qs).status_code == 401


@pytest.mark.parametrize("qs", [
    "/api/v2/read/health-scan",
    "/api/v2/read/health-scan?codes=abc",
    "/api/v2/read/health-scan?codes=600519," + ",".join(["000001"] * 50),
])
def test_health_scan_invalid_codes_400(client, token, qs):
    r = client.get(qs, headers=_h(token))
    assert r.status_code == 400, r.text[:200]
    assert r.get_json()["code"] == "invalid_param"


@pytest.mark.parametrize("qs", [
    "/api/v2/read/industry-pe",
    "/api/v2/read/industry-pe?industry=" + "行" * 41,
])
def test_industry_pe_invalid_400(client, token, qs):
    r = client.get(qs, headers=_h(token))
    assert r.status_code == 400 and r.get_json()["code"] == "invalid_param"


@pytest.mark.parametrize("qs", [
    "/api/v2/read/valuation-drill",
    "/api/v2/read/valuation-drill?code=60051",
])
def test_valuation_drill_invalid_400(client, token, qs):
    r = client.get(qs, headers=_h(token))
    assert r.status_code == 400 and r.get_json()["code"] == "invalid_param"


# ───────────── E3 健康评分 ─────────────
def test_health_scan_true_values_passthrough(client, token, monkeypatch):
    seen = {}

    def _fake(codes, fetcher=None, data=None):
        seen["codes"] = codes
        seen["fetcher"] = fetcher
        return [{"code": codes[0], "composite": 68.0, "priority": "HIGH",
                 "dims": {"技术面": 80.0, "资金面": 60.0, "财务健康": 70.0, "估值": 55.0},
                 "unavailable_dims": [], "complete": True, "error": None}]

    monkeypatch.setattr(health_score, "run_health_scan", _fake)
    r = client.get("/api/v2/read/health-scan?codes=600519,000001", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    j = r.get_json()
    assert j["status"] == "ok" and j["code"] == "ok", j
    d = j["data"]
    assert set(d) == {"items", "count", "note"}, d
    assert seen["codes"] == ["600519", "000001"], seen
    assert seen["fetcher"] is not None, "须把真 fetcher 注入模块"
    assert d["count"] == 1 and d["items"][0]["composite"] == 68.0, d
    assert d["items"][0]["priority"] == "HIGH", d


def test_health_scan_failure_is_honest_not_fabricated(client, token, monkeypatch):
    def _boom(*a, **kw):
        raise RuntimeError("取数全挂")

    monkeypatch.setattr(health_score, "run_health_scan", _boom)
    r = client.get("/api/v2/read/health-scan?codes=600519", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert d["count"] == 1 and len(d["items"]) == 1, d
    item = d["items"][0]
    assert item["composite"] is None and item["priority"] is None, item
    assert all(v is None for v in item["dims"].values()), item
    assert "扫描失败" in item["error"], item


# ───────────── E4 同行业 PE ─────────────
def test_industry_pe_true_values_passthrough(client, token, monkeypatch):
    seen = {}

    def _fake(industry, fetcher=None):
        seen["industry"] = industry
        return {"industry": industry, "n": 12, "median": 28.5,
                "status": "ok", "reason": ""}

    monkeypatch.setattr(valuation, "industry_pe_median", _fake)
    r = client.get("/api/v2/read/industry-pe?industry=白酒", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert seen["industry"] == "白酒", seen
    assert set(d) == {"industry", "n", "median", "status", "reason"}, d
    assert d["n"] == 12 and d["median"] == 28.5 and d["status"] == "ok", d


def test_industry_pe_failure_is_unavailable_not_zero(client, token, monkeypatch):
    def _boom(*a, **kw):
        raise RuntimeError("成分股取数失败")

    monkeypatch.setattr(valuation, "industry_pe_median", _boom)
    r = client.get("/api/v2/read/industry-pe?industry=白酒", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert d["median"] is None and d["status"] == "unavailable", d
    assert "取数失败" in d["reason"] and d["n"] == 0, d


# ───────────── E5 估值深钻 ─────────────
def test_valuation_drill_true_values_passthrough(client, token, monkeypatch):
    payload = {
        "code": "600519", "industry": "白酒",
        "band": {"pe": {"pct": 42.0}, "pb": {"pct": 55.0}, "span": "2020-01~2026-12"},
        "ind": {"status": "ok", "ratio": 1.1},
        "peers": {"status": "ok", "rows": []},
        "dupont": {"status": "ok", "roe": 0.3},
        "cur_pb": 8.2,
    }
    monkeypatch.setattr(valuation, "collect_valuation", lambda code, fetcher=None: payload)
    r = client.get("/api/v2/read/valuation-drill?code=600519", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert set(d) == set(payload), d
    assert d["cur_pb"] == 8.2 and d["band"]["span"] == "2020-01~2026-12", d


def test_valuation_drill_failure_is_unavailable_not_fabricated(client, token, monkeypatch):
    def _boom(*a, **kw):
        raise RuntimeError("装配失败")

    monkeypatch.setattr(valuation, "collect_valuation", _boom)
    r = client.get("/api/v2/read/valuation-drill?code=600519", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert d["cur_pb"] is None and d["band"] is None, d
    for key in ("ind", "peers", "dupont"):
        assert d[key]["status"] == "unavailable" and "失败" in d[key]["reason"], d


# ───────────── E7 stock-profile.concept 诚实 null ─────────────
def test_stock_profile_concept_null_when_unavailable(client, token, monkeypatch):
    monkeypatch.setattr(rr, "_sp_name_from_pool", lambda code: "贵州茅台")
    monkeypatch.setattr(rr, "_sp_fundamentals", lambda code: {"industry": "白酒"})
    monkeypatch.setattr(rr, "_sp_board", lambda code: "沪市主板")
    monkeypatch.setattr(rr, "_sp_core_business", lambda code: "茅台酒")
    monkeypatch.setattr(rr, "_sp_concept", lambda code: None)
    r = client.get("/api/v2/read/stock-profile?code=600519", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert "concept" in d and d["concept"] is None, "取不到概念必须 null，不得编造"

# ───────────── E6 龙虎榜双源兜底 / 热度字段 ─────────────
def test_dragon_tiger_detail_has_heat_and_honest_source(client, token, monkeypatch):
    import pandas as pd
    from modules import lhb as lhb_mod

    sample = pd.DataFrame({
        "代码": ["600519", "000001"],
        "名称": ["贵州茅台", "平安银行"],
        "净买额": [2.5e8, -1.2e8],
        "涨跌幅": [3.0, -2.0],
        "source": ["sina", "sina"],
    })
    monkeypatch.setattr(lhb_mod, "fetch_lhb_dual_source", lambda date=None: sample)
    monkeypatch.setattr(lhb_mod, "summarize", lambda df: None)
    r = client.get("/api/v2/read/dragon-tiger?date=20261218&fallback=1", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert d["source"] == "sina", "备源数据必须如实标来源，不得冒充主源"
    assert isinstance(d["detail"], list) and len(d["detail"]) == 2, d
    assert all("heat" in row and isinstance(row["heat"], (int, float)) for row in d["detail"]), d
    assert d["detail"][0]["heat"] > d["detail"][1]["heat"], "热度应按 榜额归一+0.3|涨跌| 分化"


def test_dragon_tiger_default_path_unchanged_source_none(client, token, monkeypatch):
    import pandas as pd
    from modules import lhb as lhb_mod

    sample = pd.DataFrame({"代码": ["600519"], "名称": ["贵州茅台"], "净买额": [2.5e8]})
    monkeypatch.setattr(lhb_mod, "fetch_lhb", lambda date=None: sample)
    monkeypatch.setattr(lhb_mod, "summarize", lambda df: None)
    r = client.get("/api/v2/read/dragon-tiger?date=20261218", headers=_h(token))
    assert r.status_code == 200, r.text[:300]
    d = r.get_json()["data"]
    assert d["source"] is None, "单源路径无来源标注时如实 null，不冒充"
    assert len(d["detail"]) == 1 and "heat" in d["detail"][0], d
