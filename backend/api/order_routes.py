"""
backend/api/order_routes.py
---------------------------
实盘交易 + 智能条件单 API。

账户：
  GET  /api/trade/account          查询（无则自动创建默认模拟账户）
  PUT  /api/trade/account          更新券商配置 / live 开关 / 风控参数
  POST /api/trade/account/health   券商通道健康检查
持仓与订单：
  GET  /api/trade/positions        持仓列表
  GET  /api/trade/orders           订单流水（最近 200 条）
  POST /api/trade/orders           手动下单 {stock_code, stock_name, side, quantity, price?}
条件单：
  GET    /api/cond-orders          列表
  POST   /api/cond-orders          新建
  PUT    /api/cond-orders/<id>     启停 {active}
  DELETE /api/cond-orders/<id>     删除
  POST   /api/cond-orders/scan     手动触发一轮扫描（当前用户视角，走全局扫描）
"""
from __future__ import annotations  # noqa: I001

import json
import math
import re

from flask import Blueprint, current_app, g, request  # noqa: F401
import logging

from ..auth.decorators import jwt_required
from ..extensions import db
from ..models import ConditionalOrder, RealAccount, RealOrder, RealPosition
from ..utils.params import validate_stock_code, json_body
from ..utils.response import fail, ok

bp = Blueprint("trade", __name__, url_prefix="/api")

logger = logging.getLogger(__name__)

_BROKER_TYPES = ("sim", "qmt", "easytrader")
_TRIGGER_TYPES = ("margin_stock", "margin_market", "ma5_break_up", "ma5_break_down")


def _is_password_key(key: object) -> bool:
    """与 RealAccount.to_dict 的脱敏口径一致：key 含 pass/pwd 视为密码类字段。"""
    k = str(key).lower()
    return "pass" in k or "pwd" in k


def _is_masked_value(value: object) -> bool:
    """前端脱敏占位符：去掉首尾空白后全部是 *（如 ******）。"""
    if not isinstance(value, str):
        return False
    s = value.strip()
    return bool(s) and set(s) == {"*"}


def _merge_password_fields(incoming: dict, old: dict) -> dict:
    """处理密码类字段的占位符/保留/清除，返回新配置 dict。

    规则（仅密码类字段，键名大小写不敏感）：
      - 缺省未传 → 沿用旧真实值，避免局部更新把已存密码丢掉；
      - 全 * 占位符（******）→ 沿用旧真实值，旧无 / 旧也是占位符则删除；
      - 空串 / null → 显式清除；
      - 其它值 → 视为新密码。
    非密码字段按传入值替换；嵌套 dict 递归处理。
    """
    old_by_lower = {str(k).lower(): v for k, v in old.items()}
    merged = dict(incoming)
    handled: set[str] = set()
    for k, v in list(merged.items()):
        old_val = old_by_lower.get(str(k).lower())
        if isinstance(v, dict):
            merged[k] = _merge_password_fields(v, old_val if isinstance(old_val, dict) else {})
        elif _is_password_key(k):
            # 本请求显式出现的密码字段一律标记为「已处理」，避免下面的兜底又把旧值带回来。
            handled.add(str(k).lower())
            if v is None or v == "":
                merged.pop(k, None)
            elif _is_masked_value(v):
                if old_val is not None and not _is_masked_value(old_val):
                    merged[k] = old_val
                else:
                    merged.pop(k, None)

    for old_k, old_v in old.items():
        if isinstance(old_v, dict) or not _is_password_key(old_k):
            continue
        if str(old_k).lower() in handled:
            continue
        if old_v is None or old_v == "" or _is_masked_value(old_v):
            continue
        merged[old_k] = old_v
    return merged


def _get_or_create_account(user_id: int) -> RealAccount:
    acc = RealAccount.query.filter_by(user_id=user_id).first()
    if acc is None:
        acc = RealAccount(user_id=user_id)
        db.session.add(acc)
        db.session.commit()
    return acc


# ================================================================== 账户
@bp.get("/trade/account")
@jwt_required
def trade_account():
    acc = _get_or_create_account(g.current_user.id)
    return ok(data=acc.to_dict(), message="success")


@bp.put("/trade/account")
@jwt_required
def trade_account_update():
    data = json_body()
    acc = _get_or_create_account(g.current_user.id)

    if "broker_type" in data:
        bt = str(data.get("broker_type") or "sim").strip().lower()
        if bt not in _BROKER_TYPES:
            return fail(message="不支持的券商类型", code="invalid_param", http_status=400)
        acc.broker_type = bt
    if "broker_config" in data:
        cfg = data.get("broker_config")
        if cfg is None:
            # 显式 null = 不修改：避免把含密码的券商配置误清空（要清空请传 {}）。
            pass
        elif not isinstance(cfg, dict):
            return fail(message="broker_config 须为对象", code="invalid_param", http_status=400)
        else:
            acc.broker_config = json.dumps(
                _merge_password_fields(cfg, acc.config_dict()), ensure_ascii=False)
    if "live_mode" in data:
        raw_live = data.get("live_mode")
        # 严格布尔：拒绝字符串 "false"/"true" 等被 bool() 误判（"false" 真值会开启实盘）。
        if not isinstance(raw_live, bool):
            return fail(message="live_mode 须为布尔值", code="invalid_param", http_status=400)
        if raw_live and acc.broker_type == "sim":
            return fail(message="模拟账本无需开启实盘模式；请先选择并配置真实券商通道",
                        code="invalid_param", http_status=400)
        acc.live_mode = raw_live
    if "max_order_amount" in data:
        try:
            v = float(data["max_order_amount"])
            if not math.isfinite(v) or v <= 0:
                raise ValueError
            acc.max_order_amount = v
        except (TypeError, ValueError, OverflowError):
            return fail(message="单笔金额上限须为正数", code="invalid_param", http_status=400)
    if "daily_loss_limit" in data:
        try:
            v = float(data["daily_loss_limit"])
            if not math.isfinite(v) or v <= 0:
                raise ValueError
            acc.daily_loss_limit = v
        except (TypeError, ValueError, OverflowError):
            return fail(message="当日亏损停手线须为正数", code="invalid_param", http_status=400)
    # 严格 True 才清除：避免 "false" 等真值字符串误解除停手。
    if data.get("clear_risk_pause") is True:
        acc.risk_paused_date = None

    db.session.commit()
    return ok(data=acc.to_dict(), message="账户已更新")


@bp.post("/trade/account/health")
@jwt_required
def trade_account_health():
    from ..broker import BrokerUnavailable, get_broker
    acc = _get_or_create_account(g.current_user.id)
    try:
        broker = get_broker(acc, db.session)
        return ok(data=broker.health_check(), message="success")
    except BrokerUnavailable as e:
        logger.warning("券商健康检查不可用: %s", e)
        return fail(message="券商服务暂时不可用，请稍后重试", code="broker_unavailable", http_status=503)
    except Exception:
        return fail(message="服务内部错误", code="internal_error", http_status=500)


# ================================================================== 持仓 / 订单
@bp.get("/trade/positions")
@jwt_required
def trade_positions():
    rows = (RealPosition.query.filter_by(user_id=g.current_user.id)
            .order_by(RealPosition.updated_at.desc()).all())
    return ok(data=[r.to_dict() for r in rows], message="success")


@bp.get("/trade/orders")
@jwt_required
def trade_orders():
    rows = (RealOrder.query.filter_by(user_id=g.current_user.id)
            .order_by(RealOrder.created_at.desc()).limit(200).all())
    return ok(data=[r.to_dict() for r in rows], message="success")


@bp.post("/trade/orders")
@jwt_required
def trade_place_order():
    from ..broker import execute_order
    data = json_body()
    code = (str(data.get("stock_code") or "")).strip()
    name = (str(data.get("stock_name") or "")).strip()
    side = (str(data.get("side") or "")).strip().lower()
    try:
        quantity = int(data.get("quantity") or 0)
    except (TypeError, ValueError, OverflowError):
        return fail(message="数量无效", code="invalid_param", http_status=400)
    price = data.get("price")
    try:
        price = float(price) if price not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        return fail(message="价格无效", code="invalid_param", http_status=400)
    if price is not None:
        # 负数/NaN 会被下游当作「无有效限价」回落到市价，从而绕过单笔金额风控；
        # 这里显式拒绝，0 归一为市价。
        if not math.isfinite(price):
            return fail(message="价格须为有限数值（0 表示市价）", code="invalid_param", http_status=400)
        if price == 0:
            price = None
        elif price < 0:
            return fail(message="价格不能为负数（0 表示市价）", code="invalid_param", http_status=400)

    if not validate_stock_code(code)[0]:
        return fail(message="股票代码须为 6 位数字", code="invalid_param", http_status=400)
    if side not in ("buy", "sell"):
        return fail(message="方向须为 buy/sell", code="invalid_param", http_status=400)
    if quantity <= 0 or quantity % 100 != 0:
        return fail(message="数量须为 100 的整数倍", code="invalid_param", http_status=400)

    acc = _get_or_create_account(g.current_user.id)
    order, result = execute_order(acc, db.session, code=code, name=name,
                                  side=side, quantity=quantity, price=price,
                                  source="manual")
    db.session.commit()
    if result.ok:
        return ok(data=order.to_dict(), message=result.message or "下单成功")
    return fail(message=result.message or "下单未成功", code="order_failed", http_status=400)


@bp.post("/trade/orders/sync")
@jwt_required
def trade_orders_sync():
    """手动同步券商委托回报（仅 live 账户；券商不可用时如实返回原因）。"""
    from ..broker.reconcile import sync_order_status
    acc = _get_or_create_account(g.current_user.id)
    try:
        stats = sync_order_status(acc, db.session)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("同步券商委托回报失败")
        return fail(message="同步失败，请稍后重试", code="internal_error", http_status=500)
    if not stats.get("ok"):
        busy = bool(stats.get("busy"))
        return fail(message=stats.get("message") or "同步失败",
                    code="sync_busy" if busy else "broker_unavailable",
                    http_status=409 if busy else 503)
    return ok(data=stats, message=stats.get("message") or "同步完成")


# ================================================================== 条件单
@bp.get("/cond-orders")
@jwt_required
def cond_list():
    rows = (ConditionalOrder.query.filter_by(user_id=g.current_user.id)
            .order_by(ConditionalOrder.created_at.desc()).limit(200).all())
    return ok(data=[r.to_dict() for r in rows], message="success")


@bp.post("/cond-orders")
@jwt_required
def cond_create():
    data = json_body()
    code = (str(data.get("stock_code") or "")).strip()
    name = (str(data.get("stock_name") or "")).strip()
    trigger_type = (str(data.get("trigger_type") or "")).strip()
    action = (str(data.get("action") or "buy")).strip().lower()
    params = data.get("trigger_params") or {}
    expire_date = (str(data.get("expire_date") or "")).strip() or None
    try:
        quantity = int(data.get("quantity") or 0)
    except (TypeError, ValueError, OverflowError):
        return fail(message="数量无效", code="invalid_param", http_status=400)

    if trigger_type not in _TRIGGER_TYPES:
        return fail(message="不支持的触发类型", code="invalid_param", http_status=400)
    if not validate_stock_code(code)[0]:
        return fail(message="股票代码须为 6 位数字", code="invalid_param", http_status=400)
    if action not in ("buy", "sell"):
        return fail(message="动作须为 buy/sell", code="invalid_param", http_status=400)
    if quantity <= 0 or quantity % 100 != 0:
        return fail(message="数量须为 100 的整数倍", code="invalid_param", http_status=400)
    if not isinstance(params, dict):
        return fail(message="trigger_params 须为对象", code="invalid_param", http_status=400)
    if trigger_type in ("margin_stock", "margin_market"):
        try:
            th = float(params.get("threshold") or 0)
            if not math.isfinite(th) or th <= 0:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            return fail(message="阈值须为正数", code="invalid_param", http_status=400)
    if expire_date and not re.match(r"^\d{4}-\d{2}-\d{2}$", expire_date):
        return fail(message="到期日格式须为 YYYY-MM-DD", code="invalid_param", http_status=400)

    # 每用户 pending 条件单上限，防滥用
    pending_cnt = ConditionalOrder.query.filter_by(
        user_id=g.current_user.id, status="pending").count()
    if pending_cnt >= 50:
        return fail(message="待触发条件单已达上限（50 条）", code="limit_exceeded", http_status=400)

    co = ConditionalOrder(
        user_id=g.current_user.id, stock_code=code, stock_name=name,
        trigger_type=trigger_type,
        trigger_params=json.dumps(params, ensure_ascii=False),
        action=action, quantity=quantity, expire_date=expire_date)
    db.session.add(co)
    db.session.commit()
    return ok(data=co.to_dict(), message="条件单已创建")


@bp.put("/cond-orders/<int:oid>")
@jwt_required
def cond_toggle(oid: int):
    co = ConditionalOrder.query.filter_by(id=oid, user_id=g.current_user.id).first()
    if co is None:
        return fail(message="条件单不存在", code="not_found", http_status=404)
    data = json_body()
    if "active" in data:
        if co.status != "pending":
            return fail(message="仅待触发状态可启停", code="invalid_state", http_status=400)
        raw_active = data["active"]
        # 严格布尔：避免 "false" 等真值字符串把条件单误启用（实盘会触发真实委托）。
        if not isinstance(raw_active, bool):
            return fail(message="active 须为布尔值", code="invalid_param", http_status=400)
        co.active = raw_active
    db.session.commit()
    return ok(data=co.to_dict(), message="已更新")


@bp.delete("/cond-orders/<int:oid>")
@jwt_required
def cond_delete(oid: int):
    co = ConditionalOrder.query.filter_by(id=oid, user_id=g.current_user.id).first()
    if co is None:
        return fail(message="条件单不存在", code="not_found", http_status=404)
    db.session.delete(co)
    db.session.commit()
    return ok(data={"deleted": oid}, message="已删除")


@bp.post("/cond-orders/scan")
@jwt_required
def cond_scan_now():
    """手动触发一轮扫描（仅当前用户的条件单，返回统计）。"""
    from ..conditional_engine import scan_and_execute
    try:
        stats = scan_and_execute(current_app._get_current_object(), user_id=g.current_user.id)
        if stats.get("busy"):
            return fail(message="已有扫描在进行中，请稍后重试", code="scan_busy", http_status=409)
        return ok(data=stats, message="扫描完成")
    except Exception:
        return fail(message="服务内部错误", code="internal_error", http_status=500)
