"""
backend/tests/test_alert_routes_evaluate.py
--------------------------------------------
A1 批次端点契约测试（E1 个股预警评估 + T2 市场告警规则三端点）：

  - POST /api/price-alerts/evaluate：triggered 三态（True 回写 DB / None 待验证
    不回写且响应 null），alert_ids 过滤与越权 404，未鉴权 401；
  - GET/PUT /api/alert-rules：规则清单 + 通道可用性；非法结构 422；
  - POST /api/alert-rules/evaluate：三值逻辑评估、触发写日志、push 透传真实原因。

外部依赖（fetcher / snapshot / 规则文件 / 推送）全部 monkeypatch，
绝不写真实 data/alert_rules.json、绝不发起网络请求。

运行：
    python -m pytest backend/tests/test_alert_routes_evaluate.py -q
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

from backend.app import create_app  # noqa: E402
from backend.extensions import db  # noqa: E402
from backend.config import Config  # noqa: E402
from backend.models import User, PriceAlert  # noqa: E402
import backend.api.market_routes as market_routes  # noqa: E402
import modules.alert_evaluation as alert_evaluation  # noqa: E402
import modules.alert_rules as alert_rules  # noqa: E402
import modules.push_channel as push_channel  # noqa: E402


# ---------------------------------------------------------------- fixtures
@pytest.fixture
def app(tmp_path):
    class _TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 't.db'}"
        RATE_LIMIT_ENABLED = False
        TESTING = True
        JWT_EXPIRES_SECONDS = 3600

    application = create_app(_TestConfig)
    with application.app_context():
        db.create_all()
        for uname in ("alice", "bob"):
            u = User(username=uname, role="user")
            u.set_password("Pass@123")
            db.session.add(u)
        db.session.commit()
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def _token(client, username):
    r = client.post("/api/auth/login", json={"username": username, "password": "Pass@123"})
    assert r.status_code == 200, f"login failed: {r.status_code} {r.text[:200]}"
    return r.get_json()["data"]["token"]


def _H(tok):
    return {"Authorization": f"Bearer {tok}"}


def _mk_alert(app, username, code="600519", atype="price", target=10.0):
    with app.app_context():
        u = User.query.filter_by(username=username).one()
        a = PriceAlert(user_id=u.id, stock_code=code, stock_name="测试股",
                       alert_type=atype, condition="above", target_price=target,
                       active=True, triggered=False)
        db.session.add(a)
        db.session.commit()
        return a.id


# ---------------------------------------------------------------- E1 个股评估
def test_evaluate_writes_true_and_keeps_none(client, app, monkeypatch):
    """triggered=True 回写 DB；None（待验证）不回写且响应 null——不谎报 False。"""
    id_true = _mk_alert(app, "alice")
    id_none = _mk_alert(app, "alice", target=99.0)

    def fake_parallel(alerts, fetcher=None):
        out = []
        for a in alerts:
            if a["id"] == id_true:
                out.append((True, "现价 12.00 / 目标 10.00"))
            else:
                out.append((None, "行情不可用"))
        return out

    monkeypatch.setattr(alert_evaluation, "evaluate_alerts_parallel", fake_parallel)
    monkeypatch.setattr(market_routes, "get_fetcher", lambda: object())

    tok = _token(client, "alice")
    r = client.post("/api/price-alerts/evaluate", headers=_H(tok))
    assert r.status_code == 200, r.text[:300]
    data = r.get_json()["data"]
    assert len(data) == 2
    by_id = {d["id"]: d for d in data}
    assert by_id[id_true]["triggered"] is True
    assert by_id[id_none]["triggered"] is None  # JSON null

    with app.app_context():
        row_t = db.session.get(PriceAlert, id_true)
        row_n = db.session.get(PriceAlert, id_none)
        assert row_t.triggered is True and row_t.triggered_at is not None
        assert row_n.triggered is False  # DB 保持创建默认，未被谎写


def test_evaluate_alert_ids_filters_and_403_foreign(client, app, monkeypatch):
    """alert_ids 只评估指定项；他人 id / 不存在 id → 404。"""
    mine = _mk_alert(app, "alice")
    others = _mk_alert(app, "bob")
    seen = []

    def fake_parallel(alerts, fetcher=None):
        seen.extend(a["id"] for a in alerts)
        return [(False, "监测中") for _ in alerts]

    monkeypatch.setattr(alert_evaluation, "evaluate_alerts_parallel", fake_parallel)
    monkeypatch.setattr(market_routes, "get_fetcher", lambda: object())

    tok = _token(client, "alice")
    r = client.post("/api/price-alerts/evaluate", json={"alert_ids": [mine]},
                    headers=_H(tok))
    assert r.status_code == 200 and seen == [mine]

    r = client.post("/api/price-alerts/evaluate",
                    json={"alert_ids": [mine, others]}, headers=_H(tok))
    assert r.status_code == 404

    r = client.post("/api/price-alerts/evaluate",
                    json={"alert_ids": ["not-int"]}, headers=_H(tok))
    assert r.status_code == 422


def test_evaluate_requires_auth(client):
    r = client.post("/api/price-alerts/evaluate")
    assert r.status_code in (401, 403)


# ---------------------------------------------------------------- T2 规则端点
def test_rules_get_and_put_roundtrip(client, app, monkeypatch):
    """GET 返回 rules+channels；PUT 合法保存→回读一致；非法结构 422。"""
    saved = {}

    def fake_save(rules, path=None):
        saved["rules"] = rules
        return True

    monkeypatch.setattr(alert_rules, "save_rules", fake_save)

    tok = _token(client, "alice")
    r = client.get("/api/alert-rules", headers=_H(tok))
    assert r.status_code == 200
    data = r.get_json()["data"]
    assert isinstance(data["rules"], list) and isinstance(data["channels"], dict)
    assert "log" in data["channels"]

    rule = {"id": "rX", "name": "温度过低", "logic": "AND",
            "conditions": [{"metric": "temperature", "op": "lt", "value": 20}],
            "channel": "log"}
    r = client.put("/api/alert-rules", json={"rules": [rule]}, headers=_H(tok))
    assert r.status_code == 200, r.text[:300]
    assert saved["rules"][0]["id"] == "rX"
    assert saved["rules"][0]["channel"] == "log"  # 缺省回退

    for bad, why in [
        ({"rules": "nope"}, "非数组"),
        ({"rules": [{"id": "", "conditions": [{"metric": "t", "op": "gt", "value": 1}]}]}, "空 id"),
        ({"rules": [{"id": "r1", "conditions": []}]}, "空 conditions"),
        ({"rules": [{"id": "r1", "conditions": [{"metric": "t", "op": "hack", "value": 1}]}]}, "非法 op"),
        ({"rules": [{"id": "r1", "conditions": [{"metric": "t", "op": "gt", "value": 1}], "channel": "sms"}]}, "非法 channel"),
    ]:
        r = client.put("/api/alert-rules", json=bad, headers=_H(tok))
        assert r.status_code == 422, f"{why} 应 422: {r.status_code} {r.text[:200]}"


def test_rules_evaluate_tri_state_log_and_push(client, app, monkeypatch):
    """评估：快照注入 → 触发规则写日志；push=True 透传真实原因（不伪造发送）。"""
    monkeypatch.setattr(alert_rules, "load_rules", lambda path=None: [
        {"id": "r1", "name": "情绪冰点", "logic": "AND",
         "conditions": [{"metric": "temperature", "op": "lt", "value": 20}],
         "channel": "log"},
        {"id": "r2", "name": "涨停潮", "logic": "AND",
         "conditions": [{"metric": "limit_up", "op": "gt", "value": 80},
                        {"metric": "median_chg", "op": "gt", "value": 5}],
         "channel": "log"},
    ])
    # 快照：temperature=10（触发 r1）；limit_up 缺失（r2 AND 有未知 → 不触发，不猜测）
    monkeypatch.setattr(alert_rules, "build_market_snapshot",
                        lambda: {"temperature": 10.0, "zt_fail_ratio": 50.0})
    log_calls = []

    def fake_write(lines, path=None):
        log_calls.append(list(lines))
        return True

    monkeypatch.setattr(alert_rules, "write_alert_log", fake_write)
    push_calls = []
    monkeypatch.setattr(push_channel, "push_text",
                        lambda text, prefer="auto": (push_calls.append(text) or
                                                     {"sent": False, "channel": "none",
                                                      "reason": "未配置任何可用推送通道"}))

    tok = _token(client, "alice")
    r = client.post("/api/alert-rules/evaluate", json={}, headers=_H(tok))
    assert r.status_code == 200, r.text[:300]
    data = r.get_json()["data"]
    assert data["snapshot"]["temperature"] == 10.0
    assert data["triggered_count"] == 1
    r1 = next(x for x in data["results"] if x["id"] == "r1")
    r2 = next(x for x in data["results"] if x["id"] == "r2")
    assert r1["triggered"] is True
    assert r2["triggered"] is False and r2["detail"]["unknown"]  # unknown 明细透出
    assert len(log_calls) == 1 and "情绪冰点" in log_calls[0][0]
    assert data["push"] is None  # 未要求推送

    r = client.post("/api/alert-rules/evaluate", json={"push": True}, headers=_H(tok))
    data = r.get_json()["data"]
    assert data["push"]["sent"] is False
    assert "未配置" in data["push"]["reason"]  # 真实原因，绝不伪造发送
    assert push_calls and "StockSignal 告警" in push_calls[0]


def test_rules_endpoints_require_auth(client):
    assert client.get("/api/alert-rules").status_code in (401, 403)
    assert client.put("/api/alert-rules", json={"rules": []}).status_code in (401, 403)
    assert client.post("/api/alert-rules/evaluate").status_code in (401, 403)
