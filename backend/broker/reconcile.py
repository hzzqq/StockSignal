"""
backend/broker/reconcile.py
---------------------------
券商委托回报对账：把 live 委托的成交 / 撤单回写本地订单与持仓。

红线：
1. 只读查询券商（query_orders），绝不重下单、不改风控语义；
2. 只处理 mode=live、status ∈ {submitted, partial} 且带券商委托号的订单；
3. 按「本地已回写 filled_qty」做增量入账：重复同步不会重复加仓 / 加钱；
4. 券商不可用 / 查询异常 → 订单保持原状并返回真实原因，绝不编造成交；
5. 不回写 live 账户 cash（券商资金以券商为准，本地 cash 是模拟账本口径）。
"""
from __future__ import annotations

import logging
import threading
from datetime import timedelta
from typing import Any

from ..utils.timeutil import utc_now
from . import get_broker
from .base import BrokerOrderState, BrokerUnavailable

logger = logging.getLogger("stocksignal.broker.reconcile")

# 同一进程内串行对账：手动同步与定时同步撞车时直接拒绝，避免重复入账。
_SYNC_LOCK = threading.Lock()
# 调度器幂等启动标记
_SCHEDULER_LOCK = threading.Lock()
_SCHEDULER_STARTED = False

_OPEN_STATUSES = ("submitted", "partial")
_TERMINAL_STATUSES = ("cancelled", "rejected", "failed")


def _fill_locked_date(order) -> str:
    """成交锁定日取「委托创建日」（naive UTC → 北京日期）。

    隔日才同步到的历史成交不能按同步当天再锁一天：按委托日计算，
    跨日同步时 locked_date 已过期，持仓会立即可卖。
    """
    created = order.created_at or utc_now()
    return (created + timedelta(hours=8)).strftime("%Y-%m-%d")


def _apply_fill(order, state: BrokerOrderState, db_session) -> int:
    """按券商回报增量回写订单与持仓，返回本次新增成交数量。"""
    from ..models import RealPosition

    booked = int(order.filled_qty or 0)
    target = int(state.filled_qty or 0)
    delta = target - booked
    if delta <= 0:
        return 0
    # 防御：券商回报数量超过委托数量属于异常数据，最多补到委托数量并留痕。
    max_delta = max(0, int(order.quantity or 0) - booked)
    if delta > max_delta:
        logger.warning("订单 %s 券商成交 %s 股超过委托 %s 股，按委托数量封顶回写",
                       order.id, target, order.quantity)
        delta = max_delta
    if delta <= 0:
        return 0

    px = float(state.avg_price or 0) or float(order.price or 0)
    order.filled_qty = booked + delta
    order.filled_amount = round(float(order.filled_amount or 0) + delta * px, 2)
    order.amount = order.filled_amount
    if px > 0:
        order.price = px

    pos = (db_session.query(RealPosition)
           .filter_by(user_id=order.user_id, stock_code=order.stock_code)
           .first())
    if order.side == "buy":
        if pos is None:
            pos = RealPosition(user_id=order.user_id, stock_code=order.stock_code,
                               stock_name=order.stock_name or "",
                               quantity=0, available=0, avg_cost=0.0)
            db_session.add(pos)
        total_cost = (pos.avg_cost or 0.0) * (pos.quantity or 0) + delta * px
        pos.quantity = (pos.quantity or 0) + delta
        pos.avg_cost = round(total_cost / pos.quantity, 4) if pos.quantity else 0.0
        # 成交当日买入计入 T+1 锁定；锁定日按委托日计算（隔日同步不会多锁一天）。
        pos.locked_qty = (pos.locked_qty or 0) + delta
        pos.locked_date = _fill_locked_date(order)
    else:
        if pos is None:
            logger.warning("订单 %s 卖出成交 %s 股，但本地无持仓镜像，跳过持仓回写",
                           order.id, delta)
        else:
            pos.quantity = max(0, (pos.quantity or 0) - delta)
            pos.available = max(0, (pos.available or 0) - delta)
            if pos.quantity == 0:
                db_session.delete(pos)
    if pos is not None and px > 0:
        pos.last_price = px
    return delta


def _next_status(order, state: BrokerOrderState) -> str:
    qty = int(order.quantity or 0)
    filled = int(order.filled_qty or 0)
    if qty > 0 and filled >= qty:
        return "filled"
    if state.status in _TERMINAL_STATUSES:
        return state.status
    if filled > 0:
        return "partial"
    return "submitted"


def sync_order_status(account, db_session) -> dict:
    """同步单个账户的 live 委托回报。调用方负责 commit。

    返回 dict：ok / available / synced / matched / unmatched / booked_qty / message。
    """
    from ..models import RealOrder

    stats: dict[str, Any] = {"ok": True, "available": True, "busy": False, "synced": 0,
             "matched": 0, "unmatched": 0, "booked_qty": 0, "message": ""}

    if not account.live_mode or account.broker_type in (None, "", "sim"):
        stats.update(available=False, message="当前为模拟账本，无券商回报可同步")
        return stats

    if not _SYNC_LOCK.acquire(blocking=False):
        stats.update(ok=False, busy=True, message="已有同步任务在进行中，请稍后重试")
        return stats
    try:
        orders = (db_session.query(RealOrder)
                  .filter(RealOrder.user_id == account.user_id,
                          RealOrder.mode == "live",
                          RealOrder.status.in_(_OPEN_STATUSES),
                          RealOrder.broker_order_id.isnot(None))
                  .all())
        if not orders:
            stats["message"] = "没有待同步的实盘委托"
            return stats

        try:
            broker = get_broker(account, db_session)
            states = broker.query_orders()
        except BrokerUnavailable as e:
            logger.warning("券商回报不可用（user=%s）：%s", account.user_id, e)
            stats.update(ok=False, available=False, message=f"券商回报不可用：{e}")
            return stats
        except Exception as e:  # 适配器未捕获异常也如实降级，不静默
            logger.exception("券商回报查询异常（user=%s）", account.user_id)
            stats.update(ok=False, available=False, message=f"券商回报查询异常：{e}")
            return stats

        by_id = {str(s.broker_order_id): s for s in states if s.broker_order_id}
        for order in orders:
            state = by_id.get(str(order.broker_order_id))
            if state is None:
                stats["unmatched"] += 1
                continue
            stats["matched"] += 1
            stats["booked_qty"] += _apply_fill(order, state, db_session)
            order.broker_status = (state.raw_status or state.status)[:32]
            order.synced_at = utc_now()
            order.status = _next_status(order, state)
            if state.message and order.status in _TERMINAL_STATUSES:
                order.message = state.message[:255]
            stats["synced"] += 1

        stats["message"] = (
            f"同步 {stats['synced']} 笔，新增成交 {stats['booked_qty']} 股，"
            f"未匹配 {stats['unmatched']} 笔"
        )
        return stats
    finally:
        _SYNC_LOCK.release()


def sync_all_live_accounts(app) -> dict:
    """定时任务入口：遍历所有 live 账户同步回报（逐账户提交，互不影响）。"""
    from ..extensions import db
    from ..models import RealAccount

    total = {"accounts": 0, "synced": 0, "booked_qty": 0, "failed": 0}
    with app.app_context():
        accounts = (RealAccount.query
                    .filter(RealAccount.live_mode.is_(True),
                            RealAccount.broker_type.notin_(("sim", "")))
                    .all())
        for acc in accounts:
            total["accounts"] += 1
            try:
                stats = sync_order_status(acc, db.session)
                db.session.commit()
                total["synced"] += stats.get("synced", 0)
                total["booked_qty"] += stats.get("booked_qty", 0)
                if not stats.get("ok"):
                    total["failed"] += 1
            except Exception:
                db.session.rollback()
                total["failed"] += 1
                logger.exception("账户 %s 委托对账异常", acc.id)
    return total


def start_reconcile_scheduler(app, interval_minutes: int = 2) -> None:
    """交易时段券商回报定时同步（守护线程，幂等；测试环境自动跳过）。"""
    import os
    import threading as _threading
    import time

    global _SCHEDULER_STARTED
    if os.environ.get("PYTEST_CURRENT_TEST") or app.config.get("TESTING"):
        return
    if os.environ.get("STOCKSIGNAL_ENABLE_BROKER_RECONCILE", "1") == "0":
        logger.info("STOCKSIGNAL_ENABLE_BROKER_RECONCILE=0，跳过委托对账调度器")
        return
    with _SCHEDULER_LOCK:
        if _SCHEDULER_STARTED:
            return
        _SCHEDULER_STARTED = True

    def _loop():
        from . import in_trading_window
        logger.info("委托回报对账调度器启动，间隔 %s 分钟", interval_minutes)
        while True:
            try:
                if in_trading_window():
                    stats = sync_all_live_accounts(app)
                    if stats["synced"]:
                        logger.info("委托回报对账: %s", stats)
            except Exception:
                logger.exception("委托回报对账调度循环异常")
            time.sleep(max(60, interval_minutes * 60))

    _threading.Thread(target=_loop, name="broker-reconcile-scheduler", daemon=True).start()
