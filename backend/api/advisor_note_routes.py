"""backend/api/advisor_note_routes.py —— v1 情绪笔记 / 投研笔记写能力端点化（A4-T1）。

逐字复用 modules/shepherd_note.py 的既有算法与落盘语义，不重构、不另起一套：
  - load_notes() / save_note() / delete_note() / backfill_actuals() /
    backtest_real() / summary_of() / _ds()
  - 笔记文件由 shepherd_note.NOTE_FILE 决定（monkeypatch 该属性即可隔离测试）
  - 回填真源固定为 <repo root>/data/shepherd_history.csv，与 shepherd_note._ROOT 同口径

诚实边界（绝不伪造成功）：
  - 笔记缺失/损坏 → 空 dict，count=0；
  - 保存/删除失败如实以 saved=False / deleted=False 透出；
  - 回填对真源缺失/缺列/解析失败返回 available=False + 真实 reason，backfilled=None（不补 0）；
  - 回测失败时 analysis 原样透出空结构，available=False + meta["error"] 原文，不伪造命中率。
"""
from __future__ import annotations  # noqa: I001

import logging
import os
import re
from datetime import date as _date
from datetime import timedelta

import pandas as pd
from flask import Blueprint, request

from modules import shepherd_note

from ..auth.decorators import jwt_required
from ..utils.errors import ValidationError
from ..utils.params import json_body
from ..utils.response import ok

bp = Blueprint("advisor_note", __name__, url_prefix="/api/v2/read")

# 与 modules/shepherd_note.py 的 _ROOT 同口径：从模块文件上溯三级到仓库根
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HISTORY_CSV = os.path.join(_ROOT, "data", "shepherd_history.csv")

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_INT_RE = re.compile(r"^[+-]?\d+$")
_logger = logging.getLogger(__name__)


def _normalize_date(value) -> str:
    """用 shepherd_note._ds 归一日期，并严格校验为真实存在的 YYYY-MM-DD。"""
    if value is None or isinstance(value, bool):
        raise ValidationError("date 必填且须为 YYYY-MM-DD")
    d = shepherd_note._ds(value)
    if not isinstance(d, str) or not _DATE_RE.fullmatch(d):
        raise ValidationError("date 必填且须为 YYYY-MM-DD")
    try:
        _date.fromisoformat(d)
    except ValueError:
        raise ValidationError("date 须为合法日历日期（YYYY-MM-DD）")  # noqa: B904
    return d


def _parse_int(raw, name: str, default: int, lo: int | None = None, hi: int | None = None) -> int:
    """严格解析整数参数：bool / 小数 / 非数字 / 越界一律 422（不静默兜底）。"""
    if raw is None:
        return default
    if isinstance(raw, bool):
        raise ValidationError(f"{name} 必须是整数")
    if isinstance(raw, int):
        v = raw
    elif isinstance(raw, str) and _INT_RE.fullmatch(raw.strip()):
        v = int(raw.strip())
    else:
        raise ValidationError(f"{name} 必须是整数")
    if lo is not None and v < lo:
        raise ValidationError(f"{name} 不得小于 {lo}")
    if hi is not None and v > hi:
        raise ValidationError(f"{name} 不得大于 {hi}")
    return v


def _unavailable(reason: str):
    """真源不可用时的诚实降级：backfilled=None，绝不补 0 或伪造回填数。"""
    return ok(data={"available": False, "backfilled": None, "reason": reason},
              message="真源不可用，未执行回填")


@bp.get("/advisor-notes")
@jwt_required
def get_advisor_notes():
    """GET /api/v2/read/advisor-notes —— 返回全部情绪笔记与条数。"""
    notes = shepherd_note.load_notes()
    if not isinstance(notes, dict):
        notes = {}
    return ok(data={"notes": notes, "count": len(notes)})


@bp.put("/advisor-notes")
@jwt_required
def put_advisor_note():
    """PUT /api/v2/read/advisor-notes —— 保存/更新某日笔记。

    body: {date: str, indicators: dict, forecast?: dict, user_note?: str}
    """
    body = json_body()
    d = _normalize_date(body.get("date"))

    indicators = body.get("indicators")
    if not isinstance(indicators, dict) or not indicators:
        raise ValidationError("indicators 必须是非空对象")

    forecast = body.get("forecast")
    if forecast is not None and not isinstance(forecast, dict):
        raise ValidationError("forecast 必须是对象")

    user_note = body.get("user_note", "")
    if user_note is not None and not isinstance(user_note, str):
        raise ValidationError("user_note 必须是字符串")

    try:
        saved = shepherd_note.save_note(
            d, indicators, forecast=forecast, user_note=user_note or "")
    except Exception as e:  # noqa: BLE001
        _logger.warning("[advisor_note] 保存笔记异常: %s", e)
        return ok(data={"saved": False, "date": d},
                  message=f"笔记保存失败：{e}")

    if not saved:
        return ok(data={"saved": False, "date": d},
                  message="笔记保存失败（写入 data/shepherd_notes.json 失败）")
    return ok(data={"saved": True, "date": d}, message="笔记已保存")


@bp.delete("/advisor-notes")
@jwt_required
def delete_advisor_note():
    """DELETE /api/v2/read/advisor-notes?date=YYYY-MM-DD —— 幂等删除。"""
    d = _normalize_date(request.args.get("date"))
    try:
        deleted = shepherd_note.delete_note(d)
    except Exception as e:  # noqa: BLE001
        _logger.warning("[advisor_note] 删除笔记异常: %s", e)
        return ok(data={"deleted": False, "date": d}, message=f"笔记删除失败：{e}")
    return ok(data={"deleted": bool(deleted), "date": d},
              message="笔记已删除" if deleted else "笔记不存在，无需删除")


@bp.post("/advisor-notes/backfill")
@jwt_required
def backfill_advisor_notes():
    """POST /api/v2/read/advisor-notes/backfill —— 后端从真源 CSV 回填次日实际走势。

    可选 days（int，默认 0=全量）：>0 时按日期过滤 CSV 到最近 N 天。
    不接受前端上传 DataFrame；真源缺失/缺列/解析失败如实降级。
    """
    raw_days = request.args.get("days")
    if raw_days is None:
        raw_days = json_body().get("days")
    days = _parse_int(raw_days, "days", default=0, lo=0)

    try:
        df = pd.read_csv(HISTORY_CSV)
    except Exception as e:  # noqa: BLE001
        _logger.warning("[advisor_note] 真源 CSV 读取失败: %s", e)
        return _unavailable(str(e))

    missing = [c for c in ("date", "zt_prev_ret") if c not in df.columns]
    if missing:
        reason = f"真源 CSV 缺少必需列: {', '.join(missing)}"
        _logger.warning("[advisor_note] %s", reason)
        return _unavailable(reason)

    if days > 0:
        try:
            parsed = pd.to_datetime(df["date"], errors="coerce")
            valid = parsed.dropna()
            if valid.empty:
                reason = "真源 CSV 的 date 列无可解析日期，无法按 days 过滤"
                _logger.warning("[advisor_note] %s", reason)
                return _unavailable(reason)
            cutoff = valid.max() - timedelta(days=days - 1)
            df = df.loc[parsed >= cutoff].copy()
        except Exception as e:  # noqa: BLE001
            _logger.warning("[advisor_note] 按 days 过滤真源 CSV 失败: %s", e)
            return _unavailable(str(e))

    try:
        backfilled = int(shepherd_note.backfill_actuals(df))
    except Exception as e:  # noqa: BLE001
        _logger.warning("[advisor_note] 回填次日走势失败: %s", e)
        return _unavailable(str(e))

    return ok(data={"available": True, "backfilled": backfilled, "reason": None},
              message=f"回填完成，更新 {backfilled} 条笔记")


@bp.get("/advisor-notes/backtest")
@jwt_required
def backtest_advisor_notes():
    """GET /api/v2/read/advisor-notes/backtest?days=60 —— 真机历史回测。"""
    days = _parse_int(request.args.get("days"), "days", default=60, lo=1, hi=365)
    analysis, meta = shepherd_note.backtest_real(days)
    meta = meta or {}
    reason = meta.get("error")
    available = not reason
    return ok(data={
        "analysis": analysis,
        "summary": shepherd_note.summary_of(analysis),
        "available": available,
        "reason": reason,
    }, message="回测完成" if available else f"回测不可用：{reason}")
