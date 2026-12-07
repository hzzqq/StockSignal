"""
backend/tests/test_broker_reconcile.py
--------------------------------------
券商委托回报对账测试（全部用假券商，绝不触网 / 绝不触真实资金）：

  1) 已成交回报：订单回写 + 持仓建仓（T+1 锁定），账户 cash 不被误改；
  2) 重复同步幂等：同一回报同步两次不重复加仓 / 加钱；
  3) 部分成交 → 全额成交：按增量累计成交数量与金额；
  4) 卖出成交：持仓与可用数量同步扣减；
  5) 券商不可用：订单保持 submitted + 返回真实原因，绝不编造成交；
  6) 非 live / 无券商委托号：不同步；
  7) execute_order：submitted 不写成交额；
  8) 迁移脚本：幂等加列 + 历史回填；
  9) 手动同步 API 端点。
"""
from __future__ import annotations

import os
import sqlite3
import sys
from datetime import timedelta

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest

from backend.app import create_app
from backend.broker.base import BrokerOrderState, BrokerUnavailable, OrderResult
from backend.broker.reconcile import sync_order_status
from backend.config import Config
from backend.extensions import db
from backend.models import RealAccount, RealOrder, RealPosition, User
from backend.auth.service import issue_token
from backend.utils.timeutil import utc_now


@pytest.fixture
def app(tmp_path):
    class _TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'reconcile.db'}"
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
        app.config["_uid"] = u.id
    yield app
    with app.app_context():
        db.drop_all()


class _FakeBroker:
    def __init__(self, states=None, error: Exception | None = None):
        self.states = states or []
        self.error = error

    def query_orders(self):
        if self.error is not None:
            raise self.error
        return self.states


def _live_account(uid: int) -> RealAccount:
    acc = RealAccount(user_id=uid, broker_type="qmt", live_mode=True, cash=100000.0)
    db.session.add(acc)
    db.session.commit()
    return acc


def _submitted_order(uid: int, *, side="buy", qty=100, price=10.0,
                     broker_id="B1", code="600900") -> RealOrder:
    o = RealOrder(user_id=uid, stock_code=code, stock_name="测试股", side=side,
                  price=price, quantity=qty, amount=0.0, status="submitted",
                  mode="live", broker_order_id=broker_id)
    db.session.add(o)
    db.session.commit()
    return o


def _patch_broker(monkeypatch, broker):
    monkeypatch.setattr("backend.broker.reconcile.get_broker", lambda acc, s: broker)


# ================================================================== 1) 成交回写 + 幂等
def test_sync_fills_order_and_position_once(app, monkeypatch):
    with app.app_context():
        uid = app.config["_uid"]
        acc = _live_account(uid)
        order = _submitted_order(uid)
        _patch_broker(monkeypatch, _FakeBroker([
            BrokerOrderState(broker_order_id="B1", status="filled",
                             filled_qty=100, avg_price=10.0, raw_status="56"),
        ]))

        stats = sync_order_status(acc, db.session)
        db.session.commit()

        assert stats["ok"] and stats["synced"] == 1
        order = db.session.get(RealOrder, order.id)
        assert order.status == "filled"
        assert order.filled_qty == 100
        assert order.filled_amount == 1000.0
        assert order.amount == 1000.0
        assert order.synced_at is not None
        pos = RealPosition.query.filter_by(user_id=uid, stock_code="600900").first()
        assert pos and pos.quantity == 100
        assert pos.available == 0 and pos.locked_qty == 100  # T+1 当日买入锁定
        assert pos.avg_cost == 10.0
        assert acc.cash == 100000.0  # live 资金以券商为准，本地现金不参与对账

        # 重复同步：同一回报不得重复加仓 / 加钱
        stats2 = sync_order_status(acc, db.session)
        db.session.commit()
        # 已 filled 的订单不在待同步集合里
        assert stats2["synced"] == 0
        pos = RealPosition.query.filter_by(user_id=uid, stock_code="600900").first()
        assert pos.quantity == 100
        order = db.session.get(RealOrder, order.id)
        assert order.filled_amount == 1000.0


def test_sync_partial_then_full_incremental(app, monkeypatch):
    with app.app_context():
        uid = app.config["_uid"]
        acc = _live_account(uid)
        order = _submitted_order(uid, qty=300, broker_id="B2")
        _patch_broker(monkeypatch, _FakeBroker([
            BrokerOrderState(broker_order_id="B2", status="partial",
                             filled_qty=100, avg_price=10.0),
        ]))
        sync_order_status(acc, db.session)
        db.session.commit()
        order = db.session.get(RealOrder, order.id)
        assert order.status == "partial" and order.filled_qty == 100
        assert order.amount == 1000.0

        # 同一部分成交回报重复同步：幂等，不得重复入账
        stats0 = sync_order_status(acc, db.session)
        db.session.commit()
        assert stats0["synced"] == 1 and stats0["booked_qty"] == 0
        order = db.session.get(RealOrder, order.id)
        assert order.filled_qty == 100 and order.filled_amount == 1000.0
        assert RealPosition.query.filter_by(user_id=uid, stock_code="600900").first().quantity == 100

        # 券商回报推进到全部成交：只补增量 200 股
        _patch_broker(monkeypatch, _FakeBroker([
            BrokerOrderState(broker_order_id="B2", status="filled",
                             filled_qty=300, avg_price=10.2),
        ]))
        stats = sync_order_status(acc, db.session)
        db.session.commit()
        order = db.session.get(RealOrder, order.id)
        assert order.status == "filled"
        assert order.filled_qty == 300
        assert order.filled_amount == pytest.approx(3040.0)  # 100*10 + 200*10.2
        pos = RealPosition.query.filter_by(user_id=uid, stock_code="600900").first()
        assert pos.quantity == 300
        assert pos.avg_cost == pytest.approx(3040.0 / 300, rel=1e-4)
        assert stats["booked_qty"] == 200


def test_sync_previous_day_fill_is_immediately_available(app, monkeypatch):
    """隔日才同步到的成交按委托日锁定，不应再多锁一天（T+1 口径不变）。"""
    with app.app_context():
        uid = app.config["_uid"]
        acc = _live_account(uid)
        order = _submitted_order(uid, broker_id="D1")
        order.created_at = utc_now() - timedelta(days=1)
        db.session.commit()
        _patch_broker(monkeypatch, _FakeBroker([
            BrokerOrderState(broker_order_id="D1", status="filled",
                             filled_qty=100, avg_price=10.0),
        ]))
        sync_order_status(acc, db.session)
        db.session.commit()
        pos = RealPosition.query.filter_by(user_id=uid, stock_code="600900").first()
        assert pos.locked_qty == 100
        assert pos.to_dict()["available"] == 100  # 委托日已过，立即可卖


# ================================================================== 2) 卖出
def test_sync_sell_reduces_position(app, monkeypatch):
    with app.app_context():
        uid = app.config["_uid"]
        acc = _live_account(uid)
        db.session.add(RealPosition(user_id=uid, stock_code="600900", stock_name="测试股",
                                    quantity=500, available=500, locked_qty=0, avg_cost=9.0))
        db.session.commit()
        order = _submitted_order(uid, side="sell", qty=200, broker_id="S1")
        _patch_broker(monkeypatch, _FakeBroker([
            BrokerOrderState(broker_order_id="S1", status="filled",
                             filled_qty=200, avg_price=12.0),
        ]))
        sync_order_status(acc, db.session)
        db.session.commit()
        pos = RealPosition.query.filter_by(user_id=uid, stock_code="600900").first()
        assert pos.quantity == 300 and pos.available == 300
        order = db.session.get(RealOrder, order.id)
        assert order.status == "filled" and order.filled_amount == 2400.0
        assert acc.cash == 100000.0


# ================================================================== 3) 降级
def test_sync_broker_unavailable_keeps_order(app, monkeypatch):
    with app.app_context():
        uid = app.config["_uid"]
        acc = _live_account(uid)
        order = _submitted_order(uid)
        _patch_broker(monkeypatch, _FakeBroker(
            error=BrokerUnavailable("QMT 未启动")))

        stats = sync_order_status(acc, db.session)
        db.session.commit()

        assert stats["ok"] is False and stats["available"] is False
        assert "QMT 未启动" in stats["message"]
        order = db.session.get(RealOrder, order.id)
        assert order.status == "submitted"
        assert order.filled_qty == 0 and order.amount == 0.0
        assert order.synced_at is None
        assert RealPosition.query.filter_by(user_id=uid).count() == 0


def test_sync_skips_non_live_and_missing_broker_id(app, monkeypatch):
    with app.app_context():
        uid = app.config["_uid"]
        sim = RealAccount(user_id=uid, broker_type="sim", live_mode=False)
        db.session.add(sim)
        db.session.commit()
        called = {"n": 0}

        def _boom(acc, s):
            called["n"] += 1
            raise AssertionError("非 live 账户不应查询券商")

        monkeypatch.setattr("backend.broker.reconcile.get_broker", _boom)
        stats = sync_order_status(sim, db.session)
        assert stats["ok"] and stats["synced"] == 0 and called["n"] == 0

        sim.broker_type = "qmt"
        sim.live_mode = True
        db.session.commit()
        _submitted_order(uid, broker_id=None)
        stats2 = sync_order_status(sim, db.session)
        assert stats2["synced"] == 0 and called["n"] == 0


# ================================================================== 4) execute_order 语义
def test_execute_order_submitted_does_not_book_amount(app, monkeypatch):
    from backend.broker import execute_order

    with app.app_context():
        uid = app.config["_uid"]
        acc = RealAccount(user_id=uid, broker_type="qmt", live_mode=True)
        db.session.add(acc)
        db.session.commit()

        class _SubmitOnly:
            def place_order(self, code, side, quantity, price=None):
                return OrderResult(ok=True, status="submitted", price=10.0,
                                   filled_qty=0, broker_order_id="Q1",
                                   message="已报")

        monkeypatch.setattr("backend.broker.get_broker", lambda a, s: _SubmitOnly())
        order, result = execute_order(acc, db.session, code="600900", name="测试股",
                                      side="buy", quantity=100, price=10.0,
                                      skip_risk=True)
        assert result.ok and order.status == "submitted"
        assert order.broker_order_id == "Q1"
        assert order.amount == 0.0          # 未成交不得写成交额
        assert order.filled_qty == 0
        assert order.filled_amount == 0.0


# ================================================================== 5) 状态映射
@pytest.mark.parametrize("raw,expect", [
    ("56", "filled"), (56, "filled"), ("55", "partial"),
    ("54", "cancelled"), ("57", "rejected"), ("50", "submitted"),
])
def test_qmt_status_mapping(raw, expect):
    from backend.broker.live import _qmt_status

    assert _qmt_status(raw, 0, 100) == expect


@pytest.mark.parametrize("raw,traded,expect", [
    ("未成交", 0, "submitted"), ("未成交", 100, "partial"),
    ("已成交", 100, "filled"), ("部分成交", 100, "partial"),
    ("已撤单", 0, "cancelled"), ("废单", 0, "rejected"),
])
def test_easytrader_status_mapping(raw, traded, expect):
    from backend.broker.live import _et_status

    assert _et_status(raw, traded, 100) == expect


# ================================================================== 6) 迁移
def test_migrate_order_fill_adds_columns_and_backfills(tmp_path):
    from backend.scripts.migrate_add_order_fill import migrate

    db_file = tmp_path / "old_orders.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        "CREATE TABLE real_orders (id INTEGER PRIMARY KEY, user_id INTEGER, "
        "status TEXT, quantity INTEGER, amount FLOAT)"
    )
    conn.execute("INSERT INTO real_orders (user_id, status, quantity, amount) "
                 "VALUES (1, 'filled', 100, 1000)")
    conn.execute("INSERT INTO real_orders (user_id, status, quantity, amount) "
                 "VALUES (1, 'submitted', 200, 2000)")
    conn.commit()
    conn.close()

    class _AppLike:
        config = {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file}"}

    assert migrate(_AppLike()) is True
    conn = sqlite3.connect(db_file)
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(real_orders)")}
        assert {"filled_qty", "filled_amount", "broker_status", "synced_at"} <= cols
        filled = conn.execute(
            "SELECT filled_qty, filled_amount FROM real_orders WHERE status='filled'"
        ).fetchone()
        assert filled == (100, 1000.0)
        submitted = conn.execute(
            "SELECT amount, filled_amount FROM real_orders WHERE status='submitted'"
        ).fetchone()
        assert submitted == (0, 0.0)  # 未成交不记成交额
    finally:
        conn.close()
    assert migrate(_AppLike()) is False


# ================================================================== 7) API
def test_sync_endpoint(app, monkeypatch):
    with app.app_context():
        uid = app.config["_uid"]
        _live_account(uid)
        _submitted_order(uid, broker_id="B9")
        u = db.session.get(User, uid)
        token = issue_token(u)
    _patch_broker(monkeypatch, _FakeBroker([
        BrokerOrderState(broker_order_id="B9", status="filled",
                         filled_qty=100, avg_price=11.0),
    ]))
    client = app.test_client()
    resp = client.post("/api/trade/orders/sync",
                       headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body["status"] == "ok" and body["data"]["synced"] == 1
    with app.app_context():
        order = RealOrder.query.filter_by(user_id=uid).first()
        assert order.status == "filled" and order.filled_amount == 1100.0
