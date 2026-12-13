# -*- coding: utf-8 -*-  # noqa: UP009
"""backend/tests/test_read_routes_cache_speedups.py — 提速缓存回归守卫（缺陷4）。

验证（全离线、零网络、独立测试码段避免跨用例缓存污染）：

  1. _w4b_financial：进程级 TTL 3h 缓存生效（同 code+report 二次调用不再回源），
     None/空结果不缓存（瞬时失败不锁 3h，诚实语义）；
  2. _sp_core_business：TTL 1h 缓存生效（真值只拉一次），
     '' / 异常按空结果处理不缓存；
  3. /research-deep 已砍掉不消费的 income 源（四源 -> 三源并行）：
     - AST 守卫：research_deep 函数体不再引用 _w4b_financial；
     - 行为守卫：即使 _w4b_financial 被替换为炸弹，端点仍 200（证明未调用）。
"""
from __future__ import annotations

import ast
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

from modules import cache_utils  # noqa: E402
import backend.api.read_routes as rr  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_ttl_cache():
    """前后清空全局 TTL 缓存，避免用例间/与其他测试串扰。"""
    cache_utils.clear_cache()
    yield
    cache_utils.clear_cache()


# ───────────── 1. _w4b_financial TTL 3h ─────────────

def test_w4b_financial_caches_by_code_and_report(monkeypatch):
    import pandas as pd
    calls = {"n": 0}
    tiny = pd.DataFrame({"科目": ["营业总收入"], "2026-09-30": [1.0]})

    def fake_fetch(code, report_type):
        calls["n"] += 1
        return tiny

    monkeypatch.setattr(rr, "_w4b_financial_fetch", fake_fetch)

    a = rr._w4b_financial("999001", "income")
    b = rr._w4b_financial("999001", "income")
    assert calls["n"] == 1, "同 code+report 二次调用应命中缓存，不再回源"
    assert a is b, "缓存命中应返回同一对象"

    rr._w4b_financial("999001", "balance")
    assert calls["n"] == 2, "不同 report 应是不同缓存键，各自回源一次"


def test_w4b_financial_none_not_cached(monkeypatch):
    calls = {"n": 0}

    def fake_fetch(code, report_type):
        calls["n"] += 1
        return None

    monkeypatch.setattr(rr, "_w4b_financial_fetch", fake_fetch)
    assert rr._w4b_financial("999002", "income") is None
    assert rr._w4b_financial("999002", "income") is None
    assert calls["n"] == 2, "None（瞬时失败）不得缓存，每次应诚实重试"


# ───────────── 2. _sp_core_business TTL 1h ─────────────

class _CountingFetcher:
    def __init__(self, ret):
        self.ret = ret
        self.calls = 0

    def get_core_business(self, code):
        self.calls += 1
        return self.ret


def test_sp_core_business_caches_hit(monkeypatch):
    f = _CountingFetcher("茅台酒及系列酒的生产与销售")
    monkeypatch.setattr("backend.api.market_routes.get_fetcher", lambda: f)
    assert rr._sp_core_business("999003") == "茅台酒及系列酒的生产与销售"
    assert rr._sp_core_business("999003") == "茅台酒及系列酒的生产与销售"
    assert f.calls == 1, "同 code 二次调用应命中 1h 缓存"


def test_sp_core_business_empty_and_exception_not_cached(monkeypatch):
    f_empty = _CountingFetcher("")
    monkeypatch.setattr("backend.api.market_routes.get_fetcher", lambda: f_empty)
    assert rr._sp_core_business("999004") is None
    assert rr._sp_core_business("999004") is None
    assert f_empty.calls == 2, "''（取不到）不应缓存，须每次诚实重试"

    class _Boom:
        def get_core_business(self, code):
            raise RuntimeError("同花顺不可用")

    monkeypatch.setattr("backend.api.market_routes.get_fetcher", lambda: _Boom())
    assert rr._sp_core_business("999004") is None


# ───────────── 3. research-deep 砍 income 源 ─────────────

def _research_deep_src():
    src_path = os.path.join(BACKEND_DIR, "api", "read_routes.py")
    tree = ast.parse(open(src_path, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "research_deep":
            return node
    raise AssertionError("read_routes.py 中未找到 research_deep 定义")


def test_research_deep_no_financial_source():
    node = _research_deep_src()
    assert "_w4b_financial" not in ast.dump(node), (
        "research-deep 的 income 源输出不消费（白拉一次 akshare），"
        "应保持三源并行（basic/spot/kline），不得回接 _w4b_financial"
    )


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    from backend.app import create_app
    from backend.config import Config

    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = (
            f"sqlite:///{tmp_path_factory.mktemp('db') / 'a.db'}"
        )

    application = create_app(_C)
    return application


@pytest.fixture(scope="module")
def client(app):
    return app.test_client()


@pytest.fixture(scope="module")
def token(app):
    from backend.extensions import db
    from backend.models import User
    from backend.auth.service import issue_token

    with app.app_context():
        db.create_all()
        u = User(username="cachefixuser", role="user")
        u.set_password("Pass@123")
        db.session.add(u)
        db.session.commit()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_research_deep_does_not_call_financial(client, token, monkeypatch):
    """行为守卫：_w4b_financial 即使存在且会炸，research-deep 也不得调用它。"""
    from datetime import date as _d, timedelta as _td
    import pandas as pd

    base = _d(2026, 11, 5)
    n = 70
    dates = [(base + _td(days=i)).strftime("%Y-%m-%d") for i in range(n)]
    kline = pd.DataFrame({
        "date": dates,
        "open": [1.0] * n, "high": [2.0] * n, "low": [0.5] * n,
        "close": [1.5] * n, "volume": [100.0] * n,
    })
    monkeypatch.setattr(rr, "_w4b_basic", lambda code: {
        "name": "贵州茅台", "industry": "白酒", "price": 1688.0,
        "pe_ttm": 28.1, "market_cap": 21000.0})
    monkeypatch.setattr(rr, "_w4b_spot", lambda code: {
        "datetime": "2026-11-07 15:00:00"})

    def _boom_kline(code, period):
        return kline

    monkeypatch.setattr(rr, "_w4b_kline", _boom_kline)

    def _boom_fin(code, rt):
        raise AssertionError("research-deep 不应调用 _w4b_financial（income 源已砍）")

    monkeypatch.setattr(rr, "_w4b_financial", _boom_fin)

    resp = client.get("/api/v2/read/research-deep?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:300]
    d = resp.get_json()["data"]
    assert d["price"] == 1688.0 and d["market_cap"] == 21000.0
    assert d["deep_analysis_available"] is False


# ───────────── 4. /theme-transmission 两段取数缓存（T-1297）─────────────

def test_theme_transmission_titles_cached_by_limit(client, token, monkeypatch):
    """新闻标题按 limit 缓存 5 分钟：同 limit 二次请求不再回源；不同 limit 各一份。

    缺陷实证（T-1297）：路由每次新建 EventMiner 抓新闻（实测 0.8s）+ 49 条标题
    SnowNLP 情感分析（0.7s），稳态 1.1~1.5s，而新闻本身按分钟级变化。
    """
    calls = {"n": 0}

    def _fake_titles(limit):
        calls["n"] += 1
        return ["算力需求超预期"] * limit

    monkeypatch.setattr(rr, "_theme_transmission_titles", _fake_titles)
    monkeypatch.setattr(rr, "_theme_transmission_index", lambda titles: {"算力": [{"code": "688256"}]})

    r1 = client.get("/api/v2/read/theme-transmission?limit=33", headers=_auth(token))
    r2 = client.get("/api/v2/read/theme-transmission?limit=33", headers=_auth(token))
    assert r1.status_code == r2.status_code == 200
    assert calls["n"] == 1, "同 limit 二次请求应命中 5 分钟档缓存，不再重抓新闻"
    assert r2.get_json()["data"]["n_titles"] == 33

    client.get("/api/v2/read/theme-transmission?limit=34", headers=_auth(token))
    assert calls["n"] == 2, "不同 limit 必须是不同缓存键，各自回源一次"


def test_theme_transmission_titles_failure_not_cached(client, token, monkeypatch):
    """抓不到新闻标题（返回 None）→ 不缓存，下次请求诚实重试，仍给出 unavailable 信封。"""
    calls = {"n": 0}

    def _none_titles(limit):
        calls["n"] += 1
        return None

    monkeypatch.setattr(rr, "_theme_transmission_titles", _none_titles)
    monkeypatch.setattr(rr, "_theme_transmission_index", lambda titles: {"算力": [{"code": "688256"}]})

    for _ in range(2):
        resp = client.get("/api/v2/read/theme-transmission?limit=61", headers=_auth(token))
        assert resp.status_code == 200
        d = resp.get_json()["data"]
        assert d["status"] == "unavailable"
        assert d["entries"] == [] and d["n_titles"] == 0
        assert "新闻标题" in d["reason"], "如实说明是标题取不到，不笼统归因"
    assert calls["n"] == 2, "取不到标题不得缓存（否则瞬时失败被锁死 5 分钟）"


def test_theme_transmission_concept_index_unavailable_not_cached(client, token, monkeypatch):
    """真取数路径：概念成分股索引取不到 → 不缓存、下次诚实重抓，并说明是概念数据缺失。

    新闻标题这一段的缓存照常生效（标题已拿到就不该因为概念挂了再抓一遍新闻）。
    """
    import pandas as pd
    from modules import event_graph as evg_mod
    from modules import news as news_mod

    news_calls = {"n": 0}
    idx_calls = {"n": 0}

    class _FakeEM:
        def mine_events(self, limit=60, auto_save=False):
            news_calls["n"] += 1
            return pd.DataFrame({"title": ["算力需求超预期"], "date": ["2026-12-11"]})

    def _empty_index(titles, **kw):
        idx_calls["n"] += 1
        return {}

    monkeypatch.setattr(news_mod, "EventMiner", _FakeEM)
    monkeypatch.setattr(evg_mod, "build_index_for_titles", _empty_index)

    for _ in range(2):
        resp = client.get("/api/v2/read/theme-transmission?limit=77", headers=_auth(token))
        assert resp.status_code == 200
        d = resp.get_json()["data"]
        assert d["status"] == "unavailable"
        assert d["n_concepts"] == 0 and d["entries"] == []
        assert "概念成分股索引" in d["reason"], "如实说明是概念数据取不到，不伪装成『没新闻』"
    assert idx_calls["n"] == 2, "概念索引取不到不得缓存（否则 5 分钟内一直报不可用）"
    assert news_calls["n"] == 1, "标题已缓存，不应因概念失败而重复抓新闻"
