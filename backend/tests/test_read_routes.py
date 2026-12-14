# -*- coding: utf-8 -*-  # noqa: UP009
"""
backend/tests/test_read_routes.py — W1 只读端点回归守卫。

验证：
  1. 每个新端点无 token -> 401（鉴权闸门）；
  2. 有合法 token 且背后数据文件存在 -> 200 + 信封 {status:ok, code:ok, ...}；
  3. 背后文件缺失 -> 200 + status=error（优雅降级，绝不 500）；
  4. 非法 date/user 参数 -> 400 validation_error（防穿越）；
  5. /api/openapi.json 覆盖 /api/v2/read/* 路径。

为避免触碰真实 data/，测试把 read_routes 模块的目录常量 monkeypatch 到临时树。
"""
from __future__ import annotations

import json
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
import backend.api.read_routes as rr  # noqa: E402


# 实际请求用的具体路径（含参数/具体日期）
ENDPOINTS = [
    "/api/v2/read/six-dim?code=600519",
    "/api/v2/read/fundamentals?code=600519",
    "/api/v2/read/financials?code=600519",
    "/api/v2/read/stock-kline?code=600519",
    "/api/v2/read/daily-snapshot",
    "/api/v2/read/daily-recommendation",
    "/api/v2/read/user-dashboard",
    "/api/v2/read/alert-rules",
    "/api/v2/read/alert-log",
    "/api/v2/read/virtual-users-sim",
    "/api/v2/read/p1-signals",
    "/api/v2/read/snapshot-dates",
    "/api/v2/read/snapshot/2026-08-31",
    "/api/v2/read/paper-trades?user=demo",
    "/api/v2/read/review-notes?date=2026-08-31",
    "/api/v2/read/webapps",
    "/api/v2/read/breadth-timeseries",
    "/api/v2/read/ladder-detail",
    "/api/v2/read/breadth-history",
    "/api/v2/read/event-pool",
    "/api/v2/read/prediction-log",
    "/api/v2/read/p1-sync-status",
    "/api/v2/read/backtest-runs",
    "/api/v2/read/data-refresh-state",
    "/api/v2/read/factor-analysis?codes=600519,000001,300750&days=60&factor=momentum&n_layers=5&forward=1",
    "/api/v2/read/backtest?ticker=600519&start=2024-01-01&end=2024-12-31&strategy=multi_factor",
    "/api/v2/read/market-panorama?k=8",
    "/api/v2/read/portfolio",
    "/api/v2/read/fund-flow",
    "/api/v2/read/trading-account",
    "/api/v2/read/macro-data",
    "/api/v2/read/dragon-tiger",
    "/api/v2/read/theme",
    "/api/v2/read/theme-transmission?limit=60",
    "/api/v2/read/strong",
    "/api/v2/read/sector-rotation",
    "/api/v2/read/watch",
    "/api/v2/read/quote-board",
]

# OpenAPI spec 中的路径（<date> 在 spec 里被渲染成 {date}）
SPEC_PATHS = [
    "/api/v2/read/six-dim",
    "/api/v2/read/fundamentals",
    "/api/v2/read/financials",
    "/api/v2/read/stock-kline",
    "/api/v2/read/daily-snapshot",
    "/api/v2/read/daily-recommendation",
    "/api/v2/read/user-dashboard",
    "/api/v2/read/alert-rules",
    "/api/v2/read/alert-log",
    "/api/v2/read/virtual-users-sim",
    "/api/v2/read/p1-signals",
    "/api/v2/read/snapshot-dates",
    "/api/v2/read/snapshot/{date}",
    "/api/v2/read/paper-trades",
    "/api/v2/read/review-notes",
    "/api/v2/read/webapps",
    "/api/v2/read/breadth-timeseries",
    "/api/v2/read/ladder-detail",
    "/api/v2/read/breadth-history",
    "/api/v2/read/event-pool",
    "/api/v2/read/prediction-log",
    "/api/v2/read/p1-sync-status",
    "/api/v2/read/backtest-runs",
    "/api/v2/read/data-refresh-state",
    "/api/v2/read/factor-analysis",
    "/api/v2/read/backtest",
    "/api/v2/read/market-panorama",
]


@pytest.fixture(autouse=True)
def _clear_cached_ttl_store():
    """隔离 modules.cache_utils 进程级缓存（fund-flow 等端点走 cached_ttl 600s/1800s）。

    否则同测试内的多阶段 monkeypatch（充分取数 -> 空数据降级）会命中
    上一阶段缓存的成功结果，守卫失真。
    """
    from modules import cache_utils

    cache_utils._CACHE.clear()
    yield
    cache_utils._CACHE.clear()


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
        u = User(username="rwuser", role="user")
        u.set_password("Pass@123")
        db.session.add(u)
        db.session.commit()
    return application


@pytest.fixture(scope="module")
def client(app, tmp_path_factory, request):
    # 构造隔离的临时数据树并 monkeypatch 模块目录常量
    root = tmp_path_factory.mktemp("readroot")
    data = root / "data"
    reports = root / "reports"
    webapps = root / "webapps"
    for d in (data, reports, webapps):
        d.mkdir(parents=True, exist_ok=True)

    (data / "daily_snapshot.json").write_text(json.dumps({"date": "2026-08-31", "temperature": 42}),
                                              encoding="utf-8")
    (data / "daily_recommendation.json").write_text(json.dumps({"picks": [{"code": "600519"}]}),
                                                   encoding="utf-8")
    (data / "user_dashboard.json").write_text(json.dumps({"layout": "grid"}), encoding="utf-8")
    (data / "alert_rules.json").write_text(json.dumps({"rules": []}), encoding="utf-8")
    (data / "alerts.log").write_text("[2026-08-31] rule fired\n", encoding="utf-8")
    (reports / "virtual_users_sim.json").write_text(json.dumps({"meta": {"n_users": 100}}),
                                                   encoding="utf-8")

    p1 = data / "p1_signals"
    p1.mkdir(exist_ok=True)
    (p1 / "signal_ev.json").write_text(json.dumps({"model": "ev", "top": [{"code": "600519"}]}),
                                       encoding="utf-8")

    snaps = data / "snapshots"
    snaps.mkdir(exist_ok=True)
    (snaps / "2026-08-31.json").write_text(json.dumps({"date": "2026-08-31"}), encoding="utf-8")
    (snaps / "2026-09-01.json").write_text(
        json.dumps({
            "date": "2026-09-01",
            "temperature": 40,
            "indicators": {
                "up_count": 2000,
                "down_count": 1500,
                "limit_up": 50,
                "limit_down": 10,
                "red_ratio": 57.0,
                "median_chg": 0.4,
            },
        }),
        encoding="utf-8",
    )

    (data / "shepherd_ladder_history.json").write_text(
        json.dumps({
            "2026-09-01": {
                "date": "2026-09-01",
                "distribution": {"5": 1, "3": 4, "1": 45},
                "max_boards": 5,
                "total_connect": 18,
                "updated_at": "2026-09-01T15:30",
            }
        }),
        encoding="utf-8",
    )

    # 长周期广度历史（个别字段为 NaN，验证 _sanitize 清洗为 null）
    (data / "shepherd_history.json").write_text(
        json.dumps([
            {
                "date": "2026-08-31",
                "up_count": 3500,
                "down_count": 1500,
                "limit_up": 70,
                "limit_down": 5,
                "red_ratio": 70.0,
                "connect_hl": 7,
                "zt_fail_ratio": 9.0,
                "zt_prev_ret": 2.3,
            },
            {
                "date": "2026-09-01",
                "up_count": 2000,
                "down_count": 1500,
                "limit_up": 50,
                "limit_down": 10,
                "red_ratio": 57.0,
                "connect_hl": float("nan"),
                "zt_fail_ratio": 11.0,
                "zt_prev_ret": 1.0,
            },
        ]),
        encoding="utf-8",
    )

    # W3 后续簇 · 5 个真实数据源（字段名按 2026-11-07 真扫，非臆造）
    (data / "event_pool_brief.json").write_text(
        json.dumps({
            "date": "2026-11-06",
            "model": "ev",
            "source": "P1-QuantFactor EV 事件因子",
            "note": "统计意义上的超额收益概率排序，非买卖指令",
            "count": 1,
            "pool": [{"rank": 1, "symbol": "sh600707", "score": 100.0,
                      "raw_rank": 1.0, "raw_pred": 0.098, "signal": "看多",
                      "source": "P1-ev-top_long"}],
        }),
        encoding="utf-8",
    )
    (data / "prediction_log.json").write_text(
        json.dumps([
            {"date": "2026-09-02", "temp": 33.8, "cycle": "退潮", "bias": "偏空",
             "pct": 10, "realized": 0.02, "hit": False},
            {"date": "2026-11-06", "temp": 33.0, "cycle": "修复试探", "bias": "中性",
             "pct": 29, "event_adj": 2, "event_available": True,
             "realized": None, "hit": None},
        ]),
        encoding="utf-8",
    )
    (data / "p1_sync_status.json").write_text(
        json.dumps({
            "run_at": "2026-11-07T15:19:07",
            "mode": "scheduler",
            "ok": True,
            "target_dir": "E:/secret/top_level",
            "signal_dir": "E:/secret/top_level_signal",
            "status_file": "E:/secret/top_level_status",
            "health": {
                "status": "warn",
                "message": "4 个副本超出新鲜度 SLA",
                "signal_dir": "E:/secret/health_signal",
                "status_file": "E:/secret/health_status",
                "rows": [{"file": "signal_ev_h10.json", "model_key": "ev",
                          "latest_date": "2026-10-21", "age_days": 17}],
            },
            # 嵌套在 dict / list 内的敏感 key，验证 _strip_sensitive 是递归的
            "extra_info": {
                "nested_dict": {"target_dir": "E:/secret/nested_dict",
                                "signal_dir": "E:/secret/nested_sd", "ok": True},
                "nested_list": [{"target_dir": "E:/secret/nested_list",
                                 "status_file": "E:/secret/nested_sf", "n": 1}],
            },
        }),
        encoding="utf-8",
    )
    (data / "backtest_runs.json").write_text(
        json.dumps({"runs": [{
            "run_id": "20261023-162048-009d8c07562a",
            "created_at": "2026-10-23T16:20:48",
            "status": "success",
            "params": {"ticker": "601088", "strategy": "multi_factor"},
            "summary": {"total_return_pct": -1.88, "sharpe_ratio": -0.31},
        }]}),
        encoding="utf-8",
    )
    (data / "data_refresh_state.json").write_text(
        json.dumps({
            "attempts_today": 1,
            "last_run_date": "2026-11-05",
            "last_result": "ok",
            "finished_at": "2026-11-05T19:23:31",
            "last_csv_date": "2026-11-02",
            "detail": "exit=0 末行推进",
        }),
        encoding="utf-8",
    )

    (data / "paper_demo.json").write_text(json.dumps({"cash": 100000}), encoding="utf-8")
    # rwuser 是本测试模块的 JWT 登录用户（token fixture）——自有账本用于隔离断言
    (data / "paper_rwuser.json").write_text(json.dumps({"cash": 200000}), encoding="utf-8")
    (data / "review_notes_2026-08-31.md").write_text("# 复盘\n今日缩量。\n", encoding="utf-8")

    wa = webapps / "foo"
    wa.mkdir(parents=True, exist_ok=True)
    (wa / "meta.json").write_text(
        json.dumps({"title": "Demo WebApp", "entry": "index.html", "added": "2026-08-31"}),
        encoding="utf-8",
    )

    # 隔离：保存 read_routes 原始目录常量，测试模块结束后还原，避免「直接赋值」泄漏到整个
    # pytest 会话（此前 rr._DATA_DIR 等被直接指向临时树且未还原，导致排在后面的测试读到错误数据）。
    _saved_rr = {
        "_DATA_DIR": rr._DATA_DIR,
        "_REPORTS_DIR": rr._REPORTS_DIR,
        "_WEBAPPS_DIR": rr._WEBAPPS_DIR,
        "_FILE_WHITELIST": rr._FILE_WHITELIST,
    }
    rr._DATA_DIR = data.resolve()
    rr._REPORTS_DIR = reports.resolve()
    rr._WEBAPPS_DIR = webapps.resolve()
    rr._FILE_WHITELIST = {
        "daily_snapshot": data / "daily_snapshot.json",
        "daily_recommendation": data / "daily_recommendation.json",
        "user_dashboard": data / "user_dashboard.json",
        "alert_rules": data / "alert_rules.json",
        "alert_log": data / "alerts.log",
        "virtual_users_sim": reports / "virtual_users_sim.json",
        "ladder_detail": data / "shepherd_ladder_history.json",
        "breadth_history": data / "shepherd_history.json",
        "event_pool": data / "event_pool_brief.json",
        "prediction_log": data / "prediction_log.json",
        "p1_sync_status": data / "p1_sync_status.json",
        "backtest_runs": data / "backtest_runs.json",
        "data_refresh_state": data / "data_refresh_state.json",
    }

    def _restore_rr_dirs():
        for _k, _v in _saved_rr.items():
            setattr(rr, _k, _v)

    request.addfinalizer(_restore_rr_dirs)
    return app.test_client()


@pytest.fixture(scope="module")
def token(app):
    with app.app_context():
        u = User.query.filter_by(username="rwuser").first()
        return issue_token(u)


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_auth_gate_requires_token(client):
    """所有新端点无 token 必须 401。"""
    for ep in ENDPOINTS:
        resp = client.get(ep)
        assert resp.status_code == 401, f"无 token 应 401: {ep} -> {resp.status_code}"


def test_existing_files_return_ok_envelope(client, token):
    """背后文件存在 -> 200 + status=ok 信封。"""
    # 固定文件类
    for ep, key in (
        ("/api/v2/read/daily-snapshot", "daily_snapshot.json"),
        ("/api/v2/read/daily-recommendation", "daily_recommendation.json"),
        ("/api/v2/read/user-dashboard", "user_dashboard.json"),
        ("/api/v2/read/alert-rules", "alert_rules.json"),
        ("/api/v2/read/alert-log", "alerts.log"),
        ("/api/v2/read/virtual-users-sim", "virtual_users_sim.json"),
    ):
        obj = client.get(ep, headers=_auth(token)).get_json()
        assert obj["status"] == "ok" and obj["code"] == "ok", f"{ep}: {obj}"

    # 目录/参数化类
    obj = client.get("/api/v2/read/p1-signals", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and "signal_ev.json" in obj["data"], obj

    obj = client.get("/api/v2/read/snapshot-dates", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and "2026-08-31" in obj["data"], obj

    obj = client.get("/api/v2/read/snapshot/2026-08-31", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["data"]["date"] == "2026-08-31", obj

    # 模拟账本用户隔离（authz 修复 2026-11-29）：无参读自身账本；?user= 自报他人一律 403。
    # 旧断言（rwuser token + ?user=demo 读到 demo 账本）本身就是跨用户泄漏行为，已翻转。
    obj = client.get("/api/v2/read/paper-trades", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["data"]["cash"] == 200000, obj
    obj = client.get("/api/v2/read/paper-trades?user=demo", headers=_auth(token)).get_json()
    assert obj["status"] == "error" and obj["code"] == "forbidden", obj

    obj = client.get("/api/v2/read/review-notes?date=2026-08-31",
                     headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and "复盘" in obj["data"]["content"], obj

    obj = client.get("/api/v2/read/webapps", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["data"][0]["title"] == "Demo WebApp", obj


def test_daily_recommendation_boundary_gate_drops_high(client, token):
    """T-245：输出边界二道闸——即便 JSON 含 overall_level==high 的标的，也被剔除。

    验证 unknown≠guilty：low / not_scanned 一律保留；仅已确认 high 被剔除，且
    在返回信封注明剔除数（不静默）。还原模块级临时文件，避免污染同模块其它用例。
    """
    import json as _json
    path = rr._FILE_WHITELIST["daily_recommendation"]
    original = path.read_text(encoding="utf-8")
    payload = {"picks": [
        {"code": "600519", "name": "安全", "risk_scan": {"status": "scanned", "overall_level": "low"}},
        {"code": "600666", "name": "高危", "risk_scan": {"status": "scanned", "overall_level": "high"}},
        {"code": "600888", "name": "未扫", "risk_scan": {"status": "not_scanned"}},
    ]}
    try:
        path.write_text(_json.dumps(payload), encoding="utf-8")
        obj = client.get("/api/v2/read/daily-recommendation", headers=_auth(token)).get_json()
        assert obj["status"] == "ok" and obj["code"] == "ok", obj
        codes = [p["code"] for p in obj["data"]["picks"]]
        assert "600666" not in codes, "高危标的应被输出边界二道闸剔除"
        assert "600519" in codes and "600888" in codes, "low / not_scanned 应保留（unknown≠guilty）"
        assert obj["data"].get("risk_gate_boundary_dropped") == 1
    finally:
        path.write_text(original, encoding="utf-8")

    # W3 新增只读端点（聚合 snapshots / 读取 shepherd_ladder_history）
    obj = client.get("/api/v2/read/breadth-timeseries", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and isinstance(obj["data"], list) and len(obj["data"]) >= 1, obj
    bt = next((r for r in obj["data"] if r["date"] == "2026-09-01"), None)
    assert bt is not None and bt["up_count"] == 2000, obj

    obj = client.get("/api/v2/read/ladder-detail", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and isinstance(obj["data"], list) and len(obj["data"]) >= 1, obj
    ld = next((r for r in obj["data"] if r["date"] == "2026-09-01"), None)
    assert ld is not None and ld["max_boards"] == 5, obj

    # 长周期广度历史（shepherd_history，含 NaN 字段须被清洗为 null）
    obj = client.get("/api/v2/read/breadth-history", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and isinstance(obj["data"], list) and len(obj["data"]) >= 1, obj
    bh = next((r for r in obj["data"] if r["date"] == "2026-09-01"), None)
    assert bh is not None and bh["connect_hl"] is None, obj  # NaN -> None（_sanitize）


def _collect_keys(obj, out=None):
    """递归收集响应中出现过的所有 dict key（脱敏验证不做字符串包含判断）。"""
    if out is None:
        out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            _collect_keys(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_keys(v, out)
    return out


def test_w3_endpoints_fields_and_sensitive_stripping(client, token):
    """W3 后续簇 5 端点：字段真值 + p1-sync-status 递归剔除 target_dir。"""
    h = _auth(token)

    obj = client.get("/api/v2/read/event-pool", headers=h).get_json()
    assert obj["status"] == "ok", obj
    assert obj["data"]["count"] == 1 and obj["data"]["pool"][0]["symbol"] == "sh600707", obj
    assert obj["data"]["note"] == "统计意义上的超额收益概率排序，非买卖指令", obj

    obj = client.get("/api/v2/read/prediction-log", headers=h).get_json()
    assert obj["status"] == "ok" and isinstance(obj["data"], list) and len(obj["data"]) == 2, obj
    assert obj["data"][0]["date"] == "2026-09-02", obj
    assert obj["data"][1]["hit"] is None and obj["data"][1]["realized"] is None, obj

    obj = client.get("/api/v2/read/p1-sync-status", headers=h).get_json()
    assert obj["status"] == "ok" and obj["data"]["ok"] is True, obj
    assert obj["data"]["health"]["status"] == "warn", obj
    keys = _collect_keys(obj)
    for banned in ("target_dir", "signal_dir", "status_file"):
        assert banned not in keys, f"敏感 key {banned} 未被递归剔除"
    # 防御性：任何 E: 绝对路径泄露都不允许（含被转义的反斜杠形式）
    dump = json.dumps(obj, ensure_ascii=False)
    assert ("E:/" not in dump) and ("E:\\" not in dump), f"响应泄露绝对路径: {dump[:200]}"

    obj = client.get("/api/v2/read/backtest-runs", headers=h).get_json()
    assert obj["status"] == "ok", obj
    assert obj["data"]["runs"][0]["run_id"] == "20261023-162048-009d8c07562a", obj
    assert obj["data"]["runs"][0]["summary"]["total_return_pct"] == -1.88, obj

    obj = client.get("/api/v2/read/data-refresh-state", headers=h).get_json()
    assert obj["status"] == "ok" and obj["data"]["last_result"] == "ok", obj


def test_missing_files_graceful_error(client, token):
    """文件缺失 -> 200 + status=error（优雅，不 500）。"""
    # paper-trades 已用户隔离：?user=nobody 属自报他人 -> 403 forbidden（见
    # test_paper_ledger_user_isolation），不再落入本 not_found 循环。
    for ep in (
        "/api/v2/read/snapshot/2099-01-01",
        "/api/v2/read/review-notes?date=2099-01-01",
    ):
        resp = client.get(ep, headers=_auth(token))
        assert resp.status_code == 200, f"{ep} 缺失应 200 而非 {resp.status_code}: {resp.text[:120]}"
        obj = resp.get_json()
        assert obj["status"] == "error" and obj["code"] == "not_found", f"{ep}: {obj}"


def test_invalid_params_validation_error(client, token):
    """非法 date/user -> 400 validation_error（防穿越）。"""
    for ep in (
        "/api/v2/read/snapshot/2026-13-99",
        "/api/v2/read/paper-trades?user=bad%2Fuser",  # 含 '/'
        "/api/v2/read/review-notes?date=not-a-date",
    ):
        resp = client.get(ep, headers=_auth(token))
        assert resp.status_code == 400, f"{ep} 应 400: {resp.status_code} {resp.text[:120]}"
        obj = resp.get_json()
        assert obj["code"] == "validation_error", f"{ep}: {obj}"


def test_paper_ledger_user_isolation(client, token):
    """authz 修复守卫：模拟账本读端点用户隔离（/paper-trades 与 /trading-account 同款）。

    - ?user= 自报自己（与 JWT 同名）-> 放行（兼容显式调用方）；
    - ?user= 自报他人 -> 403 forbidden（哪怕对方账本文件真实存在）；
    - trading-account 同款：?user=admin 必 403，绝不吐 admin 账本。
    """
    obj = client.get("/api/v2/read/paper-trades?user=rwuser", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["data"]["cash"] == 200000, obj

    resp = client.get("/api/v2/read/paper-trades?user=demo", headers=_auth(token))
    assert resp.status_code == 403, f"自报他人应 403: {resp.status_code} {resp.text[:200]}"
    j = resp.get_json()
    assert j["code"] == "forbidden", j

    resp = client.get("/api/v2/read/trading-account?user=admin", headers=_auth(token))
    assert resp.status_code == 403, f"trading-account 自报他人应 403: {resp.status_code} {resp.text[:200]}"
    assert resp.get_json()["code"] == "forbidden"


def test_openapi_covers_read_routes(client):
    """spec 必须覆盖全部 /api/v2/read/* 路径且标注 BearerAuth。"""
    spec = client.get("/api/openapi.json").get_json()
    paths = spec["paths"]
    for base in SPEC_PATHS:
        node = paths.get(base)
        assert node is not None, f"spec 缺失路径: {base}"
        assert "get" in node, f"{base} 缺 get"
        assert node["get"].get("security") == [{"BearerAuth": []}], f"{base} 未标注鉴权"


# ───────────── W4-A 六维评分端点：确定性回归（monkeypatch 三取数源，零网络）─────────────
# 仅 patch 模块级 _six_dim_hist/_six_dim_spot/_six_dim_fin，端点内部的
# get_fetcher / akshare / compute_dims 均为真实逻辑或纯函数，绝不触发网络调用。


def _fake_hist_ok():
    """含中文「收盘」+「日期」列的 120 根日线，末根为权威日期来源。"""
    import pandas as pd
    n = 120
    return pd.DataFrame({
        "日期": pd.date_range("2026-01-01", periods=n).strftime("%Y-%m-%d").tolist(),
        "收盘": [100.0 + i * 0.5 for i in range(n)],
    })


def _fake_fin_roe_only():
    """财务摘要只含 ROE 行、不含「净利润同比」行 → fundamental 有值 / growth 缺失。"""
    import pandas as pd
    return pd.DataFrame([
        {"选项": "常用指标", "指标": "净资产收益率(加权)", "2025-09-30": "15.3"},
        {"选项": "常用指标", "指标": "归母净利润", "2025-09-30": "100.0"},
    ])


def _patch_six_dim(monkeypatch, hist, spot, fin):
    monkeypatch.setattr(rr, "_six_dim_hist", lambda code: hist)
    monkeypatch.setattr(rr, "_six_dim_spot", lambda code: spot)
    monkeypatch.setattr(rr, "_six_dim_fin", lambda code: fin)


def test_six_dim_requires_token(client):
    """六维端点无 token -> 401（鉴权闸门先于参数校验与取数）。"""
    resp = client.get("/api/v2/read/six-dim?code=600519")
    assert resp.status_code == 401, resp.get_data(as_text=True)[:200]


def test_six_dim_ok_envelope(client, token, monkeypatch):
    """合法 code + 三源齐备 -> 200 + 标准 ok 信封 + 契约字段齐全。"""
    h = _fake_hist_ok()
    _patch_six_dim(monkeypatch, h,
                   {"换手率": 2.5, "量比": 1.2, "市盈率-动态": 28.1, "市净率": 8.2},
                   _fake_fin_roe_only())
    resp = client.get("/api/v2/read/six-dim?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    for k in ("code", "dims", "overall", "coverage", "missing", "date", "raw", "note"):
        assert k in d, f"data 缺字段 {k}: {d}"
    assert d["code"] == "600519"
    assert list(d["dims"].keys()) == ["technical", "capital", "value",
                                      "growth", "fundamental", "cycle"]
    assert d["date"] == str(h["日期"].iloc[-1])[:10]  # 取自 K 线末根，非 now()
    assert isinstance(d["raw"], dict) and "state" in d["raw"]
    assert d["raw"]["pe"] == 28.1 and d["raw"]["pb"] == 8.2


def test_six_dim_invalid_and_missing_code(client, token):
    """非法 / 缺失 code -> 400 invalid_param（参数校验先于取数，零网络）。"""
    for qs in ("?code=abc", "?code=60051", "?code=6005199", ""):
        resp = client.get(f"/api/v2/read/six-dim{qs}", headers=_auth(token))
        assert resp.status_code == 400, f"{qs}: {resp.status_code}"
        obj = resp.get_json()
        assert obj["status"] == "error" and obj["code"] == "invalid_param", obj


def test_six_dim_missing_dims_null_and_coverage(client, token, monkeypatch):
    """部分源缺字段 -> 对应维必须为 null（禁止补 0）、missing/coverage 正确、overall 不含缺维。"""
    # spot 仅 pe/pb（无换手率/量比）→ capital 缺；fin 仅 ROE（无同比）→ growth 缺
    _patch_six_dim(monkeypatch, _fake_hist_ok(),
                   {"市盈率-动态": 28.1, "市净率": 8.2},
                   _fake_fin_roe_only())
    d = client.get("/api/v2/read/six-dim?code=600519",
                   headers=_auth(token)).get_json()["data"]
    assert d["dims"]["capital"] is None, "缺失维必须为 null，禁止补 0"
    assert d["dims"]["growth"] is None, "缺失维必须为 null，禁止补 0"
    assert d["missing"] == ["capital", "growth"], d["missing"]
    assert d["coverage"] == 6 - len(d["missing"]) == 4, d["coverage"]
    valid = [v for v in d["dims"].values() if v is not None]
    assert len(valid) == 4 and all(isinstance(v, float) for v in valid), d["dims"]
    assert abs(d["overall"] - round(sum(valid) / 4, 1)) < 1e-9, d


def test_six_dim_all_sources_fail_honest_degradation(client, token, monkeypatch):
    """三源全失败 -> status 仍 ok（不伪装失败/不 500），六维全 null、coverage=0、overall=null。"""
    _patch_six_dim(monkeypatch, None, {}, None)
    resp = client.get("/api/v2/read/six-dim?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    assert all(v is None for v in d["dims"].values()), d["dims"]
    assert d["coverage"] == 0 and d["overall"] is None, d
    assert d["date"] is None and d["missing"] == list(d["dims"].keys()), d


def test_six_dim_nan_inf_sanitized(client, token, monkeypatch):
    """raw 含 NaN/Inf -> 清洗为 null，响应不含裸 NaN/Infinity 字面量（合法 JSON）。"""
    _patch_six_dim(monkeypatch, _fake_hist_ok(),
                   {"换手率": float("nan"), "量比": float("inf"),
                    "市盈率-动态": 28.1, "市净率": 8.2},
                   _fake_fin_roe_only())
    resp = client.get("/api/v2/read/six-dim?code=600519", headers=_auth(token))
    body = resp.get_data(as_text=True)
    assert "NaN" not in body and "Infinity" not in body, body[:300]
    raw = resp.get_json()["data"]["raw"]
    assert raw["turnover"] is None, raw   # NaN -> null
    assert raw["vol_ratio"] is None, raw  # Inf -> null
    assert raw["pe"] == 28.1, raw


def test_six_dim_in_frontend_spec_file():
    """磁盘 frontend-v2/spec/openapi.json 必须覆盖 /api/v2/read/six-dim 且标注 BearerAuth。"""
    path = os.path.join(PROJECT_ROOT, "frontend-v2", "spec", "openapi.json")
    with open(path, "r", encoding="utf-8") as f:
        spec = json.load(f)
    node = spec["paths"].get("/api/v2/read/six-dim")
    assert node is not None and "get" in node, "spec 缺 /api/v2/read/six-dim"
    assert node["get"].get("security") == [{"BearerAuth": []}], node


def test_six_dim_parallel_source_failure_degrades(client, token, monkeypatch):
    """三源并行路径：某源抛异常（失败）-> 对应维 null、coverage 正确、overall 非 0 兜底。

    走真实 fetch_many（不 patch 它）：_six_dim_spot 抛异常被 _safe 吞成 None，
    端点按 {} 降级；验证 capital/value 为 null（禁止补 0），overall 只对有效维等权平均。
    """
    def boom_spot(code):
        raise RuntimeError("spot source timeout")

    monkeypatch.setattr(rr, "_six_dim_hist", lambda code: _fake_hist_ok())
    monkeypatch.setattr(rr, "_six_dim_spot", boom_spot)
    monkeypatch.setattr(rr, "_six_dim_fin", lambda code: _fake_fin_roe_only())

    resp = client.get("/api/v2/read/six-dim?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    assert d["dims"]["capital"] is None and d["dims"]["value"] is None, \
        "spot 源失败 -> capital/value 必须为 null（禁止补 0）"
    assert d["coverage"] == 6 - len(d["missing"]), d
    valid = [v for v in d["dims"].values() if v is not None]
    assert valid and abs(d["overall"] - round(sum(valid) / len(valid), 1)) < 1e-9, d


def test_six_dim_parallel_timeout_degrades(client, token, monkeypatch):
    """整批超时/未完成项（预填 None）-> 对应维 null、date=null、coverage 正确、overall 非 0 兜底。

    patch fetch_many 模拟 hist 超时未完成（res['hist']=None）、其余两源已完成，
    验证端点按 None 诚实降级，绝不拿 0 或 now() 兜底。
    """
    def fake_fetch_many(tasks, max_workers=None, timeout=None):
        return {
            "hist": None,  # 超时/未完成
            "spot": {"市盈率-动态": 28.1, "市净率": 8.2},
            "fin": _fake_fin_roe_only(),
        }

    monkeypatch.setattr("modules.fetch_parallel.fetch_many", fake_fetch_many)
    resp = client.get("/api/v2/read/six-dim?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    assert d["dims"]["technical"] is None and d["dims"]["cycle"] is None, d["dims"]
    assert d["date"] is None, "hist 超时 -> date 必须 null，绝不用 now() 兜底"
    assert d["coverage"] == 6 - len(d["missing"]), d
    valid = [v for v in d["dims"].values() if v is not None]
    assert valid and abs(d["overall"] - round(sum(valid) / len(valid), 1)) < 1e-9, d


# ───────────── W4-B 三端点确定性回归（monkeypatch _w4b_* 取数源，零网络）─────────────
# 仅 patch 模块级 _w4b_basic/_w4b_spot/_w4b_kline/_w4b_financial（端点内 lambda 引用
# 模块全局，patch 对 fetch_many 线程池可见，与 W4-A _patch_six_dim 同款，已验证）。
# perf / financials rows 均走真实纯逻辑（_w4b_compute_perf / _w4b_financial_rows），
# 只用假 DataFrame 喂入，绝不真调 akshare / 新浪 / 东财 / BaoStock。

_W4B_OK_NOTE = "逐字段独立取数、独立降级；缺失为 null 且不补 0"


def _w4b_fake_basic():
    return {"name": "贵州茅台", "industry": "白酒", "price": 1688.0,
            "pe_ttm": 28.1, "market_cap": 21000.0}


def _w4b_fake_spot():
    return {"datetime": "2026-11-07 15:00:00", "current": 1688.0}


def _w4b_fake_kline(with_bad=False):
    import pandas as pd
    df = pd.DataFrame({
        "date": ["2026-11-05", "2026-11-06", "2026-11-07"],
        "open": [1.0, 2.0, 3.0],
        "close": [1.1, 2.2, 3.3],
        "high": [1.2, 2.3, 3.4],
        "low": [0.9, 1.9, 2.9],
        "volume": [100, 200, 300],
    })
    if with_bad:
        df.loc[1, "close"] = float("nan")   # 原生 NaN：验证 _sanitize 清洗
        df.loc[1, "open"] = float("inf")    # 原生 Inf：验证 _sanitize 清洗
    return df


def _w4b_fake_fin_tables():
    """income/balance/cash 三表（行=报告期、列=科目），2 期，喂真实 _w4b_* 纯逻辑。"""
    import pandas as pd
    inc = pd.DataFrame({
        "报告期": ["2026-09-30", "2025-09-30"],
        "营业总收入": [1.2e11, 1.0e11],
        "净利润": [6.0e10, 5.0e10],
        "营业成本": [1.0e10, 0.9e10],
        "基本每股收益": [47.0, 39.0],
        "扣除非经常性损益后的净利润": [5.8e10, 4.8e10],
    })
    bal = pd.DataFrame({
        "报告期": ["2026-09-30", "2025-09-30"],
        "资产总计": [2.5e11, 2.2e11],
        "负债合计": [5.0e10, 4.5e10],
        "所有者权益合计": [2.0e11, 1.75e11],
        "流动资产合计": [1.5e11, 1.3e11],
        "流动负债合计": [4.5e10, 4.0e10],
        "实收资本(或股本)": [1.256e9, 1.256e9],
    })
    cash = pd.DataFrame({
        "报告期": ["2026-09-30", "2025-09-30"],
        "经营活动产生的现金流量净额": [6.5e10, 5.5e10],
        "每股经营活动产生的现金流量净额": [51.7, 43.8],
    })
    return {"income": inc, "balance": bal, "cash": cash}


def _patch_w4b_all_ok(monkeypatch):
    """五源齐备（basic/spot/kline/income/balance/cash），用于 ok 信封真值断言。"""
    monkeypatch.setattr(rr, "_w4b_basic", lambda code: _w4b_fake_basic())
    monkeypatch.setattr(rr, "_w4b_spot", lambda code: _w4b_fake_spot())
    monkeypatch.setattr(rr, "_w4b_kline", lambda code, period="daily": _w4b_fake_kline())
    _tables = _w4b_fake_fin_tables()
    monkeypatch.setattr(rr, "_w4b_financial", lambda code, rt: _tables.get(rt))
    monkeypatch.setattr(rr, "_w4b_abstract_ded", lambda code: None)  # 防端点真联网调摘要源


def _patch_w4b_all_fail(monkeypatch):
    """所有源失败（返回 None）—— 诚实降级态：字段 null / rows [] / date null / status ok。"""
    monkeypatch.setattr(rr, "_w4b_basic", lambda code: None)
    monkeypatch.setattr(rr, "_w4b_spot", lambda code: None)
    monkeypatch.setattr(rr, "_w4b_kline", lambda code, period="daily": None)
    monkeypatch.setattr(rr, "_w4b_financial", lambda code, rt: None)
    monkeypatch.setattr(rr, "_w4b_abstract_ded", lambda code: None)  # 防端点真联网调摘要源


# ───────────── 端点 1：GET /api/v2/read/fundamentals ─────────────

def test_fundamentals_requires_token(client):
    """无 token -> 401（鉴权闸门先于参数校验与取数，零网络）。"""
    assert client.get("/api/v2/read/fundamentals?code=600519").status_code == 401


def test_fundamentals_ok_envelope(client, token, monkeypatch):
    """五源齐备 -> 标准 ok 信封 + 契约字段齐全 + perf 9 字段真值 + 双日期独立。"""
    _patch_w4b_all_ok(monkeypatch)
    resp = client.get("/api/v2/read/fundamentals?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    for k in ("code", "name", "industry", "price", "pe_ttm", "market_cap",
              "spot_date", "kline_date", "perf", "priceDomain", "date", "note"):
        assert k in d, f"data 缺字段 {k}: {d}"
    assert d["code"] == "600519" and d["name"] == "贵州茅台" and d["industry"] == "白酒"
    assert d["price"] == 1688.0 and d["pe_ttm"] == 28.1 and d["market_cap"] == 21000.0
    assert d["priceDomain"] == "market" and d["note"] == _W4B_OK_NOTE
    assert d["spot_date"] == "2026-11-07" and d["kline_date"] == "2026-11-07"
    assert d["date"] == d["spot_date"]  # date 明确取 spot_date
    assert set(d["perf"].keys()) == {
        "revenue_yi", "revenue_yoy", "net_profit_yi", "profit_yoy",
        "gross_margin", "roe", "alr", "current_ratio", "equity_ratio",
    }
    assert d["perf"]["revenue_yi"] == 1200.0  # 1.2e11 / 1e8，真实计算非编造
    assert d["perf"]["net_profit_yi"] == 600.0
    assert d["perf"]["roe"] == 30.0 and d["perf"]["alr"] == 20.0


def test_fundamentals_invalid_and_missing_code(client, token):
    """非法 / 缺失 code -> 400 invalid_param（校验先于取数，零网络）。"""
    for qs in ("?code=abc", "?code=60051", "?code=6005199", "?code=60051x", ""):
        resp = client.get(f"/api/v2/read/fundamentals{qs}", headers=_auth(token))
        assert resp.status_code == 400, f"{qs}: {resp.status_code}"
        obj = resp.get_json()
        assert obj["status"] == "error" and obj["code"] == "invalid_param", obj


def test_fundamentals_source_exception_honest_degradation(client, token, monkeypatch):
    """某源抛异常 -> 对应字段 null 且 status 仍 ok（fetch_many._safe 吞异常，绝不 500）。"""
    _patch_w4b_all_ok(monkeypatch)

    def boom(code):
        raise RuntimeError("get_fundamentals timeout")

    monkeypatch.setattr(rr, "_w4b_basic", boom)
    resp = client.get("/api/v2/read/fundamentals?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    assert d["name"] is None and d["industry"] is None and d["price"] is None
    assert d["pe_ttm"] is None and d["market_cap"] is None
    # 其余源不受影响：spot_date / perf 仍有真值（逐字段独立降级）
    assert d["spot_date"] == "2026-11-07" and d["perf"]["revenue_yi"] == 1200.0


def test_fundamentals_all_sources_fail_honest(client, token, monkeypatch):
    """全源失败 -> status 仍 ok，所有字段 null、perf 全 None、date null（不用 now()）。"""
    _patch_w4b_all_fail(monkeypatch)
    resp = client.get("/api/v2/read/fundamentals?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    for k in ("name", "industry", "price", "pe_ttm", "market_cap",
              "spot_date", "kline_date", "date"):
        assert d[k] is None, f"{k} 必须 null，禁止 now()/补 0 兜底: {d[k]}"
    assert all(v is None for v in d["perf"].values()), d["perf"]
    assert d["priceDomain"] == "market"  # 常量字段保留


def test_fundamentals_nan_inf_sanitized(client, token, monkeypatch):
    """basic 含 NaN/Inf -> 响应清洗为 null，body 不含裸 NaN/Infinity 字面量。"""
    _patch_w4b_all_ok(monkeypatch)
    bad = _w4b_fake_basic()
    bad["price"] = float("nan")
    bad["pe_ttm"] = float("inf")
    monkeypatch.setattr(rr, "_w4b_basic", lambda code: bad)
    resp = client.get("/api/v2/read/fundamentals?code=600519", headers=_auth(token))
    body = resp.get_data(as_text=True)
    assert "NaN" not in body and "Infinity" not in body, body[:300]
    d = resp.get_json()["data"]
    assert d["price"] is None and d["pe_ttm"] is None, d


def test_fundamentals_date_never_now_and_spot_independent(client, token, monkeypatch):
    """spot 失败而 kline 成功：date 必须 null（不用 now()、不用 kline_date 顶替），
    kline_date 仍独立有值 —— 验证契约「两者独立、禁止互相兜底」。"""
    _patch_w4b_all_ok(monkeypatch)
    monkeypatch.setattr(rr, "_w4b_spot", lambda code: None)  # spot 取数失败
    d = client.get("/api/v2/read/fundamentals?code=600519",
                   headers=_auth(token)).get_json()["data"]
    assert d["spot_date"] is None and d["date"] is None, d
    assert d["kline_date"] == "2026-11-07", "kline_date 不受 spot 失败影响，但不得顶替 date"
    assert d["perf"]["revenue_yi"] == 1200.0  # 财务源仍正常


# ───────────── 端点 2：GET /api/v2/read/financials ─────────────

def test_financials_requires_token(client):
    assert client.get("/api/v2/read/financials?code=600519").status_code == 401


def test_financials_ok_envelope(client, token, monkeypatch):
    """三表齐备 -> ok 信封 + rows 真实列名 + 倒序 + date=最新报告期 + report 默认 income。"""
    _patch_w4b_all_ok(monkeypatch)
    resp = client.get("/api/v2/read/financials?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    for k in ("code", "report", "rows", "date", "note"):
        assert k in d, f"data 缺字段 {k}: {d}"
    assert d["code"] == "600519" and d["report"] == "income" and d["note"] == _W4B_OK_NOTE
    assert isinstance(d["rows"], list) and len(d["rows"]) == 2, d["rows"]
    r0 = d["rows"][0]
    for col in ("报告期", "标签", "营业总收入", "归母净利润", "扣非净利润", "每股收益",
                "净资产收益率", "销售净利率", "销售毛利率", "资产负债率", "每股经营现金流"):
        assert col in r0, f"rows 缺契约列 {col}: {list(r0.keys())}"
    assert any(c.endswith("_同比") for c in r0) and any(c.endswith("_环比") for c in r0)
    assert d["date"] == "2026-09-30" == r0["报告期"]  # 权威数据日 = 最新报告期
    assert r0["营业总收入"] == 1200.0  # 真实计算，非编造演示行


def test_financials_invalid_code_and_report(client, token):
    """非法 / 缺 code、非法 report -> 400 invalid_param（校验先于取数）。"""
    for qs in ("?code=abc", "?code=60051", ""):
        resp = client.get(f"/api/v2/read/financials{qs}", headers=_auth(token))
        assert resp.status_code == 400, f"{qs}: {resp.status_code}"
        assert resp.get_json()["code"] == "invalid_param", qs
    resp = client.get("/api/v2/read/financials?code=600519&report=foo", headers=_auth(token))
    assert resp.status_code == 400 and resp.get_json()["code"] == "invalid_param", resp.get_json()


def test_financials_report_variants_echo(client, token, monkeypatch):
    """report ∈{income,balance,cash} 均合法并原样回显（零网络）。"""
    _patch_w4b_all_ok(monkeypatch)
    for rep in ("income", "balance", "cash", "INCOME"):
        resp = client.get(f"/api/v2/read/financials?code=600519&report={rep}",
                          headers=_auth(token))
        assert resp.status_code == 200, f"{rep}: {resp.status_code}"
        d = resp.get_json()["data"]
        assert d["report"] == rep.lower(), d


def test_financials_partial_source_degrades(client, token, monkeypatch):
    """balance/cash 失败 -> 跨表衍生列为 null，income 相关列仍有值，status ok（不补 0）。"""
    _patch_w4b_all_ok(monkeypatch)
    _tables = _w4b_fake_fin_tables()
    monkeypatch.setattr(rr, "_w4b_financial",
                        lambda code, rt: _tables.get(rt) if rt == "income" else None)
    obj = client.get("/api/v2/read/financials?code=600519",
                     headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    rows = obj["data"]["rows"]
    assert rows, "income 在 -> 仍应产出 rows（按报告期）"
    assert rows[0]["营业总收入"] == 1200.0, rows[0]
    assert rows[0]["资产负债率"] is None, "balance 缺失 -> 资产负债率必须 null，禁止补 0"


def test_financials_all_sources_fail_honest(client, token, monkeypatch):
    """三表全失败 -> rows=[]、date=null、status ok（不造演示行、不用 now()）。"""
    _patch_w4b_all_fail(monkeypatch)
    obj = client.get("/api/v2/read/financials?code=600519",
                     headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    assert obj["data"]["rows"] == [] and obj["data"]["date"] is None, obj["data"]


def test_financials_nan_inf_sanitized(client, token, monkeypatch):
    """rows 含原生 NaN/Inf -> _sanitize 洗成 null，body 不含裸字面量。"""
    _patch_w4b_all_ok(monkeypatch)
    monkeypatch.setattr(rr, "_w4b_financial_rows", lambda inc, bal, cash, ded_series=None: [
        {"报告期": "2026-09-30", "营业总收入": float("nan"),
         "归母净利润": float("inf"), "资产负债率": 20.0},
    ])
    resp = client.get("/api/v2/read/financials?code=600519", headers=_auth(token))
    body = resp.get_data(as_text=True)
    assert "NaN" not in body and "Infinity" not in body, body[:300]
    d = resp.get_json()["data"]
    assert d["rows"][0]["营业总收入"] is None and d["rows"][0]["归母净利润"] is None, d
    assert d["date"] == "2026-09-30", d


def test_financials_limit_truncates(client, token, monkeypatch):
    """limit=1 -> 仅最新 1 行（倒序截断），date 仍为最新报告期。"""
    _patch_w4b_all_ok(monkeypatch)
    d = client.get("/api/v2/read/financials?code=600519&limit=1",
                   headers=_auth(token)).get_json()["data"]
    assert len(d["rows"]) == 1 and d["rows"][0]["报告期"] == "2026-09-30", d
    assert d["date"] == "2026-09-30", d


# ───────────── 端点 2 补充：扣非净利润摘要源兜底 ─────────────

def test_financials_ded_abstract_fallback(client, token, monkeypatch):
    """利润表无扣非科目 -> 摘要补充源兜底：rows 扣非真值 + note 标注真实来源（不冒充主表）。"""
    import pandas as pd
    _patch_w4b_all_ok(monkeypatch)
    tables = _w4b_fake_fin_tables()
    inc_no_ded = tables["income"].drop(columns=["扣除非经常性损益后的净利润"])
    monkeypatch.setattr(rr, "_w4b_financial",
                        lambda code, rt: {**tables, "income": inc_no_ded}.get(rt))
    ded = pd.Series({pd.Timestamp("2026-09-30"): 5.9e10,
                     pd.Timestamp("2025-09-30"): 4.9e10})
    monkeypatch.setattr(rr, "_w4b_abstract_ded", lambda code: ded)
    obj = client.get("/api/v2/read/financials?code=600519", headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    rows = d["rows"]
    assert rows and rows[0]["报告期"] == "2026-09-30", d
    assert rows[0]["扣非净利润"] == 590.0, rows[0]  # 5.9e10 / 1e8，真值非编造
    assert rows[0]["扣非净利润_同比"] == 20.41, rows[0]  # (5.9-4.9)/4.9 真实计算
    assert "新浪财务摘要" in d["note"] and "利润表主表无此科目" in d["note"], d["note"]


def test_financials_ded_absent_honest(client, token, monkeypatch):
    """补充源也拿不到 -> 扣非净利润 None（诚实 null，不补 0）、note 不标注摘要来源。"""
    _patch_w4b_all_ok(monkeypatch)
    tables = _w4b_fake_fin_tables()
    inc_no_ded = tables["income"].drop(columns=["扣除非经常性损益后的净利润"])
    monkeypatch.setattr(rr, "_w4b_financial",
                        lambda code, rt: {**tables, "income": inc_no_ded}.get(rt))
    monkeypatch.setattr(rr, "_w4b_abstract_ded", lambda code: None)
    d = client.get("/api/v2/read/financials?code=600519",
                   headers=_auth(token)).get_json()["data"]
    rows = d["rows"]
    assert rows and rows[0]["扣非净利润"] is None, rows[0]
    assert "新浪财务摘要" not in d["note"], d["note"]


def test_w4b_rows_ded_fallback_no_extra_periods():
    """纯函数级：利润表无扣非列 + ded 兜底生效；摘要独有报告期禁止造行（行主轴以三表为准）。"""
    import pandas as pd
    tables = _w4b_fake_fin_tables()
    inc = tables["income"].drop(columns=["扣除非经常性损益后的净利润"])
    ded = pd.Series({
        pd.Timestamp("2026-09-30"): 5.9e10,
        pd.Timestamp("2025-09-30"): 4.9e10,
        pd.Timestamp("2026-06-30"): 3.9e10,  # 摘要独有报告期，禁止为其造行
    })
    rows = rr._w4b_financial_rows(inc, tables["balance"], tables["cash"], ded_series=ded)
    periods = [r["报告期"] for r in rows]
    assert "2026-06-30" not in periods, periods
    assert len(rows) == 2, periods
    by_period = {r["报告期"]: r for r in rows}
    assert by_period["2026-09-30"]["扣非净利润"] == 590.0, by_period["2026-09-30"]
    assert by_period["2025-09-30"]["扣非净利润"] == 490.0, by_period["2025-09-30"]


def test_w4b_rows_income_ded_column_preferred():
    """纯函数级：利润表自带扣非列 -> 优先利润表真值，ded_series 不顶替。"""
    import pandas as pd
    tables = _w4b_fake_fin_tables()
    ded = pd.Series({pd.Timestamp("2026-09-30"): 9.9e10})
    rows = rr._w4b_financial_rows(tables["income"], tables["balance"], tables["cash"],
                                  ded_series=ded)
    by_period = {r["报告期"]: r for r in rows}
    # 利润表 5.8e10 -> 580.0 亿；摘要 9.9e10 不得顶替
    assert by_period["2026-09-30"]["扣非净利润"] == 580.0, by_period["2026-09-30"]


def _w4b_fake_fin_tables_12():
    """12 期 fake 三表（倒序 2023-12-31..2026-09-30），供同比窗口契约测试。"""
    import pandas as pd
    periods = ["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30",
               "2025-06-30", "2025-03-31", "2024-12-31", "2024-09-30", "2024-06-30",
               "2024-03-31", "2023-12-31"]
    n = len(periods)
    inc = pd.DataFrame({
        "报告期": periods,
        "营业总收入": [1.0e11 + i * 5e9 for i in range(n)],
        "净利润": [5.0e10 + i * 2e9 for i in range(n)],
        "营业成本": [0.9e10] * n,
        "基本每股收益": [40.0] * n,
        "扣除非经常性损益后的净利润": [4.8e10 + i * 1e9 for i in range(n)],
    })
    bal = pd.DataFrame({
        "报告期": periods,
        "资产总计": [2.5e11] * n,
        "负债合计": [5.0e10] * n,
        "所有者权益合计": [2.0e11] * n,
        "流动资产合计": [1.5e11] * n,
        "流动负债合计": [4.5e10] * n,
        "实收资本(或股本)": [1.256e9] * n,
    })
    cash = pd.DataFrame({
        "报告期": periods,
        "经营活动产生的现金流量净额": [6.5e10] * n,
        "每股经营活动产生的现金流量净额": [51.7] * n,
    })
    return {"income": inc, "balance": bal, "cash": cash}


def test_financials_yoy_complete_in_displayed_window(client, token, monkeypatch):
    """同比折线补齐契约：源 12 期 + 默认展示 8 期 -> 窗口内全部报告期同比非 null。

    真因回归锁：fetch_financial 旧版硬编码 head(8)，8 期窗口前 4 期无去年同期
    -> _compute_yoy 算不出 -> 同比 NaN -> 前端折线前段断线。深取后 yoy 在
    截断前按全量期数计算，展示窗口内不再有缺口。
    """
    _patch_w4b_all_ok(monkeypatch)
    t12 = _w4b_fake_fin_tables_12()
    monkeypatch.setattr(rr, "_w4b_financial", lambda code, rt: t12.get(rt))
    obj = client.get("/api/v2/read/financials?code=600519", headers=_auth(token)).get_json()
    assert obj["status"] == "ok", obj
    rows = obj["data"]["rows"]
    assert len(rows) == 8, f"默认 limit=8 应截断为 8 期: {len(rows)}"
    missing = [r["报告期"] for r in rows if r.get("营业总收入_同比") is None]
    assert missing == [], f"默认 8 期窗口内同比缺口（折线断点）: {missing}"
    # 环比同样要求窗口内全齐（_compute_qoq 相邻期口径，深取后必然满足）
    missing_qoq = [r["报告期"] for r in rows if r.get("营业总收入_环比") is None]
    assert missing_qoq == [], f"默认 8 期窗口内环比缺口: {missing_qoq}"


# ───────────── 端点 3：GET /api/v2/read/stock-kline ─────────────

def test_stock_kline_requires_token(client):
    assert client.get("/api/v2/read/stock-kline?code=600519").status_code == 401


def test_stock_kline_ok_envelope(client, token, monkeypatch):
    """kline 齐备 -> ok 信封 + 英文列 + rows 按 date 升序 + date=末根[:10]。"""
    _patch_w4b_all_ok(monkeypatch)
    resp = client.get("/api/v2/read/stock-kline?code=600519", headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    obj = resp.get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    d = obj["data"]
    for k in ("code", "period", "rows", "date", "note"):
        assert k in d, f"data 缺字段 {k}: {d}"
    assert d["code"] == "600519" and d["period"] == "daily" and d["note"] == _W4B_OK_NOTE
    assert len(d["rows"]) == 3, d["rows"]
    for col in ("date", "open", "close", "high", "low", "volume"):
        assert col in d["rows"][0], f"rows 缺英文列 {col}: {list(d['rows'][0].keys())}"
    assert [r["date"] for r in d["rows"]] == ["2026-11-05", "2026-11-06", "2026-11-07"]
    assert d["date"] == "2026-11-07", d  # 权威数据日 = 最后一根


def test_stock_kline_invalid_code_and_period(client, token):
    """非法 / 缺 code、非法 period -> 400 invalid_param。"""
    for qs in ("?code=abc", "?code=60051", ""):
        resp = client.get(f"/api/v2/read/stock-kline{qs}", headers=_auth(token))
        assert resp.status_code == 400, f"{qs}: {resp.status_code}"
        assert resp.get_json()["code"] == "invalid_param", qs
    resp = client.get("/api/v2/read/stock-kline?code=600519&period=tick", headers=_auth(token))
    assert resp.status_code == 400 and resp.get_json()["code"] == "invalid_param", resp.get_json()


def test_stock_kline_source_fail_honest(client, token, monkeypatch):
    """kline 失败 -> rows=[]、date=null、status ok（不用 now()、不 500）。"""
    _patch_w4b_all_fail(monkeypatch)
    obj = client.get("/api/v2/read/stock-kline?code=600519",
                     headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    assert obj["data"]["rows"] == [] and obj["data"]["date"] is None, obj["data"]


def test_stock_kline_nan_inf_sanitized(client, token, monkeypatch):
    """端点存在主因：kline 含原生 NaN/Inf -> _sanitize 洗成 null，body 无裸字面量
    （/api/kline 直接 df.to_dict 有 NaN 裸奔风险，本端点必须修复）。"""
    _patch_w4b_all_ok(monkeypatch)
    monkeypatch.setattr(rr, "_w4b_kline",
                        lambda code, period="daily": _w4b_fake_kline(with_bad=True))
    resp = client.get("/api/v2/read/stock-kline?code=600519", headers=_auth(token))
    body = resp.get_data(as_text=True)
    assert "NaN" not in body and "Infinity" not in body, body[:300]
    rows = resp.get_json()["data"]["rows"]
    mid = next(r for r in rows if r["date"] == "2026-11-06")
    assert mid["close"] is None and mid["open"] is None, mid


def test_stock_kline_limit_ascending(client, token, monkeypatch):
    """limit=2 -> tail(2) 取最近 2 根且仍升序，date 仍为末根。"""
    _patch_w4b_all_ok(monkeypatch)
    d = client.get("/api/v2/read/stock-kline?code=600519&limit=2",
                   headers=_auth(token)).get_json()["data"]
    assert [r["date"] for r in d["rows"]] == ["2026-11-06", "2026-11-07"], d["rows"]
    assert d["date"] == "2026-11-07", d


def test_stock_kline_date_never_now(client, token, monkeypatch):
    """全源失败：date 必须 null，绝不拿 datetime.now() 兜底。"""
    _patch_w4b_all_fail(monkeypatch)
    d = client.get("/api/v2/read/stock-kline?code=600519",
                   headers=_auth(token)).get_json()["data"]
    assert d["date"] is None and d["rows"] == [], d


# ───────────── 并发超时降级（照 six-dim parallel_timeout_degrades）─────────────

def test_w4b_parallel_timeout_degrades(client, token, monkeypatch):
    """fetch_many 整批超时/未完成项（预填 None）-> 三端点均诚实降级、status ok、
    date=null、绝不 500 / 补 0 / now() 兜底。"""
    def fake_fetch_many(tasks, max_workers=None, timeout=None):
        return {key: None for key, _ in tasks}  # 全部超时未完成

    monkeypatch.setattr("modules.fetch_parallel.fetch_many", fake_fetch_many)

    obj = client.get("/api/v2/read/fundamentals?code=600519",
                     headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    assert obj["data"]["date"] is None and obj["data"]["spot_date"] is None, obj["data"]
    assert all(v is None for v in obj["data"]["perf"].values()), obj["data"]["perf"]

    obj = client.get("/api/v2/read/financials?code=600519",
                     headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["data"]["rows"] == [] and obj["data"]["date"] is None, obj

    obj = client.get("/api/v2/read/stock-kline?code=600519",
                     headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["data"]["rows"] == [] and obj["data"]["date"] is None, obj


# ───────────── 磁盘 openapi.json 覆盖（照 test_six_dim_in_frontend_spec_file）─────────────

def test_w4b_in_frontend_spec_file():
    """磁盘 frontend-v2/spec/openapi.json 必须覆盖三个新 path 且标注 BearerAuth。"""
    path = os.path.join(PROJECT_ROOT, "frontend-v2", "spec", "openapi.json")
    with open(path, "r", encoding="utf-8") as f:
        spec = json.load(f)
    for base in ("/api/v2/read/fundamentals", "/api/v2/read/financials",
                 "/api/v2/read/stock-kline"):
        node = spec["paths"].get(base)
        assert node is not None and "get" in node, f"spec 缺 {base}"
        assert node["get"].get("security") == [{"BearerAuth": []}], f"{base} 未标注鉴权"


def test_factor_analysis_endpoint(client, token, monkeypatch):
    """factor-analysis：有效标的≥3 -> 200 + status=ok（含 ic_summary/layered_cum/long_short_cum）；
    有效标的<3 -> status=error（insufficient_data），诚实不编造、不补零。"""
    import pandas as pd
    import modules.page_utils as pu

    def _fake_df(code=None):
        n = 61
        idx = pd.date_range("2026-01-01", periods=n, freq="D")
        # 每只标的斜率不同 -> 截面上有差异（rank_ic 要求截面 nunique≥2，否则为 NaN）。
        slope = 1 + ((int(str(code or "0")[-3:]) % 50) / 100.0)
        close = [100 + slope * (i + (i % 7)) for i in range(n)]
        return pd.DataFrame({"日期": idx, "收盘": close})

    monkeypatch.setattr(pu, "hist_cached", _fake_df)

    # 1) 充分数据：3 只标的 + n_layers=3（≤标的数，可分层）-> ok 信封 + 三层图表数据
    resp = client.get(
        "/api/v2/read/factor-analysis?codes=600519,000001,300750&days=60&factor=momentum&n_layers=3&forward=1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["factor"] == "momentum" and d["n_layers"] == 3
    assert isinstance(d["ic_summary"], dict) and (d["ic_summary"].get("n") or 0) >= 1
    assert len(d["layered_cum"]) >= 1
    assert len(d["long_short_cum"]) >= 1
    # 诚实红线：数值缺失应为 null，绝不允许补 0（ic_summary.n 为真实样本数，非 0）
    assert d["ic_summary"]["n"] != 0

    # 1b) 修复回归：4 只标的 + n_layers=5（标的<分层数）-> 仍出分层/多空，且 n_layers_used 为真实层数
    resp1b = client.get(
        "/api/v2/read/factor-analysis?codes=600519,000001,300750,000021&days=60&factor=momentum&n_layers=5&forward=1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp1b.status_code == 200, resp1b.get_data(as_text=True)
    d1b = resp1b.get_json()["data"]
    assert d1b["n_layers"] == 5 and d1b["n_layers_used"] <= 4, d1b
    assert len(d1b["layered_cum"]) >= 1, "4 只标的配 5 层，分层曲线不应为空"
    assert len(d1b["long_short_cum"]) >= 1, "多空曲线不应为空"
    assert d1b.get("layer_note"), "实际分层数<请求层数时须诚实说明"

    # 2) 不足 3 只标的 -> 诚实 error，不给出因子结论
    resp2 = client.get(
        "/api/v2/read/factor-analysis?codes=600519&days=60",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp2.status_code == 200
    body2 = resp2.get_json()
    assert body2["status"] == "error"
    assert body2["code"] == "insufficient_data"


def test_backtest_endpoint(client, token, monkeypatch):
    """backtest：有效取数 -> 200 + status=ok（含 summary/equity_curve/trades）；
    取数为空 -> status=error（insufficient_data），诚实不编造、不补零；
    ticker 非法 -> 400 invalid_param。"""
    import pandas as pd
    from modules.backtest import Backtester
    from modules.backtest_result import BacktestResult
    import backend.api.read_routes as rr

    # 旁路遥测替换掉：本测试不写真实 data/backtest_runs.json（那是老板的运行时数据）。
    monkeypatch.setattr(rr, "_record_backtest_run", lambda params, summary: None)

    n = 30
    idx = pd.date_range("2024-01-02", periods=n, freq="B")
    # 单调上行 + 轻微波动 -> 有正收益、有回撤，足以撑起 summary 与曲线。
    close = [100 + i * 1.5 + (i % 3) for i in range(n)]
    df = pd.DataFrame({
        "date": idx,
        "close": close,
        "position": [1] * n,
        "cash": [0.0] * n,
        "total_asset": [100000 + i * 150.0 for i in range(n)],
        "cumulative_return": [i * 0.15 for i in range(n)],
        "daily_return": [0.15] * n,
        "drawdown": [-0.5 * (i % 5) for i in range(n)],
    })
    trades = [{
        "entry_date": idx[0], "exit_date": idx[5],
        "entry_price": 100.0, "exit_price": 108.0,
        "profit_pct": 7.5, "exit_reason": "止盈", "bars_held": 5,
    }]

    def _fake_run(ticker, start, end, strategy="multi_factor", **kw):
        return BacktestResult(ticker, strategy, df, 100000, trades)

    monkeypatch.setattr(Backtester, "run", staticmethod(_fake_run))

    # 1) 充分数据 -> ok 信封 + summary/曲线/交易
    resp = client.get(
        "/api/v2/read/backtest?ticker=600519&start=2024-01-01&end=2024-12-31&strategy=multi_factor",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["ticker"] == "600519" and d["strategy"] == "multi_factor"
    assert d["total_return_pct"] is not None and d["total_return_pct"] != 0
    assert d["sharpe_ratio"] is not None
    assert len(d["equity_curve"]) == n
    assert d["equity_curve"][-1]["date"] == str(idx[-1])[:10]
    assert len(d["trades"]) == 1
    assert d["trades"][0]["exit_reason"] == "止盈"

    # 2) 取数为空（df.empty）-> 诚实 error
    def _fake_run_empty(ticker, start, end, strategy="multi_factor", **kw):
        return BacktestResult(ticker, strategy, pd.DataFrame(), 100000, [])

    monkeypatch.setattr(Backtester, "run", staticmethod(_fake_run_empty))
    resp2 = client.get(
        "/api/v2/read/backtest?ticker=600519&start=2024-01-01&end=2024-12-31",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp2.status_code == 200
    body2 = resp2.get_json()
    assert body2["status"] == "error"
    assert body2["code"] == "insufficient_data"

    # 3) ticker 非法 -> 400 invalid_param
    resp3 = client.get(
        "/api/v2/read/backtest?ticker=abc&start=2024-01-01&end=2024-12-31",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp3.status_code == 400
    assert resp3.get_json()["code"] == "invalid_param"


def test_backtest_endpoint_records_run_with_single_source_cost(client, token, monkeypatch):
    """v2 回测成功 → 写 run 记录，且记录的成本 == 实际传给引擎的成本 == trading_costs 单源。

    T-1323：费率单源化后，记录若不带成本，就无法解释「同标的/区间/策略为何收益不同」；
    记录值若与传参不一致（比如记录常量但调用用默认值），等于谎报。
    """
    import pandas as pd
    from modules.backtest import Backtester
    from modules.backtest_result import BacktestResult
    from modules import trading_costs as tc
    import backend.api.read_routes as rr

    n = 10
    idx = pd.date_range("2024-01-02", periods=n, freq="B")
    df = pd.DataFrame({
        "date": idx,
        "close": [100 + i for i in range(n)],
        "position": [1] * n,
        "cash": [0.0] * n,
        "total_asset": [100000 + i * 100.0 for i in range(n)],
        "cumulative_return": [i * 0.1 for i in range(n)],
        "daily_return": [0.1] * n,
        "drawdown": [0.0] * n,
    })
    engine_kwargs: dict = {}

    def _fake_run(ticker, start, end, strategy="multi_factor", **kw):
        engine_kwargs.update(kw)
        return BacktestResult(ticker, strategy, df, 100000, [])

    monkeypatch.setattr(Backtester, "run", staticmethod(_fake_run))
    recorded: list = []
    monkeypatch.setattr(rr, "_record_backtest_run",
                        lambda params, summary: recorded.append((params, summary)))

    resp = client.get(
        "/api/v2/read/backtest?ticker=600519&start=2024-01-01&end=2024-12-31&strategy=dual_trend",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    assert resp.get_json()["status"] == "ok"

    # 传到引擎的成本 == 单源常量（不是默认值兜底，命名明确才不会漂移）
    assert engine_kwargs["commission"] == tc.COMMISSION_RATE
    assert engine_kwargs["slippage_pct"] == tc.SLIPPAGE_RATE
    assert engine_kwargs["stamp_tax_pct"] == tc.STAMP_TAX_RATE

    assert len(recorded) == 1, recorded
    params, summary = recorded[0]
    assert params["commission"] == tc.COMMISSION_RATE
    assert params["slippage_pct"] == tc.SLIPPAGE_RATE
    assert params["stamp_tax_pct"] == tc.STAMP_TAX_RATE
    assert params["ticker"] == "600519" and params["strategy"] == "dual_trend"
    assert params["start"] == "2024-01-01" and params["end"] == "2024-12-31"
    assert params["source"] == "v2-read-backtest"
    assert params["initial_capital"] is not None, "本金也要落盘，否则无法复现"
    assert summary, "summary 不能为空（历史记录的价值就在于可回溯指标）"


def test_backtest_endpoint_skips_record_when_data_empty(client, token, monkeypatch):
    """取数为空 → 不写 run 记录：没跑成不算一次运行，绝不能留下编造的历史。"""
    import pandas as pd
    from modules.backtest import Backtester
    from modules.backtest_result import BacktestResult
    import backend.api.read_routes as rr

    def _fake_run_empty(ticker, start, end, strategy="multi_factor", **kw):
        return BacktestResult(ticker, strategy, pd.DataFrame(), 100000, [])

    monkeypatch.setattr(Backtester, "run", staticmethod(_fake_run_empty))
    recorded: list = []
    monkeypatch.setattr(rr, "_record_backtest_run",
                        lambda params, summary: recorded.append((params, summary)))

    resp = client.get(
        "/api/v2/read/backtest?ticker=600519&start=2024-01-01&end=2024-12-31",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.get_json()["code"] == "insufficient_data"
    assert recorded == [], recorded


def test_record_backtest_run_swallows_write_failure(monkeypatch):
    """注册表写失败只留日志、不向上抛：旁路遥测绝不能拖垮回测响应。"""
    import modules.backtest_runs as br
    import backend.api.read_routes as rr

    def _boom(**kw):
        raise OSError("disk full")

    monkeypatch.setattr(br, "record_run", _boom)
    rr._record_backtest_run({"ticker": "600519"}, {})  # 不应抛异常


def test_market_panorama_endpoint(client, token, monkeypatch):
    """market-panorama（56 状态机 + 57 全景共享）：regime 可用 -> 200 + status=ok
    （含 regime/slavester_latest/shepherd_series/shepherd_unavailable）；
    regime 不可用 -> status=error（insufficient_data），诚实不编造。"""
    import pandas as pd
    from modules import market_regime as mr
    from modules import shepherd_history as sh

    state_order = ["暴涨", "普涨", "结构牛", "震荡", "恐慌", "暴跌"]
    fake_report = {
        "available": True,
        "data": {"rows": 100, "start": "2020-01-01", "end": "2026-08-21"},
        "latest": {"date": "2026-08-21", "state": "震荡", "confidence": 0.42,
                   "metrics": {"red_ratio": 51.3, "limit_up": 40, "limit_down": 8}},
        "state_distribution": {s: 10 for s in state_order},
        "transition_matrix": {a: {b: 1 / len(state_order) for b in state_order} for a in state_order},
        "analogs": [
            {"date": "2023-05-04", "distance": 1.2, "state": "普涨",
             "metrics": {"red_ratio": 62.0, "limit_up": 55, "limit_down": 3},
             "forward": {"d5": {"avg_red": 55.0, "up_frac": 0.6, "median_delta": 1.1}}},
        ],
    }
    idx = pd.date_range("2026-08-01", periods=5, freq="B")
    fake_df = pd.DataFrame({
        "date": idx, "red_ratio": [50.0, 51.0, 52.0, 49.0, 51.3],
        "limit_up": [30, 35, 40, 28, 40], "limit_down": [10, 8, 9, 12, 8],
        "connect_hl": [5, 6, 7, 4, 6], "zt_fail_ratio": [0.2, 0.18, 0.15, 0.22, 0.19],
    })
    fake_meta = {"available": ["red_ratio", "limit_up"], "unavailable": [("zt_fail_ratio", "该日数据源缺失")]}

    monkeypatch.setattr(mr, "regime_report", lambda k=8: fake_report)
    monkeypatch.setattr(sh, "get_shepherd_indicators", lambda days=60: (fake_df, fake_meta))

    resp = client.get(
        "/api/v2/read/market-panorama?k=8",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["regime"]["latest"]["state"] == "震荡"
    assert d["regime"]["state_distribution"]["震荡"] == 10
    assert len(d["regime"]["analogs"]) == 1
    assert d["shepherd_latest"].get("red_ratio") == 51.3
    assert len(d["shepherd_series"]) == 5
    assert d["shepherd_unavailable"] == [["zt_fail_ratio", "该日数据源缺失"]]
    assert d["date"] == "2026-08-21"

    # 2) regime 不可用 -> 诚实 error
    monkeypatch.setattr(mr, "regime_report", lambda k=8: {"available": False, "reason": "广度历史为空（数据缺失）"})
    resp2 = client.get(
        "/api/v2/read/market-panorama?k=8",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp2.status_code == 200
    body2 = resp2.get_json()
    assert body2["status"] == "error"
    assert body2["code"] == "insufficient_data"


def test_portfolio_endpoint(client, token, monkeypatch):
    """portfolio（45 持仓中心）：持仓充分 -> 200 + status=ok（含 summary/positions/
    attribution/weights/curve）；持仓为空 -> status=error（insufficient_data）；
    计算异常 -> compute_error（诚实降级，不 500）。"""
    import pandas as pd
    from modules import portfolio as pf_mod

    pnl_df = pd.DataFrame([
        {"ticker": "600519", "name": "贵州茅台", "buy_date": "2026-01-02", "buy_price": 1700.0,
         "shares": 100, "remaining_shares": 100, "cost": 170000.0, "current_price": 1800.0,
         "market_value": 180000.0, "realized_pnl": 0.0, "pnl": 10000.0, "pnl_pct": 5.88},
        {"ticker": "000001", "name": "平安银行", "buy_date": "2026-01-03", "buy_price": 12.0,
         "shares": 1000, "remaining_shares": 500, "cost": 6000.0, "current_price": 11.0,
         "market_value": 5500.0, "realized_pnl": 0.0, "pnl": -500.0, "pnl_pct": -8.33},
    ])
    attr_df = pd.DataFrame([
        {"ticker": "600519", "name": "贵州茅台", "pnl": 10000.0, "pnl_pct": 5.88, "contribution": 104.17},
        {"ticker": "000001", "name": "平安银行", "pnl": -500.0, "pnl_pct": -8.33, "contribution": -4.17},
    ])
    summary = {"total_cost": 176000.0, "total_market_value": 185500.0, "total_pnl": 9500.0,
               "total_pnl_pct": 5.4, "position_count": 2}

    class _Fetcher:
        @staticmethod
        def get_daily(symbol, start=None, end=None):
            n = 20
            idx = pd.date_range("2026-01-01", periods=n, freq="B")
            return pd.DataFrame({"close": [100.0 + i for i in range(n)]}, index=idx)

    class _FakePM:
        fetcher = _Fetcher()

        def calc_pnl(self):
            return pnl_df

        def summary(self):
            return summary

        def pnl_attribution(self):
            return attr_df

    monkeypatch.setattr(pf_mod, "PortfolioManager", _FakePM)

    # 1) 充分持仓 -> ok 信封 + 全字段
    resp = client.get(
        "/api/v2/read/portfolio",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["summary"]["position_count"] == 2
    assert len(d["positions"]) == 2
    assert d["positions"][0]["current_price"] == 1800.0
    # 市值占比之和应≈100（此处 180000/185500*100）
    assert abs(sum(w["weight_pct"] for w in d["weights"]) - 100.0) < 1e-6
    assert len(d["attribution"]) == 2
    # 净值曲线尽力而为：两标的同序列 -> 公共日期≥2
    assert d["curve_available"] is True
    assert len(d["curve"]) >= 2
    assert d["curve"][0]["portfolio"] is not None

    # 2) 持仓为空 -> 诚实 insufficient_data
    class _FakeEmpty:
        fetcher = _Fetcher()

        def calc_pnl(self):
            return pd.DataFrame()

        def summary(self):
            return {"total_cost": 0, "total_market_value": 0, "total_pnl": 0,
                    "total_pnl_pct": 0, "position_count": 0}

        def pnl_attribution(self):
            return pd.DataFrame()

    monkeypatch.setattr(pf_mod, "PortfolioManager", _FakeEmpty)
    resp2 = client.get(
        "/api/v2/read/portfolio",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp2.status_code == 200
    body2 = resp2.get_json()
    assert body2["status"] == "error"
    assert body2["code"] == "insufficient_data"

    # 3) 计算异常 -> compute_error（不 500）
    class _FakeBoom:
        fetcher = _Fetcher()

        def calc_pnl(self):
            raise RuntimeError("boom")

        def summary(self):
            return {}

        def pnl_attribution(self):
            return pd.DataFrame()

    monkeypatch.setattr(pf_mod, "PortfolioManager", _FakeBoom)
    resp3 = client.get(
        "/api/v2/read/portfolio",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp3.status_code == 200
    body3 = resp3.get_json()
    assert body3["status"] == "error"
    assert body3["code"] == "compute_error"


def test_portfolio_curve_uses_index_api_and_real_dates(client, token, monkeypatch):
    """T-1298：净值曲线三处硬伤一起钉住。

    1) 基准沪深300 必须走 get_index（指数链路）。此前用 get_daily("000300")，
       个股映射把 000300 当深市票（sz.000300 / 0.000300），四源全取不到 →
       基准线恒 None，且每次请求都重试退避（实测 1.7s 全耗在这）。
    2) 日期轴必须是真交易日。此前取 df.index（RangeIndex）→ 曲线 date 变成 "0","1"…，
       前端 x 轴显示行号，多标的还按行号对齐。
    3) 组合线与基准线必须同起点 100。此前组合线多乘 100 起点 10000，基准被压成贴底直线。
    """
    import pandas as pd
    from modules import portfolio as pf_mod

    dates = pd.bdate_range("2026-03-02", periods=20).strftime("%Y-%m-%d").tolist()
    pnl_df = pd.DataFrame([
        {"ticker": "600519", "name": "贵州茅台", "buy_date": "2026-03-02", "buy_price": 1700.0,
         "shares": 100, "remaining_shares": 100, "cost": 170000.0, "current_price": 1800.0,
         "market_value": 180000.0, "realized_pnl": 0.0, "pnl": 10000.0, "pnl_pct": 5.88},
    ])
    attr_df = pd.DataFrame([
        {"ticker": "600519", "name": "贵州茅台", "pnl": 10000.0, "pnl_pct": 5.88, "contribution": 100.0},
    ])
    seen = {"get_index": [], "get_daily": []}

    class _Fetcher:
        @staticmethod
        def get_daily(symbol, start=None, end=None):
            seen["get_daily"].append(symbol)
            if symbol == "000300":  # 指数绝不能走个股接口
                raise AssertionError("沪深300 属指数，必须走 get_index，不得用 get_daily")
            # 真实形态：date 列 + RangeIndex（正是此前把日期当成行号的诱因）
            return pd.DataFrame({"date": dates, "close": [100.0 + i for i in range(len(dates))]})

        @staticmethod
        def get_index(symbol, start=None, end=None):
            seen["get_index"].append(symbol)
            return pd.DataFrame({"date": dates, "close": [4000.0 + i for i in range(len(dates))]})

    class _FakePM:
        fetcher = _Fetcher()

        def calc_pnl(self):
            return pnl_df

        def summary(self):
            return {"total_cost": 170000.0, "total_market_value": 180000.0, "total_pnl": 10000.0,
                    "total_pnl_pct": 5.88, "position_count": 1}

        def pnl_attribution(self):
            return attr_df

    monkeypatch.setattr(pf_mod, "PortfolioManager", _FakePM)
    resp = client.get("/api/v2/read/portfolio", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    d = resp.get_json()["data"]

    assert seen["get_index"] == ["000300"], "基准必须走指数接口"
    assert d["curve_available"] is True
    curve = d["curve"]
    assert len(curve) == len(dates)
    # 1) 日期是真交易日，不是行号
    assert curve[0]["date"] == dates[0], f"日期轴仍是行号：{curve[0]['date']!r}"
    assert curve[-1]["date"] == dates[-1]
    # 2) 两条线同起点 100（此前组合线是 10000）
    assert curve[0]["portfolio"] == 100.0, "组合线起点必须是 100"
    assert curve[0]["benchmark"] == 100.0, "基准线起点必须是 100"
    # 3) 基准线真的有数（此前恒 None）
    assert all(c["benchmark"] is not None for c in curve), "基准线缺失（应取到沪深300）"


def test_portfolio_curve_skips_when_date_close_mismatch(client, token, monkeypatch):
    """日期轴与收盘价不等长 → 宁可不给曲线（curve_available=False），也不给错位曲线。"""
    import pandas as pd
    from modules import portfolio as pf_mod

    pnl_df = pd.DataFrame([
        {"ticker": "600519", "name": "贵州茅台", "buy_date": "2026-03-02", "buy_price": 1700.0,
         "shares": 100, "remaining_shares": 100, "cost": 170000.0, "current_price": 1800.0,
         "market_value": 180000.0, "realized_pnl": 0.0, "pnl": 10000.0, "pnl_pct": 5.88},
    ])

    class _Fetcher:
        @staticmethod
        def get_daily(symbol, start=None, end=None):
            # 5 个日期配 4 个收盘价：长度不等
            return pd.DataFrame({"date": ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06"],
                                 "close": [100.0, 101.0, 102.0, 103.0]})

        @staticmethod
        def get_index(symbol, start=None, end=None):
            raise RuntimeError("不应走到基准取数")

    class _FakePM:
        fetcher = _Fetcher()

        def calc_pnl(self):
            return pnl_df

        def summary(self):
            return {"total_cost": 170000.0, "total_market_value": 180000.0, "total_pnl": 10000.0,
                    "total_pnl_pct": 5.88, "position_count": 1}

        def pnl_attribution(self):
            return pd.DataFrame()

    monkeypatch.setattr(pf_mod, "PortfolioManager", _FakePM)
    resp = client.get("/api/v2/read/portfolio", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    d = resp.get_json()["data"]
    assert d["curve_available"] is False
    assert d["curve"] == [], "长度不等时必须放弃曲线，不得截断拼接"


def test_portfolio_missing_market_value_weight_pct_none(client, token, monkeypatch):
    """持仓市值缺失：缺市值者 weight_pct=None（不补 0、不参与分母），unavailable 标注。"""
    import pandas as pd
    from modules import portfolio as pf_mod

    pnl_df = pd.DataFrame([
        {"ticker": "600519", "name": "贵州茅台", "buy_date": "2026-01-02", "buy_price": 1700.0,
         "shares": 100, "remaining_shares": 100, "cost": 170000.0, "current_price": 1800.0,
         "market_value": 180000.0, "realized_pnl": 0.0, "pnl": 10000.0, "pnl_pct": 5.88},
        {"ticker": "000001", "name": "平安银行", "buy_date": "2026-01-03", "buy_price": 12.0,
         "shares": 1000, "remaining_shares": 500, "cost": 6000.0, "current_price": None,
         "market_value": None, "realized_pnl": 0.0, "pnl": -500.0, "pnl_pct": -8.33},
    ])
    attr_df = pd.DataFrame([
        {"ticker": "600519", "name": "贵州茅台", "pnl": 10000.0, "pnl_pct": 5.88, "contribution": 104.17},
    ])
    summary = {"total_cost": 176000.0, "total_market_value": 180000.0, "total_pnl": 9500.0,
               "total_pnl_pct": 5.4, "position_count": 2}

    class _Fetcher:
        @staticmethod
        def get_daily(symbol, start=None, end=None):
            n = 20
            idx = pd.date_range("2026-01-01", periods=n, freq="B")
            return pd.DataFrame({"close": [100.0 + i for i in range(n)]}, index=idx)

    class _FakePM:
        fetcher = _Fetcher()

        def calc_pnl(self):
            return pnl_df

        def summary(self):
            return summary

        def pnl_attribution(self):
            return attr_df

    monkeypatch.setattr(pf_mod, "PortfolioManager", _FakePM)
    resp = client.get(
        "/api/v2/read/portfolio",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    d = resp.get_json()["data"]
    assert len(d["weights"]) == 2
    by_ticker = {w["ticker"]: w["weight_pct"] for w in d["weights"]}
    assert by_ticker["600519"] == 100.0
    assert by_ticker["000001"] is None  # 缺市值者不补 0
    assert d["unavailable"] == ["market_value_missing"]
    # 有市值的标的权重和为 100，不被缺市值者稀释
    assert sum(v for v in by_ticker.values() if v is not None) == 100.0


def test_fund_flow_endpoint(client, token, monkeypatch):
    """fund-flow（35 资金流向）：四块取数充分 -> 200 + status=ok，各块 available=True；
    取数为空 -> 该块 available=False（诚实降级，不 500、不补 0）；异常 -> 仍 200（不 500）。"""
    import pandas as pd
    from modules import fundflow as ff_mod
    from modules import margin_trading as mt_mod

    nb = {
        "boards": [{"板块": "沪股通", "资金方向": "北向", "成交净买额": 1.2e8, "资金净流入": 3.4e8,
                    "上涨数": 300, "下跌数": 150, "指数涨跌幅": 1.2}],
        "trade_date": "2026-11-08", "total_inflow": 5.0e8, "sh_inflow": 3.0e8, "sz_inflow": 2.0e8,
        "northbound_net_available": True, "last_net_buy": 9.9e9, "last_net_buy_date": "2024-08-15",
        "cumulative": 1.8e12, "cumulative_date": "2024-08-15",
    }
    ind = pd.DataFrame([
        # 2026-11-22 单位修正：get_industry_fund_flow（同花顺）列单位已是亿，
        # 端点直通不做 /1e8（旧夹具按元单位断言 100.0 亿，固化了缩小 1e8 倍的 bug）
        {"行业": "半导体", "涨跌幅": 2.5, "流入资金": 125.0, "流出资金": 112.5, "净额": 12.5,
         "领涨股": "中芯国际", "领涨股涨跌幅": 5.1},
        {"行业": "银行", "涨跌幅": -1.1, "流入资金": 20.0, "流出资金": 25.0, "净额": -5.0,
         "领涨股": "招商银行", "领涨股涨跌幅": -0.8},
    ])
    mk = pd.DataFrame([
        {"日期": "2026-11-06", "上证-涨跌幅": 0.5, "主力净流入-净额": 1.2e10, "主力净流入-净占比": 3.1,
         "超大单净流入-净额": 6.0e9, "大单净流入-净额": 6.0e9, "中单净流入-净额": -5.0e9},
        {"日期": "2026-11-07", "上证-涨跌幅": -0.3, "主力净流入-净额": -8.0e9, "主力净流入-净占比": -2.2,
         "超大单净流入-净额": -4.0e9, "大单净流入-净额": -4.0e9, "中单净流入-净额": 3.0e9},
    ])
    mg = pd.DataFrame([
        {"日期": "2026-11-06", "sh_rzmr": 3.0e10, "sz_rzmr": 2.0e10, "total_rzmr": 5.0e10,
         "sh_rzye": 7.0e11, "sz_rzye": 6.0e11, "total_rzye": 1.3e12,
         "sh000001": 3300.0, "sz399001": 11000.0, "sz399006": 2300.0},
    ])
    mg_summary = {
        "date": "2026-11-06", "total_rzmr_yi": 500.0, "total_rzye_yi": 13000.0, "sh_rzmr_yi": 300.0,
        "sz_rzmr_yi": 200.0, "rzmr_change_yi": 12.5, "rzye_change_yi": -8.3,
        "rzmr_change_pct": 2.5, "rzye_change_pct": -0.6,
    }

    monkeypatch.setattr(ff_mod, "get_northbound_fund_flow", lambda: nb)
    monkeypatch.setattr(ff_mod, "get_industry_fund_flow", lambda: ind)
    monkeypatch.setattr(ff_mod, "get_market_fund_flow", lambda days=30: mk)
    monkeypatch.setattr(mt_mod, "get_margin_trading_data", lambda days=180: mg)
    monkeypatch.setattr(mt_mod, "get_latest_margin_summary", lambda: mg_summary)

    # 1) 充分取数 -> ok 信封 + 四块均可用
    resp = client.get("/api/v2/read/fund-flow", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["northbound"]["available"] is True
    assert d["northbound"]["total_inflow"] == 5.0  # 5.0e8 元 -> 5.0 亿
    assert d["northbound"]["boards"][0]["net_inflow"] == 3.4  # 3.4e8 -> 3.4 亿
    assert d["northbound"]["last_net_buy"] == 99.0  # 9.9e9 -> 99.0 亿
    assert d["industry"]["available"] is True
    assert len(d["industry"]["rows"]) == 2
    assert d["industry"]["rows"][0]["net"] == 12.5  # 同花顺列单位已是亿，直通
    assert d["market"]["available"] is True
    assert len(d["market"]["rows"]) == 2
    assert d["market"]["rows"][0]["main_net"] == 120.0  # 1.2e10 -> 120.0 亿
    assert d["margin"]["available"] is True
    assert d["margin"]["rows"][0]["total_rzmr_yi"] == 500.0  # 5.0e10 -> 500.0 亿
    assert d["margin"]["latest"]["total_rzye_yi"] == 13000.0
    assert d["unavailable"] == []

    # 2) 取数为空 -> 各块 available=False（诚实降级，不 500、不补 0）
    #    先清 _ff_cached 的 600s 成功缓存（阶段1 已写入），否则本阶段命中缓存直接 available=True
    from modules.cache_utils import _CACHE as _ct_cache
    _ct_cache.clear()
    monkeypatch.setattr(ff_mod, "get_northbound_fund_flow", lambda: {})
    monkeypatch.setattr(ff_mod, "get_industry_fund_flow", lambda: pd.DataFrame())
    monkeypatch.setattr(ff_mod, "get_market_fund_flow", lambda days=30: pd.DataFrame())
    monkeypatch.setattr(mt_mod, "get_margin_trading_data", lambda days=180: pd.DataFrame())
    monkeypatch.setattr(mt_mod, "get_latest_margin_summary", lambda: {})
    resp2 = client.get("/api/v2/read/fund-flow", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    body2 = resp2.get_json()
    assert body2["status"] == "ok"  # 仍 200，分块降级而非整页 error
    d2 = body2["data"]
    assert d2["northbound"]["available"] is False
    assert d2["industry"]["available"] is False
    assert d2["market"]["available"] is False
    assert d2["margin"]["available"] is False

    # 3) 取数抛异常 -> 仍 200（不 500），各块降级
    def _boom():
        raise RuntimeError("boom")
    monkeypatch.setattr(ff_mod, "get_northbound_fund_flow", _boom)
    monkeypatch.setattr(ff_mod, "get_industry_fund_flow", _boom)
    monkeypatch.setattr(ff_mod, "get_market_fund_flow", _boom)
    monkeypatch.setattr(mt_mod, "get_margin_trading_data", _boom)
    monkeypatch.setattr(mt_mod, "get_latest_margin_summary", _boom)
    resp3 = client.get("/api/v2/read/fund-flow", headers={"Authorization": f"Bearer {token}"})
    assert resp3.status_code == 200
    body3 = resp3.get_json()
    assert body3["status"] == "ok"
    assert body3["data"]["northbound"]["available"] is False


def test_trading_account_endpoint(client, token, tmp_path, monkeypatch):
    """trading-account（43 实盘交易只读概览）：聚合本地模拟账本；无账本 → 诚实空态。

    只读、不暴露任何写接口；缺账本 available=False + 空数据（不 500、不补 0）。
    """
    # 写一个自洽的本地模拟账本到临时目录，并 monkeypatch _DATA_DIR 指向它
    import backend.api.read_routes as rr
    ledger = {
        "init_cash": 1000000.0, "cash": 870944.0,
        "positions": {"600519": {"name": "贵州茅台", "qty": 100, "avg_cost": 1290.56}},
        "trades": [
            {"time": "2026-09-09 12:10", "code": "600519", "name": "贵州茅台",
             "side": "买", "price": 1290.56, "qty": 100, "amount": 129056.0},
        ],
        "equity": [["2026-09-09 12:10", 1000000.0]],
    }
    # 用户隔离（authz 修复）：账本文件名 = JWT 用户名（rwuser），无参读取
    ledger_path = tmp_path / "paper_rwuser.json"
    ledger_path.write_text(json.dumps(ledger, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(rr, "_DATA_DIR", tmp_path.resolve())

    # 1) 充分账本 -> ok 信封 + account/positions/orders 三块齐备
    resp = client.get("/api/v2/read/trading-account", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["account"]["available"] is True
    assert d["account"]["broker_type"] == "sim"
    assert d["account"]["mode"] == "模拟"
    assert d["account"]["cash"] == 870944.0
    # 持仓成本 = 100 * 1290.56 = 129056.0；总资产 = cash + 持仓成本
    assert d["positions"][0]["code"] == "600519"
    assert d["positions"][0]["cost_basis"] == pytest.approx(129056.0)
    assert d["account"]["position_cost"] == pytest.approx(129056.0)
    assert d["account"]["total_assets"] == pytest.approx(870944.0 + 129056.0)
    assert d["orders"][0]["side"] == "买"
    assert d["orders"][0]["amount"] == pytest.approx(129056.0)

    # 2) 无账本（删除自有账本文件后）-> 仍 200、available=False + 空数据（诚实降级）
    ledger_path.unlink()
    resp2 = client.get("/api/v2/read/trading-account", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    body2 = resp2.get_json()
    assert body2["status"] == "ok"
    assert body2["data"]["account"]["available"] is False
    assert body2["data"]["positions"] == []
    assert body2["data"]["orders"] == []

    # 3) user 格式非法 -> 400（格式校验先于归属校验，防穿越不变）
    resp3 = client.get("/api/v2/read/trading-account?user=../etc", headers={"Authorization": f"Bearer {token}"})
    assert resp3.status_code == 400


def test_macro_data_endpoint(client, token, monkeypatch):
    """macro-data（84 宏观数据）：fetch_all 聚合多指标，逐指标独立降级（None）；
    regime 取不到→None；整体异常→仍 200、unavailable=['macro_fetch_failed']。"""
    from modules import macro_data as md_mod

    sample = {
        "pmi": {"key": "pmi", "name": "制造业 PMI", "unit": "%", "freq": "月",
                "source": "国家统计局", "region": "国内", "desc": "荣枯线 50",
                "value": 51.2, "prev": 50.8, "change": 0.4, "date": "2026-11-01",
                "stale": False, "from_cache": False},
        "cpi": None,  # 取不到，诚实降级（不补 0）
        "dxy": {"key": "dxy", "name": "美元指数 DXY", "unit": "点", "freq": "日",
                "source": "ICE", "region": "全球", "desc": "强美元",
                "value": 102.3, "prev": 101.8, "change": 0.5, "date": "2026-11-08",
                "stale": False, "from_cache": False},
    }
    regime = {"score": 62, "sub": {"dxy": 55.0, "us_treasury_10y": 60.0},
              "parts": {"dxy": 102.3, "us_treasury_10y": 4.1},
              "yield_curve": None, "cn_us_spread": None,
              "dates": {"dxy": "2026-11-08", "us_treasury_10y": "2026-11-08"}}

    # 1) 充分取数 -> ok 信封 + indicators + regime + unavailable 列出缺失 key
    monkeypatch.setattr(md_mod, "fetch_all", lambda: sample)
    seen = {}

    def _regime(indicators=None):
        seen["indicators"] = indicators
        return regime

    # T-1299：路由必须把 fetch_all 的结果交给评分，避免同一请求重复回源
    monkeypatch.setattr(md_mod, "global_regime_score", _regime)
    resp = client.get("/api/v2/read/macro-data", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    assert seen["indicators"] is sample, "路由未把已取指标传给 global_regime_score（会重复回源）"
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["indicators"]["pmi"]["value"] == 51.2
    assert d["indicators"]["cpi"] is None  # 取不到如实 null
    assert d["indicators"]["dxy"]["value"] == 102.3
    assert d["regime"]["score"] == 62
    assert d["regime"]["sub"]["dxy"] == 55.0
    assert d["unavailable"] == ["cpi"]

    # 2) regime 取不到 -> None（不编造评分）
    monkeypatch.setattr(md_mod, "global_regime_score", lambda *a, **k: None)
    resp2 = client.get("/api/v2/read/macro-data", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    assert resp2.get_json()["data"]["regime"] is None
    # 指标仍正常
    assert resp2.get_json()["data"]["indicators"]["pmi"]["value"] == 51.2

    # 3) 整体异常 -> 仍 200、unavailable=['macro_fetch_failed']（不 500）
    def _boom():
        raise RuntimeError("boom")
    monkeypatch.setattr(md_mod, "fetch_all", _boom)
    resp3 = client.get("/api/v2/read/macro-data", headers={"Authorization": f"Bearer {token}"})
    assert resp3.status_code == 200
    assert resp3.get_json()["data"]["unavailable"] == ["macro_fetch_failed"]
    assert resp3.get_json()["data"]["indicators"] == {}


def test_dragon_tiger_endpoint(client, token, monkeypatch):
    """dragon-tiger（85 龙虎榜）：fetch_lhb→DataFrame + summarize→摘要；
    净买列识别不到→buy/sell_top 降级 None（detail 保留）；fetch 失败→仍 200、unavailable=['lhb_fetch_failed']。
    """
    import pandas as pd
    from modules import lhb as lhb_mod

    sample_df = pd.DataFrame({
        "代码": ["600519", "000001", "300750"],
        "名称": ["贵州茅台", "平安银行", "宁德时代"],
        "净买额": [2.5e8, -1.2e8, 0.8e8],
    })
    summary = {
        "count": 3,
        "net_col": "净买额",
        "net_sum": 2.1e8,
        "buy_top": sample_df,
        "sell_top": sample_df,
    }

    # 1) 充分取数 -> ok 信封 + count/net_col/net_sum_yi + buy/sell_top 已归一化
    monkeypatch.setattr(lhb_mod, "fetch_lhb", lambda date=None: sample_df)
    monkeypatch.setattr(lhb_mod, "summarize", lambda df: summary)
    resp = client.get("/api/v2/read/dragon-tiger", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["count"] == 3
    assert d["net_col"] == "净买额"
    assert d["net_sum_yi"] == 2.1  # 2.1e8 / 1e8
    assert isinstance(d["buy_top"], list) and len(d["buy_top"]) == 3
    assert d["buy_top"][0]["code"] == "600519"
    assert d["buy_top"][0]["name"] == "贵州茅台"
    assert d["buy_top"][0]["net_yi"] == 2.5
    assert isinstance(d["sell_top"], list) and len(d["sell_top"]) == 3
    assert d["detail"] is not None and len(d["detail"]) == 3  # 原始明细保留
    assert d["unavailable"] == []

    # 2) summarize 返回 None（净买列识别不到）→ buy/sell_top 降级 None，detail 仍保留
    monkeypatch.setattr(lhb_mod, "summarize", lambda df: None)
    resp2 = client.get("/api/v2/read/dragon-tiger", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    d2 = resp2.get_json()["data"]
    assert d2["buy_top"] is None
    assert d2["sell_top"] is None
    assert d2["detail"] is not None  # 宁缺毋滥，但明细可查
    assert d2["unavailable"] == ["net_col_missing"]

    # 3) fetch_lhb 返回 None（取不到）→ 仍 200、unavailable=['lhb_fetch_failed']、buy_top None
    monkeypatch.setattr(lhb_mod, "fetch_lhb", lambda date=None: None)
    resp3 = client.get("/api/v2/read/dragon-tiger", headers={"Authorization": f"Bearer {token}"})
    assert resp3.status_code == 200
    d3 = resp3.get_json()["data"]
    assert d3["buy_top"] is None
    assert d3["detail"] is None
    assert d3["unavailable"] == ["lhb_fetch_failed"]

    # 4) fetch_lhb 抛异常 → 仍 200（不 500）、unavailable=['lhb_fetch_failed']
    def _boom(date=None):
        raise RuntimeError("boom")
    monkeypatch.setattr(lhb_mod, "fetch_lhb", _boom)
    resp4 = client.get("/api/v2/read/dragon-tiger", headers={"Authorization": f"Bearer {token}"})
    assert resp4.status_code == 200
    d4 = resp4.get_json()["data"]
    assert d4["buy_top"] is None
    assert d4["unavailable"] == ["lhb_fetch_failed"]


def test_theme_endpoint(client, token, monkeypatch):
    """theme（75 题材热点）：load_concepts→概念快照；缺板块名称→降级；
    取不到→仍 200、unavailable=['theme_concepts_unavailable']、concepts=[]。
    """
    import pandas as pd
    from modules import theme_heat as th_mod

    df = pd.DataFrame({
        "板块名称": ["AI", "机器人", "光伏"],
        "涨跌幅": [3.5, 1.2, -2.1],
        "总市值": [1e12, 8e11, 5e11],
        "换手率": [8.0, 5.0, 9.0],
        "上涨家数": [10, 8, 3],
        "下跌家数": [2, 3, 9],
        "领涨股票": ["寒武纪", "拓普集团", "—"],
    })
    df["_chg"] = df["涨跌幅"]
    df["_turnover_p"] = [80.0, 50.0, 90.0]
    df["_life"] = ["高潮", "发酵", "退潮"]

    # 1) 充分取数 → ok + summary + concepts + lifecycle_counts
    monkeypatch.setattr(th_mod, "load_concepts", lambda: df)
    resp = client.get("/api/v2/read/theme", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["summary"]["count"] == 3
    assert d["summary"]["n_up"] == 2
    assert d["summary"]["n_down"] == 1
    assert d["summary"]["top_name"] == "AI"
    assert d["summary"]["top_chg"] == 3.5
    assert len(d["concepts"]) == 3
    ai = next(c for c in d["concepts"] if c["name"] == "AI")
    assert ai["chg"] == 3.5
    assert ai["lifecycle"] == "高潮"
    assert ai["mv"] == 1e12
    assert d["lifecycle_counts"] == {"高潮": 1, "发酵": 1, "退潮": 1}
    assert d["unavailable"] == []

    # 2) load_concepts 返回 None → 仍 200、unavailable、concepts=[]
    monkeypatch.setattr(th_mod, "load_concepts", lambda: None)
    resp2 = client.get("/api/v2/read/theme", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    d2 = resp2.get_json()["data"]
    assert d2["concepts"] == []
    assert d2["unavailable"] == ["theme_concepts_unavailable"]

    # 3) 缺板块名称字段 → 降级（无法绘制）
    df_no_name = df.drop(columns=["板块名称"])
    monkeypatch.setattr(th_mod, "load_concepts", lambda: df_no_name)
    resp3 = client.get("/api/v2/read/theme", headers={"Authorization": f"Bearer {token}"})
    assert resp3.status_code == 200
    d3 = resp3.get_json()["data"]
    assert d3["unavailable"] == ["theme_name_field_missing"]


def test_theme_endpoint_ths_fallback_contract(client, token, monkeypatch):
    """同花顺 fallback 必须在 API 层显式标源/口径/净额，不把代理量伪装成东财市值。"""
    import pandas as pd
    from modules import theme_heat as th_mod

    df = pd.DataFrame({
        "板块名称": ["AI", "光伏"],
        "涨跌幅": [3.5, -2.0],
        "净额": [12.5, -3.2],
        "领涨股票": ["寒武纪", "通威股份"],
        "_source": [th_mod.SOURCE_THS, th_mod.SOURCE_THS],
        "_heat_basis": ["资金净额绝对值分位", "资金净额绝对值分位"],
        "_net_yi": [12.5, -3.2],
        "_chg": [3.5, -2.0],
        "_turnover_p": [100.0, 50.0],
        "_life": ["高潮", "平淡"],
    })
    monkeypatch.setattr(th_mod, "load_concepts", lambda: df)

    resp = client.get("/api/v2/read/theme", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    d = resp.get_json()["data"]
    assert d["source"] == th_mod.SOURCE_THS
    assert d["unavailable"] == ["theme_eastmoney_unavailable"]
    assert "同花顺概念资金流真实源" in d["note"]
    assert "非换手率、非总市值" in d["note"]
    ai = next(c for c in d["concepts"] if c["name"] == "AI")
    assert ai["net_yi"] == 12.5
    assert ai["mv"] is None
    assert ai["turnover"] is None


def test_theme_transmission_endpoint(client, token, monkeypatch):
    """theme-transmission（75 ④ 事件传导）：抓标题→命中概念→共现排序；取不到标题→unavailable；异常→仍 200。"""
    import pandas as pd
    from modules import cache_utils
    from modules import event_graph as evg_mod
    from modules import news as news_mod

    cache_utils.clear_cache()  # T-1297：端点结果有 5 分钟缓存，先清避免串扰

    class _FakeEM:
        def mine_events(self, limit=60, auto_save=False):
            return pd.DataFrame({"title": ["算力需求超预期", "光伏出口下滑"], "date": ["2026-11-09", "2026-11-08"]})

    monkeypatch.setattr(news_mod, "EventMiner", _FakeEM)
    monkeypatch.setattr(evg_mod, "build_index_for_titles", lambda titles, max_concepts=8, fetch_members=None: {"算力": ["688256"]})
    monkeypatch.setattr(evg_mod, "build_transmission", lambda titles, idx: {
        "status": "ok", "basis": "文本共现", "disclaimer": "非收益预测",
        "entries": [{"name": "寒武纪", "code": "688256", "score": 9, "direction": "利好",
                     "dir_color": "#dc2626", "concepts": "算力", "evidence": "算力需求超预期", "direct": True}],
        "concepts_hit": ["算力"], "members_unavailable": [],
    })

    resp = client.get("/api/v2/read/theme-transmission?limit=60", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    d = resp.get_json()["data"]
    assert d["status"] == "ok"
    assert d["n_titles"] == 2
    assert d["n_concepts"] == 1
    assert d["entries"][0]["name"] == "寒武纪"
    assert d["concepts_hit"] == ["算力"]

    # 2) 取不到标题 → unavailable（不编臆造题材表）
    # T-1297：本端点结果有 5 分钟档缓存，换 fake 前必须先清，否则会命中上一步的 ok
    cache_utils.clear_cache()

    class _FakeEMEmpty:
        def mine_events(self, limit=60, auto_save=False):
            return pd.DataFrame({"title": [], "date": []})
    monkeypatch.setattr(news_mod, "EventMiner", _FakeEMEmpty)
    resp2 = client.get("/api/v2/read/theme-transmission?limit=60", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    d2 = resp2.get_json()["data"]
    assert d2["status"] == "unavailable"
    assert d2["entries"] == []

    # 3) 异常 → 仍 200、status=unavailable（不 500）
    cache_utils.clear_cache()

    def _boom():
        raise RuntimeError("boom")
    monkeypatch.setattr(news_mod, "EventMiner", _boom)
    resp3 = client.get("/api/v2/read/theme-transmission?limit=60", headers={"Authorization": f"Bearer {token}"})
    assert resp3.status_code == 200
    assert resp3.get_json()["data"]["status"] == "unavailable"


def test_strong_endpoint(client, token, monkeypatch):
    """strong（76 实时强势榜）：load_spot_with_source→全市场快照→多因子评分；
    取不到→仍 200、unavailable=['spot_unavailable']、items=[]；计算异常→仍 200。
    """
    import pandas as pd
    from modules import spot_rank as sr_mod
    from modules import risk_gate as rg_mod

    df = pd.DataFrame({
        "代码": ["600519", "000001", "300750", "688256"],
        "名称": ["贵州茅台", "平安银行", "宁德时代", "寒武纪"],
        "最新价": [1685.0, 11.5, 210.0, 95.0],
        "涨跌幅": [3.5, -1.2, 2.1, 5.6],
        "成交额": [5e9, 3e9, 4e9, 2e9],
        "换手率": [1.5, 2.5, 3.0, 8.0],
        "量比": [1.2, 0.9, 1.5, 2.1],
    })
    monkeypatch.setattr(sr_mod, "load_spot_with_source", lambda: (df, "东财实时快照（直连）"))

    seen_gate = {}

    def _fake_gate(cand, top_k, **kw):
        seen_gate.update(kw)
        return [], {"kicked": [], "gate_size": len(cand), "scanned_real": len(cand)}

    monkeypatch.setattr(rg_mod, "scan_and_gate", _fake_gate)

    # 1) 充分取数 → ok + 评分降序 + items 全量
    resp = client.get("/api/v2/read/strong", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["src_label"] == "东财实时快照（直连）"
    assert len(d["items"]) == 4
    # T-1301：闸门必须带时间预算（旧行为是硬等 12s 边界后丢弃大部分结果）
    assert 0 < float(seen_gate.get("scan_timeout") or 0) < 12, seen_gate
    assert int(seen_gate.get("scan_workers") or 0) >= 1, seen_gate
    # score 降序：寒武纪(688256, chg 5.6) 评分最高，排第一
    assert d["items"][0]["code"] == "688256"
    top = d["items"][0]
    assert top["score"] is not None and top["s_chg"] is not None and top["s_vr"] is not None
    assert d["unavailable"] == []
    assert d["date"] is None

    # 2) 取不到快照 → 仍 200、unavailable、items=[]
    monkeypatch.setattr(sr_mod, "load_spot_with_source", lambda: (None, "不可用"))
    resp2 = client.get("/api/v2/read/strong", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    d2 = resp2.get_json()["data"]
    assert d2["items"] == []
    assert d2["unavailable"] == ["spot_unavailable"]

    # 3) strong_score 计算异常 → 仍 200、unavailable=['strong_compute_failed']
    def _boom_score(d):
        raise RuntimeError("boom")
    monkeypatch.setattr(sr_mod, "load_spot_with_source", lambda: (df, "东财实时快照（直连）"))
    monkeypatch.setattr(sr_mod, "strong_score", _boom_score)
    resp3 = client.get("/api/v2/read/strong", headers={"Authorization": f"Bearer {token}"})
    assert resp3.status_code == 200
    d3 = resp3.get_json()["data"]
    assert d3["unavailable"] == ["strong_compute_failed"]


def test_strong_endpoint_gate_partial_is_disclosed(client, token, monkeypatch):
    """T-1301：六维排雷没扫完时必须如实标``risk_gate_partial``，不假装全覆盖。"""
    import pandas as pd
    from modules import risk_gate as rg_mod
    from modules import spot_rank as sr_mod

    df = pd.DataFrame({
        "代码": ["600519", "000001"],
        "名称": ["贵州茅台", "平安银行"],
        "最新价": [1685.0, 11.5],
        "涨跌幅": [3.5, -1.2],
        "成交额": [5e9, 3e9],
        "换手率": [1.5, 2.5],
        "量比": [1.2, 0.9],
    })
    monkeypatch.setattr(sr_mod, "load_spot_with_source", lambda: (df, "东财实时快照（直连）"))
    # 200 只只扫完 1 只 → 部分覆盖
    monkeypatch.setattr(rg_mod, "scan_and_gate",
                        lambda cand, top_k, **kw: ([], {"kicked": [],
                                                        "gate_size": len(cand),
                                                        "scanned_real": 1}))
    resp = client.get("/api/v2/read/strong", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    d = resp.get_json()["data"]
    assert d["unavailable"] == ["risk_gate_partial"]
    assert len(d["items"]) == 2, "部分覆盖不得影响榜单主体输出"


def test_sector_rotation_endpoint(client, token, monkeypatch):
    """sector-rotation（12 板块轮动）：get_industry_fund_flow→行业 涨跌幅+净额+领涨股；
    取不到→仍 200、unavailable=['industry_flow_unavailable']、items=[]；解析异常→仍 200。
    """
    import pandas as pd
    from modules import fundflow as ff_mod

    df = pd.DataFrame({
        "行业": ["半导体", "白酒", "银行", "军工"],
        "涨跌幅": [3.5, -1.2, 0.8, 2.1],
        "流入资金": [5e9, 3e9, 4e9, 2e9],
        "流出资金": [4e9, 3.5e9, 3e9, 1.5e9],
        "净额": [1e9, -0.5e9, 1e9, 0.5e9],
        "领涨股": ["中微公司", "贵州茅台", "招商银行", "中航沈飞"],
        "领涨股涨跌幅": [6.2, -0.5, 1.1, 3.4],
    })
    monkeypatch.setattr(ff_mod, "get_industry_fund_flow", lambda: df)

    # 1) 充分取数 → ok + items 全量 + src_label + 净额(亿) 正确
    resp = client.get("/api/v2/read/sector-rotation", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["src_label"] == "行业资金流(akshare)"
    assert len(d["items"]) == 4
    # 净额转亿：半导体 1e9 -> 10.0
    sem = next(x for x in d["items"] if x["name"] == "半导体")
    assert sem["chg_pct"] == 3.5
    assert sem["net"] == 10.0
    assert sem["leader"] == "中微公司"
    assert sem["leader_chg_pct"] == 6.2
    # 白酒净流出 -0.5e9 -> -5.0
    bai = next(x for x in d["items"] if x["name"] == "白酒")
    assert bai["net"] == -5.0
    assert d["unavailable"] == []
    assert d["date"] is None

    # 2) 取不到 → 仍 200、unavailable、items=[]
    monkeypatch.setattr(ff_mod, "get_industry_fund_flow", lambda: None)
    resp2 = client.get("/api/v2/read/sector-rotation", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    d2 = resp2.get_json()["data"]
    assert d2["items"] == []
    assert d2["unavailable"] == ["industry_flow_unavailable"]
    assert d2["src_label"] == "行业资金流不可用"


def test_watch_endpoint(client, token, app, monkeypatch):
    """watch（14 智能盯盘）：自选股 + 逐只主力资金流 + 板块异动 + 资金流阈值预警；
    金额(元)->亿元转换正确；阈值分级（强/弱）正确；板块缺失→仍 200 + unavailable。
    全程 monkeypatch 取数源，零网络。
    """
    import pandas as pd
    from modules import fundflow as ff_mod
    from backend.extensions import db
    from backend.models import Watchlist, Stock, User
    from backend.api import read_routes as rr

    # 准备自选股数据（按测试账号隔离）
    with app.app_context():
        u = User.query.filter_by(username="rwuser").first()
        Watchlist.query.filter_by(user_id=u.id).delete()
        for code, name in (("600519", "贵州茅台"), ("000001", "平安银行")):
            if not Stock.query.filter_by(code=code).first():
                db.session.add(Stock(code=code, name=name))
            db.session.add(Watchlist(user_id=u.id, stock_code=code, note="盯盘测试"))
        db.session.commit()

    # 逐只主力资金流：600519 流入强 / 000001 流出弱（元 -> 亿：5e8->5.0）
    def fake_fund(code, use_estimate_fallback=True, timeout=12.0):
        data = {
            "600519": {"source": "akshare", "main_net": 5e8, "main_net_pct": 4.2,
                       "big_net": 3e8, "super_net": 2e8, "latest_date": "2026-11-10"},
            "000001": {"source": "estimate", "main_net": -2e8, "main_net_pct": -3.5,
                       "big_net": None, "super_net": None, "latest_date": "2026-11-10"},
        }
        return data.get(code, {"source": "none", "main_net": None, "main_net_pct": None,
                              "big_net": None, "super_net": None, "latest_date": None})

    monkeypatch.setattr(ff_mod, "get_individual_fund_flow", fake_fund)

    sdf = pd.DataFrame({
        "行业": ["半导体", "白酒"],
        "涨跌幅": [3.5, -1.2],
        "净额": [1e9, -0.5e9],
        "领涨股": ["中微公司", "贵州茅台"],
        "领涨股涨跌幅": [6.2, -0.5],
    })
    monkeypatch.setattr(ff_mod, "get_industry_fund_flow", lambda: sdf)

    # 逐只实时行情：600519 有完整报价 / 000001 缺失（该行 quote 全 null，不补 0）
    quotes = {
        "600519": {"current": 1500.0, "prev_close": 1480.0, "high": 1510.0,
                   "low": 1475.0, "volume": 12000, "amount": 1.8e9,
                   "datetime": "2026-12-04 15:00:00"},
        "000001": None,
    }
    monkeypatch.setattr(rr, "_morning_quote", lambda code: quotes.get(code))

    # 1) 充分取数 → ok + 结构 + 金额转换 + 阈值分级
    resp = client.get("/api/v2/read/watch", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["summary"]["watch_count"] == 2
    assert d["summary"]["with_fund"] == 2
    assert d["summary"]["with_quote"] == 1
    assert d["summary"]["strong_count"] == 1
    assert d["summary"]["weak_count"] == 1

    wl = {w["code"]: w for w in d["watchlist"]}
    assert wl["600519"]["name"] == "贵州茅台"
    assert wl["600519"]["note"] == "盯盘测试"
    assert wl["600519"]["fund"]["main_net"] == 5.0      # 5e8 元 -> 5.0 亿
    assert wl["600519"]["fund"]["main_net_pct"] == 4.2
    assert wl["600519"]["fund"]["source"] == "akshare"
    assert wl["000001"]["fund"]["main_net"] == -2.0     # -2e8 元 -> -2.0 亿
    assert wl["000001"]["fund"]["source"] == "estimate"

    # 实时行情：派生字段由前后收盘价计算；缺失行全 null
    q = wl["600519"]["quote"]
    assert q["price"] == 1500.0
    assert q["change_amt"] == 20.0
    assert abs(q["change_pct"] - 1.35) < 0.01
    assert abs(q["amplitude"] - 2.36) < 0.01
    assert q["volume"] == 12000
    assert q["amount"] == 1.8e9
    assert q["date"] == "2026-12-04"
    for k in ("price", "prev_close", "change_amt", "change_pct", "amplitude",
              "volume", "amount", "date"):
        assert wl["000001"]["quote"][k] is None, f"000001.quote.{k} 缺失应保持 None"

    al = {a["code"]: a for a in d["alerts"]}
    assert al["600519"]["level"] == "强"
    assert al["000001"]["level"] == "弱"

    assert len(d["sector_items"]) == 2
    sem = next(x for x in d["sector_items"] if x["name"] == "半导体")
    assert sem["net"] == 10.0                           # 1e9 元 -> 10.0 亿
    assert d["src_labels"]["sector"] == "行业资金流(akshare)"
    assert d["unavailable"] == []

    # 2) 板块缺失 → 仍 200 + sector_items=[] + unavailable 标注
    monkeypatch.setattr(ff_mod, "get_industry_fund_flow", lambda: None)
    resp2 = client.get("/api/v2/read/watch", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    d2 = resp2.get_json()["data"]
    assert d2["sector_items"] == []
    assert "sector_flow_unavailable" in d2["unavailable"]
    # 自选股与预警不受影响（已 monkeypatch 仍在）
    assert d2["summary"]["watch_count"] == 2


def test_quote_board_endpoint(client, token, app, monkeypatch):
    """quote-board（10 行情看板）：指数 + 板块涨跌榜 + 市场状态；
    金额(元)->亿元转换正确；指数/板块缺失→仍 200 + unavailable 标注、不补 0；
    市场状态为服务器时间真实计算（bool/非空文本/int），不是伪造数据日。
    全程 monkeypatch 取数源 + 指数报价源，零网络。
    """
    import pandas as pd
    import backend.api.read_routes as read_routes
    from modules import fundflow as ff_mod

    # 指数：5 个定义中让 3 个取到、2 个取不到（诚实降级 current=None，不补 0）
    def fake_index_quote(symbol, name):
        table = {
            "sh000001": (3955.9, 3946.2, 9.7, 0.25, "2026-11-11"),
            "sz399001": (13210.4, 13188.5, 21.9, 0.17, "2026-11-11"),
            "sz399006": (2785.6, 2801.2, -15.6, -0.56, "2026-11-11"),
        }
        if symbol in table:
            cur, pc, chg, pct, dt = table[symbol]
            return {"code": symbol, "name": name, "current": cur, "prev_close": pc,
                    "change": chg, "change_pct": pct, "date": dt}
        return {"code": symbol, "name": name, "current": None, "prev_close": None,
                "change": None, "change_pct": None, "date": None}

    monkeypatch.setattr(read_routes, "_w4x_index_quote", fake_index_quote)

    sdf = pd.DataFrame({
        "行业": ["半导体", "白酒"],
        "涨跌幅": [3.5, -1.2],
        "净额": [1e9, -0.5e9],
        "领涨股": ["中微公司", "贵州茅台"],
        "领涨股涨跌幅": [6.2, -0.5],
    })
    monkeypatch.setattr(ff_mod, "get_industry_fund_flow", lambda: sdf)

    # 1) 充分取数 → ok + 结构完整 + 指数降级 + 金额换算 + 市场状态字段
    resp = client.get("/api/v2/read/quote-board", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok", body
    d = body["data"]
    assert d["summary"]["index_count"] == 5
    assert d["summary"]["index_available"] == 3      # 仅 3 只取到，不把缺失当 0 填
    assert d["summary"]["sector_count"] == 2
    assert d["summary"]["sector_available"] is True

    idx = {x["code"]: x for x in d["indices"]}
    assert idx["sh000001"]["name"] == "上证指数"
    assert idx["sh000001"]["current"] == 3955.9
    assert idx["sh000001"]["change_pct"] == 0.25
    assert idx["sh000001"]["date"] == "2026-11-11"
    # 取不到的两个指数：字段为 None（诚实降级），不是 0
    assert idx["sh000016"]["current"] is None
    assert idx["sh000016"]["change_pct"] is None
    assert idx["sh000300"]["current"] is None

    sem = next(x for x in d["sectors"] if x["name"] == "半导体")
    assert sem["net"] == 10.0                         # 1e9 元 -> 10.0 亿
    assert sem["chg_pct"] == 3.5
    assert sem["leader"] == "中微公司"
    assert d["src_labels"]["sectors"] == "行业资金流(akshare)"
    assert d["src_labels"]["indices"] == "主要指数(akshare 日线)"

    ms = d["market_status"]
    assert isinstance(ms["is_open"], bool)
    assert isinstance(ms["text"], str) and ms["text"]
    assert isinstance(ms["refresh_ms"], int) and ms["refresh_ms"] >= 0
    assert d["unavailable"] == []
    assert "非投资建议" in d["note"]

    # 2) 板块缺失 → 仍 200 + sectors=[] + unavailable 标注；指数不受影响
    monkeypatch.setattr(ff_mod, "get_industry_fund_flow", lambda: None)
    resp2 = client.get("/api/v2/read/quote-board", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 200
    d2 = resp2.get_json()["data"]
    assert d2["sectors"] == []
    assert "sector_flow_unavailable" in d2["unavailable"]
    assert d2["summary"]["index_available"] == 3     # 指数块独立，不受板块缺失影响
    assert d2["src_labels"]["sectors"] is None

    # 3) 指数全取不到 → 仍 200 + index_available=0 + src_labels.indices=None（不谎报来源）
    monkeypatch.setattr(read_routes, "_w4x_index_quote", lambda symbol, name: {
        "code": symbol, "name": name, "current": None, "prev_close": None,
        "change": None, "change_pct": None, "date": None})
    resp3 = client.get("/api/v2/read/quote-board", headers={"Authorization": f"Bearer {token}"})
    assert resp3.status_code == 200
    d3 = resp3.get_json()["data"]
    assert d3["summary"]["index_available"] == 0
    assert d3["src_labels"]["indices"] is None
    assert all(x["current"] is None for x in d3["indices"])
    # 全降级必须在 unavailable 标注，不能静默（V8 子进程失败的主场景）
    assert "index_quotes_unavailable" in d3["unavailable"]


def test_index_daily_v8_isolation(app, monkeypatch):
    """V8 native 崩溃隔离回归守卫（2026-11-10 真后端浏览器联调抓到的高危缺陷）。

    真缺陷：_w4x_index_daily 原先在 Flask 进程内被 fetch_many 多线程直调
    ak.stock_zh_index_daily，触发 py_mini_racer(V8)
    ``[FATAL:partition_address_space.cc(243)] Check failed`` native 崩溃，
    try/except 捕获不到，直接杀死整个后端进程；Dashboard "/" 顺带打
    index-quotes，真实用户打开首页即打挂 5050。

    守卫三件事（每一条都能真实抓回潮，不是走过场的健康检查）：
      ① 父进程取数函数体内绝不 import akshare / 直调新浪日线，且 worker 存在；
      ② 子进程正常返回 NDJSON 时能还原 DataFrame 与权威数据日（不是 now()）；
      ③ 子进程 native 崩溃 / 超时只做逐指数诚实降级（None，不补 0），父进程不抛。
    """
    import ast
    import importlib.util
    import subprocess
    import types
    from pathlib import Path

    import pandas as pd
    import backend.api.read_routes as read_routes

    # ① 源码级防回潮：把「进程内直调」写成 AST 断言，改回去立刻红
    src = Path(read_routes.__file__).read_text(encoding="utf-8")
    bodies = {
        n.name: ast.get_source_segment(src, n)
        for n in ast.parse(src).body
        if isinstance(n, ast.FunctionDef)
        and n.name in ("_w4x_index_daily", "_w4x_index_daily_batch")
    }
    assert set(bodies) == {"_w4x_index_daily", "_w4x_index_daily_batch"}
    for name, body in bodies.items():
        assert "import akshare" not in body, f"{name} 回潮到 Flask 进程内 import akshare"
        assert "stock_zh_index_daily(" not in body, f"{name} 回潮到进程内直调新浪日线"
    assert read_routes._INDEX_WORKER.is_file(), "独立解释器 worker 缺失"
    orig_batch = read_routes._w4x_index_daily_batch

    # ①b worker 的 NDJSON 序列化口径：中文列 + 日期统一 YYYY-MM-DD
    spec = importlib.util.spec_from_file_location(
        "_index_daily_worker_probe", read_routes._INDEX_WORKER)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)     # 模块顶层不 import akshare，安全
    rows = worker._rows_for(pd.DataFrame({
        "日期": ["2026-11-10 00:00:00", "2026-11-11 00:00:00"],
        "收盘": [3946.2, 3955.9],
        "开盘": [3940.0, 3946.2],
    }))
    assert [r["日期"] for r in rows] == ["2026-11-10", "2026-11-11"]
    assert rows[-1]["收盘"] == 3955.9

    # ② 正常 NDJSON -> DataFrame -> 权威数据日
    read_routes._INDEX_DAILY_CACHE.clear()
    day_rows = [
        {"日期": "2026-11-10", "开盘": 3940.0, "收盘": 3946.2,
         "最高": 3960.0, "最低": 3930.0, "成交量": 1e8},
        {"日期": "2026-11-11", "开盘": 3946.2, "收盘": 3955.9,
         "最高": 3960.0, "最低": 3940.0, "成交量": 1.2e8},
    ]
    monkeypatch.setattr(read_routes, "_w4x_index_daily_batch",
                        lambda symbols: {"sh000001": day_rows})
    df = read_routes._w4x_index_daily("sh000001")
    assert df is not None and len(df) == 2
    q = read_routes._w4x_index_quote("sh000001", "上证指数")
    assert q["current"] == 3955.9 and q["prev_close"] == 3946.2
    assert q["change_pct"] == 0.25
    assert q["date"] == "2026-11-11"     # 权威数据日来自数据本身，不是 now()

    # ③ 模拟 V8 native 崩溃：rc != 0，但崩溃前已 flush 的那只仍诚实保留
    # 先撤掉 ② 的取数桩，让下面的 subprocess 崩溃模拟真正走产品代码路径
    monkeypatch.setattr(read_routes, "_w4x_index_daily_batch", orig_batch)
    read_routes._INDEX_DAILY_CACHE.clear()
    crashed = subprocess.CompletedProcess(
        args=[], returncode=-1073741819,
        stdout='{"symbol": "sh000001", "rows": []}\n',
        stderr="[FATAL:partition_address_space.cc(243)] Check failed")
    fake = types.SimpleNamespace(
        TimeoutExpired=subprocess.TimeoutExpired,
        CREATE_NO_WINDOW=0,
        run=lambda *a, **k: crashed)
    monkeypatch.setattr(read_routes, "subprocess", fake)
    assert read_routes._w4x_index_daily_batch(["sh000001", "sz399001"]) == {"sh000001": []}
    assert read_routes._w4x_index_daily("sh000001") is None
    q2 = read_routes._w4x_index_quote("sh000001", "上证指数")
    assert all(q2[k] is None for k in
               ("current", "prev_close", "change", "change_pct", "date"))

    # ③b 硬超时同样只降级、不抛异常穿透到 Flask
    read_routes._INDEX_DAILY_CACHE.clear()

    def _timeout(*a, **k):
        raise subprocess.TimeoutExpired(
            cmd="worker", timeout=10.0,
            output='{"symbol": "sz399001", "rows": []}\n')

    fake.run = staticmethod(_timeout)
    assert read_routes._w4x_index_daily_batch(["sz399001"]) == {"sz399001": []}
    read_routes._INDEX_DAILY_CACHE.clear()


# ───────────── stock-kline 年线周期 + 起止日期范围（kline-backend-impl）─────────────

def _fake_kline_5():
    """5 根日期递增日线，供闭区间过滤断言。"""
    import pandas as pd
    return pd.DataFrame({
        "date": ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"],
        "open": [1.0, 2.0, 3.0, 4.0, 5.0],
        "close": [1.1, 2.1, 3.1, 4.1, 5.1],
        "high": [1.2, 2.2, 3.2, 4.2, 5.2],
        "low": [0.9, 1.9, 2.9, 3.9, 4.9],
        "volume": [100, 200, 300, 400, 500],
    })


def test_stock_kline_yearly_period_echo(client, token, monkeypatch):
    """period=yearly -> 200 + 回显 yearly；底层 fetcher 收到的 period 必须是 yearly。"""
    seen = {}

    def fake(code, period="daily", start=None, end=None):
        seen.update(code=code, period=period, start=start, end=end)
        return _w4b_fake_kline()

    monkeypatch.setattr(rr, "_w4b_kline", fake)
    resp = client.get("/api/v2/read/stock-kline?code=600519&period=yearly",
                      headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    d = resp.get_json()["data"]
    assert d["period"] == "yearly"
    assert d["start"] is None and d["end"] is None
    assert seen["code"] == "600519" and seen["period"] == "yearly"
    assert seen["start"] is None and seen["end"] is None, seen
    assert len(d["rows"]) == 3


def test_stock_kline_date_range_passthrough_and_closed_filter(client, token, monkeypatch):
    """合法 start/end -> 透传底层 + rows 闭区间过滤 + date 取过滤后末根。"""
    seen = {}

    def fake(code, period="daily", start=None, end=None):
        seen.update(start=start, end=end)
        return _fake_kline_5()

    monkeypatch.setattr(rr, "_w4b_kline", fake)
    resp = client.get(
        "/api/v2/read/stock-kline?code=600519&start=2026-11-02&end=2026-11-04",
        headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    d = resp.get_json()["data"]
    assert seen == {"start": "2026-11-02", "end": "2026-11-04"}, seen
    assert d["start"] == "2026-11-02" and d["end"] == "2026-11-04"
    assert [r["date"] for r in d["rows"]] == ["2026-11-02", "2026-11-03", "2026-11-04"]
    assert d["date"] == "2026-11-04"  # 权威数据日 = 过滤后末根，非全量末根 2026-11-05


def test_stock_kline_invalid_dates_400(client, token):
    """日期格式非法（20260101 / 2026-02-30）-> 400 invalid_param，不静默忽略。"""
    for qs in ("&start=20260101", "&start=2026-02-30", "&start=2026-1-1",
               "&end=20260101", "&end=2026-02-30"):
        resp = client.get(f"/api/v2/read/stock-kline?code=600519{qs}",
                          headers=_auth(token))
        assert resp.status_code == 400, f"{qs}: {resp.status_code}"
        assert resp.get_json()["code"] == "invalid_param", qs


def test_stock_kline_start_after_end_400(client, token):
    """start>end -> 400 invalid_param。"""
    resp = client.get(
        "/api/v2/read/stock-kline?code=600519&start=2026-11-05&end=2026-11-01",
        headers=_auth(token))
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"


def test_stock_kline_single_date_param_ok(client, token, monkeypatch):
    """只给 start 或只给 end -> 200，缺失端回显 None，单边过滤生效。"""
    seen = []

    def fake(code, period="daily", start=None, end=None):
        seen.append((start, end))
        return _fake_kline_5()

    monkeypatch.setattr(rr, "_w4b_kline", fake)
    d1 = client.get("/api/v2/read/stock-kline?code=600519&start=2026-11-03",
                    headers=_auth(token)).get_json()["data"]
    assert [r["date"] for r in d1["rows"]] == ["2026-11-03", "2026-11-04", "2026-11-05"]
    assert d1["start"] == "2026-11-03" and d1["end"] is None
    d2 = client.get("/api/v2/read/stock-kline?code=600519&end=2026-11-02",
                    headers=_auth(token)).get_json()["data"]
    assert [r["date"] for r in d2["rows"]] == ["2026-11-01", "2026-11-02"]
    assert d2["start"] is None and d2["end"] == "2026-11-02"
    assert seen == [("2026-11-03", None), (None, "2026-11-02")], seen


def test_stock_kline_no_date_keeps_two_arg_monkeypatch(client, token, monkeypatch):
    """回归守卫：无 start/end 时旧 lambda code, period='daily' 两参数 monkeypatch 仍工作。"""
    monkeypatch.setattr(rr, "_w4b_kline",
                        lambda code, period="daily": _w4b_fake_kline())
    resp = client.get("/api/v2/read/stock-kline?code=600519&period=weekly",
                      headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    d = resp.get_json()["data"]
    assert [r["date"] for r in d["rows"]] == ["2026-11-05", "2026-11-06", "2026-11-07"]
    assert d["start"] is None and d["end"] is None


def test_stock_kline_yearly_fail_honest(client, token, monkeypatch):
    """yearly 取数失败 -> rows=[]、date=null、status ok（绝不 now()、不 500、不伪造）。"""
    monkeypatch.setattr(rr, "_w4b_kline",
                        lambda code, period="daily", start=None, end=None: None)
    obj = client.get("/api/v2/read/stock-kline?code=600519&period=yearly",
                     headers=_auth(token)).get_json()
    assert obj["status"] == "ok" and obj["code"] == "ok", obj
    assert obj["data"]["rows"] == [] and obj["data"]["date"] is None, obj["data"]


def _fake_kline_n(n=150):
    """n 根日期递增日线（工作日跨度），供长区间 limit 守卫。"""
    import pandas as pd
    dates = pd.bdate_range("2026-01-05", periods=n)
    return pd.DataFrame({
        "date": [d.strftime("%Y-%m-%d") for d in dates],
        "open": [float(i + 1) for i in range(n)],
        "close": [float(i + 1.1) for i in range(n)],
        "high": [float(i + 1.2) for i in range(n)],
        "low": [float(i + 0.9) for i in range(n)],
        "volume": [100 + i for i in range(n)],
    })


def test_stock_kline_wide_range_not_truncated_by_120(client, token, monkeypatch):
    """回归守卫：显式宽区间（150 交易日）不得被默认 limit=120 截断——
    date 取区间末根，rows 覆盖整段真实 K 线。"""
    monkeypatch.setattr(rr, "_w4b_kline",
                        lambda code, period="daily", start=None, end=None: _fake_kline_n(150))
    resp = client.get(
        "/api/v2/read/stock-kline?code=600519&start=2026-01-01&end=2026-12-31",
        headers=_auth(token))
    assert resp.status_code == 200, resp.get_data(as_text=True)[:200]
    d = resp.get_json()["data"]
    assert len(d["rows"]) == 150, f"宽区间被截断为 {len(d['rows'])} 根"
    assert d["rows"][0]["date"] == "2026-01-05" and d["rows"][-1]["date"] == d["date"]
    # 150 工作日末根约 2026-08 中旬；末根 date 为权威数据日非 now()
    assert d["date"].startswith("2026-"), d["date"]


def test_stock_kline_explicit_limit_wins_over_range_span(client, token, monkeypatch):
    """显式 ?limit= 始终优先于区间跨度放大值，仍钳 1~2000。"""
    monkeypatch.setattr(rr, "_w4b_kline",
                        lambda code, period="daily", start=None, end=None: _fake_kline_n(150))
    d = client.get(
        "/api/v2/read/stock-kline?code=600519&start=2026-01-01&end=2026-12-31&limit=5",
        headers=_auth(token)).get_json()["data"]
    assert len(d["rows"]) == 5


def test_compare_one_still_rejects_yearly(client, token):
    """compare_one 继续用 _W4B_PERIODS：yearly 仍 400（与 stock-kline 隔离不外溢）。"""
    resp = client.get("/api/v2/read/compare-one?code=600519&period=yearly",
                      headers=_auth(token))
    assert resp.status_code == 400 and resp.get_json()["code"] == "invalid_param", resp.get_json()


