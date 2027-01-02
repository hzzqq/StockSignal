"""
backend/api/alert_routes.py
----------------------------
自选股预警 API（按当前登录用户隔离）。支持价格 / 技术形态 / 成交量异动 / 公告 四类预警。
"""
from __future__ import annotations  # noqa: I001
import json
from flask import Blueprint, g, request  # noqa: F401
from sqlalchemy import select
from ..auth.decorators import jwt_required
from ..extensions import db
from ..models import PriceAlert
from ..utils.response import ok, fail
from ..utils.errors import ValidationError, NotFoundError

from ..utils.params import json_body
ALERT_TYPES = ("price", "pattern", "volume", "announcement")

bp = Blueprint("alert", __name__, url_prefix="/api")


@bp.get("/price-alerts")
@jwt_required
def list_alerts():
    """GET /api/price-alerts —— 返回当前用户全部预警（含已触发）。"""
    rows = db.session.execute(
        select(PriceAlert)
        .where(PriceAlert.user_id == g.current_user.id)
        .order_by(PriceAlert.created_at.desc())
    ).scalars()
    return ok(data=[r.to_dict() for r in rows])


@bp.post("/price-alerts")
@jwt_required
def create_alert():
    """POST /api/price-alerts
    body: {
      stock_code, stock_name?,
      alert_type: "price"|"pattern"|"volume"|"announcement",
      condition?: "above"|"below", target_price?: float,   # price 用
      params?: {pattern_name?, volume_ratio?, keyword?}     # 其余类型用
    }
    """
    data = json_body()
    code = (data.get("stock_code") or "").strip()
    alert_type = (data.get("alert_type") or "price").strip().lower()
    raw_params = data.get("params") or {}

    if not code:
        raise ValidationError("股票代码不能为空")
    if alert_type not in ALERT_TYPES:
        raise ValidationError("alert_type 只能是 price/pattern/volume/announcement")

    name = (data.get("stock_name") or "").strip()
    condition = (data.get("condition") or "above").strip().lower()
    target = 0.0
    params_json = None

    if alert_type == "price":
        try:
            target = float(data.get("target_price"))
        except (TypeError, ValueError):
            raise ValidationError("目标价格必须是数字")  # noqa: B904
        if condition not in ("above", "below"):
            raise ValidationError("condition 只能是 above 或 below")
        if target <= 0:
            raise ValidationError("目标价格必须大于 0")
    elif alert_type == "pattern":
        pname = (raw_params.get("pattern_name") or "").strip() if isinstance(raw_params, dict) else ""
        if not pname:
            raise ValidationError("形态预警需指定 pattern_name")
        params_json = json.dumps({"pattern_name": pname}, ensure_ascii=False)
    elif alert_type == "volume":
        try:
            vr = float(raw_params.get("volume_ratio"))
        except (TypeError, ValueError, AttributeError):
            raise ValidationError("成交量异动预警需指定 volume_ratio（数字）")  # noqa: B904
        if vr <= 0:
            raise ValidationError("volume_ratio 必须大于 0")
        params_json = json.dumps({"volume_ratio": vr}, ensure_ascii=False)
    elif alert_type == "announcement":
        kw = (raw_params.get("keyword") or "").strip() if isinstance(raw_params, dict) else ""
        if not kw:
            raise ValidationError("公告预警需指定 keyword")
        params_json = json.dumps({"keyword": kw}, ensure_ascii=False)

    alert = PriceAlert(
        user_id=g.current_user.id,
        stock_code=code,
        stock_name=name,
        alert_type=alert_type,
        condition=condition,
        target_price=target,
        params=params_json,
        active=True,
        triggered=False,
    )
    db.session.add(alert)
    db.session.commit()
    return ok(data=alert.to_dict(), message="预警创建成功", code="created")


@bp.put("/price-alerts/<int:alert_id>/toggle")
@jwt_required
def toggle_alert(alert_id: int):
    """PUT /api/price-alerts/5/toggle —— 启用/停用切换。"""
    alert = db.session.execute(
        select(PriceAlert).where(
            PriceAlert.id == alert_id,
            PriceAlert.user_id == g.current_user.id,
        )
    ).scalar_one_or_none()
    if not alert:
        raise NotFoundError("预警不存在")
    alert.active = not alert.active
    db.session.commit()
    return ok(data=alert.to_dict(), message="状态已更新")


@bp.delete("/price-alerts/<int:alert_id>")
@jwt_required
def delete_alert(alert_id: int):
    """DELETE /api/price-alerts/5 —— 仅删除本人预警。"""
    alert = db.session.execute(
        select(PriceAlert).where(
            PriceAlert.id == alert_id,
            PriceAlert.user_id == g.current_user.id,
        )
    ).scalar_one_or_none()
    if not alert:
        raise NotFoundError("预警不存在")
    db.session.delete(alert)
    db.session.commit()
    return ok(message="预警已删除")


# ── E1：个股预警触发评估（能力自 pages/47 抽取进 modules.alert_evaluation）──

@bp.post("/price-alerts/evaluate")
@jwt_required
def evaluate_alerts():
    """POST /api/price-alerts/evaluate —— 并行评估预警并回写触发状态。

    body 可选：``{"alert_ids": [int]}``（只评估指定 id，须属当前用户）；
    缺省 = 当前用户全部启用中（active）预警。
    诚实三态：True/False 回写 DB triggered；None（待验证：行情不可用/
    未配置参数）**不回写** DB、响应中如实以 null 透出，不谎报 False。
    超时/异常项 detail='评估超时或失败'（有界池整批 timeout=15s）。
    """
    from modules.alert_evaluation import evaluate_alerts_parallel

    from ..api.market_routes import get_fetcher

    data = json_body()
    ids = data.get("alert_ids")
    if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, int) for i in ids)):
        raise ValidationError("alert_ids 必须是整数数组")

    stmt = select(PriceAlert).where(PriceAlert.user_id == g.current_user.id)
    if ids:
        stmt = stmt.where(PriceAlert.id.in_(ids))
    else:
        stmt = stmt.where(PriceAlert.active.is_(True))
    rows = db.session.execute(stmt.order_by(PriceAlert.created_at.desc())).scalars().all()
    if ids and len(rows) != len(set(ids)):
        raise NotFoundError("存在不属于当前用户的预警 id 或 id 不存在")

    alerts = [r.to_dict() for r in rows]
    results = evaluate_alerts_parallel(alerts, fetcher=get_fetcher())
    out = []
    for a, (triggered, detail) in zip(alerts, results, strict=False):
        if triggered is not None:
            row = next(r for r in rows if r.id == a["id"])
            row.triggered = bool(triggered)
            if triggered:
                from backend.utils.timeutil import utc_now
                row.triggered_at = utc_now()
        out.append({
            "id": a["id"],
            "stock_code": a["stock_code"],
            "stock_name": a["stock_name"],
            "alert_type": a["alert_type"],
            "triggered": triggered,  # None → JSON null（待验证）
            "detail": detail,
        })
    db.session.commit()
    return ok(data=out, message=f"已评估 {len(out)} 条预警")


# ── T2：市场告警规则端点（包装 modules.alert_rules 引擎，规则全局共享）──

_RULE_CHANNELS = ("log", "wecom", "feishu")
_RULE_OPS = ("gt", "ge", "lt", "le", "eq", "ne")


def _validate_rules(rules):
    """校验规则清单结构；非法即 422（不静默修正）。"""
    if not isinstance(rules, list):
        raise ValidationError("rules 必须是数组")
    for r in rules:
        if not isinstance(r, dict) or not str(r.get("id") or "").strip():
            raise ValidationError("每条规则必须有非空 id")
        conds = r.get("conditions")
        if not isinstance(conds, list) or not conds:
            raise ValidationError(f"规则 {r.get('id')} 的 conditions 必须是非空数组")
        for c in conds:
            if not isinstance(c, dict) or c.get("op") not in _RULE_OPS:
                raise ValidationError(f"规则 {r.get('id')} 存在非法 op（允许 gt/ge/lt/le/eq/ne）")
            if c.get("metric") is None:
                raise ValidationError(f"规则 {r.get('id')} 存在缺 metric 的条件")
        ch = r.get("channel") or "log"
        if ch not in _RULE_CHANNELS:
            raise ValidationError(f"规则 {r.get('id')} 的 channel 只能是 log/wecom/feishu")


@bp.get("/alert-rules")
@jwt_required
def list_alert_rules():
    """GET /api/alert-rules —— 返回规则清单 + 各通道可用性（缺凭证=不可用）。"""
    from modules.alert_rules import channel_status, load_rules

    chans = {
        name: {"label": label, "available": avail}
        for name, (label, avail) in channel_status().items()
    }
    return ok(data={"rules": load_rules(), "channels": chans})


@bp.put("/alert-rules")
@jwt_required
def save_alert_rules():
    """PUT /api/alert-rules —— 保存规则清单（body {"rules":[...]}）。

    规则全局共享（data/alert_rules.json，与 v1 页 74 口径一致，不做账号隔离）。
    通道缺凭证时保存仍允许——评估/推送端点会如实标注不可用，绝不伪造发送。
    """
    from modules.alert_rules import save_rules

    data = json_body()
    rules = data.get("rules")
    _validate_rules(rules)
    normalized = []
    for r in rules:
        normalized.append({
            "id": str(r["id"]).strip(),
            "name": str(r.get("name") or r["id"]).strip(),
            "logic": str(r.get("logic") or "AND").upper(),
            "conditions": [dict(c) for c in r["conditions"]],
            "channel": r.get("channel") or "log",
        })
    if not save_rules(normalized):
        return fail(message="规则保存失败（写入 data/alert_rules.json 失败）", code="save_failed", http_status=500)
    return ok(data={"rules": normalized}, message="规则已保存")


@bp.post("/alert-rules/evaluate")
@jwt_required
def evaluate_market_rules():
    """POST /api/alert-rules/evaluate —— 评估全部市场告警规则。

    body 可选：``{"push": true}`` 时对触发规则走 push_channel 推送
    （承接 v1 页 74 的手动推送；自动调度链路不受影响）。
    触发规则默认追加写入 data/alerts.log（log 通道）。
    快照指标缺失 → 规则按三值语义「无法确认为真」，不误报；快照/结果
    全量透出供前端展示 unknown 明细。
    """
    from modules.alert_rules import build_market_snapshot, evaluate_all, load_rules, write_alert_log
    from modules.push_channel import build_alert_message, push_text

    data = json_body()
    do_push = bool(data.get("push"))

    rules = load_rules()
    snapshot = build_market_snapshot()
    results = evaluate_all(rules, snapshot)
    triggered = [r for r in results if r["triggered"]]

    logged = None
    if triggered:
        from datetime import datetime as _dt
        lines = [f"{_dt.now():%Y-%m-%d %H:%M} | {r.get('name') or r.get('id')}" for r in triggered]
        logged = write_alert_log(lines)

    push_result = None
    if do_push:
        msg = build_alert_message(triggered, snapshot)
        push_result = push_text(msg)  # {"sent", "channel", "reason"} 失败带真实原因

    return ok(data={
        "snapshot": snapshot,
        "results": results,
        "triggered_count": len(triggered),
        "log_written": logged,
        "push": push_result,
    })
