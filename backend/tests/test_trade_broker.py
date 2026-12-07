"""
backend/tests/test_trade_broker.py
----------------------------------
实盘交易闭环测试（P1 补测试覆盖，之前为零测试）：

  1) SimulatedBroker 模拟撮合：买入建仓/卖出平仓/资金不足拒绝/数量非100倍数拒绝
  2) risk_check 风控：交易时段（盘内/盘外）、单笔金额上限、当日亏损停手线
  3) get_broker 工厂：sim 分支默认返回 SimulatedBroker；live 分支依赖缺失抛 BrokerUnavailable
  4) execute_order 统一入口：sim 模式落 RealOrder 流水 + 风控拦截落 rejected
  5) conditional_engine.evaluate_order：ma5_break_up / ma5_break_down / margin_stock 触发判定
  6) scan_and_execute：条件单触发后经 broker 落单（sim）

隔离：每个用例独立临时 SQLite；行情源用 monkeypatch 替换，绝不触网。
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest
from flask import Flask

from backend.app import create_app
from backend.extensions import db
from backend.config import Config
from backend.models import User, RealAccount, RealOrder, RealPosition, ConditionalOrder
from backend.broker import (
    SimulatedBroker, get_broker, risk_check, execute_order,
    BrokerUnavailable, in_trading_window,
)
from backend.broker.base import OrderResult
from backend.conditional_engine import evaluate_order, scan_and_execute
from backend.auth.service import issue_token


@pytest.fixture
def app(tmp_path):
    class _TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'trade.db'}"
        TESTING = True
        SECRET_KEY = "test"
        JWT_SECRET_KEY = "test"
    app = create_app(_TestConfig)
    with app.app_context():
        db.create_all()
        u = User(username="trader", role="user")
        u.set_password("x")
        db.session.add(u)
        db.session.commit()
        uid = u.id
    app.config["_uid"] = uid
    yield app
    with app.app_context():
        db.drop_all()


def _quote(px):
    return lambda code: px


# ================================================================== 1) 模拟撮合
def test_sim_buy_and_sell(app):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], cash=100000.0)
        db.session.add(acc)
        db.session.commit()
        br = SimulatedBroker(acc, db.session, quote_fn=_quote(10.0))
        r = br.place_order("600900", "buy", 100)
        assert r.ok and r.status == "filled"
        assert acc.cash == 100000.0 - 100 * 10.0
        pos = RealPosition.query.filter_by(user_id=acc.user_id, stock_code="600900").first()
        assert pos and pos.quantity == 100 and pos.avg_cost == 10.0
        # T+1：模拟跨日解锁后再卖（当日买入不可卖）
        pos.locked_date = "2000-01-01"
        db.session.commit()
        # 卖出
        r2 = br.place_order("600900", "sell", 100)
        assert r2.ok and r2.status == "filled"
        assert acc.cash == 100000.0


def test_sim_insufficient_cash(app):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], cash=500.0)
        db.session.add(acc)
        db.session.commit()
        br = SimulatedBroker(acc, db.session, quote_fn=_quote(10.0))
        r = br.place_order("600900", "buy", 100)  # 需 1000 元
        assert not r.ok and r.status == "rejected"
        assert "资金不足" in r.message


def test_sim_qty_must_be_100(app):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], cash=100000.0)
        db.session.add(acc)
        db.session.commit()
        br = SimulatedBroker(acc, db.session, quote_fn=_quote(10.0))
        r = br.place_order("600900", "buy", 150)  # 非 100 倍数
        assert not r.ok and r.status == "rejected"


def test_sim_no_quote_fails(app):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], cash=100000.0)
        db.session.add(acc)
        db.session.commit()
        br = SimulatedBroker(acc, db.session, quote_fn=lambda code: None)
        r = br.place_order("600900", "buy", 100)
        assert not r.ok and r.status == "failed"


# ================================================================== 2) 风控
def test_risk_check_outside_trading_window(app, monkeypatch):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"])
        db.session.add(acc)
        db.session.commit()
        # 周日 00:00 盘外
        now = datetime(2026, 8, 23, 0, 0, tzinfo=timezone(timedelta(hours=8)))
        monkeypatch.setattr("backend.broker._now_bj", lambda: now)
        assert not in_trading_window(now)
        reason = risk_check(acc, db.session, "600900", "buy", 100, 10.0)
        assert reason and "交易时段" in reason


def test_risk_check_inside_window_passes(app, monkeypatch):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"])
        db.session.add(acc)
        db.session.commit()
        # 周三 10:00 盘内
        now = datetime(2026, 8, 26, 10, 0, tzinfo=timezone(timedelta(hours=8)))
        monkeypatch.setattr("backend.broker._now_bj", lambda: now)
        assert in_trading_window(now)
        reason = risk_check(acc, db.session, "600900", "buy", 100, 10.0)
        assert reason is None


def test_risk_check_amount_limit(app, monkeypatch):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], max_order_amount=1000.0)
        db.session.add(acc)
        db.session.commit()
        now = datetime(2026, 8, 26, 10, 0, tzinfo=timezone(timedelta(hours=8)))
        monkeypatch.setattr("backend.broker._now_bj", lambda: now)
        # 100 股 * 50 元 = 5000 > 1000 上限
        reason = risk_check(acc, db.session, "600900", "buy", 100, 50.0)
        assert reason and "上限" in reason


def test_risk_check_daily_loss_pause(app, monkeypatch):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], risk_paused_date="2026-08-26")
        db.session.add(acc)
        db.session.commit()
        now = datetime(2026, 8, 26, 10, 0, tzinfo=timezone(timedelta(hours=8)))
        monkeypatch.setattr("backend.broker._now_bj", lambda: now)
        reason = risk_check(acc, db.session, "600900", "buy", 100, 10.0)
        assert reason and "停手" in reason


# ================================================================== 3) 工厂
def test_get_broker_sim_default(app):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"])  # live_mode=False
        db.session.add(acc)
        db.session.commit()
        br = get_broker(acc, db.session)
        assert isinstance(br, SimulatedBroker)
        assert not br.is_live


def test_get_broker_live_unavailable(app, monkeypatch):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], broker_type="qmt", live_mode=True,
                          broker_config='{"qmt_path":"/x","account_id":"123"}')
        db.session.add(acc)
        db.session.commit()
        # xtquant 在测试环境不存在 → 应抛 BrokerUnavailable
        with pytest.raises(BrokerUnavailable):
            get_broker(acc, db.session)


# ================================================================== 4) execute_order 统一入口
def test_execute_order_sim_filled_and_audit(app, monkeypatch):
    with app.app_context():
        monkeypatch.setattr("backend.broker._server_quote", _quote(10.0))
        monkeypatch.setattr("backend.broker._now_bj",
                            lambda: datetime(2026, 8, 26, 10, 0, tzinfo=timezone(timedelta(hours=8))))
        acc = RealAccount(user_id=app.config["_uid"], cash=100000.0)
        db.session.add(acc)
        db.session.commit()
        order, result = execute_order(acc, db.session, code="600900", name="长电科技",
                                      side="buy", quantity=100, price=10.0, source="manual")
        db.session.commit()
        assert result.ok and order.status == "filled"
        assert order.amount == 1000.0
        assert RealOrder.query.filter_by(user_id=acc.user_id).count() == 1


def test_execute_order_risk_rejected_audited(app, monkeypatch):
    with app.app_context():
        monkeypatch.setattr("backend.broker._server_quote", _quote(10.0))
        monkeypatch.setattr("backend.broker._now_bj",
                            lambda: datetime(2026, 8, 26, 10, 0, tzinfo=timezone(timedelta(hours=8))))
        acc = RealAccount(user_id=app.config["_uid"], cash=100000.0,
                          max_order_amount=500.0)  # 100*10=1000 > 500
        db.session.add(acc)
        db.session.commit()
        order, result = execute_order(acc, db.session, code="600900", name="",
                                      side="buy", quantity=100, price=10.0)
        db.session.commit()
        assert not result.ok and order.status == "rejected"
        # 风控拒绝也落流水（可审计）
        assert RealOrder.query.filter_by(user_id=acc.user_id).count() == 1


# ================================================================== 5) 条件单评估
def test_cond_ma5_break_up_triggers(app, monkeypatch):
    co = ConditionalOrder(user_id=app.config["_uid"], stock_code="600900",
                          trigger_type="ma5_break_up", action="buy", quantity=100)
    # 构造：昨收<=昨MA5，现价>今MA5
    closes = [9.0, 9.1, 9.0, 9.2, 8.9]  # 末值8.9<MA5(9.04)，满足昨收<=昨MA5
    monkeypatch.setattr("backend.conditional_engine._recent_closes", lambda code, n=10: closes)
    monkeypatch.setattr("backend.conditional_engine._latest_price", lambda code: 9.5)  # 现价突破
    hit, info = evaluate_order(co)
    assert hit, info


def test_cond_ma5_break_down_triggers(app, monkeypatch):
    co = ConditionalOrder(user_id=app.config["_uid"], stock_code="600900",
                          trigger_type="ma5_break_down", action="sell", quantity=100)
    closes = [10.0, 10.1, 10.0, 10.2, 10.1]  # MA5≈10.08
    monkeypatch.setattr("backend.conditional_engine._recent_closes", lambda code, n=10: closes)
    monkeypatch.setattr("backend.conditional_engine._latest_price", lambda code: 9.5)  # 跌破
    hit, info = evaluate_order(co)
    assert hit, info


def test_cond_margin_stock(app, monkeypatch):
    co = ConditionalOrder(user_id=app.config["_uid"], stock_code="600900",
                          trigger_type="margin_stock", action="buy", quantity=100,
                          trigger_params='{"threshold": 1000}')
    monkeypatch.setattr("modules.margin_trading.get_stock_margin_buy",
                        lambda code: {"date": "2026-08-25", "rzmr": 2_000_000})  # 200万元 < 1000万
    hit, info = evaluate_order(co)
    assert not hit  # 200万 < 1000万阈值
    monkeypatch.setattr("modules.margin_trading.get_stock_margin_buy",
                        lambda code: {"date": "2026-08-25", "rzmr": 20_000_000})  # 2000万 >= 1000万
    hit2, _ = evaluate_order(co)
    assert hit2


# ================================================================== 6) 扫描执行落单
def test_scan_and_execute_fills_conditional(app, monkeypatch):
    with app.app_context():
        monkeypatch.setattr("backend.conditional_engine._recent_closes",
                            lambda code, n=10: [9.0, 9.1, 9.0, 9.2, 8.9])
        monkeypatch.setattr("backend.conditional_engine._latest_price", lambda code: 9.5)
        monkeypatch.setattr("backend.broker._server_quote", _quote(9.5))
        monkeypatch.setattr("backend.broker._now_bj",
                            lambda: datetime(2026, 8, 26, 10, 0, tzinfo=timezone(timedelta(hours=8))))
        co = ConditionalOrder(user_id=app.config["_uid"], stock_code="600900",
                              stock_name="长电科技", trigger_type="ma5_break_up",
                              action="buy", quantity=100, status="pending", active=True)
        db.session.add(co)
        acc = RealAccount(user_id=app.config["_uid"], cash=100000.0)
        db.session.add(acc)
        db.session.commit()

        stats = scan_and_execute(app)
        assert stats["checked"] >= 1
        assert stats["triggered"] >= 1
        assert stats["filled"] >= 1
        # 模拟账本应已建仓
        pos = RealPosition.query.filter_by(user_id=acc.user_id, stock_code="600900").first()
        assert pos and pos.quantity == 100


# ================================================================== 7) 账户密码占位符
def _auth_headers(app):
    with app.app_context():
        u = User.query.filter_by(username="trader").first()
        tok = issue_token(u)
    return {"Authorization": f"Bearer {tok}"}


def test_account_update_drops_placeholder_password_without_old(app):
    """首次保存前端回传 ****** → 直接丢弃，不把占位符当真实密码写库。"""
    client = app.test_client()
    resp = client.put(
        "/api/trade/account",
        json={"broker_type": "easytrader",
              "broker_config": {"use": "ths", "exe_path": "C:/x.exe", "password": "******"}},
        headers=_auth_headers(app),
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        cfg = acc.config_dict()
        assert cfg.get("use") == "ths"
        assert "password" not in cfg


def test_account_update_keeps_old_password_on_placeholder(app):
    """已保存密码 + 前端回传 ****** → 沿用旧密码，不覆盖成占位符。"""
    with app.app_context():
        acc = RealAccount(
            user_id=app.config["_uid"], broker_type="easytrader",
            broker_config='{"use":"ths","exe_path":"C:/x.exe","password":"secret"}',
        )
        db.session.add(acc)
        db.session.commit()
    client = app.test_client()
    resp = client.put(
        "/api/trade/account",
        json={"broker_config": {"use": "ths", "exe_path": "C:/x.exe", "password": "******"}},
        headers=_auth_headers(app),
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        assert acc.config_dict().get("password") == "secret"


def test_account_update_drops_legacy_placeholder_password(app):
    """旧配置本身已写成 ******（历史脏数据）→ 再次回传占位符时清除，不继续认假值。"""
    with app.app_context():
        acc = RealAccount(
            user_id=app.config["_uid"], broker_type="easytrader",
            broker_config='{"use":"ths","exe_path":"C:/x.exe","password":"******"}',
        )
        db.session.add(acc)
        db.session.commit()
    client = app.test_client()
    resp = client.put(
        "/api/trade/account",
        json={"broker_config": {"use": "ths", "exe_path": "C:/x.exe", "password": "******"}},
        headers=_auth_headers(app),
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        assert "password" not in acc.config_dict()


def test_account_update_keeps_non_password_asterisk_value(app):
    """非密码字段即便是全 * 也照常保存（占位符只针对密码类字段）。"""
    client = app.test_client()
    resp = client.put(
        "/api/trade/account",
        json={"broker_config": {"qmt_path": "C:/QMT", "account_id": "******"}},
        headers=_auth_headers(app),
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        assert acc.config_dict().get("account_id") == "******"


def test_account_update_password_key_case_insensitive(app):
    """旧键名大小写不同（Password）也能沿用真实密码，与脱敏口径保持一致。"""
    with app.app_context():
        acc = RealAccount(
            user_id=app.config["_uid"], broker_type="easytrader",
            broker_config='{"use":"ths","exe_path":"C:/x.exe","Password":"secret"}',
        )
        db.session.add(acc)
        db.session.commit()
    client = app.test_client()
    resp = client.put(
        "/api/trade/account",
        json={"broker_config": {"use": "ths", "exe_path": "C:/x.exe", "password": "******"}},
        headers=_auth_headers(app),
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        cfg = acc.config_dict()
        assert cfg.get("password") == "secret"
        assert "Password" not in cfg


# ================================================================== 7b) 密码占位符边界
def test_account_update_null_config_keeps_password(app):
    """broker_config 显式 null = 不修改，不得清空含密码的配置。"""
    with app.app_context():
        db.session.add(RealAccount(
            user_id=app.config["_uid"], broker_type="easytrader",
            broker_config='{"use":"ths","exe_path":"C:/x.exe","password":"secret"}',
        ))
        db.session.commit()
    client = app.test_client()
    resp = client.put("/api/trade/account", json={"broker_config": None},
                      headers=_auth_headers(app))
    assert resp.status_code == 200, resp.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        cfg = acc.config_dict()
        assert cfg.get("password") == "secret"
        assert cfg.get("use") == "ths"


def test_account_update_partial_config_keeps_password(app):
    """只传部分字段（不带 password）时，旧密码保留，不因整体替换而丢失。"""
    with app.app_context():
        db.session.add(RealAccount(
            user_id=app.config["_uid"], broker_type="easytrader",
            broker_config='{"use":"ths","exe_path":"C:/x.exe","password":"secret"}',
        ))
        db.session.commit()
    client = app.test_client()
    resp = client.put("/api/trade/account",
                      json={"broker_config": {"use": "universal"}},
                      headers=_auth_headers(app))
    assert resp.status_code == 200, resp.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        cfg = acc.config_dict()
        assert cfg.get("use") == "universal"
        assert cfg.get("password") == "secret"
        assert "exe_path" not in cfg  # 非密码字段仍按替换语义


def test_account_update_empty_or_null_password_clears(app):
    """空串 / null 是显式清除，不能把旧密码带回来。"""
    client = app.test_client()
    with app.app_context():
        db.session.add(RealAccount(
            user_id=app.config["_uid"], broker_type="easytrader",
            broker_config='{"use":"ths","password":"secret"}',
        ))
        db.session.commit()
    r1 = client.put("/api/trade/account",
                    json={"broker_config": {"use": "ths", "password": ""}},
                    headers=_auth_headers(app))
    assert r1.status_code == 200, r1.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        assert "password" not in acc.config_dict()
    client.put("/api/trade/account",
               json={"broker_config": {"password": "secret2"}},
               headers=_auth_headers(app))
    client.put("/api/trade/account",
               json={"broker_config": {"password": None}},
               headers=_auth_headers(app))
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        assert "password" not in acc.config_dict()


def test_account_update_nested_password_placeholder(app):
    """嵌套配置里的 ****** 也要识别，不能把占位符当真实密码存进嵌套结构。"""
    with app.app_context():
        db.session.add(RealAccount(
            user_id=app.config["_uid"], broker_type="easytrader",
            broker_config='{"auth":{"user":"u1","password":"secret"}}',
        ))
        db.session.commit()
    client = app.test_client()
    resp = client.put(
        "/api/trade/account",
        json={"broker_config": {"auth": {"user": "u2", "password": "******"}}},
        headers=_auth_headers(app),
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        auth = acc.config_dict()["auth"]
        assert auth["user"] == "u2"
        assert auth["password"] == "secret"


# ================================================================== 8) 输入校验（实盘安全）
def _in_window(monkeypatch):
    monkeypatch.setattr("backend.broker._now_bj",
                        lambda: datetime(2026, 8, 26, 10, 0, tzinfo=timezone(timedelta(hours=8))))


def test_place_order_rejects_negative_price(app, monkeypatch):
    """负价必须 400，不能被下游回落成市价单（否则绕过单笔金额风控）。"""
    _in_window(monkeypatch)
    monkeypatch.setattr("backend.broker._server_quote", lambda code: 10.0)
    with app.app_context():
        db.session.add(RealAccount(user_id=app.config["_uid"], cash=100000.0))
        db.session.commit()
    client = app.test_client()
    resp = client.post(
        "/api/trade/orders",
        json={"stock_code": "600900", "side": "buy", "quantity": 100, "price": -5},
        headers=_auth_headers(app),
    )
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"
    with app.app_context():
        assert RealOrder.query.filter_by(user_id=app.config["_uid"]).count() == 0


def test_place_order_rejects_non_finite_price(app, monkeypatch):
    _in_window(monkeypatch)
    with app.app_context():
        db.session.add(RealAccount(user_id=app.config["_uid"], cash=100000.0))
        db.session.commit()
    client = app.test_client()
    resp = client.post(
        "/api/trade/orders",
        json={"stock_code": "600900", "side": "buy", "quantity": 100, "price": 1e999},
        headers=_auth_headers(app),
    )
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"


def test_place_order_quantity_overflow_returns_400(app):
    """1e999 会变成 inf，int(inf) 抛 OverflowError；必须收敛为 400 而非 500。"""
    client = app.test_client()
    resp = client.post(
        "/api/trade/orders",
        json={"stock_code": "600900", "side": "buy", "quantity": 1e999},
        headers=_auth_headers(app),
    )
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"


def test_account_update_rejects_string_live_mode(app):
    """字符串 "false" 经 bool() 会变真值并开启实盘；必须拒绝（失败即关闭）。"""
    client = app.test_client()
    r1 = client.put("/api/trade/account", json={"broker_type": "qmt"},
                    headers=_auth_headers(app))
    assert r1.status_code == 200, r1.get_data(as_text=True)
    r2 = client.put("/api/trade/account", json={"live_mode": "false"},
                    headers=_auth_headers(app))
    assert r2.status_code == 400
    assert r2.get_json()["code"] == "invalid_param"
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        assert acc.live_mode is False


def test_account_update_rejects_non_finite_risk_limit(app):
    client = app.test_client()
    resp = client.put("/api/trade/account", json={"max_order_amount": 1e999},
                      headers=_auth_headers(app))
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"
    resp2 = client.put("/api/trade/account", json={"daily_loss_limit": 1e999},
                       headers=_auth_headers(app))
    assert resp2.status_code == 400


def test_account_update_clear_pause_requires_boolean_true(app):
    """clear_risk_pause 只认严格 True；"false" 等真值字符串不得误解除停手。"""
    with app.app_context():
        db.session.add(RealAccount(user_id=app.config["_uid"], risk_paused_date="2026-12-05"))
        db.session.commit()
    client = app.test_client()
    resp = client.put("/api/trade/account", json={"clear_risk_pause": "false"},
                      headers=_auth_headers(app))
    assert resp.status_code == 200, resp.get_data(as_text=True)
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        assert acc.risk_paused_date == "2026-12-05"
    client.put("/api/trade/account", json={"clear_risk_pause": True},
               headers=_auth_headers(app))
    with app.app_context():
        acc = RealAccount.query.filter_by(user_id=app.config["_uid"]).first()
        assert acc.risk_paused_date is None


def test_cond_toggle_rejects_string_active(app):
    """字符串 "false" 不得把条件单误启用（实盘会触发真实委托）。"""
    with app.app_context():
        co = ConditionalOrder(user_id=app.config["_uid"], stock_code="600900",
                              trigger_type="ma5_break_up", action="buy",
                              quantity=100, status="pending", active=False)
        db.session.add(co)
        db.session.commit()
        oid = co.id
    client = app.test_client()
    resp = client.put(f"/api/cond-orders/{oid}", json={"active": "false"},
                      headers=_auth_headers(app))
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_param"
    with app.app_context():
        assert db.session.get(ConditionalOrder, oid).active is False


# ================================================================== 9) 条件单扫描安全
def test_scan_and_execute_scoped_to_user(app, monkeypatch):
    """手动扫描必须只处理当前用户的条件单，不能越权触发他人的实盘委托。"""
    with app.app_context():
        other = User(username="other_trader", role="user")
        other.set_password("x")
        db.session.add(other)
        db.session.commit()
        other_id = other.id
        db.session.add_all([
            ConditionalOrder(user_id=app.config["_uid"], stock_code="600900",
                             trigger_type="ma5_break_up", action="buy", quantity=100,
                             status="pending", active=True),
            ConditionalOrder(user_id=other_id, stock_code="600901",
                             trigger_type="ma5_break_up", action="buy", quantity=100,
                             status="pending", active=True),
        ])
        db.session.commit()
        other_order_id = ConditionalOrder.query.filter_by(user_id=other_id).first().id

    monkeypatch.setattr("backend.conditional_engine.evaluate_order", lambda co: (False, "no"))
    stats = scan_and_execute(app, user_id=app.config["_uid"])
    assert stats["checked"] == 1
    with app.app_context():
        untouched = db.session.get(ConditionalOrder, other_order_id)
        assert untouched.status == "pending"
        assert untouched.last_checked_at is None


def test_scan_and_execute_mutex_returns_busy(app):
    """调度器与手动扫描并发时，后到者返回 busy，避免同一条件单被重复下单。"""
    import backend.conditional_engine as ce
    assert ce._SCAN_LOCK.acquire(blocking=False)
    try:
        stats = ce.scan_and_execute(app)
        assert stats.get("busy") is True
        assert stats["checked"] == 0
    finally:
        ce._SCAN_LOCK.release()


def test_cond_scan_route_returns_409_when_busy(app):
    import backend.conditional_engine as ce
    assert ce._SCAN_LOCK.acquire(blocking=False)
    try:
        client = app.test_client()
        resp = client.post("/api/cond-orders/scan", headers=_auth_headers(app))
        assert resp.status_code == 409
        assert resp.get_json()["code"] == "scan_busy"
    finally:
        ce._SCAN_LOCK.release()


def test_eval_ma5_break_skips_when_quote_unavailable(monkeypatch):
    """取不到现价时不得用昨收冒充现价，避免基于过期数据触发真实委托。"""
    co = ConditionalOrder(user_id=1, stock_code="600900", trigger_type="ma5_break_up",
                          action="buy", quantity=100)
    # 这组数据在「用昨收当现价」的旧实现下会误判为上穿
    monkeypatch.setattr("backend.conditional_engine._recent_closes",
                        lambda code, n=10: [11.0, 9.9, 9.9, 9.9, 10.0])
    monkeypatch.setattr("backend.conditional_engine._latest_price", lambda code: None)
    hit, info = evaluate_order(co)
    assert not hit
    assert "无法获取最新价" in info


def test_scan_expiry_uses_beijing_now(app, monkeypatch):
    """到期判断必须按北京日期；服务器时区不是东八区时也不能晚/早一天失效。"""
    monkeypatch.setattr(
        "backend.broker._now_bj",
        lambda: datetime(2030, 1, 2, 9, 30, tzinfo=timezone(timedelta(hours=8))),
    )
    with app.app_context():
        co = ConditionalOrder(user_id=app.config["_uid"], stock_code="600900",
                              trigger_type="ma5_break_up", action="buy", quantity=100,
                              status="pending", active=True, expire_date="2030-01-01")
        db.session.add(co)
        db.session.commit()
        oid = co.id
    stats = scan_and_execute(app, user_id=app.config["_uid"])
    assert stats["expired"] == 1
    with app.app_context():
        co = db.session.get(ConditionalOrder, oid)
        assert co.status == "expired"
        assert co.active is False


# ================================================================== 10) 风控切日时区
def test_risk_check_daily_loss_uses_beijing_day_boundary(app, monkeypatch):
    """当日亏损停手按北京 0 点切日：北京 0-8 点的成交必须计入当天。"""
    monkeypatch.setattr(
        "backend.broker._now_bj",
        lambda: datetime(2026, 8, 26, 9, 30, tzinfo=timezone(timedelta(hours=8))),
    )
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], max_order_amount=0.0,
                          daily_loss_limit=1000.0)
        db.session.add(acc)
        db.session.commit()
        # 北京 2026-08-26 04:00 == UTC 2026-08-25 20:00（属北京当天）
        db.session.add(RealOrder(
            user_id=acc.user_id, stock_code="600900", side="buy", price=50.0,
            quantity=100, amount=5000.0, status="filled", mode="sim", source="manual",
            created_at=datetime(2026, 8, 25, 20, 0),
        ))
        db.session.commit()
        reason = risk_check(acc, db.session, "600900", "buy", 100, 10.0)
        assert reason and "停手" in reason
        assert acc.risk_paused_date == "2026-08-26"


# ================================================================== 11) 模拟账本 T+1
def test_sim_t1_same_day_buy_not_sellable(app):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], cash=100000.0)
        db.session.add(acc)
        db.session.commit()
        br = SimulatedBroker(acc, db.session, quote_fn=_quote(10.0))
        assert br.place_order("600900", "buy", 100).ok
        pos = RealPosition.query.filter_by(user_id=acc.user_id, stock_code="600900").first()
        assert pos.quantity == 100 and pos.available == 0 and pos.locked_qty == 100
        r = br.place_order("600900", "sell", 100)
        assert not r.ok and "可卖" in r.message


def test_sim_t1_next_day_sellable(app):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], cash=100000.0)
        db.session.add(acc)
        db.session.commit()
        br = SimulatedBroker(acc, db.session, quote_fn=_quote(10.0))
        assert br.place_order("600900", "buy", 100).ok
        pos = RealPosition.query.filter_by(user_id=acc.user_id, stock_code="600900").first()
        pos.locked_date = "2000-01-01"  # 模拟已跨日
        db.session.commit()
        assert br.place_order("600900", "sell", 100).ok
        assert RealPosition.query.filter_by(user_id=acc.user_id, stock_code="600900").first() is None


def test_sim_t1_multi_day_partial(app):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], cash=100000.0)
        db.session.add(acc)
        db.session.commit()
        br = SimulatedBroker(acc, db.session, quote_fn=_quote(10.0))
        assert br.place_order("600900", "buy", 100).ok
        pos = RealPosition.query.filter_by(user_id=acc.user_id, stock_code="600900").first()
        pos.locked_date = "2000-01-01"  # 跨日
        db.session.commit()

        # 跨日再买 100：先解锁旧 100，再锁新 100
        assert br.place_order("600900", "buy", 100).ok
        pos = RealPosition.query.filter_by(user_id=acc.user_id, stock_code="600900").first()
        assert pos.quantity == 200 and pos.available == 100 and pos.locked_qty == 100

        # 可用只有 100，卖 200 拒绝；卖 100 成功，剩 100 仍锁定
        r = br.place_order("600900", "sell", 200)
        assert not r.ok and "可卖" in r.message
        assert br.place_order("600900", "sell", 100).ok
        pos = RealPosition.query.filter_by(user_id=acc.user_id, stock_code="600900").first()
        assert pos.quantity == 100 and pos.available == 0 and pos.locked_qty == 100


def test_position_to_dict_shows_unlocked_available_without_write(app):
    with app.app_context():
        pos = RealPosition(user_id=app.config["_uid"], stock_code="600900",
                           quantity=100, available=0, locked_qty=100,
                           locked_date="2000-01-01", avg_cost=10.0, last_price=0.0)
        db.session.add(pos)
        db.session.commit()
        pid = pos.id
        assert pos.to_dict()["available"] == 100
        # 只读计算：DB 里的 available 仍是 0，等下次下单才落库
        db.session.expire_all()
        assert db.session.get(RealPosition, pid).available == 0


def test_sim_legacy_position_without_lock_is_sellable(app):
    with app.app_context():
        acc = RealAccount(user_id=app.config["_uid"], cash=1000.0)
        db.session.add(acc)
        db.session.add(RealPosition(user_id=acc.user_id, stock_code="600900",
                                    quantity=100, available=100, avg_cost=10.0,
                                    last_price=10.0))
        db.session.commit()
        br = SimulatedBroker(acc, db.session, quote_fn=_quote(10.0))
        assert br.place_order("600900", "sell", 100).ok


def test_migrate_position_t1_adds_columns_and_backfills(tmp_path):
    import sqlite3

    from backend.scripts.migrate_add_position_t1 import migrate

    db_file = tmp_path / "old.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        "CREATE TABLE real_positions (id INTEGER PRIMARY KEY, user_id INTEGER, "
        "stock_code TEXT, quantity INTEGER, available INTEGER)"
    )
    conn.execute(
        "INSERT INTO real_positions (user_id, stock_code, quantity, available) "
        "VALUES (1, '600900', 100, 0)"
    )
    conn.commit()
    conn.close()

    class _AppLike:
        config = {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file}"}

    assert migrate(_AppLike()) is True
    conn = sqlite3.connect(db_file)
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(real_positions)")}
        assert {"locked_qty", "locked_date"} <= cols
        # 回填：老数据全部可卖
        assert conn.execute(
            "SELECT available, locked_qty FROM real_positions"
        ).fetchone() == (100, 0)
    finally:
        conn.close()
    # 幂等：列已存在时不再改动
    assert migrate(_AppLike()) is False
