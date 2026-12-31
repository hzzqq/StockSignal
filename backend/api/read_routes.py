# -*- coding: utf-8 -*-  # noqa: UP009
"""
backend/api/read_routes.py — W1 只读数据端点（前端 v2 替代 12 个绕过 API 的 Streamlit 页）

背景：legacy Streamlit 前端有 12 个页面直接读本地磁盘文件（data/ 等），新 React
前端（frontend-v2）要替换它们，需要把这些本地数据源用统一信封包成 REST 端点，
置于 JWT 鉴权之后。绝大多数端点为只读；parity B 批次新增的两个 PUT 端点
（user-dashboard / review-notes）会写本地偏好与笔记文件，均走原子写。

安全约束（防穿越）：
  - 固定白名单端点：路径在代码里写死为绝对允许路径，用户无法注入路径段；
  - 参数化端点（按 date / user 拼路径）：用正则管形状 + 拼接后解析路径必须落在
    允许根目录（data/）内，越界一律 400 validation_error，绝不 open 任意路径。

覆盖映射（12 页 -> 本地数据源）：
  - 54 今日决策面板、90 登录、98 仓位落地 -> daily_snapshot.json
  - 54 今日决策面板、51 每日晨报   -> p1_signals/ (signal_*.json)
  - 97 决策回放                  -> snapshots/<date>.json (+ 日期清单)
  - 36 每日荐股                  -> daily_recommendation.json (+ reports/virtual_users_sim.json)
  - 42 模拟交易                  -> paper_<user>.json
  - 51 每日晨报                  -> review_notes_<date>.md
  - 73 自定义看板                -> user_dashboard.json
  - 74 告警引擎                  -> alert_rules.json / alerts.log
  - 86 网页作品集                -> webapps/*/meta.json（扩展允许根为 webapps/）

未能映射的页（数据源非本地 JSON 文件，已向 lead 说明）：
  - 47 价格预警：数据来自后端 API/SQLite（自选股、预警记录），非本地文件；
  - 93 系统配置：数据来自后端 admin/config API 与 cache.db/news.db，非本地 JSON。
"""
from __future__ import annotations

import json
import logging
import math
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from flask import Blueprint, g, request

from modules import policy_store, sector_map
from modules.report_periods import latest_annual_report_label
from modules.site_config import CALL_TIMEOUT_CAP

from ..auth.decorators import jwt_required
from ..utils.recommend_gate import gate_recommendation  # T-245 输出边界二道闸（单一真理源）
from ..utils.response import fail, ok

bp = Blueprint("read", __name__, url_prefix="/api/v2/read")

# 项目根 = backend/api/read_routes.py 的 parents[2]
_ROOT = Path(__file__).resolve().parents[2]
_DATA_DIR = (_ROOT / "data").resolve()
_REPORTS_DIR = (_ROOT / "reports").resolve()
_WEBAPPS_DIR = (_ROOT / "webapps").resolve()

# 固定白名单：端点 key -> 绝对允许路径（user_dashboard 亦为对应 PUT 的写入目标）
_FILE_WHITELIST = {
    "daily_snapshot": _DATA_DIR / "daily_snapshot.json",
    "daily_recommendation": _DATA_DIR / "daily_recommendation.json",
    "user_dashboard": _DATA_DIR / "user_dashboard.json",
    "alert_rules": _DATA_DIR / "alert_rules.json",
    "alert_log": _DATA_DIR / "alerts.log",
    "virtual_users_sim": _REPORTS_DIR / "virtual_users_sim.json",
}

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_USER_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")
# 政策原文 policy_id = md5(source_url)，严格 32 位小写 hex 白名单（防注入 / 路径穿越）
_POLICY_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _valid_date(date: str) -> bool:
    """形状正则 + 真实日历校验（2026-13-99 这类假日期同样 400）。"""
    if not (isinstance(date, str) and _DATE_RE.fullmatch(date)):
        return False
    try:
        datetime.strptime(date, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _within(base: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _safe_file(base: Path, *parts: str):
    """拼接并校验路径落在 base 内；任一分段含穿越符 / 越界 -> 返回 None。"""
    for p in parts:
        if p in ("", ".", "..") or "/" in p or "\\" in p:
            return None
    target = (base / Path(*parts)).resolve()
    if not _within(base, target):
        return None
    return target


def _read_json(path: Path):
    """读 JSON：缺失/空 -> ('missing', None)；解析错 -> ('error', None)；成功 -> ('ok', data)。"""
    if not path.is_file() or path.stat().st_size == 0:
        return "missing", None
    try:
        with path.open("r", encoding="utf-8") as f:
            return "ok", json.load(f)
    except (json.JSONDecodeError, OSError):
        return "error", None


def _read_text(path: Path):
    if not path.is_file() or path.stat().st_size == 0:
        return "missing", None
    try:
        return "ok", path.read_text(encoding="utf-8")
    except OSError:
        return "error", None


def _not_found(label: str):
    # 文件缺失/空：返回 200 + status=error 信封（优雅降级，绝不 500）
    return fail(message=f"数据文件缺失或为空：{label}", code="not_found", http_status=200)


def _paper_user_param_or_jwt():
    """模拟账本用户隔离真理源（authz 修复 2026-11-29）。

    返回 (user, err)：err 非 None 时调用方必须原样 return err。
    - 无 ?user=：取当前 JWT 用户名（账本归属登录用户，与写端点同源）；
    - 有 ?user=：先格式校验（400 validation_error），再归属校验——
      必须等于 JWT 用户名，跨用户读取 403 forbidden；
    - JWT 用户名非法：400（防御性，正常登录链路不会出现）。
    """
    cu = getattr(g, "current_user", None)
    username = getattr(cu, "username", "") if cu is not None else ""
    if not _USER_RE.fullmatch(username):
        return None, fail(message="当前用户标识非法", code="validation_error", http_status=400)
    user = (request.args.get("user") or "").strip()
    if user:
        if not _USER_RE.fullmatch(user):
            return None, fail(message="user 非法（仅允许字母/数字/下划线，≤64）", code="validation_error", http_status=400)
        if user != username:
            return None, fail(message="模拟账本归属当前登录用户，禁止跨用户读取", code="forbidden", http_status=403)
    return username, None


def _serve_whitelist_json(key: str, label: str):
    status, data = _read_json(_FILE_WHITELIST[key])
    if status == "ok":
        return ok(data=data, message=label)
    if status == "error":
        return fail(message=f"{label} 解析失败", code="invalid_data", http_status=200)
    return _not_found(label)


def _serve_recommendation_gated(key: str, label: str):
    """每日荐股：白名单 JSON 透传 + 输出边界二道闸（T-245）。

    上游 generate_daily_recommendation 已在 apply_risk_gate 踢出 overall_level==high，
    此处再闸一次：防御陈旧/截断 JSON 或旁路写入把高危标的重新带入推荐。
    被剔除项不静默——在信封 message 注明剔除数，供前端显著提示。
    unknown≠guilty：仅剔除已确认 high，not_scanned/unknown/low/medium 一律保留。
    过滤逻辑收敛于 backend/utils/recommend_gate.gate_recommendation（与
    /api/recommendations/today、/<date> 共用同一闸）。
    """
    status, data = _read_json(_FILE_WHITELIST[key])
    if status != "ok" or not isinstance(data, dict):
        return _serve_whitelist_json(key, label)
    data, dropped = gate_recommendation(data)
    if dropped:
        return ok(data=data, message=f"{label}（输出边界二道闸剔除 {dropped} 只高危标的）")
    return ok(data=data, message=label)


def _serve_whitelist_text(key: str, label: str):
    status, data = _read_text(_FILE_WHITELIST[key])
    if status == "ok":
        return ok(data=data, message=label)
    if status == "error":
        return fail(message=f"{label} 读取失败", code="invalid_data", http_status=200)
    return _not_found(label)


def _sanitize(obj):
    """递归把 NaN/Inf 转 None，确保产出合法 JSON（浏览器 JSON.parse 拒收 NaN/Infinity）。

    部分本地数据（如 shepherd_history.json）可能含 NaN，聚合/透传前必须清洗，
    否则前端 fetch().json() 会抛 SyntaxError 静默崩页。
    """
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize(v) for v in obj]
    return obj


# ───────────────────────── 固定白名单文件端点 ─────────────────────────
@bp.get("/daily-snapshot")
@jwt_required
def daily_snapshot():
    """今日决策快照（data/daily_snapshot.json）—— 90/98/54 页的「今日」单一真理源。"""
    return _serve_whitelist_json("daily_snapshot", "daily_snapshot.json")


@bp.get("/public-overview")
def public_overview():
    """登录页公开摘要（无鉴权）—— 资金温度 / 今日市场涨跌 / AI 信号计数。

    背景：登录页左栏行情台此前调用 daily-snapshot（需鉴权），未登录永远拿不到，
    三个面板全部「—」（2026-11-17 老板截图报修）。本端点只透传展示必需的
    脱敏字段（无持仓 / 推荐 / 明细），数据缺失字段为 None，前端诚实显示「—」，
    绝不编造（与 daily-snapshot 语义一致）。
    """
    status, data = _read_json(_FILE_WHITELIST["daily_snapshot"])
    if status != "ok" or not isinstance(data, dict):
        return _not_found("public_overview")
    ind = data.get("indicators") if isinstance(data.get("indicators"), dict) else {}
    ef = data.get("event_factor") if isinstance(data.get("event_factor"), dict) else {}
    overview = {
        "date": data.get("date"),
        "as_of": data.get("as_of"),
        "cycle": data.get("cycle"),
        "temperature": data.get("temperature"),
        "indicators": {
            "up_count": ind.get("up_count"),
            "down_count": ind.get("down_count"),
            "limit_up": ind.get("limit_up"),
            "limit_down": ind.get("limit_down"),
            "red_ratio": ind.get("red_ratio"),
            "median_chg": ind.get("median_chg"),
        },
        "event_factor": {
            "long_count": ef.get("long_count"),
            "adj": ef.get("adj"),
            "as_of": ef.get("as_of"),
        },
    }
    return ok(data=_sanitize(overview), message="登录页公开摘要（脱敏只读）")


def _public_index_intraday_fetch():
    """上证指数 5 分钟 K 底层 fetch（新浪接口，本环境唯一可用指数分时源）。

    异常/空 -> None（绝不 500、绝不编造）；datalen=96 覆盖最近两个交易日的
    5 分钟 bar，供「当日分时 + 昨收基准」一次取齐。
    """
    try:
        from ..api.market_routes import get_fetcher
        df = get_fetcher().get_index_kline_sina("000001", scale=5, datalen=96)
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 公开分时取数失败返回 None，上层按空态处理，不伪造结果
        return None
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        return None
    return df


@bp.get("/public-index-intraday")
def public_index_intraday():
    """登录页上证指数当日分时（无鉴权，脱敏只读，2026-11-21 老板需求）。

    返回 {code, name, date, prev_close, rows:[{time, close}]}：
      - date = 最新一个交易日的分时 bar；prev_close = 上一交易日收盘 bar 的 close
        （真实历史数据作昨收基准，不伪造）；rows 只含 time/close 两个脱敏字段。
    取不到 -> date=null / prev_close=null / rows=[]，前端诚实显「暂无分时数据」。
    进程级 TTL 5min 缓存（skip_empty=False：空态也缓存，避免登录页每次加载都打新浪）。
    """
    from modules.cache_utils import PUBLIC_INDEX_TTL, cached_ttl

    data = cached_ttl(
        PUBLIC_INDEX_TTL, "public_index_intraday_sh000001",
        _public_index_intraday_build,
        skip_empty=False,
    )
    return ok(data=_sanitize(data), message="上证指数当日分时（公开摘要）")


def _public_index_intraday_build() -> dict:
    """public_index_intraday 底层构建（模块级，信封守卫只审计路由函数本身）。"""
    df = _public_index_intraday_fetch()
    empty: dict = {"code": "sh000001", "name": "上证指数", "date": None,
                   "prev_close": None, "rows": []}
    if df is None:
        return empty
    by_date: dict[str, list] = {}
    for r in df.to_dict("records"):
        t = str(r.get("time") or "")
        if len(t) < 10:
            continue
        by_date.setdefault(t[:10], []).append(r)
    if not by_date:
        return empty
    dates = sorted(by_date)
    latest = dates[-1]
    prev_close = None
    if len(dates) >= 2:
        try:
            prev_close = float(by_date[dates[-2]][-1].get("close"))
        except (TypeError, ValueError):
            prev_close = None
    out_rows = []
    for r in by_date[latest]:
        try:
            c = float(r.get("close"))
        except (TypeError, ValueError):  # ui_audit_exempt: 分时逐行解析，坏行跳过不编造
            continue
        out_rows.append({"time": str(r.get("time") or ""), "close": round(c, 2)})
    if not out_rows:
        return empty
    return {
        "code": "sh000001",
        "name": "上证指数",
        "date": latest,
        "prev_close": None if prev_close is None else round(prev_close, 2),
        "rows": out_rows,
    }


def _public_stock_name_map() -> dict[str, str]:
    """code -> name 映射（零网络真实股票池，lru_cache 复用；失败返空 dict）。"""
    try:
        from ..services.stock_pool_fallback import load_stock_pool
        pool = load_stock_pool()
        return {
            str(it.get("code") or "").strip(): str(it.get("name") or "").strip()
            for it in pool if isinstance(it, dict)
        }
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 名称水合失败降级为无名称（前端显示 —），不编造
        return {}


@bp.get("/public-picks")
def public_picks():
    """登录页「今日推荐」公开摘要（无鉴权，脱敏只读，2026-11-21 老板需求）。

    stocks: P1 量化信号 top_long 前 5（按数据日 latest_date 降序选最新文件；
            名称从股票池水合，未命中 name=None 诚实显示「—」；带数据日标注，
            绝不把滞后数据包装成「今日实时」）。
    sectors: 行业资金流净额前 3（get_industry_fund_flow，TTL 30min 缓存；
            净额原文透传 + 可比数值内部排序；失败/空 -> []，绝不编造板块）。
    两组数据都是灰度参考，不构成投资建议；disclaimer 原文带出。

    P1 解析结果按数据日文件更新节奏做 5min TTL 缓存（键含数据目录，与
    /p1-signals 同款 cached_ttl 口径）；无有效信号 -> (None, []) 诚实空态。
    """
    stocks: list[dict] = []
    as_of = None
    d = _DATA_DIR / "p1_signals"
    if d.is_dir():
        from modules.cache_utils import TTL_TIERS, cached_ttl

        def _build() -> tuple[str | None, list[dict]]:
            # 逐个解析 signal_*.json（每个 ~10MB）选 latest_date 最新的文件；
            # 结果按数据日文件更新节奏做 5min TTL 缓存（同 /p1-signals 口径），
            # 避免登录页每次请求都重读全目录。
            best = None
            for fp in sorted(d.glob("signal_*.json")):
                status, data = _read_json(fp)
                if status != "ok" or not isinstance(data, dict):
                    continue
                ld = str(data.get("latest_date") or "")
                if not ld:
                    continue
                if best is None or ld > best[0]:
                    best = (ld, data)
            if not best:
                # 诚实空态：无有效信号文件 -> (None, [])，不补 0 不编造
                return None, []
            as_of_b = best[0]
            name_by_code = _public_stock_name_map()
            stocks_b: list[dict] = []
            for it in (best[1].get("top_long") or [])[:5]:
                if not isinstance(it, dict):
                    continue
                code = str(it.get("symbol") or "")[-6:].zfill(6)
                pred = it.get("pred")
                stocks_b.append({
                    "code": code,
                    "name": name_by_code.get(code) or None,
                    "pred": pred if isinstance(pred, (int, float)) else None,
                })
            return as_of_b, stocks_b

        as_of, stocks = cached_ttl(TTL_TIERS["sentiment"], f"public_picks_p1:{d}", _build)

    sectors = _public_top_sectors()
    return ok(
        data=_sanitize({
            "stocks": stocks,
            "stocks_as_of": as_of,
            "sectors": sectors,
            "disclaimer": "量化信号与资金流均为灰度参考，不构成投资建议",
        }),
        message="今日推荐公开摘要（脱敏只读）",
    )


def _public_net_num(v) -> float | None:
    """行业资金流「净额」原文（如 '-12.50亿'）-> 可比数值（浮点，元口径）。"""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v or "").strip()
    m = re.search(r"-?\d+(\.\d+)?", s)
    if not m:
        return None
    x = float(m.group())
    if "亿" in s:
        return x * 1e8
    if "万" in s:
        return x * 1e4
    return x


def _public_top_sectors() -> list[dict]:
    """行业资金流净额前 3（TTL 30min）。空/失败 -> []，绝不编造。"""
    from modules.cache_utils import cached_ttl

    def _build():
        try:
            from modules.fundflow import get_industry_fund_flow
            df = get_industry_fund_flow()
        except Exception:  # noqa: BLE001
            # ui_audit_exempt: 已知静默降级 — 公开板块摘要取数失败返回空列表
            return []
        if df is None or not hasattr(df, "columns") or len(df) == 0:
            return []
        scored: list[tuple[float, dict]] = []
        for r in df.to_dict("records"):
            industry = str(r.get("行业") or "").strip()
            net_raw = r.get("净额")
            net_num = _public_net_num(net_raw)
            if not industry or net_num is None:
                continue
            chg = r.get("涨跌幅")
            # akshare 行业资金流「净额」列为 float64、单位亿（实测 2026-11-22：银行 43.12）；
            # 纯数值时补「亿」单位文本（列语义标注，与 v1 页面口径一致），带单位原文原样透传。
            if isinstance(net_raw, (int, float)):
                net_text: str | None = f"{net_raw:,.2f}亿"
            else:
                net_text = str(net_raw) if net_raw is not None else None
            scored.append((net_num, {
                "industry": industry,
                "chg_pct": chg if isinstance(chg, (int, float)) else None,
                "net": net_text,
            }))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:3]]

    from modules.cache_utils import PUBLIC_TOP_SECTORS_TTL
    return cached_ttl(PUBLIC_TOP_SECTORS_TTL, "public_top_sectors", _build, skip_empty=True)


@bp.get("/daily-recommendation")
@jwt_required
def daily_recommendation():
    """每日荐股（data/daily_recommendation.json）—— 36 页主体数据源；输出边界二道闸剔除高危。"""
    return _serve_recommendation_gated("daily_recommendation", "daily_recommendation.json")


@bp.get("/user-dashboard")
@jwt_required
def user_dashboard():
    """自定义看板偏好（data/user_dashboard.json）—— 73 页本地偏好。"""
    return _serve_whitelist_json("user_dashboard", "user_dashboard.json")


@bp.get("/alert-rules")
@jwt_required
def alert_rules():
    """告警规则（data/alert_rules.json）—— 74 页规则配置。"""
    return _serve_whitelist_json("alert_rules", "alert_rules.json")


@bp.get("/alert-log")
@jwt_required
def alert_log():
    """告警触发日志（data/alerts.log）—— 74 页写入的日志原文。"""
    return _serve_whitelist_text("alert_log", "alerts.log")


@bp.get("/virtual-users-sim")
@jwt_required
def virtual_users_sim():
    """虚拟用户蒙特卡洛模拟统计（reports/virtual_users_sim.json）—— 36 页历史模拟段。

    注：落在 reports/（非 data/），因是 36 页真实读取的唯一本地文件，故作为
    固定白名单扩展根纳入，路径写死、无用户注入，安全等价。
    """
    return _serve_whitelist_json("virtual_users_sim", "virtual_users_sim.json")


# ───────────────────────── P1 量化信号（目录）─────────────────────────
@bp.get("/p1-signals")
@jwt_required
def p1_signals():
    """P1 量化信号（data/p1_signals/signal_*.json）—— 54/51 页多头侧灰度参考。

    只返回前端实际消费的字段：generated_at/latest_date/top_long/top_short；
    原始 JSON 里的 daily（逐日大数组，占文件绝大部分体积）/model/horizon/quality
    等无任何消费者，全部剔除（审计见前端 P1Signals/Dashboard/schema）。
    每只 top 项保留 symbol/pred/rank 并补本地池水合的 name。

    名称水合只用零网络的本地股票池（load_stock_pool，lru_cache）；池子未命中的代码
    直接写 None（诚实空，前端显示「—」）。绝不逐票调用 _qq_spot_single：首访为个别
    新股牺牲整个端点 4s+ 不可接受，查不到就如实留空，绝不编造。
    只读响应数据，绝不写回原 JSON 文件。

    结果按数据日文件更新节奏做 5min TTL 缓存（键含数据目录），避免每次重读 ~73MB。
    目录缺失 -> not_found(200)；目录存在但无有效信号 -> ok(data={})（诚实空态）。
    """
    d = _DATA_DIR / "p1_signals"
    if not d.is_dir():
        return _not_found("p1_signals/")

    from modules.cache_utils import TTL_TIERS, cached_ttl

    def _build() -> dict[str, object]:
        # 本地池一次建 code->name 映射；池子缺失/损坏 -> 空映射，所有 name=None（诚实空）。
        name_by_code: dict[str, str] = {}
        try:
            from ..services.stock_pool_fallback import load_stock_pool

            name_by_code = {
                str(it.get("code") or "").strip(): str(it.get("name") or "").strip()
                for it in load_stock_pool()
                if isinstance(it, dict)
            }
        except Exception as e:  # noqa: BLE001 - 池不可用不得 500，留痕后按查不到处理
            logging.getLogger(__name__).warning("p1-signals 本地股票池不可用，名称全部留空: %s", e)

        out: dict[str, object] = {}
        for fp in sorted(d.glob("signal_*.json")):
            status, data = _read_json(fp)
            if status != "ok" or not isinstance(data, dict):
                continue
            sig: dict[str, object] = {
                k: data[k] for k in ("generated_at", "latest_date") if k in data
            }
            for key in ("top_long", "top_short"):
                raw = data.get(key)
                if not isinstance(raw, list):
                    sig[key] = raw
                    continue
                items = []
                for item in raw:
                    if isinstance(item, dict):
                        code = str(item.get("symbol") or "")[-6:].zfill(6)
                        items.append({**item, "name": name_by_code.get(code)})
                    else:
                        items.append(item)
                sig[key] = items
            out[fp.name] = sig
        return out

    out = cached_ttl(TTL_TIERS["sentiment"], f"p1_signals:{d}", _build)
    return ok(data=out, message="p1_signals/")


# ───────────────────────── 决策回放归档（参数化）─────────────────────────
@bp.get("/snapshot-dates")
@jwt_required
def snapshot_dates():
    """可回放归档日期清单（data/snapshots/*.json 的日期名）—— 97 页下拉源。"""
    d = _DATA_DIR / "snapshots"
    if not d.is_dir():
        return ok(data=[], message="snapshots/ 为空")
    dates = sorted(p.stem for p in d.glob("*.json") if _DATE_RE.fullmatch(p.stem))
    return ok(data=dates, message="snapshots/")


@bp.get("/snapshot/<date>")
@jwt_required
def snapshot_by_date(date: str):
    """指定日期归档快照（data/snapshots/<date>.json）—— 97 页回放主体。"""
    if not _valid_date(date or ""):
        return fail(message="日期格式非法（须为真实 YYYY-MM-DD）", code="validation_error", http_status=400)
    path = _safe_file(_DATA_DIR / "snapshots", f"{date}.json")
    if path is None:
        return fail(message="非法路径", code="validation_error", http_status=400)
    status, data = _read_json(path)
    if status == "ok":
        return ok(data=data, message=f"snapshot {date}")
    if status == "error":
        return fail(message=f"snapshot {date} 解析失败", code="invalid_data", http_status=200)
    return _not_found(f"snapshots/{date}.json")


# ───────────────────────── 模拟交易账本（参数化）─────────────────────────
@bp.get("/paper-trades")
@jwt_required
def paper_trades():
    """当前用户模拟账本（data/paper_<user>.json）—— 42 页按用户持久化账本。

    用户隔离（authz 修复 2026-11-29）：账本归属当前 JWT 用户，与写端点
    paper_write_routes._current_user 同一真理源。无 ?user= 取 JWT 用户名；
    显式 ?user= 仅接受与 JWT 相同的用户名（兼容自报自己的调用方），
    自报他人一律 403 forbidden，绝不读他人账本文件。
    """
    user, err = _paper_user_param_or_jwt()
    if err is not None:
        return err
    path = _safe_file(_DATA_DIR, f"paper_{user}.json")
    if path is None:
        return fail(message="非法路径", code="validation_error", http_status=400)
    status, data = _read_json(path)
    if status == "ok":
        return ok(data=data, message=f"paper_{user}.json")
    if status == "error":
        return fail(message=f"paper_{user}.json 解析失败", code="invalid_data", http_status=200)
    return _not_found(f"paper_{user}.json")


# ───────────────────────── 复盘笔记（参数化）─────────────────────────
@bp.get("/review-notes")
@jwt_required
def review_notes():
    """指定日期复盘笔记（data/review_notes_<date>.md）—— 51 页复盘段原文。"""
    date = (request.args.get("date") or "").strip()
    if not _valid_date(date):
        return fail(message="date 非法（须为真实 YYYY-MM-DD）", code="validation_error", http_status=400)
    path = _safe_file(_DATA_DIR, f"review_notes_{date}.md")
    if path is None:
        return fail(message="非法路径", code="validation_error", http_status=400)
    status, text = _read_text(path)
    if status == "ok":
        return ok(data={"date": date, "content": text}, message=f"review_notes_{date}.md")
    if status == "error":
        return fail(message=f"review_notes_{date}.md 读取失败", code="invalid_data", http_status=200)
    return _not_found(f"review_notes_{date}.md")


# ───────────────────────── 网页作品集（目录，扩展允许根 webapps/）─────────────────────────
@bp.get("/webapps")
@jwt_required
def webapps():
    """网页作品集元数据（webapps/*/meta.json）—— 86 页作品清单。

    路径由代码 glob 固定构造，无用户输入，杜绝穿越；返回的 meta 由页面既有的
    防御逻辑（entry 不得含 ..、不得绝对路径）在消费端二次校验。
    """
    if not _WEBAPPS_DIR.is_dir():
        return ok(data=[], message="webapps/ 为空")
    works: list[dict] = []
    for meta_path in sorted(_WEBAPPS_DIR.glob("*/meta.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - 损坏 meta 跳过，不渲染半残卡片
            continue
        if not isinstance(meta, dict):
            continue
        entry = meta.get("entry")
        if not (isinstance(meta.get("title"), str) and meta.get("title").strip()):
            continue
        if not (isinstance(entry, str) and entry.strip() and ".." not in entry
                and not entry.startswith(("/", "\\"))):
            continue
        works.append({
            "dir": meta_path.parent.name,
            "title": str(meta.get("title")).strip(),
            "desc": str(meta.get("desc") or "").strip(),
            "entry": entry.strip(),
            "version": str(meta.get("version", "—")),
            "added": str(meta.get("added", "—")),
        })
    return ok(data=works, message="webapps/")


# ───────────────────────── 广度时序（聚合 snapshots）─────────────────────────
@bp.get("/breadth-timeseries")
@jwt_required
def breadth_timeseries():
    """广度时序（data/snapshots/*.json 聚合）—— W3 广度·温度页时序图表源。

    每个 snapshot 含 indicators{up_count,down_count,limit_up,limit_down,red_ratio,
    median_chg} + 顶层 temperature；聚合为按日期升序的时序数组。路径由代码 glob 构造，
    无用户注入，安全等价白名单；目录缺失 -> ok(data=[])。
    """
    d = _DATA_DIR / "snapshots"
    if not d.is_dir():
        return ok(data=[], message="snapshots/ 为空")
    series: list[dict] = []
    for fp in sorted(d.glob("*.json")):
        if not _DATE_RE.fullmatch(fp.stem):
            continue
        status, rec = _read_json(fp)
        if status != "ok" or not isinstance(rec, dict):
            continue
        ind = rec.get("indicators") or {}
        series.append({
            "date": rec.get("date") or fp.stem,
            "temperature": rec.get("temperature"),
            "up_count": ind.get("up_count"),
            "down_count": ind.get("down_count"),
            "limit_up": ind.get("limit_up"),
            "limit_down": ind.get("limit_down"),
            "red_ratio": ind.get("red_ratio"),
            "median_chg": ind.get("median_chg"),
        })
    series.sort(key=lambda r: str(r["date"]))
    return ok(data=_sanitize(series), message="breadth-timeseries")


# ───────────────────────── 连板梯队明细（固定文件）─────────────────────────
# 与白名单同款固定绝对路径、无用户注入，安全等价。
_FILE_WHITELIST["ladder_detail"] = _DATA_DIR / "shepherd_ladder_history.json"


@bp.get("/ladder-detail")
@jwt_required
def ladder_detail():
    """连板梯队历史明细（data/shepherd_ladder_history.json）—— W3 连板共振页数据源。

    结构 {日期: {date, distribution{连板数:家数}, max_boards, total_connect, updated_at,
    [suspect?]}}；归一化为按日期升序数组返回，便于前端画板位分布+趋势。
    文件缺失 -> not_found(200)。
    """
    status, data = _read_json(_FILE_WHITELIST["ladder_detail"])
    if status == "ok":
        rows: list[dict] = []
        if isinstance(data, dict):
            for day in sorted(data.keys()):
                rec = data[day] if isinstance(data[day], dict) else {}
                rows.append({
                    "date": rec.get("date") or day,
                    "distribution": rec.get("distribution") or {},
                    "max_boards": rec.get("max_boards"),
                    "total_connect": rec.get("total_connect"),
                    "updated_at": rec.get("updated_at"),
                    "suspect": rec.get("suspect"),
                })
        return ok(data=_sanitize(rows), message="ladder-detail")
    if status == "error":
        return fail(message="shepherd_ladder_history.json 解析失败", code="invalid_data", http_status=200)
    return _not_found("shepherd_ladder_history.json")


# ───────────────────────── 事件因子回测（计算型，离线）─────────────────────────
@bp.get("/event-backtest")
@jwt_required
def event_backtest():
    """事件因子回测实验室（modules.event_backtest.run）—— 离线 walk-forward，无未来函数。

    参数（白名单校验，越界一律 400）：
      metric     ∈ {red_ratio, limit_up_ratio, limit_down_ratio}
      quantile   ∈ (0,1) 尾部比例（0.10 = 前/后 10%）
      direction  ∈ {high, low}
      horizon    ∈ {1,3,5,10}
    返回 {available, n_event, base_rate, event_rate, edge_pp, z(null if 不足),
          distribution, example_dates, method, honesty_notes}（NaN 已 _sanitize）。
    """
    from modules.event_backtest import run as _eb_run

    metric = request.args.get("metric", "limit_down_ratio")
    if metric not in ("red_ratio", "limit_up_ratio", "limit_down_ratio"):
        return fail(message="metric 不在白名单", code="validation_error", http_status=400)
    direction = request.args.get("direction", "high")
    if direction not in ("high", "low"):
        return fail(message="direction 必须是 high/low", code="validation_error", http_status=400)
    try:
        tail = float(request.args.get("quantile", "0.1"))
    except (TypeError, ValueError):
        return fail(message="quantile 解析失败（需数字）", code="validation_error", http_status=400)
    if not (0 < tail < 1):
        return fail(message="quantile 必须 ∈ (0,1)", code="validation_error", http_status=400)
    try:
        horizon = int(request.args.get("horizon", "1"))
    except (TypeError, ValueError):
        return fail(message="horizon 解析失败（需整数）", code="validation_error", http_status=400)
    if horizon not in (1, 3, 5, 10):
        return fail(message="horizon 必须是 1/3/5/10", code="validation_error", http_status=400)

    result = _eb_run(metric=metric, tail=tail, direction=direction, horizon=horizon)
    return ok(data=_sanitize(result), message="event-backtest")


# ───────────────────────── 长周期广度历史（固定文件）─────────────────────────
# 与白名单同款固定绝对路径、无用户注入，安全等价。
_FILE_WHITELIST["breadth_history"] = _DATA_DIR / "shepherd_history.json"


@bp.get("/breadth-history")
@jwt_required
def breadth_history():
    """长周期广度历史（data/shepherd_history.json）—— W3 广度·温度页长周期时序源。

    真实文件为 2007→2026 的逐日广度数组（含 up_count/down_count/limit_up/limit_down/
    red_ratio/connect_hl/zt_fail_ratio/zt_prev_ret 等，个别字段为 NaN）。读取后递归清洗
    NaN/Inf 为 None（浏览器 JSON.parse 拒收 NaN），返回干净数组；缺失 -> not_found(200)。
    """
    status, data = _read_json(_FILE_WHITELIST["breadth_history"])
    if status == "ok":
        if not isinstance(data, list):
            data = data.get("data", []) if isinstance(data, dict) else []
        return ok(data=_sanitize(data), message="breadth-history")
    if status == "error":
        return fail(message="shepherd_history.json 解析失败", code="invalid_data", http_status=200)
    return _not_found("shepherd_history.json")


# ───────────────────────── 离线广度统计分析（旧 65/67/68/69 页 v2 等价）─────────────────────────
# 与 v1 65 页侧栏时间窗口选项一致；后端只认白名单，非法值 400，不静默兜底成 250。
_ANALYTICS_WINDOWS = (60, 120, 250, 750, 2000)


def _parse_analytics_window(raw: str | None) -> tuple[int, str | None]:
    """解析 query window：缺省 250；非整数/非白名单返回诚实错误，不悄悄回落。"""
    if raw is None or not str(raw).strip():
        return 250, None
    try:
        v = int(str(raw).strip())
    except (TypeError, ValueError):
        return 250, "window 须为整数"
    if v not in _ANALYTICS_WINDOWS:
        return 250, "window 仅允许 " + "/".join(str(x) for x in _ANALYTICS_WINDOWS)
    return v, None


def _zseries_slice(result: dict, window: int) -> dict:
    """把全历史 z-score 序列截到末 window 日，并把 markers 下标重映射到新数组。

    v1 68 页画的是全历史（4771 点，JSON ~200KB）；v2 端点只回传末 window 日，
    并显式带 truncated 标记，前端如实显示「近 N 日」，不假装看到全历史。
    """
    dates = list(result.get("dates") or [])
    z = list(result.get("z") or [])
    raw = list(result.get("raw") or [])
    n = len(dates)
    start = max(0, n - window)
    markers = [
        m - start for m in (result.get("markers") or [])
        if isinstance(m, int) and start <= m < n
    ]
    return {
        "dates": dates[start:],
        "z": z[start:],
        "raw": raw[start:],
        "markers": markers,
        "truncated": start > 0,
    }


def _analytics_section(fn):
    """单段统计的诚实包装：任一模块异常/返回异常结构，只让该段 available=False，
    不拖垮其它段、不编造数据。异常原因如实带出，便于前端标注与排障。"""
    try:
        result = fn()
        if not isinstance(result, dict):
            return {"available": False, "reason": "计算结果结构异常"}
        if not result.get("available"):
            return {"available": False, "reason": str(result.get("reason") or "该段数据不可用")}
        return {**result, "available": True}
    except Exception as exc:  # noqa: BLE001 - 逐段隔离，异常不外溢到整包
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}


@bp.get("/breadth-analytics")
@jwt_required
def breadth_analytics():
    """离线可靠广度统计（4 段，只读；旧 65/67/68/69 页的 v2 等价数据源）。

    数据源统一为 modules.market_regime.load_breadth_history（data/shepherd_history.json，
    2007→2026 逐日广度真值）。四段各自独立计算与降级：
      - phase     : 投机情绪周期时钟（当前相位 + 归一化时序）
      - similar   : 历史相似日 top-N 及其后继 5/10/20 日红盘占比分布
      - inflection: 广度维度 z-score 极端后反转事件
      - duration  : 红盘占比五档持续期 + 冰点回归中性磨底时长
    诚实红线：
      - 仅用离线可靠字段 REAL_FEATURES（6 个 ~100% 非空）；OFFLINE_MISSING 的 10 个维度
        如实声明、绝不进入计算，也不把补 0 的假值当真值；
      - data_as_of 取权威数据日（模块真值），不是服务器当前时间；
      - 任一模块异常/数据不足只让该段 available=False + reason，其余段照常返回，
        前端按段显「暂无」，绝不整包 500 / 不补零 / 不编造统计。
    所有统计均为**历史描述**，不预测收益；前端须同步标注。
    """
    from modules import (
        inflection_scanner as _inflection,
    )
    from modules import (
        regime_duration as _duration,
    )
    from modules import (
        similar_day_cluster as _similar,
    )
    from modules import (
        speculative_clock as _clock,
    )
    from modules.breadth_features import OFFLINE_MISSING, REAL_FEATURES, data_as_of, labels

    window, win_err = _parse_analytics_window(request.args.get("window"))
    if win_err:
        return fail(message=win_err, code="validation_error", http_status=400)

    sections = {
        "phase": {
            "current": _analytics_section(_clock.current_phase),
            "series": _analytics_section(lambda: _clock.speculative_sentiment_series(window=window)),
        },
        "similar": _analytics_section(_similar.similar_day_cluster),
        "inflection": _analytics_section(_inflection.list_events),
        "duration": _analytics_section(_duration.regime_duration),
    }
    data = {
        "data_as_of": data_as_of(),
        "window": window,
        "reliable_dims": list(REAL_FEATURES),
        "reliable_labels": labels(),
        "offline_missing": OFFLINE_MISSING,
        "note": "统计基于离线健康镜像真值，仅用可靠字段；均为历史描述，不预测收益。",
        "sections": sections,
    }
    return ok(data=_sanitize(data), message="breadth-analytics")


@bp.get("/breadth-zseries")
@jwt_required
def breadth_zseries():
    """68 情绪拐点扫描器：单维度滚动 z-score 轨迹（按需取，不塞进聚合大包）。

    dim 必须是离线可靠字段之一（防任意列注入/路径穿越）；window 同 65 页白名单。
    数据不足/模块异常时 available=False + reason，dates/z/raw 为空数组、不补零。
    """
    from modules import inflection_scanner as _inflection
    from modules.breadth_features import REAL_FEATURES, data_as_of, labels

    dim = (request.args.get("dim") or "").strip()
    if dim not in REAL_FEATURES:
        return fail(message="dim 非法（须为离线可靠广度字段）",
                    code="validation_error", http_status=400)
    window, win_err = _parse_analytics_window(request.args.get("window"))
    if win_err:
        return fail(message=win_err, code="validation_error", http_status=400)

    section = _analytics_section(lambda: _inflection.series_for(dim))
    data = {
        "dim": dim,
        "label": labels().get(dim, dim),
        "data_as_of": data_as_of(),
        "window": window,
        "available": bool(section.get("available")),
        "reason": section.get("reason") if not section.get("available") else None,
        "dates": [], "z": [], "raw": [], "markers": [], "truncated": False,
        "note": "z-score 窗口 60 日；轨迹按 window 截取末段，均为历史形态描述、非预测。",
    }
    if section.get("available"):
        data.update(_zseries_slice(section, window))
    return ok(data=_sanitize(data), message="breadth-zseries")



# ───────────────────────── 62 / 70 / 50 三页 v2 只读端点辅助 ─────────────────────────
# 时间线分档（A 股：9:30 开盘 / 11:30 午休 / 13:00 复盘 / 15:00 收盘）
_LIMITUP_TIME_BANDS = [
    ("早板", 0, 10 * 60),
    ("上午板", 10 * 60, 11 * 60 + 30),
    ("午板", 13 * 60, 14 * 60),
    ("尾板", 14 * 60, 15 * 60 + 1),
]
_LIMITUP_BAND_COLOR = {"早板": "#dc2626", "上午板": "#f97316", "午板": "#f59e0b", "尾板": "#94a3b8", "其他": "#94a3b8", "未知": "#94a3b8"}
_LIMITUP_COL = {
    "code": ["代码"], "name": ["名称"], "boards": ["连板数"], "industry": ["所属行业"],
    "seal": ["封板资金"], "amount": ["成交额"], "first_seal": ["首次封板时间"],
    "last_seal": ["最后封板时间"], "broken": ["炸板次数"], "turnover": ["换手率"],
    "float_mv": ["流通市值"], "chg": ["涨跌幅"],
}


def _limitup_col(df, key):
    for c in _LIMITUP_COL.get(key, []):
        if c in df.columns:
            return c
    return None


def _limitup_parse_hm(v):
    if v is None:
        return None
    s = str(v).strip()
    if not s or s.lower() in ("nan", "none", "-"):
        return None
    s = s.replace(":", "").replace(".", "")
    if not s.isdigit():
        return None
    s = s.zfill(6)
    hh, mm = int(s[0:2]), int(s[2:4])
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return hh * 60 + mm


def _limitup_band_of(minutes):
    if minutes is None:
        return "未知"
    for name, lo, hi in _LIMITUP_TIME_BANDS:
        if lo <= minutes < hi:
            return name
    return "其他"


def _limitup_num_series(df, key):
    """按列取逐行数值：**缺失即 None**（不补 0 冒充真实值）。

    返回 (values, present)：
      - values[i]：该行数值（float）；列缺失 / 单元格空 / NaN / 非法 → None
      - present：该列是否存在（False = 整列缺失 → 所有行都不可得）
    """
    c = _limitup_col(df, key)
    if not c:
        return [None] * len(df), False
    out = []
    for x in df[c].tolist():
        if x is None:
            out.append(None)
            continue
        try:
            f = float(x)
        except (TypeError, ValueError):
            out.append(None)
            continue
        out.append(None if (math.isnan(f) or math.isinf(f)) else f)
    return out, True


def _limitup_industry_series(df, n_total):
    """行业列 → (字符串序列, 每行是否有真实行业, 列是否存在)。

    缺失 / 空值 → ""（不是 "None"/"nan" 这类占位字符串）；无行业时该行行业维度不可用。
    """
    c = _limitup_col(df, "industry")
    raw = df[c].tolist() if c else [None] * n_total
    series, ok = [], []
    for x in raw:
        if x is None or (isinstance(x, float) and math.isnan(x)):
            series.append("")
            ok.append(False)
            continue
        s = str(x)
        series.append(s)
        ok.append(bool(s))
    return series, ok, c is not None


def _limitup_leader_score(dims):
    """龙头综合分：按**可用维度**加权，缺失维度跳过并对可得维度重新归一。

    dims：[(weight, value_or_None), ...]
    - 四维齐全 → 与旧公式（0.35/0.25/0.20/0.20）逐位一致
    - 部分缺失 → 只用可得维度重归一（缺数据者不被当成"真实低分"）
    - 全不可得 → None（诚实的"无法评分"，而不是 0 分）
    """
    if all(v is not None for _, v in dims):
        return (0.35 * dims[0][1] + 0.25 * dims[1][1]
                + 0.20 * dims[2][1] + 0.20 * dims[3][1])
    avail = [(w, v) for w, v in dims if v is not None]
    if not avail:
        return None
    wsum = sum(w for w, _ in avail)
    if wsum <= 0:
        return None
    return sum(w * v for w, v in avail) / wsum


def _limitup_build_pool_section(df, date):
    """把涨停池明细拼装成前端契约结构（含龙头多维可解释评分）。

    诚实红线：
    - **缺列 / 缺格 → 该字段 None**（JSON null），并在 unavailable_fields 里标注，
      绝不补 0 冒充有值（0 是合法业务值，缺失必须显式为 null）；
    - **打分跳过缺失维度**：对可得维度重新归一权重，缺数据者不会被当成真实低分；
    - 正常路径（数据齐备）行为与旧版逐位一致。
    """
    n_total = len(df)
    boards_vals, boards_present = _limitup_num_series(df, "boards")
    broken_vals, broken_present = _limitup_num_series(df, "broken")
    seal_vals, seal_present = _limitup_num_series(df, "seal")
    amt_vals, amt_present = _limitup_num_series(df, "amount")

    # 连板数 / 炸板次数：前端 zod 契约要求必须是数字（z.number()，不可 null），
    # 故沿用历史占位（1 板 / 0 次），但逐行 + 整池用 unavailable_fields 显式披露占位。
    boards = [int(v) if v is not None else 1 for v in boards_vals]
    broken = [v if v is not None else 0.0 for v in broken_vals]
    first_c = _limitup_col(df, "first_seal")
    first_min = [_limitup_parse_hm(v) for v in
                 (df[first_c].tolist() if first_c else [None] * n_total)]
    bands_list = [_limitup_band_of(m) for m in first_min]
    from collections import Counter
    band_counts = Counter(b for b in bands_list if b)
    n_first = sum(1 for b in boards if b <= 1)
    n_connect = sum(1 for b in boards if b >= 2)
    max_boards = max(boards) if boards else 0
    n_broken = int(sum(1 for x in broken if x > 0))

    name_c = _limitup_col(df, "name")
    code_c = _limitup_col(df, "code")
    ind_series, ind_ok, ind_present = _limitup_industry_series(df, n_total)
    ind_count = Counter(x for x in ind_series if x)

    # 归一化基准只取**观测到**的值；占位值不参与 max（否则缺数据者被压成 0 分）
    seal_obs = [v for v in seal_vals if v is not None]
    amt_obs = [v for v in amt_vals if v is not None]
    max_seal = max(seal_obs) if seal_obs else None
    max_amt = max(amt_obs) if amt_obs else None
    max_boards_f = max(max_boards, 1)
    max_ind_f = max(max(ind_count.values()), 1) if ind_count else 1

    def _row_unavailable(i):
        miss = []
        if boards_vals[i] is None:
            miss.append("boards")
        if broken_vals[i] is None:
            miss.append("broken")
        if not ind_ok[i]:
            miss.append("industry")
        if seal_vals[i] is None:
            miss.append("seal")
        if amt_vals[i] is None:
            miss.append("amount")
        return miss

    leader_rows = []
    for i in range(n_total):
        nm = str(df[name_c].iloc[i]) if name_c else ""
        cd = str(df[code_c].iloc[i]) if code_c else ""
        ind = ind_series[i]
        b = boards[i]
        s_height = (b / max_boards_f) * 100.0 if boards_vals[i] is not None else None
        s_seal = None
        if seal_vals[i] is not None:
            s_seal = (seal_vals[i] / max_seal * 100.0) if max_seal else 0.0
        ind_n = ind_count.get(ind, 0) if ind_ok[i] else None
        s_ind = (ind_n / max_ind_f * 100.0) if ind_n is not None else None
        s_amt = None
        if amt_vals[i] is not None:
            s_amt = (amt_vals[i] / max_amt * 100.0) if max_amt else 0.0
        score = _limitup_leader_score((
            (0.35, s_height), (0.25, s_seal), (0.20, s_ind), (0.20, s_amt),
        ))
        leader_rows.append({
            "name": nm, "code": cd, "industry": ind, "boards": b,
            "score": None if score is None else round(score, 1),
            "s_height": None if s_height is None else round(s_height, 1),
            "s_seal": None if s_seal is None else round(s_seal, 1),
            "s_ind": None if s_ind is None else round(s_ind, 1),
            "s_amt": None if s_amt is None else round(s_amt, 1),
            "ind_n": ind_n, "seal": seal_vals[i], "amount": amt_vals[i],
            "unavailable_fields": _row_unavailable(i),
        })
    leader_rows.sort(key=lambda r: (r["score"] is not None, r["score"] or 0.0),
                     reverse=True)
    leaderboard = leader_rows[:10]

    rows = []
    for i in range(n_total):
        rows.append({
            "code": str(df[code_c].iloc[i]) if code_c else "",
            "name": str(df[name_c].iloc[i]) if name_c else "",
            "industry": ind_series[i],
            "boards": boards[i],
            "seal": seal_vals[i],
            "amount": amt_vals[i],
            "first_seal_band": bands_list[i],
            "broken": int(broken[i]),
            "unavailable_fields": _row_unavailable(i),
        })

    themes = []
    if ind_present:
        vc = Counter(ind_series)
        for ind, cnt in vc.most_common(10):
            if ind:
                themes.append({"industry": ind, "count": cnt})

    broken_list = []
    for i in range(n_total):
        if broken[i] > 0:
            broken_list.append({
                "name": str(df[name_c].iloc[i]) if name_c else "",
                "code": str(df[code_c].iloc[i]) if code_c else "",
                "boards": boards[i], "broken": int(broken[i]),
            })
    broken_list.sort(key=lambda r: r["boards"], reverse=True)
    broken_list = broken_list[:15]

    pool_unavailable = []
    if not boards_present:
        pool_unavailable.append("boards")
    if not broken_present:
        pool_unavailable.append("broken")
    if not ind_present:
        pool_unavailable.append("industry")
    if not seal_present:
        pool_unavailable.append("seal")
    if not amt_present:
        pool_unavailable.append("amount")

    return {
        "available": True, "date": date, "count": n_total,
        "first_boards": n_first, "connect_boards": n_connect, "max_boards": max_boards,
        "broken_count": n_broken,
        "bands": dict(band_counts),
        "rows": rows, "leaderboard": leaderboard,
        "themes": themes, "broken_list": broken_list,
        "unavailable_fields": pool_unavailable,
    }


def _limitup_build_ladder_section(lad):
    out = {"available": True, "distribution": [], "max_boards": 0, "total_connect": 0, "gaps": []}
    dist = lad.get("distribution") or []
    out["distribution"] = [[int(b), int(c)] for b, c in dist]
    out["max_boards"] = int(lad.get("max_boards", 0) or 0)
    out["total_connect"] = int(lad.get("total_connect", 0) or 0)
    lv = {int(b): int(c) for b, c in dist if int(b) >= 2}
    if lv:
        top = max(lv)
        gaps = [b for b in range(top - 1, 1, -1) if lv.get(b, 0) == 0]
        out["gaps"] = gaps
    return out


def _flatten_unavailable(meta):
    """把 meta 里各维度的 unavailable 条目拍平为统一列表。

    防御要点（2026-11-12 修真缺陷）：meta 可能含非维度注入键（如
    modules.market_drivers 在进程缓存过期时写入的 _swr_stale/_swr_age_s/
    _swr_note，其值分别为 bool/int/str），这些键不是维度 dict，不能对其调
    .get("unavailable")，否则 AttributeError → 端点 500。任何非 dict 的 info
    一律跳过；unavailable 取值非列表时以 [] 兜底，避免二次崩溃。
    """
    out = []
    if not meta or not isinstance(meta, dict):
        return out
    for dim, info in meta.items():
        if not isinstance(info, dict):
            continue
        unavail = info.get("unavailable")
        # 防御：unavailable 须为 (key, reason) 对的列表/元组；非列表（如字符串）或
        # 元素非 2 元组一律跳过，绝不二次崩溃。
        if not isinstance(unavail, (list, tuple)):
            continue
        for item in unavail:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                key, reason = item[0], item[1]
                out.append({"dim": dim, "key": key, "reason": reason or "抓取失败"})
    return out



@bp.get("/momentum-breadth")
@jwt_required
def momentum_breadth():
    """62 动量×广度 共振矩阵（离线版；旧 62 页 v2 等价数据源）。

    纯离线：数据来自 modules.market_regime.load_breadth_history（red_ratio / zt_prev_ret）。
    矩阵 = 广度五档 × 动量五档联合分布（共现天数）；当前格 / 共现强度 / 共振格轨迹均派生自同一真值。
    原方案「资金流 × 广度共振」的主力净流入属网络实时数据，离线基座无真值，故以涨停前日收益作动量代理；
    真·资金流联网可用时再增强。所有统计均为历史共现结构描述，不预测收益。
    """
    from modules import momentum_breadth_resonance as mbr

    try:
        mat = mbr.resonance_matrix()
        cur = mbr.current_cell()
        stats = mbr.resonance_stats(mat)
        traj = mbr.cell_trajectory()
    except Exception as exc:  # noqa: BLE001
        return ok(data=_sanitize({
            "available": False, "reason": f"{type(exc).__name__}: {exc}",
            "rr_labels": mbr._RR_LABELS, "mom_labels": mbr._MOM_LABELS,
            "matrix": [], "totals_row": [], "totals_col": [], "n_days": 0,
            "current": {"available": False}, "stats": {"available": False},
            "trajectory": {"available": False, "dates": [], "rr_band": [], "mom_band": []},
            "note": "离线广度历史读取失败，无法生成共振矩阵。",
        }), message="momentum-breadth")

    data = {
        "available": bool(mat.get("available")),
        "reason": None if mat.get("available") else (mat.get("reason") or "广度历史不足，无法生成共振矩阵"),
        "rr_labels": mat.get("rr_labels", []),
        "mom_labels": mat.get("mom_labels", []),
        "matrix": mat.get("matrix", []),
        "totals_row": mat.get("totals_row", []),
        "totals_col": mat.get("totals_col", []),
        "n_days": mat.get("n_days", 0),
        "current": cur,
        "stats": stats,
        "trajectory": traj,
        "note": "共振矩阵为广度（红盘率）× 动量（涨停前日收益代理）的联合分布共现天数，仅描述历史结构，非收益预测。",
    }
    return ok(data=_sanitize(data), message="momentum-breadth")


@bp.get("/limit-up-review")
@jwt_required
def limit_up_review():
    """70 涨停复盘 × 龙头识别（实时；旧 70 页 v2 等价数据源）。

    数据源：东财涨停池（akshare stock_zt_pool_em，10 分钟缓存）—— 属网络实时数据，
    离线基座无真值。联网失败时该页**诚实降级**：pool.available=False + reason，
    不展示陈旧数据、不编造当日涨停。其余上下文（状态机 / 温度 / 牧羊人指标）尽力提供。
    龙头评分为启发式加权（非预测模型）；涨停池口径为池内，全市场涨停取自牧羊人真值源。
    """
    from modules import market_regime as mr
    from modules.shepherd_history import _trading_days, get_shepherd_indicators, load_latest_snapshot
    from modules.shepherd_temperature import _zt_pool_detail_cached, get_zt_ladder

    date = (request.args.get("date") or "").strip()
    # T-1359：畸形日期不再静默回落「最近交易日」——用户传了日期却拿到另一天的数据，
    # 页面还会照常展示，属于把参数错误伪装成正常结果。缺省（空）仍自动选最近有数据交易日。
    if date:
        if not re.fullmatch(r"\d{8}", date):
            return fail(message="date 非法（须为 YYYYMMDD 的 8 位日期）",
                        code="invalid_param", http_status=400)
        try:
            datetime.strptime(date, "%Y%m%d")
        except ValueError:
            return fail(message="date 不是有效日期", code="invalid_param", http_status=400)

    effective_date = date or ""
    try:
        days = _trading_days(6)
        if not effective_date and days:
            for d in reversed(days[-4:]):
                try:
                    df0 = _zt_pool_detail_cached(d)
                    if df0 is not None and not df0.empty:
                        effective_date = d
                        break
                except Exception:  # noqa: BLE001
                    continue
            if not effective_date:
                effective_date = days[-1]
    except Exception:  # noqa: BLE001
        days = []

    pool_section = {"available": False, "reason": "未获取涨停池", "date": effective_date,
                    "count": 0, "first_boards": 0, "connect_boards": 0, "max_boards": 0,
                    "broken_count": 0, "bands": {}, "rows": [], "leaderboard": [],
                    "themes": [], "broken_list": []}
    if effective_date:
        try:
            df = _zt_pool_detail_cached(effective_date)
            if df is not None and not df.empty:
                pool_section = _limitup_build_pool_section(df, effective_date)
        except Exception as exc:  # noqa: BLE001
            pool_section = {"available": False, "reason": f"{type(exc).__name__}: {exc}",
                            "date": effective_date, "count": 0, "first_boards": 0,
                            "connect_boards": 0, "max_boards": 0, "broken_count": 0,
                            "bands": {}, "rows": [], "leaderboard": [], "themes": [],
                            "broken_list": []}

    ladder_section = {"available": False, "distribution": [], "max_boards": 0,
                      "total_connect": 0, "gaps": []}
    try:
        lad = get_zt_ladder(effective_date)
        if lad and (lad.get("distribution") or lad.get("levels")):
            ladder_section = _limitup_build_ladder_section(lad)
    except Exception as exc:  # noqa: BLE001
        ladder_section = {"available": False, "reason": f"{type(exc).__name__}: {exc}",
                          "distribution": [], "max_boards": 0, "total_connect": 0, "gaps": []}

    context_section = {"available": False}
    try:
        ctx = {}
        try:
            dfi, _meta = get_shepherd_indicators(days=5)
            if dfi is not None and not dfi.empty:
                row = dfi.iloc[-1]
                fr = row.get("zt_fail_ratio")
                ctx["fail_ratio"] = float(fr) if (fr is not None and fr == fr) else None
                lu = row.get("limit_up")
                ctx["limit_up_cnt"] = int(lu) if (lu is not None and lu == lu) else None
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).debug("limit-up-review 上下文 enrichment 失败（诚实降级）", exc_info=True)
        try:
            snap = load_latest_snapshot()
            if snap:
                ctx["cycle"] = snap.get("cycle")
                ctx["temperature"] = snap.get("temperature")
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).debug("limit-up-review 上下文 enrichment 失败（诚实降级）", exc_info=True)
        try:
            regime = mr.regime_report(k=8)
            if regime.get("available"):
                ctx["state"] = regime["latest"]["state"]
                ctx["confidence"] = regime["latest"].get("confidence")
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).debug("limit-up-review 上下文 enrichment 失败（诚实降级）", exc_info=True)
        context_section = {"available": True, **ctx}
    except Exception as exc:  # noqa: BLE001
        context_section = {"available": False, "reason": f"{type(exc).__name__}: {exc}"}

    data = {
        "available": bool(pool_section.get("available")),
        "date": effective_date,
        "note": "数据源东财涨停池（10 分钟缓存，非实时行情）；龙头评分为启发式加权，不构成投资建议。联网不可用则该页诚实降级。",
        "pool": pool_section,
        "ladder": ladder_section,
        "context": context_section,
    }
    return ok(data=_sanitize(data), message="limit-up-review")


@bp.get("/market-sentiment")
@jwt_required
def market_sentiment():
    """50 市场情绪·广度与情绪温度计（实时；旧 50 页 v2 等价数据源）。

    数据层复用 modules.market_drivers.get_market_drivers（21 指标表，单源失败优雅降级，
    网络全失败时回落 SQLite 缓存最近一次成功数据）。逐指标诚实标注 available；
    综合市场温度(0-100)由可用指标的近期分位多空加权得出，样本不足时返回 null（不补零）。
    """
    from modules.market_drivers import DIMS, get_market_drivers
    from modules.market_drivers_core import INDICATORS
    from modules.market_drivers_view import _DIR, _market_temp, _score_one_dim, _temp_level

    days_raw = (request.args.get("days") or "").strip()
    days = 180
    if days_raw:
        try:
            d = int(days_raw)
            # T-1358：上限不再静默截断（此前 days=5000 会悄悄按 1200 算，用户以为看的是 5000 日）。
            if d <= 0 or d > 1200:
                return fail(message="days 须为 1~1200 的整数（超出上限不会自动截断）",
                            code="validation_error", http_status=400)
            days = d
        except ValueError:
            return fail(message="days 非法（须为正整数）", code="validation_error", http_status=400)

    try:
        df, meta = get_market_drivers(days=days)
    except Exception as exc:  # noqa: BLE001
        return ok(data=_sanitize({
            "available": False, "reason": f"{type(exc).__name__}: {exc}",
            "data_as_of": None, "temperature": None, "level": None,
            "dims": {}, "unavailable": [], "note": "市场驱动力数据加载失败。",
        }), message="market-sentiment")

    if df is None or df.empty:
        return ok(data=_sanitize({
            "available": False, "reason": "无任何可用指标（网络与缓存均不可用）",
            "data_as_of": None, "temperature": None, "level": None,
            "dims": {}, "unavailable": _flatten_unavailable(meta),
            "note": "市场驱动力数据加载失败（网络与缓存均不可用），所有指标诚实降级。",
        }), message="market-sentiment")

    temp = _market_temp(df)
    level = _temp_level(temp) if temp is not None else None
    data_as_of = None
    try:
        dates = pd.to_datetime(df["date"], errors="coerce").dropna()
        if not dates.empty:
            data_as_of = str(dates.iloc[-1].date())
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).debug("market-sentiment 数据日期解析失败（诚实降级）", exc_info=True)

    dims = {dim: [] for dim in DIMS}
    for ind in INDICATORS:
        key = ind["key"]
        dim = ind["dim"]
        name = ind.get("name", key)
        unit = ind.get("unit", "")
        if key not in df.columns:
            continue
        s = pd.to_numeric(df[key], errors="coerce")
        if s.dropna().empty:
            continue
        # 不补零：NaN 保留为 None（_sanitize 清洗后前端显 —）
        spark = [None if (x is None or (isinstance(x, float) and x != x)) else float(x)
                 for x in s.tail(40).tolist()]
        value = float(s.iloc[-1]) if pd.notna(s.iloc[-1]) else None
        direction = _DIR.get(key, 0)
        heat = _score_one_dim(df[key], direction) if direction != 0 else None
        dims[dim].append({
            "key": key, "name": name, "unit": unit,
            "value": value, "spark": spark,
            "heat": round(heat, 1) if heat is not None else None,
            "available": True,
        })

    data = {
        "available": True,
        "data_as_of": data_as_of,
        "temperature": round(float(temp), 1) if temp is not None else None,
        "level": {"label": level[0], "emoji": level[1], "color": level[2]} if level else None,
        "dims": dims,
        "unavailable": _flatten_unavailable(meta),
        "note": "综合市场温度由可用指标近期分位多空加权得出（高=热：ADR/涨停/PE/北向/融资净买；高=冷：VIX/PCR/股息率）。温度计为风险/健康语义，与价格涨跌红绿无关。",
    }
    return ok(data=_sanitize(data), message="market-sentiment")


@bp.get("/market-drivers")
@jwt_required
def market_drivers_history():
    """15 市场驱动力 · 180 天原始归一化面板（2026-12-05 补）。

    与 /market-sentiment 同源（modules.market_drivers.get_market_drivers），
    区别是返回**完整 days 序列**与「上证(参考)」收盘线，供前端按 v1 口径
    归一化到起点=100 叠加；/market-sentiment 只返回每指标近 40 点 spark。

    契约：
      - days 缺省 180，显式非正整数或 >365 → 400（不静默截断，T-1358）。
      - 响应 available=false + reason：网络与缓存均不可用，不编造序列。
      - 序列缺失值为 null（前端显「—」/断线），绝不补 0。
      - meta 的 SWR 旧值/缓存降级标记原样带出（swr_stale/swr_note/cache_fallback），
        让前端如实提示「展示的是旧值」。
    """
    from modules.market_drivers import DIMS, INDICATORS, get_market_drivers
    from modules.market_drivers_view import _market_temp, _temp_level

    days_raw = (request.args.get("days") or "").strip()
    days = 180
    if days_raw:
        try:
            d = int(days_raw)
            # T-1358：上限不再静默截断（此前 days=999 会悄悄按 365 算）。
            if d <= 0 or d > 365:
                return fail(message="days 须为 1~365 的整数（超出上限不会自动截断）",
                            code="validation_error", http_status=400)
            days = d
        except ValueError:
            return fail(message="days 非法（须为正整数）", code="validation_error", http_status=400)

    try:
        df, meta = get_market_drivers(days=days)
    except Exception as exc:  # noqa: BLE001
        return ok(data=_sanitize({
            "available": False, "reason": f"{type(exc).__name__}: {exc}",
            "days": days, "dates": [], "series": [], "ref": None,
            "dims": list(DIMS), "unavailable": [],
            "data_as_of": None, "temperature": None, "level": None,
            "note": "市场驱动力 180 天面板加载失败。",
        }), message="market-drivers")

    if df is None or df.empty:
        return ok(data=_sanitize({
            "available": False, "reason": "无任何可用指标（网络与缓存均不可用）",
            "days": days, "dates": [], "series": [], "ref": None,
            "dims": list(DIMS), "unavailable": _flatten_unavailable(meta),
            "data_as_of": None, "temperature": None, "level": None,
            "note": "市场驱动力 180 天面板加载失败（网络与缓存均不可用），未编造序列。",
        }), message="market-drivers")

    # 日期统一为 YYYY-MM-DD；非法日期行剔除（不臆造数据日）。
    parsed = pd.to_datetime(df["date"], errors="coerce")
    keep = parsed.notna()
    if not bool(keep.any()):
        return ok(data=_sanitize({
            "available": False, "reason": "日期列全部无法解析",
            "days": days, "dates": [], "series": [], "ref": None,
            "dims": list(DIMS), "unavailable": _flatten_unavailable(meta),
            "data_as_of": None, "temperature": None, "level": None,
            "note": "市场驱动力序列日期不可解析，诚实降级。",
        }), message="market-drivers")
    df = df.loc[keep].reset_index(drop=True)
    dates = [str(x.date()) for x in pd.to_datetime(df["date"], errors="coerce").tolist()]

    def _values(series) -> list:
        s = pd.to_numeric(series, errors="coerce")
        return [None if pd.isna(v) else float(v) for v in s.tolist()]

    series_out = []
    for ind in INDICATORS:
        key = ind["key"]
        if key not in df.columns:
            continue
        s = pd.to_numeric(df[key], errors="coerce")
        if s.dropna().empty:
            continue
        series_out.append({
            "key": key,
            "name": ind.get("name", key),
            "dim": ind.get("dim", ""),
            "unit": ind.get("unit", ""),
            "values": _values(df[key]),
        })

    ref_out = None
    if "ref" in df.columns:
        ref_vals = _values(df["ref"])
        if any(v is not None for v in ref_vals):
            ref_out = {"key": "ref", "name": "上证(参考)", "values": ref_vals}

    temp = None
    try:
        temp = _market_temp(df)
    except Exception:  # noqa: BLE001 - 温度是辅助指标，失败不拖垮面板
        logging.getLogger(__name__).debug("market-drivers 温度计算失败（诚实降级）", exc_info=True)
    level = _temp_level(temp) if temp is not None else None

    meta = meta if isinstance(meta, dict) else {}
    data = {
        "available": True,
        "reason": None,
        "days": days,
        "dates": dates,
        "series": series_out,
        "ref": ref_out,
        "dims": list(DIMS),
        "unavailable": _flatten_unavailable(meta),
        "data_as_of": dates[-1] if dates else None,
        "temperature": round(float(temp), 1) if temp is not None else None,
        "level": {"label": level[0], "emoji": level[1], "color": level[2]} if level else None,
        "swr_stale": bool(meta.get("_swr_stale")) if meta.get("_swr_stale") is not None else None,
        "swr_age_s": meta.get("_swr_age_s"),
        "swr_note": meta.get("_swr_note") if isinstance(meta.get("_swr_note"), str) else None,
        "cache_fallback": bool(meta.get("_cache_fallback")),
        "note": "180 天原始序列按各指标首个有效值=100 归一化叠加；上证为参考线；缺失值不补 0。温度为辅助指标，样本不足时为 null。",
    }
    return ok(data=_sanitize(data), message="market-drivers")


def _strength_unavailable(days: int, reason: str) -> dict:
    """13 市场强弱统一降级载荷（模块级，避免在路由函数体内 return 裸 dict）。"""
    return {
        "available": False,
        "reason": reason,
        "days": days,
        "dates": [],
        "series": [],
        "data_as_of": None,
        "note": "市场强弱序列加载失败，未编造任何序列。",
    }


@bp.get("/market-strength")
@jwt_required
def market_strength():
    """13 市场强弱一览 · 归一化多线原始序列（2026-12-06 迁移）。

    复用 modules.market_strength.build_strength_df：三大指数 + 融资余额 +
    北向累计净买额 + 大盘主力累计净流入，统一返回原始值供前端按「区间首值=100」
    归一化叠加；信号灯 / 历史分位由前端按 v1 同口径派生（阈值 ±2）。

    契约：
      - days 缺省 180，显式非正整数或 >365 → 400（不静默截断，T-1358）。
      - 单路取数失败 → 该序列缺失；全部缺失 → available=false + reason。
      - NaN → null，绝不补 0；data_as_of 取真实最后日期。
    """
    from modules.market_strength import SERIES, build_strength_df

    days_raw = (request.args.get("days") or "").strip()
    days = 180
    if days_raw:
        try:
            d = int(days_raw)
            # T-1358：上限不再静默截断（此前 days=999 会悄悄按 365 算）。
            if d <= 0 or d > 365:
                return fail(message="days 须为 1~365 的整数（超出上限不会自动截断）",
                            code="validation_error", http_status=400)
            days = d
        except ValueError:
            return fail(message="days 非法（须为正整数）", code="validation_error", http_status=400)

    try:
        df = build_strength_df(days=days)
    except Exception as exc:  # noqa: BLE001
        return ok(data=_sanitize(_strength_unavailable(days, f"{type(exc).__name__}: {exc}")),
                  message="market-strength")

    if df is None or df.empty or "date" not in df.columns:
        return ok(data=_sanitize(_strength_unavailable(days, "无任何可用序列（网络/数据源均不可用）")),
                  message="market-strength")

    dates = [str(x)[:10] for x in df["date"].tolist()]
    series_out = []
    for meta in SERIES:
        key = meta["key"]
        if key not in df.columns:
            continue
        s = pd.to_numeric(df[key], errors="coerce")
        if s.dropna().empty:
            continue
        series_out.append({
            "key": key,
            "name": meta["name"],
            "unit": meta["unit"],
            "values": [None if pd.isna(v) else float(v) for v in s.tolist()],
        })

    if not series_out:
        return ok(data=_sanitize(_strength_unavailable(days, "数据源未返回任何指数/资金流字段")),
                  message="market-strength")

    data = {
        "available": True,
        "reason": None,
        "days": days,
        "dates": dates,
        "series": series_out,
        "data_as_of": dates[-1] if dates else None,
        "note": "原始序列由前端按区间首个有效值=100 归一化叠加；信号灯阈值 ±2（强=红/弱=绿/震荡=琥珀），缺失值断线不补 0。",
    }
    return ok(data=_sanitize(data), message="market-strength")


# 自选股均值叠加：最多取前 15 只，逐只收盘价按区间首值=100 归一化后按日求均值。
_WATCHLIST_AVG_MAX = 15


def _watchlist_avg_unavailable(reason: str, requested: int = 0, covered: int = 0,
                               missing: list | None = None) -> dict:
    return {
        "available": False,
        "reason": reason,
        "start": None,
        "end": None,
        "dates": [],
        "values": [],
        "requested": requested,
        "covered": covered,
        "missing": missing or [],
        "note": "自选股均值叠加失败，未编造任何序列。",
    }


@bp.get("/watchlist-avg")
@jwt_required
def watchlist_avg():
    """13 市场强弱 · 自选股区间归一化均值（起点=100），用于图表叠加。

    契约：
      - 只读当前用户自选股，最多前 15 只；JWT 隔离。
      - start/end 可选（YYYY-MM-DD），都缺省时按 days（默认 180，上限 365）回推。
      - 单只失败跳过并在 missing 中如实列出；全部失败 → available=false + reason。
      - 缺失日期不补 0；区间首值为 0/缺失的股票跳过，不参与均值。
    """
    from modules.fetch_parallel import fetch_many

    start = (request.args.get("start") or "").strip()
    end = (request.args.get("end") or "").strip()
    days_raw = (request.args.get("days") or "").strip()
    days = 180
    if days_raw:
        try:
            days = int(days_raw)
        except ValueError:
            return fail(message="days 非法（须为正整数）", code="validation_error", http_status=400)
        if days <= 0:
            return fail(message="days 必须为正整数", code="validation_error", http_status=400)
        # T-1361：不再静默截断 min(days,365)——超上限显式 400，避免「传 500 却按 365 算」。
        if days > 365:
            return fail(message="days 超出范围（1~365）", code="validation_error", http_status=400)
    if bool(start) != bool(end):
        return fail(message="start 与 end 须同时提供或同时缺省", code="validation_error", http_status=422)
    if start:
        try:
            s_date = pd.to_datetime(start, format="%Y-%m-%d")
            e_date = pd.to_datetime(end, format="%Y-%m-%d")
        except (TypeError, ValueError):
            return fail(message="start/end 须为 YYYY-MM-DD", code="validation_error", http_status=422)
        if s_date > e_date:
            return fail(message="start 不能晚于 end", code="validation_error", http_status=422)
        s_str, e_str = s_date.strftime("%Y-%m-%d"), e_date.strftime("%Y-%m-%d")
    else:
        e_str = pd.Timestamp.now().strftime("%Y-%m-%d")
        s_str = (pd.Timestamp.now() - pd.Timedelta(days=days)).strftime("%Y-%m-%d")

    from ..extensions import db
    from ..models import Watchlist

    rows = db.session.execute(
        db.select(Watchlist)
        .where(Watchlist.user_id == g.current_user.id)
        .order_by(Watchlist.created_at.desc())
    ).scalars().all()
    codes = [str(r.stock_code).strip().zfill(6) for r in rows if r.stock_code]
    if not codes:
        return ok(data=_watchlist_avg_unavailable("自选股为空，先在自选页添加股票再叠加"),
                  message="watchlist-avg")

    picked = codes[:_WATCHLIST_AVG_MAX]
    try:
        from ..api.market_routes import get_fetcher

        fetcher = get_fetcher()
        raw = fetch_many([
            (code, (lambda c=code: fetcher.get_daily(c, start=s_str, end=e_str)))
            for code in picked
        ])
    except Exception as exc:  # noqa: BLE001
        return ok(data=_watchlist_avg_unavailable(
            f"自选股行情获取失败：{type(exc).__name__}: {exc}", len(picked)),
            message="watchlist-avg")

    frames = []
    missing: list[str] = []
    for code in picked:
        d = (raw or {}).get(code)
        if d is None or getattr(d, "empty", True):
            missing.append(code)
            continue
        col = next((c for c in ("close", "收盘", "收盘价") if c in getattr(d, "columns", [])), None)
        if col is None or "date" not in getattr(d, "columns", []):
            missing.append(code)
            continue
        try:
            ser = pd.to_numeric(d[col], errors="coerce")
            idx = pd.to_datetime(d["date"], errors="coerce").dt.strftime("%Y-%m-%d")
            ser.index = idx
            ser = ser[~ser.index.isna()]
            ser = ser[~ser.index.duplicated(keep="last")].dropna()
            first = ser.iloc[0] if len(ser) else None
            if not first:
                missing.append(code)
                continue
            frames.append((ser / float(first) * 100.0).round(2))
        except Exception:  # noqa: BLE001
            missing.append(code)

    if not frames:
        return ok(data=_watchlist_avg_unavailable(
            "自选股行情全部不可用（网络或数据源异常），未编造均值",
            len(picked), 0, missing), message="watchlist-avg")

    merged = pd.concat(frames, axis=1).mean(axis=1, skipna=True).dropna().sort_index()
    out = {
        "available": True,
        "reason": None,
        "start": s_str,
        "end": e_str,
        "dates": [str(x) for x in merged.index.tolist()],
        "values": [round(float(v), 2) for v in merged.tolist()],
        "requested": len(picked),
        "covered": len(frames),
        "missing": missing,
        "note": "自选股收盘价各自按区间首个有效值=100 归一化后按日求均值；失败股票已跳过并列入 missing，不补 0。",
    }
    return ok(data=_sanitize(out), message="watchlist-avg")


_CUBE_TABS = ("global", "korea", "metals", "ai")


@bp.get("/market-cube")
@jwt_required
def market_cube():
    """17 市场魔方 · 分 tab 返回卡片数据（全球 / 日韩 / 有色 / AI）。

    复用 modules.market_cube 的取数与装配；每路独立降级，单源失败只影响对应卡片。
    `tab` 缺省 global；非法值 → 400。所有卡片缺失时 available=false 但仍返回区块，
    由前端如实展示「暂无数据」，不编造行情。
    """
    from modules.market_cube import build_tab, updated_at

    tab = (request.args.get("tab") or "global").strip() or "global"
    if tab not in _CUBE_TABS:
        return fail(message=f"tab 非法（可选 {', '.join(_CUBE_TABS)}）",
                    code="validation_error", http_status=400)

    try:
        sections = build_tab(tab)
    except Exception as exc:  # noqa: BLE001
        logger = logging.getLogger(__name__)
        logger.warning("[market-cube] tab=%s 装配异常: %s", tab, exc, exc_info=True)
        return ok(data=_sanitize({
            "tab": tab,
            "available": False,
            "reason": f"{type(exc).__name__}: {exc}",
            "updated_at": updated_at(),
            "sections": [],
            "note": "市场魔方数据装配失败，未编造任何行情。",
        }), message="market-cube")

    out_sections = []
    any_ok = False
    for title, cards in sections:
        clean = []
        for c in cards:
            status = c.get("status")
            if status == "ok":
                any_ok = True
            clean.append({
                "label": str(c.get("label") or ""),
                "value": str(c.get("value") or "—"),
                "delta": str(c.get("delta") or ""),
                "delta_dir": str(c.get("delta_dir") or "flat"),
                "meta": str(c.get("meta") or ""),
                "status": "ok" if status == "ok" else "unavailable",
                "tone": c.get("tone"),
            })
        out_sections.append({"title": title, "cards": clean})

    return ok(data=_sanitize({
        "tab": tab,
        "available": any_ok,
        "reason": None if any_ok else "当前 tab 所有数据源均不可用",
        "updated_at": updated_at(),
        "sections": out_sections,
        "note": "行情为页面加载时点快照；单源失败显性标注「暂无数据」，不补 0、不编造。",
    }), message="market-cube")


@bp.get("/sector-list")
@jwt_required
def sector_list():
    """32 智能选股 · 指定板块来源的可选板块名（网络失败如实空列表）。"""
    try:
        from modules.page_utils import get_fetcher

        df = get_fetcher().get_sector_list()
        if df is not None and not df.empty:
            cols = [c for c in ("name", "industry", "板块名称") if c in df.columns]
            names = df[cols[0]].dropna().astype(str).unique().tolist() if cols else []
        else:
            names = []
        return ok(data={"available": bool(names), "names": names,
                        "reason": None if names else "板块列表为空（网络不可用）"},
                  message="sector-list")
    except Exception as exc:  # noqa: BLE001
        return ok(data={"available": False, "names": [],
                        "reason": f"{type(exc).__name__}: {exc}"}, message="sector-list")


@bp.post("/screener-run")
@jwt_required
def screener_run():
    """32 智能选股 · 运行 12 策略组合（单/AND/OR/SCORE）+ 二道闸排雷。

    与 v1 同口径：股票池三选一（自选/板块/全市场前 N），策略参数只接受
    `DEFAULT_PARAMS` 已知键（扁平或 `strategy.key`），未知键忽略，避免注入。
    取数/分析失败返回 success=false + 原因；结果渲染前统一过二道闸，高危标的
    进 `gated.kicked` 并不进入结果，异常时如实降级放行（`gated.error`）。
    """
    from modules.stock_screener import ALL_STRATEGIES, DEFAULT_PARAMS, StockScreener

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return fail(message="body 必须是 JSON 对象", code="validation_error", http_status=422)

    source = body.get("source")
    if source not in ("watchlist", "sector", "market"):
        return fail(message="source 必须为 watchlist|sector|market",
                    code="validation_error", http_status=422)

    strategies = body.get("strategies")
    if not isinstance(strategies, list) or not strategies:
        return fail(message="strategies 必须是非空数组",
                    code="validation_error", http_status=422)
    if any(not isinstance(s, str) or s not in ALL_STRATEGIES for s in strategies):
        return fail(message="strategies 含未知策略 key",
                    code="validation_error", http_status=422)
    strategies = list(dict.fromkeys(strategies))

    mode = body.get("mode", "and")
    if mode not in ("and", "or", "score"):
        return fail(message="mode 必须为 and|or|score",
                    code="validation_error", http_status=422)

    def _int_in(name: str, default: int, lo: int, hi: int) -> int | None:
        raw = body.get(name, default)
        try:
            v = int(raw)
        except (TypeError, ValueError):
            # ui_audit_exempt: 非法整数按「未提供/非法」返回 None，由调用方转 422
            return None
        return max(lo, min(hi, v))

    top_n = _int_in("top_n", 50, 0, 500)
    workers = _int_in("workers", 4, 1, 8)
    if top_n is None or workers is None:
        return fail(message="top_n/workers 必须为整数", code="validation_error", http_status=422)

    raw_params = body.get("params") or {}
    if not isinstance(raw_params, dict):
        return fail(message="params 必须是对象", code="validation_error", http_status=422)
    allowed = set()
    for name in strategies:
        for k in DEFAULT_PARAMS.get(name, {}):
            allowed.add(k)
            allowed.add(f"{name}.{k}")
    params = {
        k: v for k, v in raw_params.items()
        if k in allowed and isinstance(v, (int, float)) and not isinstance(v, bool)
    }

    watchlist = None
    sector = None
    limit = 250
    if source == "watchlist":
        from ..extensions import db
        from ..models import Watchlist

        rows = db.session.execute(
            db.select(Watchlist)
            .where(Watchlist.user_id == g.current_user.id)
            .order_by(Watchlist.created_at.desc())
        ).scalars().all()
        watchlist = [str(r.stock_code).strip().zfill(6) for r in rows if r.stock_code]
        if not watchlist:
            return ok(data={"success": False, "count": 0, "results": [],
                            "message": "自选股为空，请先添加自选或切换其它来源",
                            "metadata": {}, "gated": None}, message="screener-run")
    elif source == "sector":
        sector = str(body.get("sector") or "").strip()
        if not sector or len(sector) > 50:
            return fail(message="sector 必须为 1~50 字符的板块名",
                        code="validation_error", http_status=422)
    else:
        limit = _int_in("limit", 250, 20, 1500)
        if limit is None:
            return fail(message="limit 必须为整数", code="validation_error", http_status=422)

    try:
        result = StockScreener().run(
            strategy_names=strategies, mode=mode, params=params, top_n=top_n,
            limit=limit, sector=sector, watchlist=watchlist, workers=workers,
        )
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).warning("[screener-run] 选股失败: %s", exc, exc_info=True)
        return ok(data={"success": False, "count": 0, "results": [],
                        "message": f"选股失败：{type(exc).__name__}: {exc}",
                        "metadata": {}, "gated": None}, message="screener-run")

    results = result.get("results") or []
    gated = None
    try:
        from modules.risk_gate import scan_and_gate

        _gated_rows, gsum = scan_and_gate(
            [{"code": r.get("code", ""), "name": r.get("name", "")} for r in results],
            top_k=len(results) or 1,
        )
        kicked = gsum.get("kicked", []) or []
        kicked_codes = {str(k.get("code")) for k in kicked}
        results = [r for r in results if str(r.get("code", "")) not in kicked_codes]
        gated = {"kicked": kicked, "summary": gsum}
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).warning("[screener-run] 二道闸异常，降级放行: %s", exc)
        gated = {"error": f"{type(exc).__name__}: {exc}"}

    data = dict(result)
    data["results"] = results
    data["count"] = len(results)
    data["gated"] = gated
    meta = dict(data.get("metadata") or {})
    from modules.stock_screener import STRATEGY_NAMES_CN

    meta["strategy_labels"] = dict(STRATEGY_NAMES_CN)
    data["metadata"] = meta
    return ok(data=_sanitize(data), message="screener-run")


@bp.get("/decision-qa")
@jwt_required
def decision_qa_answer():
    """99 决策问答 · 本地引擎（modules.decision_qa），只引用归档数据并附溯源。"""
    q = (request.args.get("q") or "").strip()
    if not q or len(q) > 500:
        return fail(message="q 必须为 1~500 字符的问题",
                    code="validation_error", http_status=422)
    try:
        from modules import decision_qa as qa

        result = qa.answer(q)
    except Exception as exc:  # noqa: BLE001
        return ok(data={"status": "unavailable",
                        "reason": f"决策问答引擎异常：{type(exc).__name__}: {exc}"},
                  message="decision-qa")
    return ok(data=_sanitize(result), message="decision-qa")


@bp.get("/etf-screener")
@jwt_required
def etf_screener():
    """33 ETF 筛选器 · akshare 实时 ETF 行情（2026-12-06 迁移）。

    复用 v1 的 `akshare.fund_etf_spot_em()` 数据源，返回代码/名称/最新价/
    涨跌幅/成交额(亿元)/换手率，供前端按关键字、涨跌幅、成交额筛选与排序。

    诚实红线：与 v1 不同，**不再降级到内置合成样本**——取不到就
    available=false + reason 原文透出，不拿假行情冒充实时。
    缺失字段为 null，前端显「—」，绝不补 0。
    """
    try:
        import akshare as ak

        df = ak.fund_etf_spot_em()
    except Exception as exc:  # noqa: BLE001
        return ok(data=_sanitize({
            "available": False,
            "reason": f"{type(exc).__name__}: {exc}",
            "source": None,
            "fetched_at": None,
            "count": 0,
            "rows": [],
            "note": "ETF 实时行情取数失败，未使用任何合成/示例数据。",
        }), message="etf-screener")

    if df is None or len(df) == 0:
        return ok(data=_sanitize({
            "available": False,
            "reason": "akshare 返回空 ETF 行情",
            "source": None,
            "fetched_at": None,
            "count": 0,
            "rows": [],
            "note": "ETF 实时行情为空，未使用任何合成/示例数据。",
        }), message="etf-screener")

    def _pick(col: str) -> pd.Series:
        if col not in df.columns:
            return pd.Series([None] * len(df))
        return pd.to_numeric(df[col], errors="coerce")

    code = df["代码"] if "代码" in df.columns else pd.Series([None] * len(df))
    name = df["名称"] if "名称" in df.columns else pd.Series([None] * len(df))
    price = _pick("最新价")
    change_pct = _pick("涨跌幅")
    amount = _pick("成交额")
    turnover = _pick("换手率")

    def _num(v, scale: float = 1.0):
        if v is None or pd.isna(v):
            return None
        try:
            return float(v) / scale
        except (TypeError, ValueError):
            # ui_audit_exempt: 单格数值清洗失败按缺失（None）处理，不补 0
            logging.getLogger(__name__).debug("ETF 行情数值转换失败: %r", v)
            return None

    rows = []
    for i in range(len(df)):
        c = code.iloc[i]
        n = name.iloc[i]
        if c is None or pd.isna(c) or not str(c).strip():
            continue
        rows.append({
            "code": str(c).strip(),
            "name": "" if n is None or pd.isna(n) else str(n).strip(),
            "price": _num(price.iloc[i]),
            "change_pct": _num(change_pct.iloc[i]),
            "amount_yi": _num(amount.iloc[i], scale=1e8),
            "turnover_rate": _num(turnover.iloc[i]),
        })

    data = {
        "available": bool(rows),
        "reason": None if rows else "行情行缺少代码字段，无法展示",
        "source": "akshare fund_etf_spot_em",
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "count": len(rows),
        "rows": rows,
        "note": "实时 ETF 行情快照；成交额已换算为亿元。akshare 实时接口不含基金类型字段，本页不做类型分类（不臆造）。缺失字段显「—」，不补 0。",
    }
    return ok(data=_sanitize(data), message="etf-screener")


# ───────── AI 分析规则库（83 页迁移：列表 / 预览 / 新增 / 启停 / 删除 / 恢复）─────────
# 对 modules.ai_skills 的薄封装：规则由人维护，接口绝不替模型静默改写规则内容。
# 存储路径固定（data/ai_skills.json），无用户注入路径；写操作沿用模块既有落盘逻辑。
_SKILL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _skill_payload(s: dict) -> dict:
    """把规则字典收敛为前端稳定结构；缺失字段如实给空值，不臆造内置标记。"""
    return {
        "id": str(s.get("id") or ""),
        "name": str(s.get("name") or ""),
        "desc": str(s.get("desc") or ""),
        "instruction": str(s.get("instruction") or ""),
        "scopes": [str(x) for x in (s.get("scopes") or [])],
        "enabled": bool(s.get("enabled")),
        "builtin": bool(s.get("builtin")),
    }


def _voice_username() -> str:
    """当前 JWT 用户名（voice_event 内部会做文件名白名单清洗）。"""
    cu = getattr(g, "current_user", None)
    return str(getattr(cu, "username", "") or "")


@bp.get("/voice-events")
@jwt_required
def list_voice_events():
    """87 语音事件 · 当前用户历史存档（只读，新的在前）。"""
    from modules import voice_event as ve

    raw = (request.args.get("limit") or "").strip()
    limit = 20
    if raw:
        try:
            limit = int(raw)
        except ValueError:
            return fail(message="limit 非法（须为正整数）", code="validation_error", http_status=400)
        if limit <= 0:
            return fail(message="limit 必须为正整数", code="validation_error", http_status=400)
        limit = min(limit, 200)
    items = ve.load_voice_events(limit, username=_voice_username())
    return ok(data=_sanitize({"items": items, "count": len(items)}), message="voice-events")


@bp.post("/voice-events")
@jwt_required
def create_voice_event():
    """87 语音事件 · 上传音频 → ASR 转写 → 规则标注 → 落盘（转写失败绝不落盘）。"""
    from modules import voice_event as ve

    f = request.files.get("file")
    if f is None:
        return fail(message="缺少音频文件（multipart 字段名 file）",
                    code="validation_error", http_status=422)
    raw = f.read(10 * 1024 * 1024 + 1)
    if len(raw) > 10 * 1024 * 1024:
        return fail(message="音频文件过大（上限 10MB）", code="validation_error", http_status=422)

    res = ve.transcribe_audio_result(raw, filename=f.filename or "audio.webm")
    if not res.get("ok"):
        return ok(data={
            "ok": False,
            "status": res.get("status"),
            "message": res.get("message"),
            "saved": False,
            "text": None,
            "card": None,
            "entry": None,
        }, message="voice-event")

    card = ve.build_voice_event_card(res["text"])
    hard = (card.get("factors") or {}).get("hard_logic") or {}
    urgency = card.get("urgency") or {}
    sentiment = card.get("sentiment") or {}
    entry = {
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "text": card["text"],
        "event": str(hard.get("hard_logic") or hard.get("reason") or ""),
        "urgency": str(urgency.get("label") or ""),
        "sentiment": str(sentiment.get("label") or ""),
        "sentiment_lean": str(sentiment.get("lean") or ""),
    }
    saved = ve.save_voice_event(entry, username=_voice_username())
    return ok(data=_sanitize({
        "ok": True,
        "status": "ok",
        "message": res.get("message") or "转写成功",
        "saved": bool(saved),
        "text": card["text"],
        "card": card,
        "entry": entry,
    }), message="voice-event")


@bp.delete("/voice-events")
@jwt_required
def clear_voice_events():
    """87 语音事件 · 清空当前用户历史（返回真实清除条数；失败如实 500）。"""
    from modules import voice_event as ve

    n = ve.clear_voice_events(username=_voice_username())
    if n < 0:
        return fail(message="清空失败（文件权限或读写异常），未删除任何数据",
                    code="io_error", http_status=500)
    return ok(data={"cleared": n}, message="voice-events cleared")


@bp.post("/voice-events/to-events")
@jwt_required
def voice_event_to_events():
    """87 语音事件 · 把已标注事件写入事件追踪主表（data/events.csv）。"""
    from modules import voice_event as ve

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return fail(message="body 必须是 JSON 对象", code="validation_error", http_status=422)
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        return fail(message="text 必须是非空字符串", code="validation_error", http_status=422)
    ticker = str(body.get("ticker") or "").strip()
    if ticker and not re.fullmatch(r"\d{6}", ticker):
        return fail(message="ticker 必须为 6 位数字或留空",
                    code="validation_error", http_status=422)

    entry = {
        "ts": body.get("ts"),
        "text": text.strip(),
        "ticker": ticker,
        "sentiment_lean": body.get("sentiment_lean"),
    }
    result = ve.save_voice_event_to_db(entry)
    return ok(data=result, message="voice-event to events")


@bp.get("/quantagent-flow")
@jwt_required
def quantagent_flow():
    """25 QuantAgent 投研 · 多智能体阶段元信息（只读，供 v2 进度面板渲染）。

    直接复用 modules.quantagent.progress.AGENT_FLOW / DEBATE_STAGES，避免前端
    另抄一份阶段名导致漂移。无网络、无副作用。
    """
    from modules.quantagent.progress import AGENT_FLOW, DEBATE_STAGES

    return ok(data=_sanitize({
        "agents": [
            {"key": k, "icon": icon, "name": name, "cls": cls}
            for k, icon, name, cls in AGENT_FLOW
        ],
        "debate": [
            {"key": k, "icon": icon, "name": name}
            for k, icon, name in DEBATE_STAGES
        ],
    }), message="quantagent-flow")


@bp.get("/skills")
@jwt_required
def list_skills():
    """GET /api/v2/read/skills —— 规则库全量 + 场景清单（只读）。"""
    from modules import ai_skills as sk

    skills = [_skill_payload(s) for s in sk.load_skills()]
    return ok(data=_sanitize({
        "scopes": [{"key": k, "label": v} for k, v in sk.SCOPES],
        "skills": skills,
        "count": len(skills),
    }), message="skills")


@bp.get("/skills-preview")
@jwt_required
def preview_skills():
    """GET /api/v2/read/skills-preview?scope=review —— 某场景实际注入的规则片段。

    直接复用 modules.ai_skills.compose_prompt，避免前端另抄一套拼接口径。
    无命中规则时 prompt 为空串（如实表示「没有额外口径约束」）。
    """
    from modules import ai_skills as sk

    scope = (request.args.get("scope") or "").strip()
    if scope not in sk.SCOPE_KEYS:
        return fail(
            message=f"scope 非法（可选 {', '.join(sk.SCOPE_KEYS)}）",
            code="validation_error", http_status=422,
        )
    hits = sk.active_skills(scope)
    return ok(data=_sanitize({
        "scope": scope,
        "count": len(hits),
        "prompt": sk.compose_prompt(scope),
    }), message="skills-preview")


@bp.post("/skills")
@jwt_required
def create_skill():
    """POST /api/v2/read/skills —— 新增一条规则（人维护，不由模型自动生成）。"""
    from modules import ai_skills as sk

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return fail(message="body 必须是 JSON 对象", code="validation_error", http_status=422)

    name = body.get("name")
    instruction = body.get("instruction")
    desc = body.get("desc", "")
    scopes = body.get("scopes")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        return fail(message="name 必须是 1~100 字符的非空字符串",
                    code="validation_error", http_status=422)
    if not isinstance(instruction, str) or not instruction.strip() or len(instruction) > 5000:
        return fail(message="instruction 必须是 1~5000 字符的非空字符串",
                    code="validation_error", http_status=422)
    if not isinstance(desc, str) or len(desc) > 200:
        return fail(message="desc 必须是不超过 200 字符的字符串",
                    code="validation_error", http_status=422)
    if not isinstance(scopes, list) or not scopes:
        return fail(message="scopes 必须是非空数组", code="validation_error", http_status=422)
    if any(not isinstance(s, str) or s not in sk.SCOPE_KEYS for s in scopes):
        return fail(message="scopes 含非法场景 key", code="validation_error", http_status=422)

    skills = sk.upsert_skill({
        "name": name.strip(),
        "desc": desc.strip(),
        "instruction": instruction.strip(),
        "scopes": list(dict.fromkeys(scopes)),
        "enabled": True,
    })
    return ok(data=_sanitize({"skills": [_skill_payload(s) for s in skills]}),
              message="skill created")


@bp.put("/skills/<sid>")
@jwt_required
def update_skill(sid: str):
    """PUT /api/v2/read/skills/<id> —— 仅允许切换启停（与 v1 页一致）。

    规则内容属于「人维护的口径」，不提供在线改写入口，避免误操作或模型代写。
    """
    from modules import ai_skills as sk

    if not _SKILL_ID_RE.fullmatch(sid or ""):
        return fail(message="非法规则 id", code="validation_error", http_status=422)
    body = request.get_json(silent=True)
    enabled = body.get("enabled") if isinstance(body, dict) else None
    if not isinstance(enabled, bool):
        return fail(message="enabled 必须是布尔值", code="validation_error", http_status=422)

    skills = sk.load_skills()
    target = next((s for s in skills if str(s.get("id")) == sid), None)
    if target is None:
        return fail(message="规则不存在", code="not_found", http_status=404)
    updated = dict(target)
    updated["enabled"] = enabled
    skills = sk.upsert_skill(updated)
    return ok(data=_sanitize({"skills": [_skill_payload(s) for s in skills]}),
              message="skill updated")


@bp.delete("/skills/<sid>")
@jwt_required
def remove_skill(sid: str):
    """DELETE /api/v2/read/skills/<id> —— 删除规则（前端需二次确认）。"""
    from modules import ai_skills as sk

    if not _SKILL_ID_RE.fullmatch(sid or ""):
        return fail(message="非法规则 id", code="validation_error", http_status=422)
    skills = sk.load_skills()
    if not any(str(s.get("id")) == sid for s in skills):
        return fail(message="规则不存在", code="not_found", http_status=404)
    skills = sk.delete_skill(sid)
    return ok(data=_sanitize({"skills": [_skill_payload(s) for s in skills]}),
              message="skill deleted")


@bp.post("/skills-reset")
@jwt_required
def reset_skills():
    """POST /api/v2/read/skills-reset —— 恢复内置默认规则（会清掉自定义规则）。"""
    from modules import ai_skills as sk

    skills = sk.reset_to_defaults()
    return ok(data=_sanitize({"skills": [_skill_payload(s) for s in skills]}),
              message="skills reset")


# ───────────────────────── W3 后续簇（5 个真实本地数据源）─────────────────────────
# 与白名单同款固定绝对路径、无用户注入，安全等价。字段名经 2026-11-07 真扫确认，
# 绝不臆造；所有响应统一递归清洗 NaN/Inf（浏览器 JSON.parse 拒收裸 NaN）。
_FILE_WHITELIST["event_pool"] = _DATA_DIR / "event_pool_brief.json"
_FILE_WHITELIST["prediction_log"] = _DATA_DIR / "prediction_log.json"
_FILE_WHITELIST["p1_sync_status"] = _DATA_DIR / "p1_sync_status.json"
_FILE_WHITELIST["backtest_runs"] = _DATA_DIR / "backtest_runs.json"
_FILE_WHITELIST["data_refresh_state"] = _DATA_DIR / "data_refresh_state.json"


def _strip_sensitive(obj, banned_keys=None):
    """递归剔除敏感 key，防本机绝对路径随响应泄露。

    p1_sync_status.json 含多类部署环境绝对路径：target_dir（同步目标目录）、
    health.signal_dir（信号目录）、health.status_file（状态文件）——三者都泄露
    'E:\\\\...\\\\data\\\\...' 本机部署路径，均不应出现在浏览器可见的 API 响应里。
    默认一并剔除；嵌套在 dict / list 内的同名 key 也递归清除。该函数只删 key，
    不改写任何值。
    """
    banned = banned_keys or {"target_dir", "signal_dir", "status_file"}
    if isinstance(obj, dict):
        return {k: _strip_sensitive(v, banned) for k, v in obj.items() if k not in banned}
    if isinstance(obj, (list, tuple)):
        return [_strip_sensitive(v, banned) for v in obj]
    return obj


def _serve_json_sanitized(key: str, label: str, strip_sensitive: bool = False):
    """读固定白名单 JSON → 可选递归脱敏 → 清洗 NaN/Inf → 统一信封。"""
    status, data = _read_json(_FILE_WHITELIST[key])
    if status == "ok":
        if strip_sensitive:
            data = _strip_sensitive(data)
        return ok(data=_sanitize(data), message=label)
    if status == "error":
        return fail(message=f"{label} 解析失败", code="invalid_data", http_status=200)
    return _not_found(label)


@bp.get("/event-pool")
@jwt_required
def event_pool():
    """事件因子池（data/event_pool_brief.json）—— W3 事件因子页。

    结构 {date, model, source, note, count, pool[{rank,symbol,score,raw_rank,
    raw_pred,signal,source}]}。note 是「统计意义上的超额收益概率排序，非买卖指令」，
    端点原样透出，前端必须原样展示，不得包装成荐股。
    """
    return _serve_json_sanitized("event_pool", "event_pool_brief.json")


_EVENT_COMPARE_NOTE = (
    "事件信号池为 P1 EV 离线快照（含 symbol/极性/强度，无历史事件日期、无逐股后续涨跌）；"
    "本页只做「信号极性 × 当日市场广度」截面对照（共振/背离/逆向），不做事件→股价因果回测。"
)


@bp.get("/event-compare")
@jwt_required
def event_compare():
    """事件信号 × 市场广度对照（60 页 v2 补全）。

    复用 modules.event_compare 的 load_event_pool / current_breadth /
    signal_breadth_compare / build_compare_rows，外加 breadth_divergence.breadth_trend
    作为红盘率趋势背景。取数失败如实 available=false + reason，不编造信号或广度。
    """
    from modules import event_compare as ec

    try:
        pool = ec.load_event_pool()
        breadth = ec.current_breadth()
        cmp = ec.signal_breadth_compare(pool_result=pool, breadth=breadth)
        rows = ec.build_compare_rows(pool_result=pool, breadth=breadth)
    except Exception as exc:  # noqa: BLE001 - 对照整体失败：如实降级，不 500
        logging.getLogger(__name__).warning("[event-compare] 取数失败: %s", exc)
        data = {
            "available": False,
            "reason": f"事件对照取数失败：{type(exc).__name__}: {exc}"[:180],
            "compare": None,
            "rows": [],
            "trend": {"available": False, "dates": [], "red_ratio": [], "note": "未取数"},
            "note": _EVENT_COMPARE_NOTE,
        }
        return ok(data=_sanitize(data), message="event-compare")

    try:
        from modules import breadth_divergence as bd

        tr = bd.breadth_trend(window_days=250)
    except Exception as exc:  # noqa: BLE001 - 趋势失败不影响对照结论
        logging.getLogger(__name__).warning("[event-compare] 红盘率趋势失败: %s", exc)
        tr = {"available": False, "dates": [], "red_ratio": [],
              "note": f"红盘率趋势暂不可用：{type(exc).__name__}"}

    data = {
        "available": bool(cmp.get("pool_available") or cmp.get("breadth_available")),
        "reason": None,
        "compare": cmp,
        "rows": rows,
        "trend": {
            "available": bool(tr.get("available")),
            "dates": tr.get("dates") or [],
            "red_ratio": tr.get("red_ratio") or [],
            "note": tr.get("note") or "",
        },
        "note": _EVENT_COMPARE_NOTE,
    }
    return ok(data=_sanitize(data), message="event-compare")


@bp.get("/announcements")
@jwt_required
def announcements():
    """60 页公告速览（东方财富公告大全，经 akshare）。

    GET ...?date=YYYY-MM-DD&type=重大事项&limit=50
      - date 缺省 = 服务器北京时间当天；支持 YYYY-MM-DD / YYYYMMDD；非法 → 400。
      - type 缺省「重大事项」，须在 NOTICE_TYPES 白名单；非法 → 400。
      - limit 缺省 50，范围 1~200；只截断 rows，total 保留全量。
      - 公告源失败 → 200 + available=false + reason/note，不编造公告；
        当日无公告 → available=true + total=0（空是真数据，不是错误）。
    """
    from modules.event_announcements import NOTICE_TYPES, fetch_notice_events

    date_raw = (request.args.get("date") or "").strip()
    if date_raw:
        m = re.fullmatch(r"(\d{4})-?(\d{2})-?(\d{2})", date_raw)
        if not m:
            return fail(message="date 非法（须为 YYYY-MM-DD 或 YYYYMMDD）",
                        code="validation_error", http_status=400)
        date_ymd = f"{m.group(1)}{m.group(2)}{m.group(3)}"
        try:
            datetime.strptime(date_ymd, "%Y%m%d")
        except ValueError:
            return fail(message="date 不是有效日期", code="validation_error", http_status=400)
        date_disp = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    else:
        from modules.time_utils import now_cst_naive
        d = now_cst_naive().date()
        date_ymd = d.strftime("%Y%m%d")
        date_disp = d.isoformat()

    symbol = (request.args.get("type") or "重大事项").strip()
    if symbol not in NOTICE_TYPES:
        return fail(message=f"type 非法（仅支持 {'/'.join(NOTICE_TYPES)}）",
                    code="validation_error", http_status=400)

    limit_raw = (request.args.get("limit") or "").strip()
    limit = 50
    if limit_raw:
        try:
            limit = int(limit_raw)
        except ValueError:
            return fail(message="limit 非法（须为整数）", code="validation_error", http_status=400)
        if limit < 1 or limit > 200:
            return fail(message="limit 超出范围（1~200）", code="validation_error", http_status=400)

    try:
        res = fetch_notice_events(date_ymd, symbol)
    except Exception as exc:  # noqa: BLE001 - 公告源异常诚实降级，不 500
        return ok(data=_sanitize({
            "available": False,
            "reason": f"公告源不可用（{type(exc).__name__}），不编造数据"[:180],
            "date": date_disp, "symbol": symbol, "total": 0, "by_type": {},
            "rows": [], "shown": 0, "types": list(NOTICE_TYPES),
            "note": "公告速览取数失败；不编造公告。",
        }), message="announcements")

    res = res if isinstance(res, dict) else {}
    rows = res.get("rows") if isinstance(res.get("rows"), list) else []
    total = res.get("total")
    total = int(total) if isinstance(total, (int, float)) else len(rows)
    available = bool(res.get("available"))
    note = res.get("note") if isinstance(res.get("note"), str) else ""
    data = {
        "available": available,
        "reason": None if available else (note or "公告源不可用，不编造数据"),
        "date": date_disp,
        "symbol": symbol,
        "total": total,
        "by_type": res.get("by_type") if isinstance(res.get("by_type"), dict) else {},
        "rows": rows[:limit],
        "shown": min(len(rows), limit),
        "types": list(NOTICE_TYPES),
        "note": note or "公告为东方财富原始披露流，类型分布是真实统计，非预测信号。",
    }
    return ok(data=_sanitize(data), message="announcements")


@bp.get("/prediction-log")
@jwt_required
def prediction_log():
    """决策预测校准日志（data/prediction_log.json）—— W3 预测校准页。

    真实文件为 32 行逐日数组；hit / realized 可为 null（尚未兑现），
    端点原样保留 null，不补 0 / false。顶层非 list 时归一为 []（同 breadth_history）。
    """
    status, data = _read_json(_FILE_WHITELIST["prediction_log"])
    if status == "ok":
        if not isinstance(data, list):
            data = data.get("data", []) if isinstance(data, dict) else []
        return ok(data=_sanitize(data), message="prediction-log")
    if status == "error":
        return fail(message="prediction_log.json 解析失败", code="invalid_data", http_status=200)
    return _not_found("prediction_log.json")


@bp.get("/p1-sync-status")
@jwt_required
def p1_sync_status():
    """P1 信号同步状态（data/p1_sync_status.json）—— W3 运维页。

    ⚠️ 原始文件含 target_dir 绝对路径，响应经 _strip_sensitive 递归剔除，
    包括嵌套在 health.rows[] 等容器内的同名 key，防部署路径泄露。
    """
    return _serve_json_sanitized("p1_sync_status", "p1_sync_status.json", strip_sensitive=True)


@bp.get("/backtest-runs")
@jwt_required
def backtest_runs():
    """回测运行记录（data/backtest_runs.json）—— W3 运维页。

    结构 {runs:[{run_id, created_at, status, params, summary}]}。
    ⚠️ total_return_pct / sharpe_ratio 可为负，端点原样透出，不取绝对值、不做平滑。
    """
    return _serve_json_sanitized("backtest_runs", "backtest_runs.json")


@bp.get("/data-refresh-state")
@jwt_required
def data_refresh_state():
    """数据刷新状态（data/data_refresh_state.json）—— W3 运维页。

    结构 {attempts_today, last_run_date, last_result, finished_at,
    last_csv_date, detail}；detail 为刷新脚本原始输出，原样透出不美化。
    """
    return _serve_json_sanitized("data_refresh_state", "data_refresh_state.json")


# ───────────────────────── 六维量化评分（W4-A，逐维独立取数/独立降级）─────────────────────────
# 契约：GET /api/v2/read/six-dim?code=600519（@jwt_required）
# 评分纯逻辑 modules.six_dim.compute_dims：六维等权、缺维为 None 且不参与 overall 平均。
# 三个取数源彼此独立、各自 try/except 降级；任一源失败只让对应维为 None，
# 绝不补 0 / 编造 / 用 now() 当权威数据日兜底。
_DIM_ORDER = ("technical", "capital", "value", "growth", "fundamental", "cycle")
_SIX_DIM_NOTE = "逐维独立取数、独立降级；缺失维为 null 且不参与 overall 平均"
# compute_dims 的 fetch_spot 期望中文键：换手率/量比/市盈率-动态/市净率
# （six_dim.py:195-204 写死，禁止臆造；akshare 快照按其列名原样透出）


def _six_dim_hist(code: str):
    """历史日线（近 ~400 自然日）：get_fetcher().get_kline(code, start, None, 'daily', 'qfq')。

    失败/空 -> None（技术/周期维缺失）。已核实：get_kline(period='daily') 实际走
    get_daily()，返回的是英文列 date/close/...（fetcher_kline.py:334-338），而
    compute_dims 要求 fetch_hist 含中文「收盘」列（six_dim.py:166）——故在此把
    close 适配为「收盘」（仅列名映射，不改数值、不补 0）。start 仅用于框定查询
    窗口，不是权威数据日；data 的 date 必须来自 K 线最后一根。
    """
    try:
        from ..api.market_routes import get_fetcher
        start = (datetime.now() - timedelta(days=400)).strftime("%Y-%m-%d")
        df = get_fetcher().get_kline(code, start, None, "daily", "qfq")
    except Exception:  # noqa: BLE001 - 取数失败仅让技术/周期维缺失，不 500
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    if df is None or len(df) == 0:
        return None
    if "收盘" not in df.columns and "close" in df.columns:
        df = df.rename(columns={"close": "收盘"})
    return df


_QQ_SPOT_TTL = 60.0
_qq_spot_cache: dict = {"key": None, "data": None, "ts": 0.0}


def _qq_spot_single(code: str) -> dict:
    """腾讯行情单票快照（2026-11-22 修复资金/价值维缺失的换源实现）。

    真机取证：ak.stock_zh_a_spot_em()（东财 push2 clist 全市场列表）在本环境
    被代理拦截 ProxyError（与 fund-flow market 块同源），capital/value 维恒缺。
    腾讯 qt.gtimg.cn 单票轻量可靠（spot_rank T-178 应急层同源先例），字段索引
    已实测对齐贵州茅台：f[1]名称 f[38]换手率 f[52]市盈率-动态 f[46]市净率 f[49]量比。
    返回中文键 dict（与 compute_dims 期望列名一致）；60s 进程级缓存防频打。
    失败 -> {}（上层回退 spot_em / 维度诚实缺失）。
    """
    now = time.time()
    if _qq_spot_cache["key"] == code and now - _qq_spot_cache["ts"] < _QQ_SPOT_TTL:
        return _qq_spot_cache["data"] or {}
    try:
        import requests

        from modules.spot_rank import _qq_headers, _qq_prefix
        url = "https://qt.gtimg.cn/q=" + _qq_prefix(code)
        resp = requests.get(url, headers=_qq_headers(), timeout=6)
        resp.raise_for_status()
        text = resp.content.decode("gbk", errors="replace")
        body = text.split('="', 1)[1].rstrip('";').rstrip('"')
        f = body.split("~")
        if len(f) < 55 or not f[2]:
            return {}
        data = {
            "名称": f[1] or None,
            "换手率": _six_dim_num(f[38]),
            "量比": _six_dim_num(f[49]),
            "市盈率-动态": _six_dim_num(f[52]),
            "市净率": _six_dim_num(f[46]),
        }
        _qq_spot_cache.update({"key": code, "data": data, "ts": now})
        return data
    except Exception:  # noqa: BLE001 - 腾讯源失败回退 spot_em，维度诚实缺失不 500
        # ui_audit_exempt: 已知静默降级 — 腾讯快照失败返回空 dict，上层按缺失处理，不伪造结果
        return {}


def _six_dim_spot(code: str):
    """实时快照行（供资金/价值/名称）：腾讯单票主源 + ak.stock_zh_a_spot_em() 回退。

    2026-11-22 换源取证（原版只走 spot_em）：东财 push2 clist 全市场列表在本环境
    被代理拦截 -> capital/value 维恒缺、名称也拿不到。现主源腾讯 qt.gtimg.cn 单票
    （换手率/量比/动态市盈率/市净率/名称，字段已实测对齐），失败回退 spot_em
    （按「代码」筛行整行透出，与 pages/72 口径一致）。任一源全失败 -> {}，
    capital/value 维如实 None，绝不补 0。
    """
    qq = _qq_spot_single(code)
    if qq.get("换手率") is not None or qq.get("市盈率-动态") is not None:
        return qq
    try:
        import akshare as ak
        df = ak.stock_zh_a_spot_em()
        if df is None or df.empty or "代码" not in df.columns:
            return {}
        row = df[df["代码"].astype(str) == str(code)]
        return row.iloc[0].to_dict() if len(row) else {}
    except Exception:  # noqa: BLE001 - akshare 挂掉仅让资金/价值维缺失，不 500
        # ui_audit_exempt: 已知静默降级 — 回退源也失败返回空 dict，上层按缺失处理，不伪造结果
        return {}


def _six_dim_fin(code: str):
    """东财财务摘要（akshare stock_financial_abstract）：异常 -> None。"""
    try:
        import akshare as ak
        return ak.stock_financial_abstract(symbol=code)
    except Exception:  # noqa: BLE001 - 财务源失败仅让成长/基本面维缺失，不 500
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None


def _six_dim_date(df):
    """K 线最后一根的权威日期（列名兼容「日期」/date，取 str(...)[:10]）。

    取不到一律 None——绝不用 datetime.now() 兜底（红线：权威数据日必须来自数据）。
    """
    if df is None or len(df) == 0:
        return None
    for col in ("日期", "date"):
        if col in df.columns:
            try:
                s = str(df[col].iloc[-1])[:10]
                return s or None
            except Exception:  # noqa: BLE001
                # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
                return None
    return None


def _six_dim_num(v):
    """raw 数值字段规范化为 float|None；NaN/Inf/非数值/None 一律 None（绝不补 0）。"""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    return None if (math.isnan(f) or math.isinf(f)) else f


@bp.get("/six-dim")
@jwt_required
def six_dim():
    """六维量化评分（技术/资金/价值/成长/基本面/周期），逐维独立取数、独立降级。

    GET /api/v2/read/six-dim?code=600519。缺失维为 null 且不参与 overall 平均；
    date 为 K 线最后一根的权威日期，取不到则 null。全响应过 _sanitize() 清洗 NaN/Inf。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)

    # 三源一次并行：整批硬边界 = CALL_TIMEOUT_CAP（默认 12s，REQ_TIMEOUT 10<12），
    # 避免 hist→spot→fin 串行超时累加（最坏由几十秒收敛到 ~12s）。fetch_many 返回
    # dict{key: 值}，超时/异常项预填 None（不缺键）；各 _six_dim_* 内部另有 try/except，
    # 双层兜底。超时/未完成源一律按 None / {} 降级，绝不 500 / 补 0。
    try:
        from modules.fetch_parallel import fetch_many  # lazy：不增加模块级导入耦合
        res = fetch_many([
            ("hist", lambda: _six_dim_hist(code)),
            ("spot", lambda: _six_dim_spot(code)),
            ("fin", lambda: _six_dim_fin(code)),
        ])
    except Exception:  # noqa: BLE001 - 并发行本身异常：三源全体降级（诚实返回 null）
        res = {}
    hist = res.get("hist")
    spot = res.get("spot") or {}
    fin = res.get("fin")
    date = _six_dim_date(hist)

    from modules.six_dim import compute_dims  # 纯逻辑，lazy 以隔离新增依赖
    result, raw = compute_dims(
        code,
        lambda _c: hist,
        lambda _c: spot,
        lambda _c: fin,
        state_fn=None,  # 保守传 None：不臆造市场状态机函数名，周期维允许如实缺失
    )

    dims = result["dims"]
    missing = [k for k in _DIM_ORDER if dims.get(k) is None]
    # 名称（2026-11-22 老板需求：个股页补股票名称展示）：数据源自带（腾讯 f[1] /
    # spot_em「名称」列），取不到为 None——绝不按代码编造。
    name = None
    if isinstance(spot, dict):
        raw_name = spot.get("名称") or spot.get("name")
        if isinstance(raw_name, str) and raw_name.strip():
            name = raw_name.strip()
    data = {
        "code": code,
        "name": name,
        "dims": dims,
        "overall": result["overall"],
        "coverage": 6 - len(missing),
        "missing": missing,
        "date": date,
        "raw": {
            "pe": _six_dim_num(raw.get("pe")),
            "pb": _six_dim_num(raw.get("pb")),
            "roe": _six_dim_num(raw.get("roe")),
            "profit_yoy": _six_dim_num(raw.get("profit_yoy")),
            "state": str(raw["state"]) if raw.get("state") is not None else None,
            "turnover": _six_dim_num(raw.get("turnover")),
            "vol_ratio": _six_dim_num(raw.get("vol_ratio")),
            "pos60": _six_dim_num(raw.get("pos60")),
        },
        "note": _SIX_DIM_NOTE,
    }
    return ok(data=_sanitize(data), message="six-dim")


# ───────────── W4-B 个股域实时只读端点（fundamentals / financials / stock-kline）─────────────
# 契约（team-lead 已拍板）：三页 24/21/22 全为实时联网计算、data/ 下零对应本地 JSON，
# 故沿用 W4-A six-dim 先例走「实时计算型只读 GET」。三页共同红线：
#   · @jwt_required + 统一 ok/fail 信封（code 为字符串业务码）+ _sanitize() 全响应清洗 NaN/Inf；
#   · code 用 ^\d{6}$ 校验，非法 -> fail(400, invalid_param)；limit 走 parse_limit_param；
#   · 多源一律 fetch_many([(key, lambda: fn())...])，不传自定义 max_workers/timeout，
#     整批硬边界 = CALL_TIMEOUT_CAP（默认 12s，REQ_TIMEOUT 10 < 12）；
#     超时/异常项按 None 降级，绝不 500、绝不补 0；W4-A 已实测该不变量。
#   · 任一字段取不到 -> null / []，禁止 0 / 50 /「持有」/ 中性默认等编造值；
#   · date 必须是权威数据日（K 线末根 date / 实时 quote datetime / 财报报告期），
#     取不到 -> null；禁止 datetime.now() 当数据日、禁止文件 mtime；
#     now()-400d 仅用于框定 K 线查询窗口（与 _six_dim_hist 一致），不是数据日。
#   · 测试环境 monkeypatch 下列 _w4b_* 取数源，绝不真调 akshare / 新浪 / 东财 / BaoStock。
_W4B_NOTE = "逐字段独立取数、独立降级；缺失为 null 且不补 0"
# w4b 财报取数深度：默认展示 8 期 + 同比需去年同期（8 期窗口前 4 期必缺），
# 20 期保证近 16 期同比/环比全齐，前端趋势折线在默认窗口内不再断线。
_W4B_FIN_DEPTH = 20
_W4B_PRICE_DOMAIN = "market"  # 22 页全页交易屏红涨绿跌口径
_W4B_REPORTS = ("income", "balance", "cash")
_W4B_PERIODS = ("daily", "weekly", "monthly")
# stock-kline 专属：新增 yearly（真实日线 YE 聚合）；compare-one 仍用 _W4B_PERIODS 不变。
_STOCK_KLINE_PERIODS = ("daily", "weekly", "monthly", "yearly")
_W4B_PERF_KEYS = (
    "revenue_yi", "revenue_yoy", "net_profit_yi", "profit_yoy",
    "gross_margin", "roe", "alr", "current_ratio", "equity_ratio",
)


# ── T-1312：K 线取数失败原因不得被洗成「暂无数据」──
# 缺陷证据：_w4b_kline 吞掉异常返回 None → 端点 rows=[] + 固定 note，前端只显示
# 「暂无 K 线数据」，用户分不清 代码错 / 源停更 / 限流 / 网络故障。北交所更糟：
# 那里根本没有可用源，却给出「建议用 600519 验证网络」的死循环建议。
# 做法：以 (code|period|start|end) 为键记录**最近一次**失败原因，端点取用后即清（pop 语义）；
# 不改 _w4b_kline 调用形态（大量测试 monkeypatch 依赖两参数签名）。
# 并发注：同标的同窗口两次请求共用一个键，成功者会清掉失败者的记录 → 该次请求回落通用
# 口径（只是说明不够具体，绝不出错数据）。
_W4B_KLINE_FAIL: dict[str, dict] = {}
_W4B_KLINE_FAIL_LOCK = threading.Lock()
_W4B_KLINE_FAIL_MAX = 256


def _w4b_kline_fail_key(code, period, start, end):
    return f"{code}|{period}|{start}|{end}"


def _w4b_kline_note_failure(code, period, start, end, kind, detail):
    """记录一次取数失败。kind: fetch_failed（抛异常）/ empty（源返回空集合）。"""
    key = _w4b_kline_fail_key(code, period, start, end)
    with _W4B_KLINE_FAIL_LOCK:
        if len(_W4B_KLINE_FAIL) >= _W4B_KLINE_FAIL_MAX:
            _W4B_KLINE_FAIL.clear()
        _W4B_KLINE_FAIL[key] = {"kind": kind, "detail": detail}


def _w4b_kline_take_failure(code, period, start, end):
    """取走并清除该次调用的失败原因（无记录返回 None）。"""
    key = _w4b_kline_fail_key(code, period, start, end)
    with _W4B_KLINE_FAIL_LOCK:
        return _W4B_KLINE_FAIL.pop(key, None)


def _w4b_kline_note(failure):
    """把一次失败翻译成用户能看懂的一句话；failure 为空则回落通用口径。"""
    if not failure:
        return _W4B_NOTE
    kind = failure.get("kind")
    detail = str(failure.get("detail") or "")[:180]
    if kind == "empty":
        return "K 线取数成功但源返回空集合：该标的在此时间窗口内无数据（非网络故障）"
    if kind == "timeout":
        return f"K 线取数超时：多源未在硬边界内返回（{detail or '无更多信息'}）"
    if detail:
        return f"K 线取数失败：{detail}"
    return _W4B_NOTE


def _w4b_limit(default, hi=200):
    """分页条数一律走 parse_limit_param（钳下界 1、防负数穿透）；lazy 导入以免改动
    文件顶部 import 区（既有 21 端点一字不动）。"""
    from ..utils.params import parse_limit_param
    return parse_limit_param("limit", default=default, hi=hi)


def _w4b_num(v):
    """数值字段 -> float|None；NaN/Inf/非数值/None 一律 None（绝不补 0）。"""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    return None if (math.isnan(f) or math.isinf(f)) else f


def _w4b_str(v):
    """字符串字段 -> str|None；None / 空串一律 None（诚实缺失，不补占位）。"""
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _w4b_basic(code):
    """get_fundamentals(code) -> dict{name,industry,price,pe_ttm,market_cap} | None。
    已核实（fetcher_fundamental.py:152-158/206-209）该接口**不返回 pb/roe**，故不臆造。"""
    try:
        from ..api.market_routes import get_fetcher
        d = get_fetcher().get_fundamentals(code)
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: BLE001 - 取数失败仅让对应字段缺失，不 500
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None


def _w4b_spot(code):
    """实时行情 datetime（spot_date 权威来源）：get_realtime_quote(code) -> dict | None。
    get_realtime_quote 确实返回 datetime（fetcher_realtime.py:189），此处取其日期，
    与 six-dim 不同（six-dim 需要它**不含**的换手率/量比等四字段才删掉该调用）。
    全源失败时该接口回退过期缓存可能带旧 datetime —— 仍是数据自带时间戳、非 now()，
    符合红线，但可能陈旧（已在回报中如实说明）。

    T-1306：显式 as_index=False。不传时新浪前缀走「指数映射优先」，000001 会被解析成
    sh000001（上证指数）→ 个股页拿到 3634 点的「今日最高」；个股上下文必须强制个股前缀。
    """
    try:
        from ..api.market_routes import get_fetcher
        d = get_fetcher().get_realtime_quote(code, as_index=False)
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None


def _w4b_kline(code, period="daily", start=None, end=None):
    """get_kline(code, start, end, period, 'qfq') -> DataFrame | None（异常/空降级）。

    start/end 缺省时仍用 now()-400d 作查询窗口（仅框定范围，非数据日）、end 传 None
    由底层补今天；旧两参数调用形态保持不变（大量测试 monkeypatch 依赖该签名）。

    T-1312：失败原因经 ``_w4b_kline_note_failure`` 记入 (code|period|start|end) 键，
    由端点取用——本函数仍返回 None，调用方行为零变化。
    """
    _fail_key = (code, period, start, end)  # 必须在 start 被改写前取原始入参
    try:
        from ..api.market_routes import get_fetcher
        if start is None:
            start = (datetime.now() - timedelta(days=400)).strftime("%Y-%m-%d")  # 仅查询窗口
        df = get_fetcher().get_kline(code, start, end, period, "qfq")
    except Exception as exc:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 取数失败返回 None，原因交由端点如实展示（T-1312）
        _w4b_kline_note_failure(*_fail_key, "fetch_failed", f"{type(exc).__name__}: {exc}")
        return None
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        _w4b_kline_note_failure(*_fail_key, "empty", "")
        return None
    _w4b_kline_take_failure(*_fail_key)  # 成功即清掉历史失败记录，避免陈旧原因污染
    return df


def _w4b_financial(code, report_type):
    """get_financial(code, report_type) -> DataFrame | None（异常/空降级）。
    已核实（_market_data_io.py fetch_financial）= ak.stock_financial_report_sina(...).head(limit)，
    「行=报告期、列=中文科目」wide DataFrame，与旧页 22 财报口径同源同列名。
    取数深度 _W4B_FIN_DEPTH=20：默认展示 8 期 + 同比需去年同期（8 期窗口前 4 期
    必缺去年同期），20 期保证近 16 期同比全齐，前端折线不再断线。

    进程级 TTL 3h 缓存（键 code+report，仿 modules/fundflow._cached 范式，经
    cache_utils.cached_ttl 收口）：财报三表原为零缓存 akshare 直连，是
    fundamentals/financials/research-deep 三端点共用的最慢源。季报数据日频更新，
    3h 远小于披露节奏；skip_empty=True —— None/空表不缓存，瞬时失败不锁 3h。
    """
    from modules.cache_utils import W4B_FINANCIAL_TTL, cached_ttl
    return cached_ttl(
        W4B_FINANCIAL_TTL, f"w4b_financial_{code}_{report_type}",
        lambda: _w4b_financial_fetch(code, report_type),
        skip_empty=True,
    )


def _w4b_financial_fetch(code, report_type, limit=None):
    try:
        from ..api.market_routes import get_fetcher
        if limit is None:
            limit = _W4B_FIN_DEPTH
        df = get_fetcher().get_financial(code, report_type, limit)
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        return None
    return df


def _w4b_abstract_ded_fetch(code):
    """新浪财务摘要 -> 扣非净利润 Series（报告期升序，索引 Timestamp）| None。

    利润表主表（stock_financial_report_sina，83 列）不含扣非科目（定期报告披露项
    不在主表），摘要表 ak.stock_financial_abstract 有「选项=常用指标 / 指标=扣非
    净利润」行、YYYYMMDD 宽列、单位元。真机核实（600519）：20260930=6.432e10。
    异常 / 无该行 / 无有效数值列 -> None（诚实降级，绝不编造）。
    """
    try:
        import akshare as ak
        import pandas as pd
        df = ak.stock_financial_abstract(symbol=code)
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        return None
    try:
        mask = pd.Series(False, index=df.index)
        hit = False
        for col in ("指标", "选项"):
            if col in df.columns:
                mask = mask | df[col].astype(str).str.strip().eq("扣非净利润")
                hit = True
        if not hit or not mask.any():
            return None
        cand = df[mask]
        if "选项" in cand.columns:  # 多组命中时优先「常用指标」组
            pref = cand[cand["选项"].astype(str).str.strip().eq("常用指标")]
            if len(pref):
                cand = pref
        row = cand.iloc[0]
        pairs = {}
        for c in df.columns:
            if c in ("选项", "指标"):
                continue
            try:
                ts = pd.Timestamp(str(c).strip())  # YYYYMMDD 宽列；非日期列解析失败即跳过
            except Exception:  # noqa: BLE001
                continue
            try:
                f = float(row[c])
            except (TypeError, ValueError):
                # ui_audit_exempt: 非数值单元格跳过（该列本可为空/文本），后续 NaN/Inf 同样剔除
                continue
            if f != f or f in (float("inf"), float("-inf")):  # NaN / Inf 诚实剔除
                continue
            pairs[ts] = f
        if not pairs:
            return None
        return pd.Series(pairs).sort_index()
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None


def _w4b_abstract_ded(code):
    """扣非净利润摘要补充源（进程级 TTL 3h 缓存，与 _w4b_financial 同范式收口）。

    skip_empty=True —— None（失败/无行）不缓存，瞬时失败不锁 3h、下次重试。
    """
    from modules.cache_utils import W4B_FINANCIAL_TTL, cached_ttl
    return cached_ttl(
        W4B_FINANCIAL_TTL, f"w4b_abstract_ded_{code}",
        lambda: _w4b_abstract_ded_fetch(code),
        skip_empty=True,
    )


def _w4b_spot_date(spot):
    """实时 quote datetime -> 'YYYY-MM-DD' | None（权威数据日，取不到不兜底）。"""
    if not isinstance(spot, dict):
        return None
    v = spot.get("datetime")
    if v is None:
        return None
    s = str(v)[:10]
    return s or None


def _w4b_kline_date(df):
    """K 线最后一根 date -> 'YYYY-MM-DD' | None（兼容「日期」/date 列，绝不 now()）。"""
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        return None
    for col in ("date", "日期"):
        if col in df.columns:
            try:
                s = str(df[col].iloc[-1])[:10]
                return s or None
            except Exception:  # noqa: BLE001
                # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
                return None
    return None


def _w4b_compute_perf(inc_df, bal_df):
    """9 字段业绩指标（复用旧页 pages/22 _calc_perf :373-444 口径）。

    真源 get_financial('income'/'balance') 为「行=报告期、列=科目」wide DataFrame，
    形态可支撑；任一字段算不出 -> None（绝不补 0 / 编造）。恒返回 9 字段 dict；
    两表全失败时为全 None 字典（逐字段独立降级，非编造）。
    """
    from modules import fundamental_helpers as fh
    out = {k: None for k in _W4B_PERF_KEYS}
    inc = inc_df if hasattr(inc_df, "columns") else None
    bal = bal_df if hasattr(bal_df, "columns") else None
    rev0 = rev1 = np0 = np1 = cost0 = None
    if inc is not None and len(inc) >= 1:
        rev_c = fh._find_col(inc, {"营业总收入", "营业收入"}, ("营业总收入", "营业收入"))
        np_c = fh._find_col(inc, {"净利润", "归属母公司股东的净利润"},
                            ("净利润", "归属母公司股东的净利润"))
        cost_c = fh._find_col(inc, {"营业成本"}, ("营业成本",))
        r0 = inc.iloc[0]
        r1 = inc.iloc[1] if len(inc) >= 2 else None
        rev0 = fh._to_num(r0[rev_c]) if rev_c else None
        np0 = fh._to_num(r0[np_c]) if np_c else None
        cost0 = fh._to_num(r0[cost_c]) if cost_c else None
        rev1 = fh._to_num(r1[rev_c]) if r1 is not None and rev_c else None
        np1 = fh._to_num(r1[np_c]) if r1 is not None and np_c else None
    av = lv = eq = ca = cl = None
    if bal is not None and len(bal) >= 1:
        asset_c = fh._find_col(bal, {"资产总计", "资产合计"}, ("资产总计", "资产合计"))
        liab_c = fh._find_col(bal, {"负债合计", "负债总计"}, ("负债合计", "负债总计"))
        equity_c = fh._find_col(bal, {"所有者权益合计", "股东权益合计"},
                                ("所有者权益合计", "股东权益合计"))
        ca_c = fh._find_col(bal, {"流动资产合计"}, ("流动资产合计",))
        cl_c = fh._find_col(bal, {"流动负债合计"}, ("流动负债合计",))
        b0 = bal.iloc[0]
        av = fh._to_num(b0[asset_c]) if asset_c else None
        lv = fh._to_num(b0[liab_c]) if liab_c else None
        eq = fh._to_num(b0[equity_c]) if equity_c else None
        ca = fh._to_num(b0[ca_c]) if ca_c else None
        cl = fh._to_num(b0[cl_c]) if cl_c else None
    if rev0:
        out["revenue_yi"] = round(rev0 / 1e8, 2)
    if rev0 and rev1:
        out["revenue_yoy"] = round((rev0 - rev1) / abs(rev1) * 100, 2)
    if np0 is not None:
        out["net_profit_yi"] = round(np0 / 1e8, 2)
    if np0 is not None and np1 is not None and np1 != 0:
        out["profit_yoy"] = round((np0 - np1) / abs(np1) * 100, 2)
    if rev0 and cost0:
        out["gross_margin"] = round((rev0 - cost0) / rev0 * 100, 2)
    if av and lv:
        out["alr"] = round(lv / av * 100, 2)
    if av and eq:
        out["equity_ratio"] = round(eq / av * 100, 2)
    if ca and cl:
        out["current_ratio"] = round(ca / cl, 2)
    if np0 is not None and eq:
        out["roe"] = round(np0 / abs(eq) * 100, 2)
    for k in _W4B_PERF_KEYS:  # 计算结果若含 NaN/Inf，诚实置 None，绝不补 0
        v = out[k]
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            out[k] = None
    return out


def _w4b_financial_rows(inc, bal, cash, ded_series=None):
    """多期财报 rows（复用旧页 pages/22 _build_financial_df :466-529 口径）。

    三表（income/balance/cash）合并为统一 DataFrame，列：报告期/标签/营业总收入/
    归母净利润/扣非净利润/每股收益/净资产收益率/销售净利率/销售毛利率/资产负债率/
    每股经营现金流 + 各 _同比/_环比。纯逻辑，仅依赖 fundamental_helpers 纯函数
    （pandas/numpy，不联网）。任一表 None -> 对应衍生列为 None（诚实逐字段降级，
    绝不补 0 / 造演示行）。返回按「报告期」倒序的 list[dict]；无法构造 -> []。

    ded_series：摘要源（stock_financial_abstract）扣非净利润 Series 兜底，仅在
    利润表提不出扣非列时启用；按其余序列的报告期取交集——行主轴以三表为准，
    摘要独有报告期不造行；利润表自带扣非列时 ded_series 不顶替（主表优先）。
    """
    try:
        import pandas as pd

        from modules import fundamental_helpers as fh
        rev = fh._extract_metric_series(inc, ["营业总收入", "营业收入"])
        np_ = fh._extract_metric_series(inc, ["净利润", "归属母公司股东的净利润",
                                               "归属于上市公司股东的净利润"])
        np_ded = fh._extract_metric_series(inc, ["扣除非经常性损益后的净利润", "扣非净利润"])
        eps = fh._extract_metric_series(inc, ["基本每股收益", "每股收益", "稀释每股收益"])
        cost = fh._extract_metric_series(inc, ["营业成本", "营业总成本"])
        equity = fh._extract_metric_series(bal, ["所有者权益合计", "股东权益合计",
                                                  "归属于母公司所有者权益合计"])
        asset = fh._extract_metric_series(bal, ["资产总计", "资产合计"])
        liab = fh._extract_metric_series(bal, ["负债合计", "负债总计"])
        ops_cf = fh._extract_metric_series(cash, ["经营活动产生的现金流量净额",
                                                   "经营活动现金流入小计", "经营活动现金流量净额"])
        share_cap = fh._extract_metric_series(bal, ["实收资本(或股本)", "股本", "实收资本"])
        ops_cf_ps = fh._extract_metric_series(cash, ["每股经营活动产生的现金流量净额",
                                                      "每股经营现金流量"])
        # 扣非兜底：利润表提不出扣非科目（新浪主表 83 列不含）且调用方给了摘要
        # Series 时启用。先按其余序列的报告期取交集——行主轴以三表为准，摘要
        # 独有报告期不造行；交集为空则不启用（诚实 None，不硬凑）。
        if np_ded is None and ded_series is not None and hasattr(ded_series, "index") \
                and len(ded_series) > 0:
            other_idx = set()
            for s in (rev, np_, eps, cost, equity, asset, liab, ops_cf, share_cap):
                if s is not None:
                    other_idx.update(s.index)
            np_ded = ded_series[ded_series.index.isin(other_idx)].sort_index()
            if len(np_ded) == 0:
                np_ded = None
        all_idx = set()
        for s in (rev, np_, np_ded, eps, cost, equity, asset, liab, ops_cf, share_cap):
            if s is not None:
                all_idx.update(s.index)
        if not all_idx:
            return []
        rows = []
        for idx in sorted(all_idx):
            row = {"报告期": idx,
                   "标签": fh._period_label(idx, "年度" if idx.month == 12 else "季度")}
            r = rev.get(idx) if rev is not None else None
            n = np_.get(idx) if np_ is not None else None
            nd = np_ded.get(idx) if np_ded is not None else None
            e = eps.get(idx) if eps is not None else None
            c = cost.get(idx) if cost is not None else None
            eq = equity.get(idx) if equity is not None else None
            ast = asset.get(idx) if asset is not None else None
            lb = liab.get(idx) if liab is not None else None
            oc = ops_cf.get(idx) if ops_cf is not None else None
            sc = share_cap.get(idx) if share_cap is not None else None
            row["营业总收入"] = round(r / 1e8, 2) if r is not None else None
            row["归母净利润"] = round(n / 1e8, 2) if n is not None else None
            row["扣非净利润"] = round(nd / 1e8, 2) if nd is not None else None
            row["每股收益"] = round(e, 3) if e is not None else None
            row["净资产收益率"] = round(n / eq * 100, 2) if n is not None and eq and eq != 0 else None
            row["销售净利率"] = round(n / r * 100, 2) if n is not None and r and r != 0 else None
            row["销售毛利率"] = round((r - c) / r * 100, 2) if r is not None and c is not None and r != 0 else None
            row["资产负债率"] = round(lb / ast * 100, 2) if lb is not None and ast and ast != 0 else None
            if oc is not None and sc is not None and sc != 0:
                row["每股经营现金流"] = round(oc / sc, 3)
            elif ops_cf_ps is not None:
                row["每股经营现金流"] = ops_cf_ps.get(idx)
            else:
                row["每股经营现金流"] = None
            rows.append(row)
        df = pd.DataFrame(rows)
        if df.empty:
            return []
        numeric_cols = ["营业总收入", "归母净利润", "扣非净利润", "每股收益",
                        "净资产收益率", "销售净利率", "销售毛利率", "每股经营现金流"]
        for col in numeric_cols:  # None -> NaN，避免 _compute_yoy/qoq 对 None 做减法抛异常
            df[col] = pd.to_numeric(df[col], errors="coerce")
        for col in numeric_cols:
            s = df.set_index("报告期")[col]
            df[f"{col}_同比"] = df["报告期"].map(fh._compute_yoy(s).to_dict())
            df[f"{col}_环比"] = df["报告期"].map(fh._compute_qoq(s).to_dict())
        df["报告期"] = df["报告期"].apply(lambda x: str(x)[:10])
        df = df.sort_values("报告期", ascending=False).reset_index(drop=True)
        return df.to_dict(orient="records")
    except Exception:  # noqa: BLE001 - 任一构造异常一律诚实返回 []，绝不 500 / 造演示行
        return []


def _w4b_kline_rows(df, limit, start=None, end=None):
    """K 线 rows：按 date 升序、可选 [start, end] 闭区间过滤、tail(limit)，英文列原样透出。

    返回 (rows, date)。rows 的 date 统一 'YYYY-MM-DD'；date = 过滤后最后一根权威数据日，
    空则 None（绝不 now()）。start/end 缺省时行为与旧两参数版本逐字节一致。
    """
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        return [], None
    if "date" not in df.columns:
        return [], None
    try:
        d = df.copy()
        d["date"] = d["date"].apply(lambda x: str(x)[:10])
        if start is not None:
            d = d[d["date"] >= start]
        if end is not None:
            d = d[d["date"] <= end]
        d = d.sort_values("date")
        if len(d) == 0:
            return [], None
        last = str(d["date"].iloc[-1])[:10] or None
        d = d.tail(limit).copy()
        return d.to_dict(orient="records"), last
    except Exception:  # noqa: BLE001
        return [], None


@bp.get("/fundamentals")
@jwt_required
def fundamentals():
    """基本面五字段 + 双日期 + 9 字段 perf（逐字段独立取数 / 独立降级）。

    GET /api/v2/read/fundamentals?code=600519。date = spot_date（实时 quote datetime），
    spot 取不到则 date=null，kline_date 不顶替。perf 真源 get_financial income/balance。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    try:
        from modules.fetch_parallel import fetch_many
        res = fetch_many([
            ("basic", lambda: _w4b_basic(code)),
            ("spot", lambda: _w4b_spot(code)),
            ("kline", lambda: _w4b_kline(code, "daily")),
            ("income", lambda: _w4b_financial(code, "income")),
            ("balance", lambda: _w4b_financial(code, "balance")),
        ])
    except Exception:  # noqa: BLE001 - 并发行本身异常：五源全体降级（诚实返回 null）
        res = {}
    basic = res.get("basic") or {}
    spot_date = _w4b_spot_date(res.get("spot"))
    kline_date = _w4b_kline_date(res.get("kline"))
    perf = _w4b_compute_perf(res.get("income"), res.get("balance"))
    data = {
        "code": code,
        "name": _w4b_str(basic.get("name")),
        "industry": _w4b_str(basic.get("industry")),
        "price": _w4b_num(basic.get("price")),
        "pe_ttm": _w4b_num(basic.get("pe_ttm")),
        "market_cap": _w4b_num(basic.get("market_cap")),
        "spot_date": spot_date,
        "kline_date": kline_date,
        "perf": perf,
        "priceDomain": _W4B_PRICE_DOMAIN,
        "date": spot_date,  # 明确取 spot_date；spot 缺失则 null，不用 kline_date 顶替
        "note": _W4B_NOTE,
    }
    return ok(data=_sanitize(data), message="fundamentals")


@bp.get("/financials")
@jwt_required
def financials():
    """多期财报 rows（三表合并，旧页 _build_financial_df 口径），按报告期倒序、limit 截断。

    GET /api/v2/read/financials?code=600519&report=income&limit=8。
    report 校验 ∈{income,balance,cash} 并回显；rows 列名与旧页一致，取不到 -> []，
    date = rows 最新「报告期」，空则 null。绝不造演示行。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    report = (request.args.get("report") or "income").strip().lower()
    if report not in _W4B_REPORTS:
        return fail(message="report 非法（须为 income/balance/cash）",
                    code="invalid_param", http_status=400)
    limit = _w4b_limit(8)
    try:
        from modules.fetch_parallel import fetch_many
        res = fetch_many([
            ("income", lambda: _w4b_financial(code, "income")),
            ("balance", lambda: _w4b_financial(code, "balance")),
            ("cash", lambda: _w4b_financial(code, "cash")),
        ])
    except Exception:  # noqa: BLE001
        res = {}
    inc_df = res.get("income")
    inc_has_ded = (inc_df is not None and hasattr(inc_df, "columns")
                   and any("扣非" in str(c) for c in inc_df.columns))
    # 利润表主表无扣非科目时才调摘要补充源（cached_ttl 3h）；主表有则零多余请求。
    ded_series = None if inc_has_ded else _w4b_abstract_ded(code)
    rows = _w4b_financial_rows(inc_df, res.get("balance"), res.get("cash"),
                               ded_series=ded_series)[:limit]
    date = rows[0]["报告期"] if rows else None
    note = _W4B_NOTE
    if not inc_has_ded and ded_series is not None and any(
            (v := r.get("扣非净利润")) is not None and v == v for r in rows):
        # v == v 过滤 to_numeric 产生的 NaN（NaN != NaN）——只在扣非真用上时标来源
        note = note + "；扣非净利润取自新浪财务摘要(stock_financial_abstract，利润表主表无此科目)"
    data = {"code": code, "report": report, "rows": rows, "date": date, "note": note}
    return ok(data=_sanitize(data), message="financials")


def _normalize_disclosure_rows(rows: list[dict], period: str) -> str | None:
    """把 akshare 披露日历原始列规整成 v2 表格契约列，返回权威数据日（或 None）。

    真实缺陷（2026-11-11 取证）：akshare.stock_report_disclosure 当前返回
    「股票代码 / 股票简称 / 首次预约 / 初次变更 / 二次变更 / 三次变更 / 实际披露」，
    而 modules.fundflow.get_disclosure_calendar 的 docstring 与前端表格都按
    「报告期 / 披露时间 / 披露状态」读取 —— 列名全部对不上，接真后端时
    披露时间/状态/报告期三列全显「—」，只有 MSW 夹具碰巧命中旧列名才正常。

    在 v2 端点边界规整（不动 v1 遗留模块，避免外溢），只做确定性派生，不编造：
      - 报告期   = 请求的 period（akshare 本就按该期查询，是事实不是补零）
      - 披露时间 = 实际披露 > 首次预约 > 旧列名，取 YYYY-MM-DD 前 10 位
      - 披露状态 = 实际披露有值→已披露；仅首次预约→预约待披露；都没有→None
      - date     = 「实际披露」列最大值（权威数据日）；全无则 None
    同时保留 akshare 原始列，便于排障与后续扩展；旧列名一并兼容（akshare 换版本不静默崩）。
    """
    def _first(row: dict, keys: tuple[str, ...]) -> str | None:
        for k in keys:
            v = row.get(k)
            if v is not None and v != "":
                return str(v)[:10]
        return None

    actual_keys = ("实际披露", "实际披露日期", "披露时间")
    reserve_keys = ("首次预约", "预约披露日期", "披露日期")
    dates: list[str] = []
    for row in rows:
        # 代码 / 名称：真实列名与前端候选列名都保留（前端读 股票代码 ?? 代码）
        if "股票代码" in row and "代码" not in row:
            row["代码"] = row["股票代码"]
        if "股票简称" in row and "名称" not in row:
            row["名称"] = row["股票简称"]
        row.setdefault("报告期", period)
        actual = _first(row, actual_keys)
        reserve = _first(row, reserve_keys)
        row["披露时间"] = actual or reserve
        if actual:
            row["披露状态"] = "已披露"
            dates.append(actual)
        elif reserve:
            row["披露状态"] = "预约待披露"
        else:
            row["披露状态"] = None
    return max(dates) if dates else None


# 财报披露日历的市场与期次白名单（2026-12-30 · T-1357）。
# market：akshare stock_report_disclosure 只覆盖沪深京三市（北交所无披露日历）；
# period：年报为主，季报/中报由 fundflow 内部 best-effort 映射到同一年年报，故一并放行。
# 非法值一律 400 —— 此前 market 静默改成沪深京、period 原样透传后被当成「这期没数据」，
# 把参数错误谎报成数据缺失，用户对不上数字还不自知。
_EARNINGS_MARKETS = ("沪市", "深市", "沪深京")
_EARNINGS_PERIOD_RE = re.compile(r"^\d{4}(年报|[一二三四1234]季报|中报)$")


@bp.get("/earnings-calendar")
@jwt_required
def earnings_calendar():
    """财报披露日历（真实 akshare 数据源，只读；旧 16 页 财报日历 的 v2 等价页）。

    GET /api/v2/read/earnings-calendar?market=沪深京&period=2025年报
    market ∈ {沪市, 深市, 沪深京}（缺省 沪深京）；period 形如 "2025年报"（缺省当年年报）。
    非法 market / period 一律 400 invalid_param（T-1357）——不静默改市场、也不把参数错误
    谎报成「这期没数据」。
    复用 modules.fundflow.get_disclosure_calendar（best-effort：akshare 限流/停用/季报映射失败
    时返回空 DataFrame）。返回 {market, period, rows, date, unavailable, note}。
    rows 经 _normalize_disclosure_rows 规整成 v2 表格契约列（报告期/披露时间/披露状态，
    并保留 akshare 原始列）；date 为「实际披露」最大值，取不到即 None，不编造。
    取数失败或空 -> ok(空结构, unavailable=True) 诚实降级，绝不 500 / 不编造。
    说明：akshare 仅支持年报披露日历，季报/中报由函数 best-effort 映射同一年年报。
    """
    market = (request.args.get("market") or "").strip() or "沪深京"
    if market not in _EARNINGS_MARKETS:
        return fail(
            message=(f"market 非法：仅支持 {'/'.join(_EARNINGS_MARKETS)}"
                     "（akshare 披露日历不覆盖北交所），不做静默替换"),
            code="invalid_param", http_status=400,
        )
    period = (request.args.get("period") or "").strip() or latest_annual_report_label()
    if not _EARNINGS_PERIOD_RE.fullmatch(period):
        return fail(
            message="period 非法：须形如 2025年报（季报/中报会自动映射到同一年年报）",
            code="invalid_param", http_status=400,
        )
    try:
        from modules.fundflow import get_disclosure_calendar
        df = get_disclosure_calendar(market=market, period=period)
    except Exception:  # noqa: BLE001
        df = None
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        data = {
            "market": market, "period": period, "rows": [], "date": None,
            "unavailable": True,
            "note": "财报披露日历暂时取不到（数据源限流或未披露），请稍后重试",
        }
        return ok(data=_sanitize(data), message="earnings-calendar")
    # to_json 自动把 NaN 转 null、序列化 numpy/日期，避免 JSON 解析崩溃
    rows = json.loads(df.to_json(orient="records", force_ascii=False, date_format="iso"))
    date = _normalize_disclosure_rows(rows, period)
    data = {
        "market": market, "period": period, "rows": rows, "date": date,
        "unavailable": False,
        "note": "数据来源：东方财富 财报预约披露日历（年报）",
    }
    return ok(data=_sanitize(data), message="earnings-calendar")


def _parse_stock_kline_date(raw):
    """严格解析 stock-kline 的 start/end：必须是 YYYY-MM-DD 且为真实日期（拒 2026-02-30）。

    合法 -> date 对象；未提供（None）-> None；非法 -> None（调用方据此 400，不静默忽略）。
    """
    if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        # ui_audit_exempt: 非法日期返回 None 由调用方显式 400，属契约而非静默吞数据
        return None


def _w4b_kline_limit(start_date, end_date):
    """K 线返回根数：无日期区间保持默认 120（兼容既有调用/monkeypatch）；
    有区间时按区间自然日跨度放大缺省 limit（自然日 >= A股交易日，保证区间内 K 线一根不漏），
    上限 2000（约 8 年）防超大响应。客户端显式 ?limit= 始终优先，仍钳 1~2000。
    """
    if start_date is None and end_date is None:
        return _w4b_limit(120)
    if start_date is not None and end_date is not None:
        span = (end_date - start_date).days + 1
    elif start_date is not None:
        span = (datetime.now().date() - start_date).days + 1
    else:  # 仅 end：底层 start 缺省 now()-400d，跨度上限即 400 天
        span = 400
    from ..utils.params import parse_limit_param
    return parse_limit_param("limit", default=min(max(span, 120), 2000), hi=2000)


@bp.get("/stock-kline")
@jwt_required
def stock_kline():
    """个股 K 线（过 _sanitize 修复 /api/kline 的 NaN 裸奔风险），英文列原样透出。

    GET /api/v2/read/stock-kline?code=600519&period=daily&limit=120
        &start=2026-01-01&end=2026-12-31（start/end 可选，闭区间过滤）。
    period 支持 daily/weekly/monthly/yearly（yearly 为真实日线 YE 聚合）。
    rows 按 date 升序、tail(limit)；date = 过滤后最后一根权威数据日，空则 null（绝不 now()）。
    无 start/end 时仍以两参数调用 _w4b_kline(code, period)，兼容既有 monkeypatch。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    period = (request.args.get("period") or "daily").strip().lower()
    if period not in _STOCK_KLINE_PERIODS:
        return fail(message="period 非法（须为 daily/weekly/monthly/yearly）",
                    code="invalid_param", http_status=400)

    # 日期参数：提供即严格校验；非法 400，绝不静默忽略；两者都有且 start>end 亦 400。
    start_raw = request.args.get("start")
    end_raw = request.args.get("end")
    start_date = end_date = None
    if start_raw is not None:
        start_date = _parse_stock_kline_date(start_raw)
        if start_date is None:
            return fail(message="start 日期非法（须为 YYYY-MM-DD 的真实日期）",
                        code="invalid_param", http_status=400)
    if end_raw is not None:
        end_date = _parse_stock_kline_date(end_raw)
        if end_date is None:
            return fail(message="end 日期非法（须为 YYYY-MM-DD 的真实日期）",
                        code="invalid_param", http_status=400)
    if start_date is not None and end_date is not None and start_date > end_date:
        return fail(message="start 不得晚于 end", code="invalid_param", http_status=400)
    start = start_date.isoformat() if start_date is not None else None
    end = end_date.isoformat() if end_date is not None else None

    limit = _w4b_kline_limit(start_date, end_date)
    try:
        from modules.fetch_parallel import fetch_many
        # 兼容性硬约束：无日期参数保持两参数调用形态，避免破坏既有 monkeypatch。
        if start is None and end is None:
            res = fetch_many([("kline", lambda: _w4b_kline(code, period))])
        else:
            res = fetch_many([("kline", lambda: _w4b_kline(code, period, start, end))])
    except Exception as exc:  # noqa: BLE001
        # T-1312：竞速层自身抛错也要留原因，不能只 res = {} 就当「没数据」
        _w4b_kline_note_failure(code, period, start, end, "fetch_failed",
                                f"{type(exc).__name__}: {exc}")
        res = {}
    rows, date = _w4b_kline_rows(res.get("kline"), limit, start, end)
    failure = _w4b_kline_take_failure(code, period, start, end)
    if failure is None and "kline" not in res and not rows:
        # fetch_many 未返回该项 = 整批硬超时/线程池没轮到，如实归类为超时
        failure = {"kind": "timeout", "detail": "多源竞速未在 CALL_TIMEOUT_CAP 内返回"}
    # 只有真拿不到 rows 时才把失败原因写进 note；有数据时保持原口径，不误伤正常响应。
    note, error = _W4B_NOTE, None
    if not rows:
        from modules.source_matrix import explain_unavailable
        market_note = explain_unavailable(code, "daily")
        if market_note:
            note, error = market_note, "source_unavailable"
        elif failure:
            note, error = _w4b_kline_note(failure), failure.get("kind")
    data = {"code": code, "period": period, "start": start, "end": end,
            "rows": rows, "date": date, "note": note, "error": error}
    return ok(data=_sanitize(data), message="stock-kline")


# ───────────── W4-C 个股对比/深度/分时只读端点（compare-one / research-deep / stock-intraday）─────────────
# 契约（与 W4-B 同款红线，team-lead 已确认）：三端点均为实时联网计算、data/ 下零对应本地 JSON，
# 沿用 W4-A/W4-B 先例走「实时计算型只读 GET」。三端点共同红线：
#   · @jwt_required + 统一 ok/fail 信封；code 用 ^\d{6}$ 校验，非法 -> fail(400, invalid_param)；
#   · 多源一律 fetch_many([(key, lambda: fn())...])，不传自定义 max_workers/timeout
#     （整批硬边界 = CALL_TIMEOUT_CAP，默认 12s）；超时/异常项按 None 降级，绝不 500、绝不补 0；
#   · 任一字段取不到 -> null / []，禁止 0 / 50 /「持有」/ 中性默认等编造值；
#   · date 必须是权威数据日（K 线末根 date / 实时 quote datetime / 分时 trade_date），
#     取不到 -> null；禁止 datetime.now() 当数据日、禁止文件 mtime；
#   · 测试环境 monkeypatch 下列 _w4b_* / _w4c_* 取数源，绝不真调 akshare / 新浪 / 东财 / BaoStock。
# 字段名清单（31 个行情/技术/评分字段）本应来自 modules.compare.py，但经核对该模块**无** _NUM_FIELDS
# 常量；真正的 31 字段名清单定义在 modules.stock_research._NUM_FIELDS（stock_research.py:440）。
# 此处仅「借用字段名清单」，绝不复制 compare.py 的 0 填充 / now() 兜底 / 补值逻辑。
_W4C_NOTE = "逐字段独立取数、独立降级；缺失为 null 且不补 0"
# 31 字段名（来源：modules.stock_research._NUM_FIELDS，行情/技术/评分混合，扁平顶层级返回）
_W4C_COMPARE_FIELDS = (
    "current_price", "prev_close", "change_pct", "entry_price", "target_price",
    "stop_price", "atr14", "support", "resistance", "lo52", "hi52",
    "ma5v", "ma10v", "ma20v", "trapped", "vol_now", "vol_avg", "vol_chg",
    "q_open", "q_high", "q_low", "q_prev", "tech_score", "news_score",
    "macro_score", "vol_score", "sector_score", "composite", "pos_pct",
    "neg_pct", "pos52",
)
assert len(_W4C_COMPARE_FIELDS) == 31, "W4-C compare-one 字段名清单必须为 31 个"


def _w4c_compare_metrics(basic, spot, kline):
    """compare-one 的 31 字段逐字段独立计算；取不到 -> None（绝不补 0）。

    可复用源（_w4b_basic/_w4b_spot/_w4b_kline）能直接/派生出的字段如实计算；
    其余字段（entry_price/target_price/stop_price/atr14/trapped/q_*/news_score/
    macro_score/sector_score/pos_*/composite/tech_score 等依赖分析引擎、本端点
    不接入）一律诚实为 None。K 线派生量：prev_close/change_pct/support/resistance/
    lo52/hi52/ma5v/ma10v/ma20v/vol_now/vol_avg/vol_chg。
    """
    basic = basic if isinstance(basic, dict) else {}
    spot = spot if isinstance(spot, dict) else {}
    kdf = kline if hasattr(kline, "columns") and len(kline) else None
    out = {f: None for f in _W4C_COMPARE_FIELDS}
    # current_price：优先 basic.price（实时价）；basic 缺失再退 spot.current
    if basic.get("price") is not None:
        out["current_price"] = _w4b_num(basic.get("price"))
    else:
        out["current_price"] = _w4b_num(spot.get("current"))
    if kdf is None:
        return out
    try:
        last = kdf.iloc[-1]
        n = len(kdf)
        prev = kdf.iloc[-1 - 1] if n >= 2 else None  # 倒数第二根（前收）
        if prev is not None:
            pc = _w4b_num(prev.get("close"))
            if pc is not None:
                out["prev_close"] = pc
                lc = _w4b_num(last.get("close"))
                if lc is not None:
                    out["change_pct"] = round((lc - pc) / pc * 100, 2)
        win = kdf.tail(60)
        out["support"] = _w4b_num(win["low"].min())
        out["resistance"] = _w4b_num(win["high"].max())
        out["lo52"] = _w4b_num(kdf["low"].min())   # 全样本最低（52 周代理，诚实不编造）
        out["hi52"] = _w4b_num(kdf["high"].max())
        vol = kdf["volume"]
        out["ma5v"] = _w4b_num(vol.tail(5).mean())
        out["ma10v"] = _w4b_num(vol.tail(10).mean())
        out["ma20v"] = _w4b_num(vol.tail(20).mean())
        out["vol_now"] = _w4b_num(last.get("volume"))
        avg = _w4b_num(vol.tail(60).mean())
        out["vol_avg"] = avg
        vn = out["vol_now"]
        if avg not in (None, 0) and vn is not None:
            out["vol_chg"] = round((vn - avg) / avg * 100, 2)
    except Exception as e:  # noqa: BLE001 - 算错即该组字段保持 None，绝不编造
        logging.getLogger(__name__).debug("成交量派生计算失败，相关字段保持 None: %s", e)
    return out


def _w4c_deep_tech(kline):
    """research-deep 技术面（由 kline 算）：ma5/ma10/ma20/ma60、amplitude；算不出 -> None。

    turnover（换手率）需流通股本，kline 无此源 -> 诚实为 None；pb 由 get_fundamentals
    不返回（_w4b_basic 已核实）-> 由端点置 None。
    """
    out = {"ma5": None, "ma10": None, "ma20": None, "ma60": None, "amplitude": None}
    kdf = kline if hasattr(kline, "columns") and len(kline) else None
    if kdf is None:
        return out
    try:
        close = kdf["close"]
        for k, w in (("ma5", 5), ("ma10", 10), ("ma20", 20), ("ma60", 60)):
            if len(kdf) >= w:
                out[k] = _w4b_num(close.tail(w).mean())
        n = len(kdf)
        if n >= 2:
            pc = _w4b_num(kdf.iloc[-2].get("close"))
            if pc not in (None, 0):
                hi = _w4b_num(kdf.iloc[-1].get("high"))
                lo = _w4b_num(kdf.iloc[-1].get("low"))
                if hi is not None and lo is not None:
                    out["amplitude"] = round((hi - lo) / pc * 100, 2)
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).debug("技术面派生计算失败，相关字段保持 None: %s", e)
    return out


def _w4c_intraday(code):
    """stock-intraday 底层 fetcher：get_fetcher().get_stock_intraday_sina(code)
    -> (df, prev_close, trade_date) 或 (None, None, None)。异常 -> (None,None,None)（绝不 500）。

    已核实（fetcher_realtime.py:412）：新浪分钟 K 线，返回 DataFrame[time,open,high,low,
    close,volume,amount] + 前收 + 交易日；本环境下是唯一的个股分时来源。
    """
    try:
        from ..api.market_routes import get_fetcher
        return get_fetcher().get_stock_intraday_sina(code)
    except Exception:  # noqa: BLE001
        return None, None, None


def _w4c_deep_quote(spot, kline):
    """当日行情 + 52 周技术位（T-1305 老板「指标太少」；全部真实可算）。

    - change_pct / high / low / amount：优先新浪五档快照 spot，缺失回退 K 线末根；
    - high_52w / low_52w：K 线最近 250 个交易日收盘高低（约 52 周）；
    - drawdown_52w：现价距 52 周高点的百分点（负数 = 回撤）。
    任一源缺失只让对应字段为 None，绝不补 0、绝不拿 now() 兜底、绝不外推。
    """
    out = {
        "change_pct": None, "high": None, "low": None, "amount": None,
        "high_52w": None, "low_52w": None, "drawdown_52w": None,
    }
    s = spot if isinstance(spot, dict) else {}
    cur = _w4b_num(s.get("current"))
    prev = _w4b_num(s.get("prev_close"))
    out["high"] = _w4b_num(s.get("high"))
    out["low"] = _w4b_num(s.get("low"))
    amt = _w4b_num(s.get("amount"))
    if amt is not None:
        out["amount"] = round(amt / 1e8, 2)  # 元 -> 亿元
    if cur is not None and prev not in (None, 0):
        out["change_pct"] = round((cur - prev) / prev * 100, 2)

    kdf = kline if hasattr(kline, "columns") and len(kline) else None
    if kdf is None:
        return out
    try:
        last = kdf.iloc[-1]
        close = kdf["close"]
        if out["high"] is None:
            out["high"] = _w4b_num(last.get("high"))
        if out["low"] is None:
            out["low"] = _w4b_num(last.get("low"))
        last_close = _w4b_num(last.get("close"))
        if out["change_pct"] is None and len(kdf) >= 2:
            prev_c = _w4b_num(close.iloc[-2])
            if last_close is not None and prev_c not in (None, 0):
                out["change_pct"] = round((last_close - prev_c) / prev_c * 100, 2)
        win = kdf.tail(250)  # 约 52 周
        if len(win):
            # 区间高低取「最高价 / 最低价」（与行情软件口径一致）；无该列才退回收盘价。
            hi = win["high"] if "high" in kdf.columns else win["close"]
            lo = win["low"] if "low" in kdf.columns else win["close"]
            out["high_52w"] = _w4b_num(hi.max())
            out["low_52w"] = _w4b_num(lo.min())
        base = cur if cur is not None else last_close
        if base is not None and out["high_52w"] not in (None, 0):
            out["drawdown_52w"] = round((base - out["high_52w"]) / out["high_52w"] * 100, 2)
    except Exception as e:  # noqa: BLE001 - 算错即该组字段保持 None，绝不编造
        logging.getLogger(__name__).debug("行情派生计算失败，相关字段保持 None: %s", e)
    return out


@bp.get("/compare-one")
@jwt_required
def compare_one():
    """单股粒度对比（31 字段扁平顶层级），逐字段独立取数、独立降级。

    GET /api/v2/read/compare-one?code=600519&period=daily。复用 _w4b_basic/_w4b_spot/
    _w4b_kline 已验证助手；date = K 线末根 date 或 spot datetime（取不到 null，绝不 now()）。
    字段取不到一律 null，禁止补 0。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    period = (request.args.get("period") or "daily").strip().lower()
    if period not in _W4B_PERIODS:
        return fail(message="period 非法（须为 daily/weekly/monthly）",
                    code="invalid_param", http_status=400)
    try:
        from modules.fetch_parallel import fetch_many
        res = fetch_many([
            ("basic", lambda: _w4b_basic(code)),
            ("spot", lambda: _w4b_spot(code)),
            ("kline", lambda: _w4b_kline(code, period)),
        ])
    except Exception:  # noqa: BLE001 - 并发行异常：三源全体降级（诚实返回 null）
        res = {}
    basic = res.get("basic")
    spot = res.get("spot")
    kline = res.get("kline")
    bdict = basic if isinstance(basic, dict) else {}
    fields = _w4c_compare_metrics(basic, spot, kline)
    date = _w4b_kline_date(kline) or _w4b_spot_date(spot)
    data = {
        "code": code,
        "name": _w4b_str(bdict.get("name")),
        "industry": _w4b_str(bdict.get("industry")),
        "period": period,
        "date": date,
        **fields,
        "note": _W4C_NOTE,
    }
    return ok(data=_sanitize(data), message="compare-one")


@bp.get("/research-deep")
@jwt_required
def research_deep():
    """24 页 deep 子视图的轻量同步技术面（price/pe_ttm/pb/market_cap + 技术字段）。

    T-1305：老板「指标太少」→ 在原有 10 项基础上补 8 项真实可算字段：涨跌幅/今日高低/
    成交额/量比/52 周高低/距 52 周高点；spot 缺失时涨跌幅与高低回退 K 线末根，52 周区间
    由 K 线 recent 250 根的最高价/最低价算（为 0 或缺失一律 None，绝不补 0 或拿量能自算）。

    GET /api/v2/read/research-deep?code=600519。复用 _w4b_basic/_w4b_spot/_w4b_kline
    三源并行；pb / turnover（换手率）来自腾讯单票快照 _qq_spot_single，取不到为 null
    （市净率 0 无业务意义也视为无效；换手率 0 是合法真实值保留）。
    旧 24 页 56 键 analysis_engine 异步深度分析**本轮不接入**，deep_analysis_available
    诚实标注为 false（前端据实展示豁免卡，不造假）。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    try:
        from modules.fetch_parallel import fetch_many
        # 四源并行。曾接入的第四源 _w4b_financial(code, "income") 输出不被任何字段
        # 消费（财报三表无 pb 估值），纯属白拉一次 akshare——已砍掉；现第四源改为
        # _qq_spot_single（腾讯单票快照），为 pb / turnover 提供真实数据。
        res = fetch_many([
            ("basic", lambda: _w4b_basic(code)),
            ("spot", lambda: _w4b_spot(code)),
            ("kline", lambda: _w4b_kline(code, "daily")),
            ("qq", lambda: _qq_spot_single(code)),
        ])
    except Exception:  # noqa: BLE001
        res = {}
    basic = res.get("basic")
    spot = res.get("spot")
    kline = res.get("kline")
    qq = res.get("qq") if isinstance(res.get("qq"), dict) else {}
    # 市净率 0 无业务意义 -> None；换手率 0 是合法真实值必须保留
    _qq_pb = _w4b_num(qq.get("市净率"))
    if _qq_pb == 0:
        _qq_pb = None
    bdict = basic if isinstance(basic, dict) else {}
    tech = _w4c_deep_tech(kline)
    quote = _w4c_deep_quote(spot, kline)
    # T-1306：现价优先取当日实时快照（与涨跌幅同源），基本面源缺价时不再显示「—」
    # （实测 601318 的 get_fundamentals 不回 price，页面现价空但涨跌幅有值，自相矛盾）。
    _spot_cur = _w4b_num(spot.get("current")) if isinstance(spot, dict) else None
    _price = _spot_cur if _spot_cur not in (None, 0) else _w4b_num(bdict.get("price"))
    date = _w4b_kline_date(kline) or _w4b_spot_date(spot)
    data = {
        "code": code,
        "name": _w4b_str(bdict.get("name")),
        "industry": _w4b_str(bdict.get("industry")),
        "date": date,
        # ── 行情（当日 + 52 周区间）：spot 优先，缺失回退 K 线，全缺为 null ──
        "price": _price,
        "change_pct": quote["change_pct"],
        "high": quote["high"],
        "low": quote["low"],
        "amount": quote["amount"],              # 成交额（亿元）
        # 腾讯单票快照「量比」；取不到 -> null（不拿成交量自算，避免口径混用）
        "volume_ratio": _w4b_num(qq.get("量比")),
        # ── 估值 / 规模 ──
        "pe_ttm": _w4b_num(bdict.get("pe_ttm")),
        "pb": _qq_pb,  # 腾讯单票快照「市净率」；取不到或为 0 -> null，不补值
        "market_cap": _w4b_num(bdict.get("market_cap")),
        # ── 均线 / 波动 / 换手 ──
        "ma5": tech.get("ma5"),
        "ma10": tech.get("ma10"),
        "ma20": tech.get("ma20"),
        "ma60": tech.get("ma60"),
        "amplitude": tech.get("amplitude"),
        "turnover": _w4b_num(qq.get("换手率")),  # 腾讯单票快照「换手率」；取不到 -> null，0 保留
        # ── 52 周技术位 ──
        "high_52w": quote["high_52w"],
        "low_52w": quote["low_52w"],
        "drawdown_52w": quote["drawdown_52w"],
        "deep_analysis_available": False,
        "note": _W4C_NOTE + "；轻量同步技术面（价格/涨跌幅/高低/成交额/量比/PE/市值/均线/振幅/52 周区间）已返回，pb/换手率/量比来自腾讯单票快照（取不到为 null）；56 键异步深度分析暂未接入，可走 POST /api/tasks type=analysis",
    }
    return ok(data=_sanitize(data), message="research-deep")


@bp.get("/stock-intraday")
@jwt_required
def stock_intraday():
    """个股分时薄封装（复用底层 get_stock_intraday_sina 新浪分钟 K 线）。

    GET /api/v2/read/stock-intraday?code=600519。返回 {code, date, rows:[...], note}；
    rows 列名原样（time/open/high/low/close/volume/amount），缺失->[]；date = 分时
    trade_date（权威），缺失->null。底层源存在，故不走 not_found；仅当整取数失败/空时
    诚实返回 rows=[]、date=null（status 仍 ok，绝不 500 / 编造）。

    prev_close（昨收基准价）：取底层 fetcher 返回的元组第 2 位，用于前端画昨收基准虚线；
    取不到 -> null（前端据此不画基准线并如实标注），绝不补 0 / 不用当日首笔开盘冒充。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    try:
        from modules.fetch_parallel import fetch_many
        res = fetch_many([("intraday", lambda: _w4c_intraday(code))])
    except Exception:  # noqa: BLE001
        res = {}
    got = res.get("intraday")
    df, prev_close, trade_date = got if isinstance(got, tuple) and len(got) == 3 else (None, None, None)
    rows = []
    date = trade_date or None
    if df is not None and hasattr(df, "columns") and len(df):
        try:
            rows = df.to_dict(orient="records")  # 列名原样透出，不重命名、不补值
        except Exception:  # noqa: BLE001
            rows = []
    data = {
        "code": code,
        "date": date,
        "rows": rows,
        "prev_close": _w4b_num(prev_close),
        "note": _W4C_NOTE + "；分时底层复用 get_stock_intraday_sina（新浪分钟K线），缺失->rows=[]、date=null，绝不编造；prev_close 取底层昨收（取不到->null，绝不补 0）",
    }
    return ok(data=_sanitize(data), message="stock-intraday")


# ───────────── v2 个股研究页：名称/简介 + 打分系统（只读）─────────────
# 契约由前端 Zod schema 逐字约定：data 字段一个不多一个不少，缺失一律 null，
# 禁止补 0 / 补 50 / 编造 patterns，date 一律权威数据日、取不到 null 禁 now()。
_SP_NOTE = "名称来自本地股票池/简介来自同花顺实时;逐字段独立降级,缺失为 null 不补值"
_TS_NOTE_BASE = (
    "技术面与多周期画像均取现有日K线纯函数计算（full_analysis / overall_technical_score / "
    "SignalEngine.technical_profile），无新增网络源；SignalEngine 只用其纯计算方法、"
    "不实例化（跳过会拉 StockFetcher/EventMiner/... 的 __init__）；"
    "date 为 K 线末根真实数据日，取不到为 null，绝不用 now()"
)


def _sp_name_from_pool(code):
    """本地股票池水合名称：建 code->name 映射，尾6位归一 str(sym)[-6:].zfill(6)。本地只读零网络。"""
    try:
        from ..services.stock_pool_fallback import load_stock_pool
        pool = load_stock_pool()
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 本地池不可读时返回 None，上层按空态处理，不伪造结果
        return None
    for it in pool or ():
        if not isinstance(it, dict):
            continue
        sym = str(it.get("code") or "")
        if sym[-6:].zfill(6) == code:
            return _w4b_str(it.get("name"))
    return None


def _sp_fundamentals(code):
    """get_fundamentals(code) 原始 dict（复用 _w4b_basic 多源降级语义），异常/非 dict -> {}。"""
    try:
        d = _w4b_basic(code)
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 取数异常返回空字典，上层逐字段 null，不伪造结果
        return {}


def _sp_board(code):
    """由代码派生板块名（纯函数 modules.market_utils.board_name），异常 -> None。"""
    try:
        from modules.market_utils import board_name
        return board_name(code) or None
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 派生失败返回 None，上层按空态处理，不伪造结果
        return None


def _sp_core_business(code):
    """同花顺主营业务（StockFetcher.get_core_business，此前 backend 零引用、本轮首次 API 化）。

    底层取不到返回 ''，异常也可能；此处保留原始返回，由端点统一规整为 None。
    绝不用 industry 顶替、绝不编造简介。

    进程级 TTL 1h 缓存（cache_utils.cached_ttl 收口）：同花顺零缓存直连是
    stock-profile 四路取数里最慢的一路。诚实边界：''（同花顺取不到）与异常
    （None）一致按空结果处理——不缓存，避免瞬时失败锁 1h，端点对 ''/None 的
    规整语义不变（均输出 null）。
    """
    from modules.cache_utils import cached_ttl

    def _fetch():
        try:
            from ..api.market_routes import get_fetcher
            v = get_fetcher().get_core_business(code)
        except Exception:  # noqa: BLE001
            # ui_audit_exempt: 已知静默降级 — 取数异常返回 None，上层按空态处理，不伪造结果
            return None
        # '' 与 None 同为「取不到」：统一成 None 走 skip_empty（不缓存），透传语义等价
        return v if isinstance(v, str) and v.strip() else None

    from modules.cache_utils import SP_CORE_TTL
    return cached_ttl(SP_CORE_TTL, f"sp_core_business_{code}", _fetch, skip_empty=True)


def _sp_concept(code):
    """个股概念兜底（A3-E7）：v1 pages/10._get_stock_concept 抽到 modules.stock_concept。

    仅取 concept 字段（industry 仍由 fundamentals 提供，避免两套口径打架）；
    取不到（异常 / 两路皆空）→ None，绝不编概念。1h TTL 与 core_business 同款，
    skip_empty=True 防瞬时失败锁死缓存。
    """
    from modules.cache_utils import cached_ttl

    def _fetch():
        try:
            from modules.stock_concept import get_stock_concept

            info = get_stock_concept(code)
            value = info.get("concept") if isinstance(info, dict) else None
            return value if isinstance(value, str) and value.strip() else None
        except Exception:  # ui_audit_exempt: 已知静默降级 — 取不到概念按 None 处理，不伪造  # noqa: BLE001
            return None

    from modules.cache_utils import SP_CORE_TTL
    return cached_ttl(SP_CORE_TTL, f"sp_concept_{code}", _fetch, skip_empty=True)


def _sp_fund_date(fund):
    """get_fundamentals 自带数据日 -> 'YYYY-MM-DD' | None；无该字段则 None，禁 now() 兜底。"""
    if not isinstance(fund, dict):
        return None
    for key in ("date", "trade_date", "datetime", "as_of", "update_date", "数据日期"):
        v = fund.get(key)
        if v in (None, ""):
            continue
        s = str(v)[:10]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return s
    return None


@bp.get("/stock-profile")
@jwt_required
def stock_profile():
    """GET /api/v2/read/stock-profile?code=600519 —— 个股名称/简介信息卡。

    data 字段全集逐字约定：code/name/industry/board/core_business/price/market_cap/
    date/note/concept。
    五路取数（本地池名称 / fundamentals / 板块派生 / 同花顺主营业务 / 概念兜底）
    独立并发，逐字段独立降级；core_business 同花顺取不到 -> None，concept 两路兜底
    取不到 -> None，绝不编造。
    date 取 fundamentals 自带数据日，取不到 null，禁 now()。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    try:
        from modules.fetch_parallel import fetch_many
        res = fetch_many([
            ("name", lambda: _sp_name_from_pool(code)),
            ("fund", lambda: _sp_fundamentals(code)),
            ("board", lambda: _sp_board(code)),
            ("core", lambda: _sp_core_business(code)),
            ("concept", lambda: _sp_concept(code)),
        ])
    except Exception:  # noqa: BLE001 - 并发行本身异常：四源全体降级（诚实返回 null）
        res = {}
    fund = res.get("fund") if isinstance(res.get("fund"), dict) else {}
    data = {
        "code": code,
        "name": _w4b_str(res.get("name")),
        "industry": _w4b_str(fund.get("industry")),
        "board": _w4b_str(res.get("board")),
        # 失败契约：同花顺取不到（底层 '' 或异常 None）-> None，绝不补 '' / 编造
        "core_business": _w4b_str(res.get("core")),
        "price": _w4b_num(fund.get("price")),
        "market_cap": _w4b_num(fund.get("market_cap")),
        "date": _sp_fund_date(fund),
        "note": _SP_NOTE,
        "concept": _w4b_str(res.get("concept")),
    }
    return ok(data=_sanitize(data), message="stock-profile")


def _sp_tech_block(df):
    """full_analysis + overall_technical_score -> contract dict | None。

    整块失败（无 df / full_analysis 抛异常）-> None；子项失败 -> 对应 null / patterns=[]。
    三维全失败时 overall=None（绝不补 50）；overall 仅在至少一维有真值时按底层算法合成。
    """
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        return None
    try:
        from modules.technical import full_analysis, overall_technical_score
        got = full_analysis(df)
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 计算异常返回 None，上层按空态处理，不伪造结果
        return None
    if not isinstance(got, dict):
        return None

    def _score(block, key):
        if not isinstance(block, dict) or "error" in block:
            return None
        return _w4b_num(block.get(key))

    trend = _score(got.get("trend"), "trend_score")
    momentum = _score(got.get("momentum"), "momentum_score")
    volume = _score(got.get("volume"), "volume_price_score")

    patterns = []
    raw_patterns = got.get("patterns")
    if isinstance(raw_patterns, list):
        for p in raw_patterns:
            nm = _w4b_str(p.get("name")) if isinstance(p, dict) else _w4b_str(p)
            if nm:
                patterns.append(nm)

    if any(s is not None for s in (trend, momentum, volume)):
        try:
            overall = _w4b_num(overall_technical_score(trend, momentum, volume))
        except Exception:  # noqa: BLE001
            # ui_audit_exempt: 已知静默降级 — 合成异常返回 None，上层按空态处理，不伪造结果
            overall = None
    else:
        overall = None  # 三维全失败 -> null，绝不补 50
    return {"trend": trend, "momentum": momentum, "volume": volume,
            "patterns": patterns, "overall": overall}


def _sp_periods_block(df):
    """多周期画像：复用 SignalEngine.technical_profile 的纯逻辑，零网络。

    已核实（signal.py:118-223）该函数只调用 self._score_by_return / _stable_offset /
    _clamp（三者均为 @staticmethod），不读任何实例状态。故用 object.__new__ 生成
    未初始化实例，跳过 __init__ 中 StockFetcher/EventMiner/SentimentAnalyzer/
    KeywordExtractor 等重型依赖，实现「直接调纯逻辑、零新增网络源」。异常 -> None。
    """
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        return None
    try:
        from modules.signal import SignalEngine
        engine = object.__new__(SignalEngine)
        prof = engine.technical_profile(df)
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 画像计算异常返回 None，上层按空态处理，不伪造结果
        return None
    if not isinstance(prof, dict):
        return None
    return {
        "short": _w4b_num(prof.get("short")),
        "mid": _w4b_num(prof.get("mid")),
        "long": _w4b_num(prof.get("long")),
        "composite": _w4b_num(prof.get("composite")),
    }


@bp.get("/technical-score")
@jwt_required
def technical_score():
    """GET /api/v2/read/technical-score?code=600519 —— 个股技术面打分系统。

    data 字段全集逐字约定：code/technical/periods/date/note。
    technical = full_analysis 的 trend/momentum/volume/patterns + overall 加权分；
    periods = SignalEngine.technical_profile 的 short/mid/long/composite（纯计算、零网络）。
    任一块异常 -> 对应字段 null，note 据实注明；date 为 K 线末根真实日，取不到 null 禁 now()。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    try:
        from modules.fetch_parallel import fetch_many
        res = fetch_many([("kline", lambda: _w4b_kline(code, "daily"))])
    except Exception:  # noqa: BLE001 - 并发行本身异常：K线降级为 None
        res = {}
    df = res.get("kline")
    try:
        tech = _sp_tech_block(df)
    except Exception:  # noqa: BLE001 - 兜底：任一块意外异常也不 500，诚实 null
        # ui_audit_exempt: 已知静默降级 — 计算异常返回 None，上层按空态处理，不伪造结果
        tech = None
    try:
        periods = _sp_periods_block(df)
    except Exception:  # noqa: BLE001 - 兜底：任一块意外异常也不 500，诚实 null
        # ui_audit_exempt: 已知静默降级 — 计算异常返回 None，上层按空态处理，不伪造结果
        periods = None
    note = _TS_NOTE_BASE
    if tech is None:
        note += "；技术面计算失败或无有效K线，technical=null，不补值"
    if periods is None:
        note += "；多周期画像计算失败或无有效K线，periods=null，不补值"
    data = {
        "code": code,
        "technical": tech,
        "periods": periods,
        "date": _w4b_kline_date(df),
        "note": note,
    }
    return ok(data=_sanitize(data), message="technical-score")


# ───────────── 指数行情只读端点（index-quotes / index-kline）─────────────
# 与 W4-B/W4-C 同款红线：@jwt_required + 统一 ok/fail 信封；code 用 ^(sh|sz)\d{6}$ 校验；
# 多源 fetch_many；异常/空降级为 null/[]，绝不 500、绝不补 0；date 为权威数据日，绝不 now()。
#
# ⚠️ V8 进程隔离（2026-11-10 真后端浏览器联调抓到的高危缺陷，勿回退）：
#   akshare 新浪日线底层会实例化 py_mini_racer(V8)。原先 _w4x_index_daily 在 Flask
#   进程内被 fetch_many 多线程并发直调，触发 V8 native FATAL
#   ([FATAL:partition_address_space.cc(243)] Check failed)，try/except 捕获不到，
#   直接杀死整个后端进程；Dashboard "/" 顺带打 index-quotes，真实用户打开首页即打挂 5050。
#   现在所有 akshare 日线调用一律走 _index_daily_worker.py 的独立解释器子进程，
#   Flask 进程只做「JSON -> DataFrame」，绝不 import akshare。
#   子进程崩溃 / 超时 → 对应指数诚实降级为 None，后端进程存活。
_INDEX_DEFS = [
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
    ("sz399006", "创业板指"),
    ("sh000016", "上证50"),
    ("sh000300", "沪深300"),
]

_INDEX_WORKER = Path(__file__).with_name("_index_daily_worker.py")
# REQ_TIMEOUT(10) < CALL_TIMEOUT_CAP(12)：worker 必须早于 fetch_many 整批超时收口。
_INDEX_WORKER_TIMEOUT = max(2.0, CALL_TIMEOUT_CAP - 2.0)
_INDEX_DAILY_TTL = 60.0       # 日线快照短缓存：避免每页都拉起一次解释器
_INDEX_DAILY_CACHE: dict[str, tuple[float, object]] = {}
_INDEX_DAILY_LOCK = threading.Lock()
_INDEX_DAILY_LOGGER = logging.getLogger(__name__)


def _w4x_index_daily_batch(symbols):
    """在独立解释器里批量取指数日线 -> {symbol: [records]}；失败/崩溃返回 {} 或子集。

    这是**唯一**允许触发 akshare 新浪日线的入口。父进程边界：
      · timeout：硬超时后 kill 子进程，已 flush 的前序 NDJSON 行仍解析使用；
      · returncode != 0（native FATAL / segfault）：不抛异常，保留已取到的行；
      · stdout 非协议行（akshare 日志）忽略；缺列 / 坏行只让该只缺失。
    绝不补 0、绝不把「取数失败」伪装成有数据。
    """
    if not symbols:
        return {}
    payload = json.dumps([s for s in symbols if isinstance(s, str) and s])
    kwargs = {
        "capture_output": True,
        "text": True,
        "timeout": _INDEX_WORKER_TIMEOUT,
        "cwd": str(_ROOT),
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run([sys.executable, str(_INDEX_WORKER), payload], **kwargs)
        stdout = proc.stdout or ""
        if proc.returncode != 0:
            _INDEX_DAILY_LOGGER.warning(
                "[index-daily] 子进程异常退出 rc=%s（V8 native 崩溃已隔离，父进程存活）；stderr=%s",
                proc.returncode, (proc.stderr or "")[-300:])
    except subprocess.TimeoutExpired as exc:
        raw = exc.stdout
        stdout = raw if isinstance(raw, str) else (
            raw.decode("utf-8", "ignore") if isinstance(raw, bytes) else "")
        _INDEX_DAILY_LOGGER.warning("[index-daily] 子进程超时 %.1fs（已 kill，父进程存活）",
                                    _INDEX_WORKER_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - 拉不起解释器时也只做诚实降级
        _INDEX_DAILY_LOGGER.warning("[index-daily] 子进程启动失败：%s: %s",
                                    type(exc).__name__, exc)
        return {}
    out: dict[str, list] = {}
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            rec = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(rec, dict):
            continue
        sym, rows = rec.get("symbol"), rec.get("rows")
        if isinstance(sym, str) and isinstance(rows, list):
            out[sym] = rows
    return out


# akshare 列名口径兼容映射（与 backend/api/_index_daily_worker.py 保持一致；
# 该文件禁止在 Flask 进程内 import，故此处独立维护同表）
_W4X_EN2CN_COLS = {
    "date": "日期",
    "open": "开盘",
    "close": "收盘",
    "high": "最高",
    "low": "最低",
    "volume": "成交量",
}


def _w4x_rows_to_df(rows):
    """子进程 rows -> DataFrame | None；列名兼容英文（akshare 1.19.1 date/open/...）
    与中文（旧版 日期/开盘/...），无收盘列（无法算涨跌）一律诚实返 None。"""
    try:
        cand = pd.DataFrame(rows)
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: rows 结构异常返回 None 是诚实降级，上层按无 K 线处理
        return None
    if len(cand) == 0:
        return None
    rename = {}
    for c in cand.columns:
        cn = _W4X_EN2CN_COLS.get(str(c).strip().lower())
        if cn and cn not in cand.columns:
            rename[c] = cn
    if rename:
        cand = cand.rename(columns=rename)
    return cand if "收盘" in cand.columns else None


def _w4x_index_daily(symbol):
    """单只指数日线 -> DataFrame | None（异常/空/子进程崩溃一律诚实降级）。

    单飞（single-flight）+ 短 TTL：fetch_many 的 5 个并发线程只触发**一次**子进程，
    其余线程等锁后命中缓存，避免起 5 个解释器把 12s 整批预算打空。
    缓存的是权威日线（date 来自数据本身，绝不 now()），不是伪造数据。
    """
    now = time.monotonic()
    with _INDEX_DAILY_LOCK:
        hit = _INDEX_DAILY_CACHE.get(symbol)
        if hit is not None and (now - hit[0]) < _INDEX_DAILY_TTL:
            return hit[1]
        batch_symbols = [code for code, _ in _INDEX_DEFS]
        if symbol not in batch_symbols:
            batch_symbols.append(symbol)
        try:
            frames = _w4x_index_daily_batch(batch_symbols)
        except Exception:  # noqa: BLE001 - 取数框架级异常：整体降级，不 500
            frames = {}
        for code in batch_symbols:
            rows = frames.get(code)
            df = _w4x_rows_to_df(rows) if rows else None
            _INDEX_DAILY_CACHE[code] = (now, df)
        return _INDEX_DAILY_CACHE[symbol][1]


def _w4x_index_quote(symbol, name):
    """单指数最新报价：当前收盘、昨收、涨跌额、涨跌幅、数据日。取不到 -> 全 None。"""
    df = _w4x_index_daily(symbol)
    if df is None or "收盘" not in df.columns or len(df) == 0:
        return {"code": symbol, "name": name, "current": None, "prev_close": None,
                "change": None, "change_pct": None, "date": None}
    try:
        d = df.sort_values("日期") if "日期" in df.columns else df
        last = d.iloc[-1]
        prev = d.iloc[-2] if len(d) >= 2 else None
        cur = _w4b_num(last.get("收盘"))
        pc = _w4b_num(prev.get("收盘")) if prev is not None else None
        chg = None if (cur is None or pc is None) else round(cur - pc, 4)
        pct = None if (chg is None or not pc) else round(chg / pc * 100, 2)
        date = _w4b_kline_date(d)
        return {"code": symbol, "name": name, "current": cur, "prev_close": pc,
                "change": chg, "change_pct": pct, "date": date}
    except Exception:  # noqa: BLE001
        return {"code": symbol, "name": name, "current": None, "prev_close": None,
                "change": None, "change_pct": None, "date": None}


@bp.get("/index-quotes")
@jwt_required
def index_quotes():
    """主要指数实时报价（外部卡片视角）：上证/深证/创业板/上证50/沪深300。
    GET /api/v2/read/index-quotes。逐指数独立取数、独立降级；全失败时 5 项仍在 items 中，
    但 current/change/date 等字段全为 null（诚实占位，不补 0、不删项），并附 note。
    """
    try:
        from modules.fetch_parallel import fetch_many
        res = fetch_many([
            (code, lambda c=code, n=name: _w4x_index_quote(c, n)) for code, name in _INDEX_DEFS
        ])
    except Exception:  # noqa: BLE001
        res = {}
    items = []
    for code, name in _INDEX_DEFS:
        q = res.get(code)
        if not isinstance(q, dict):
            q = {"code": code, "name": name, "current": None, "prev_close": None,
                 "change": None, "change_pct": None, "date": None}
        items.append(q)
    data = {"items": items, "note": _W4C_NOTE}
    return ok(data=_sanitize(data), message="index-quotes")


@bp.get("/index-kline")
@jwt_required
def index_kline():
    """指数日线 K 线（点击卡片打开详情弹窗的数据源）。
    GET /api/v2/read/index-kline?code=sh000001&limit=120。
    rows 英文列 date/open/high/low/close/volume（与 stock-kline 同源，前端 KLineChart 共用）；
    date = 最后一根权威数据日，空则 null。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"(sh|sz)\d{6}", code or ""):
        return fail(message="code 非法（须为 sh/sz + 6 位数字指数代码）",
                    code="invalid_param", http_status=400)
    limit = _w4b_limit(120)
    df = _w4x_index_daily(code)
    rows, date = _w4x_index_kline_rows(df, limit)
    data = {"code": code, "rows": rows, "date": date, "note": _W4C_NOTE}
    return ok(data=_sanitize(data), message="index-kline")


def _w4x_index_kline_rows(df, limit):
    """指数日线 -> 英文列 rows；中文列（日期/开盘/收盘/最高/最低/成交量）映射为
    date/open/close/high/low/volume（与 _w4b_kline_rows 同款红线：date 升序、tail(limit)、date 权威）。"""
    if df is None or not hasattr(df, "columns") or len(df) == 0:
        return [], None
    if "日期" not in df.columns or "收盘" not in df.columns:
        return [], None
    rename = {"日期": "date", "开盘": "open", "收盘": "close", "最高": "high", "最低": "low", "成交量": "volume"}
    try:
        d = df.rename(columns=rename).copy()
        d = d.sort_values("date")
        last = str(d["date"].iloc[-1])[:10] or None
        d = d.tail(limit).copy()
        for col in ("open", "high", "low", "close", "volume"):
            if col not in d.columns:
                d[col] = None
        d["date"] = d["date"].apply(lambda x: str(x)[:10])
        return d[["date", "open", "high", "low", "close", "volume"]].to_dict(orient="records"), last
    except Exception:  # noqa: BLE001
        return [], None


# ───────────── 因子分析（G3：IC/IR、分层收益、多空组合）─────────────
# 契约（与 W4-B/C 同款红线）：@jwt_required + 统一 ok/fail 信封；codes 用 ^\d{6}$ 校验、
# 逗号分隔（≤50）；days/n_layers/forward 经钳制；多标的取数走 fetch_many（整批超时，不阻塞）；
# 任一标的取数失败仅计入 errs，不整页 500、不编造；有效标的 < 3 时**诚实**返回
# status=error（insufficient_data），绝不补零 / 用 < 3 只硬算结论。
# 复用 modules.factor_analysis 纯函数（rank_ic/ic_series/ic_summary/layered_returns/
# cumulative/long_short/build_panels）——逻辑零改动，仅做编排与序列化。
_FA_NOTE = (
    "逐标的独立取数、独立降级；缺失为 null 且不补 0；有效标的<3 不给出因子结论"
    "（与 modules.factor_analysis.build_panels 诚实红线一致）。"
)
_FA_FACTORS = ("momentum", "reversal", "volatility", "turnover")


def _fa_int(raw, name, default, lo, hi):
    """整参校验（T-1361）：缺省 -> default；非法 / 越界 -> (None, 400 error)。

    factor-analysis 的 days/n_layers/forward 专用：此前 days=5 按 20 算、days=abc 静默
    回落 250——用户以为看的是自己那段，实际口径被悄悄改过。现与 _picker_int 同口径：
    显式给错就 400，缺省才用默认。market_panorama 的 k 不在这里（独立钳制，见该端点）。
    """
    if raw is None or str(raw).strip() == "":
        return default, None
    try:
        v = int(str(raw).strip())
    except (TypeError, ValueError):
        return None, fail(message=f"{name} 非法（须为整数）", code="invalid_param", http_status=400)
    if v < lo or v > hi:
        return None, fail(message=f"{name} 超出范围（{lo}~{hi}）", code="invalid_param", http_status=400)
    return v, None


def _fa_fetch_hist_factory(res):
    """把 fetch_many 的产出包成 build_panels 期望的 fetch_hist(code) callable。"""
    def _fetch(code):
        df = res.get(code)
        return df if hasattr(df, "columns") and len(df) else None
    return _fetch


@bp.get("/factor-analysis")
@jwt_required
def factor_analysis():
    """因子分析（IC/IR、分层收益、多空组合）。

    GET /api/v2/read/factor-analysis?codes=600519,000001,300750&days=250&factor=momentum&n_layers=5&forward=1
    复用 modules.factor_analysis 纯函数 + page_utils.hist_cached 实时取数；返回三层图表数据
    （IC 序列 / 分层累计 / 多空累计）+ IC 汇总 + 取数错误清单。

    有效标的 < 3 或全取数失败 → 诚实 status=error（insufficient_data），前端据实渲染「数据不足」，
    不补零 / 不编造。date = IC 序列末根权威日期（取不到 null，绝不 now()）。
    """
    raw_codes = (request.args.get("codes") or "").strip()
    codes = [c.strip() for c in raw_codes.split(",") if re.fullmatch(r"\d{6}", c.strip())] if raw_codes else []
    # T-1361：完全不传 codes 才给演示标的（首页联调）；显式传了但一只都不匹配
    # （如 ?codes=abc）→ 400，不再静默换成茅台/平安/宁德——否则「没指定」与「全非法」不可区分。
    if raw_codes and not codes:
        return fail(message="codes 非法（须为逗号分隔的 6 位数字代码，如 600519,000001）",
                    code="invalid_param", http_status=400)
    if not codes:
        codes = ["600519", "000001", "300750"]
    if len(codes) > 50:
        return fail(message="codes 过多（≤50）", code="invalid_param", http_status=400)

    days, err = _fa_int(request.args.get("days"), "days", 250, 20, 1000)
    if err:
        return err
    factor = (request.args.get("factor") or "momentum").strip()
    if factor not in _FA_FACTORS:
        factor = "momentum"
    n_layers, err = _fa_int(request.args.get("n_layers"), "n_layers", 5, 2, 10)
    if err:
        return err
    forward, err = _fa_int(request.args.get("forward"), "forward", 1, 1, 20)
    if err:
        return err

    # 逐只日线：fetch_many 共享有界池 + 整批超时（避免单标的 akshare 阻塞拖垮整体）。
    try:
        from modules import page_utils
        from modules.fetch_parallel import fetch_many
        res = fetch_many(
            [(c, (lambda c=c: page_utils.hist_cached(c))) for c in codes],
            timeout=CALL_TIMEOUT_CAP,
        )
    except Exception:  # noqa: BLE001 - 并发行异常：全体降级（诚实返回 null）
        res = {}
    fetch_hist = _fa_fetch_hist_factory(res)

    try:
        from modules.factor_analysis import build_panels, cumulative, ic_series, ic_summary, layered_returns, long_short
        fp, ret, errs = build_panels(codes, days, factor, fetch_hist)
    except Exception as e:  # noqa: BLE001 - 纯函数异常：诚实降级，不 500
        return fail(message=f"因子分析计算失败：{type(e).__name__}: {e}", code="compute_error", http_status=200)

    # 诚实红线：有效标的 < 3 → 不给出结论（与 V1 71 页一致）。
    if fp is None or ret is None:
        return fail(
            message="有效标的不足 3 只或取数全部失败，无法得出因子结论",
            code="insufficient_data", http_status=200,
        )

    ic = ic_series(fp, ret, forward)
    summary = ic_summary(ic)
    layered = layered_returns(fp, ret, n_layers, forward)
    layered_cum = cumulative(layered)
    ls = long_short(layered)
    ls_cum = ((1 + ls.fillna(0)).cumprod() - 1) if len(ls) else ls

    def _series_to_rows(s):
        out = []
        for d, v in s.items():
            out.append({"date": str(d)[:10], "ic": (None if (v is None or (isinstance(v, float) and math.isnan(v))) else float(v))})
        return out

    ic_rows = _series_to_rows(ic)
    # 分层累计：columns 为层号(0..n-1)，转字符串键 + NaN/Inf → None。
    layered_rows = []
    for d, row in layered_cum.iterrows():
        rec = {"date": str(d)[:10]}
        for col in layered_cum.columns:
            v = row[col]
            rec[str(col)] = None if (v is None or (isinstance(v, float) and math.isnan(v))) else float(v)
        layered_rows.append(rec)
    ls_rows = _series_to_rows(ls_cum) if len(ls_cum) else []

    # 实际分层数以分层收益的真实列数为准：qcut(duplicates="drop") 在样本少于
    # 请求层数时会自然少分（如 4 只标的配 5 层 → 4 层）。诚实回传，前端显示真实层数。
    n_layers_used = int(layered.shape[1]) if layered is not None and not layered.empty else 0
    layer_note = ""
    if n_layers_used and n_layers_used < n_layers:
        layer_note = (
            f"有效标的不足，分层数由请求的 {n_layers} 层按实际数据收敛为 {n_layers_used} 层；"
            "未伪造不存在的层。"
        )
    elif n_layers_used == 0:
        layer_note = "有效标的不足或截面差异不够，分层/多空结论不可用（不补零、不伪造）。"

    data = {
        "codes": codes,
        "days": days,
        "factor": factor,
        "forward": forward,
        "n_layers": n_layers,
        "n_layers_used": n_layers_used,
        "layer_note": layer_note,
        "ic_series": ic_rows,
        "ic_summary": summary,
        "layered_cum": layered_rows,
        "long_short_cum": ls_rows,
        "errs": [[c, r] for c, r in errs],
        "date": ic_rows[-1]["date"] if ic_rows else None,
        "note": _FA_NOTE,
    }
    return ok(data=_sanitize(data), message="factor-analysis")


# ───────── 策略回测（G3：单标的多因子 / 均线 / 事件驱动回测）─────────
# 契约（与 W4-B/C 同款红线）：@jwt_required + 统一 ok/fail 信封；ticker 用 ^\d{6}$ 校验；
# strategy 限定 event_driven / ma_cross / multi_factor（非法回落 multi_factor）；
# start/end 用 ^\d{4}-\d{2}-\d{2}$ 校验（缺失回落演示窗口）；整段 Backtester.run 套
# run_with_timeout(CALL_TIMEOUT_CAP) 硬边界，绝不因实时取数阻塞拖垮整体；
# 取数为空（df.empty）→ 诚实 status=error（insufficient_data），不补零、不编造；
# NaN/Inf 经 _sanitize 转 null，前端据实渲染「—」/「数据不足」。
_BT_NOTE = (
    "单标的独立回测；取数为空时诚实返回 insufficient_data 而非补零曲线；"
    "total_return/sharpe/win_rate 等口径与 modules.backtest.BacktestResult 一致。"
)
_BT_STRATEGIES = ("event_driven", "ma_cross", "multi_factor", "dual_trend")
_DAILY_PICKER_STRATEGIES = ("multi_factor", "dual_trend")
_DAILY_PICKER_TIMEOUT = 180  # 每日选股批量回测：池子评分重计算，单独放宽硬边界


class _PickerUnavailable(Exception):
    """每日选股回测拿不到可用结果：**不写缓存**，把原因原样透给前端。"""


def _picker_cache_key(params: dict) -> str:
    """回测结果缓存键（参数全量入键：任一参数变化都必须重算）。"""
    return "backtest_daily_picker:" + "|".join(f"{k}={params[k]}" for k in sorted(params))


def _build_daily_picker_payload(params: dict) -> dict:
    """跑一次每日选股回测并组装契约 payload（成功结果可进缓存）。

    T-1302：这个端点此前无任何缓存，且整批取数用 12s 单次调用边界兜 100 只股票，
    结果恒定是「等 12~13s → 说没有股票通过过滤」。改进：
    - 取数预算放宽到 ``backtest._PICKER_FETCH_BUDGET``（90s，外层仍 180s 封顶）；
    - 编织好的结果由调用方按 ``TTL_TIERS["fundamental"]``（30 分钟）缓存——
      历史回测在同一参数下是确定性的，数据日频更新，30 分钟内复用不降级可信度；
    - 失败一律抛 ``_PickerUnavailable``（不缓存，下次诚实重算）。
    """
    from modules.backtest import Backtester
    from modules.timeout_exec import run_with_timeout

    res = run_with_timeout(
        lambda: Backtester().daily_picker_backtest(
            start=params["start"], end=params["end"],
            stock_pool_size=params["stock_pool_size"], top_k=params["top_k"],
            hold_days=params["hold_days"], min_score=params["min_score"],
            max_workers=params["max_workers"], strategy=params["strategy"],
        ),
        timeout=_DAILY_PICKER_TIMEOUT,
    )
    if res is None:
        raise _PickerUnavailable("选股回测执行失败或超时（详见后端日志），未产生结果")
    if getattr(res, "returns_df", None) is None or res.returns_df.empty:
        raise _PickerUnavailable("未产生有效数据，请扩大日期范围或增加股票池大小")

    highlight_cols = ("date", "code", "name", "score", "buy_price", "sell_price",
                      "hold_return_pct", "rsi2", "rsi14", "reasons")
    top_k = params["top_k"]
    latest = res.latest_picks(n=top_k)
    prev = res.prev_picks(n=top_k)
    returns = _picker_rows(res.returns_df, ("date", "cumulative_return_pct", "avg_return_pct"))
    picks_all = res.picks_df.sort_values("date", ascending=False) if "date" in res.picks_df.columns else res.picks_df
    picks = _picker_rows(picks_all, highlight_cols, limit=500)

    return {
        "available": True,
        "reason": None,
        "params": params,
        "summary": res.summary(),
        "latest_picks": _picker_rows(latest, highlight_cols),
        "prev_picks": _picker_rows(prev, highlight_cols),
        "returns": returns,
        "picks": picks,
        "date": returns[-1]["date"] if returns else None,
        "note": ("每日选股回测：逐日从股票池评分取 top_k，历史模拟，非未来收益保证；"
                 "dual_trend 为纯趋势策略（GMMA+一目+ADX），不依赖 RSI 低位。"),
    }


def _daily_picker_unavailable(params: dict, reason: str) -> dict:
    return {
        "available": False,
        "reason": reason[:180],
        "params": params, "summary": None, "latest_picks": [], "prev_picks": [],
        "returns": [], "picks": [], "date": None,
        "note": "每日选股回测为历史模拟，非未来收益保证；无有效数据时不编造。",
    }


def _record_backtest_run(params: dict, summary: dict) -> None:
    """旁路遥测：把本次 v2 回测写入 run 注册表（data/backtest_runs.json）。

    与 v1 策略回测页共用同一份注册表（运维页 /read/backtest-runs 可查）。
    写入失败只留日志、绝不影响回测响应——结果比历史记录重要。
    测试用 monkeypatch 替换本函数，避免写老板的真实运行时数据。
    """
    try:
        from modules.backtest_runs import record_run
        record_run(params=params, status="success", summary=summary)
    except Exception as e:  # noqa: BLE001 - 旁路遥测失败不阻断回测
        logging.getLogger(__name__).warning(
            "[v2/read/backtest] run 记录写入失败（回测结果不受影响）：%s", e)


@bp.get("/backtest")
@jwt_required
def backtest():
    """策略回测。

    GET /api/v2/read/backtest?ticker=600519&start=2024-01-01&end=2024-12-31&strategy=multi_factor
    复用 modules.backtest.Backtester.run（fetch + 信号 + 模拟一体），返回：
    - 摘要指标（total_return_pct / annualized_return_pct / max_drawdown_pct / sharpe_ratio /
      win_rate_pct / profit_factor / avg_trade_return_pct / trade_count / exposure_pct）
    - equity_curve：逐日 {date, cumulative_return, total_asset, drawdown}
    - trades：逐笔 {entry_date, exit_date, entry_price, exit_price, profit_pct, exit_reason, bars_held}
    - date：回测末根权威数据日（取不到 null，绝不 now()）。

    ticker/start/end/strategy 非法 → fail(400, invalid_param)（T-1359 起不再静默回落演示窗口）；
    缺省（不传）仍用 2024 全年演示窗口 + multi_factor；
    取数为空 → 诚实 status=error（insufficient_data）。

    副作用（T-1323）：成功且数据非空时，会把本次回测写入 run 注册表
    data/backtest_runs.json（含三档成本与 source 标记），供运维页
    /api/v2/read/backtest-runs 与 v1 策略回测页共用回溯；写入失败只留日志，不影响响应。
    """
    ticker = (request.args.get("ticker") or "").strip()
    if not re.fullmatch(r"\d{6}", ticker):
        return fail(message="ticker 非法（须为 6 位数字代码）", code="invalid_param", http_status=400)

    start = (request.args.get("start") or "").strip()
    end = (request.args.get("end") or "").strip()
    # T-1359：显式传了非法区间/策略就 400，不再悄悄换成演示窗口（2024 全年）或默认策略——
    # 否则用户以为看的是自己那段的回测，实际是别人的区间。缺省（空）仍用演示窗口。
    if start and not _valid_date(start):
        return fail(message="start 非法（须为 YYYY-MM-DD 的真实日期）",
                    code="invalid_param", http_status=400)
    if end and not _valid_date(end):
        return fail(message="end 非法（须为 YYYY-MM-DD 的真实日期）",
                    code="invalid_param", http_status=400)
    # T-1361：两个都合法但反序 → 400 明说顺序；此前反着传会被 Backtester 当成
    # 「区间取数为空」，用户看不出是区间传反了。
    if start and end and start > end:
        return fail(message="start 不能晚于 end", code="invalid_param", http_status=400)
    start = start or "2024-01-01"
    end = end or "2024-12-31"

    strategy = (request.args.get("strategy") or "multi_factor").strip()
    if strategy not in _BT_STRATEGIES:
        return fail(message=f"strategy 非法（仅支持 {'/'.join(_BT_STRATEGIES)}）",
                    code="invalid_param", http_status=400)

    # 成本费率取单源（modules/trading_costs）：显式传入并落进 run 记录，
    # 保证「记录的成本 = 本次实际生效的成本」（T-1323）。
    from modules.trading_costs import COMMISSION_RATE, SLIPPAGE_RATE, STAMP_TAX_RATE

    # 整段 run 套硬边界：实时取数阻塞也不会拖垮整体（与 factor-analysis 同款红线）。
    try:
        from modules.backtest import Backtester
        from modules.timeout_exec import run_with_timeout
        bt = Backtester()
        res = run_with_timeout(
            lambda: bt.run(ticker, start, end, strategy=strategy,
                           commission=COMMISSION_RATE,
                           slippage_pct=SLIPPAGE_RATE,
                           stamp_tax_pct=STAMP_TAX_RATE),
            timeout=CALL_TIMEOUT_CAP,
        )
    except Exception as e:  # noqa: BLE001 - 构造/取数异常：诚实降级，不 500
        return fail(message=f"回测执行失败：{type(e).__name__}: {e}", code="compute_error", http_status=200)

    if res is None or res.df is None or res.df.empty:
        return fail(
            message=f"标的 {ticker} 在 {start}~{end} 区间取数为空，无法回测",
            code="insufficient_data", http_status=200,
        )

    # 资金曲线：逐日累计收益 / 总资产 / 回撤（NaN/Inf 经 _sanitize 转 null）。
    equity_curve = []
    for _, row in res.df.iterrows():
        equity_curve.append({
            "date": str(row["date"])[:10],
            "cumulative_return": float(row["cumulative_return"]) if pd.notna(row.get("cumulative_return")) else None,
            "total_asset": float(row["total_asset"]) if pd.notna(row.get("total_asset")) else None,
            "drawdown": float(row["drawdown"]) if pd.notna(row.get("drawdown")) else None,
        })

    # 逐笔交易：日期转字符串、数值落库前 round（NaN/Inf 经 _sanitize 兜底）。
    trades = []
    for t in res.trades:
        trades.append({
            "entry_date": str(t["entry_date"])[:10] if t.get("entry_date") is not None else None,
            "exit_date": str(t["exit_date"])[:10] if t.get("exit_date") is not None else None,
            "entry_price": float(t["entry_price"]) if pd.notna(t.get("entry_price")) else None,
            "exit_price": float(t["exit_price"]) if pd.notna(t.get("exit_price")) else None,
            "profit_pct": float(t["profit_pct"]) if pd.notna(t.get("profit_pct")) else None,
            "exit_reason": t.get("exit_reason"),
            "bars_held": int(t["bars_held"]) if pd.notna(t.get("bars_held")) else None,
        })

    summary = res.summary()
    # 旁路遥测：写入 run 注册表（与 v1 回测页同一份 data/backtest_runs.json）。
    # 带上三档成本，费率调整后仍能解释「同参数为何收益不同」；写入失败不影响响应。
    _record_backtest_run(
        {
            "ticker": ticker, "start": start, "end": end, "strategy": strategy,
            "initial_capital": summary.get("initial_capital"),
            "commission": COMMISSION_RATE,
            "slippage_pct": SLIPPAGE_RATE,
            "stamp_tax_pct": STAMP_TAX_RATE,
            "source": "v2-read-backtest",
        },
        summary,
    )
    data = {
        "ticker": ticker,
        "strategy": strategy,
        "start": start,
        "end": end,
        "initial_capital": summary.get("initial_capital"),
        "final_value": summary.get("final_value"),
        "total_return_pct": summary.get("total_return_pct"),
        "annualized_return_pct": summary.get("annualized_return_pct"),
        "max_drawdown_pct": summary.get("max_drawdown_pct"),
        "sharpe_ratio": summary.get("sharpe_ratio"),
        "win_rate_pct": summary.get("win_rate_pct"),
        "profit_factor": summary.get("profit_factor"),
        "avg_trade_return_pct": summary.get("avg_trade_return_pct"),
        "trade_count": summary.get("trade_count"),
        "exposure_pct": summary.get("exposure_pct"),
        "start_date": summary.get("start_date"),
        "end_date": summary.get("end_date"),
        "equity_curve": equity_curve,
        "trades": trades,
        "date": summary.get("end_date") or None,
        "note": _BT_NOTE,
    }
    return ok(data=_sanitize(data), message="backtest")


def _picker_int(name: str, default: int, lo: int, hi: int):
    """解析并钳制整数 query 参数；非法 -> (None, error_response)。"""
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default, None
    try:
        v = int(raw)
    except (TypeError, ValueError):
        return None, fail(message=f"{name} 非法（须为整数）", code="invalid_param", http_status=400)
    if v < lo or v > hi:
        return None, fail(message=f"{name} 超出范围（{lo}~{hi}）", code="invalid_param", http_status=400)
    return v, None


def _picker_rows(df, cols: tuple[str, ...], limit: int | None = None) -> list[dict]:
    """DataFrame -> 契约 rows（缺列补 None；NaN/NaT 由 _sanitize 统一转 null）。"""
    if df is None or getattr(df, "empty", True):
        return []
    out: list[dict] = []
    take = df.head(limit) if limit else df
    for _, r in take.iterrows():
        rec = {}
        for c in cols:
            v = r.get(c)
            if c in ("date", "选股日期") and v is not None and not pd.isna(v):
                rec[c] = str(v)[:10]
            else:
                rec[c] = v
        out.append(rec)
    return out


@bp.get("/backtest-daily-picker")
@jwt_required
def backtest_daily_picker():
    """每日选股批量回测（30 页 v2 补全，支持 multi_factor / dual_trend）。

    GET ...?start=2026-11-01&end=2026-12-01&stock_pool_size=100&top_k=5&hold_days=1
              &min_score=40&strategy=multi_factor&max_workers=4
    复用 modules.backtest.Backtester.daily_picker_backtest；池评分重计算，单独 180s 硬边界。
    无有效数据 / 异常 → 200 + available=false + reason，不编造推荐或收益曲线。

    T-1302：成功结果按 ``TTL_TIERS["fundamental"]``（30 分钟）缓存（键=全部入参），
    同参数重复打开秒开；失败**不缓存**，下次诚实重算并把原因透给前端。
    """
    start = (request.args.get("start") or "").strip()
    end = (request.args.get("end") or "").strip()
    # T-1361：显式传了就严格校验（形状 + 真实日历），不再静默换成「近 30 天~今天」；
    # 都缺省才回退默认窗口。2026-02-30 这类假日期不再放行。
    if start and not _valid_date(start):
        return fail(message="start 非法（须为 YYYY-MM-DD 的真实日期）",
                    code="invalid_param", http_status=400)
    if end and not _valid_date(end):
        return fail(message="end 非法（须为 YYYY-MM-DD 的真实日期）",
                    code="invalid_param", http_status=400)
    if start and end and start > end:
        return fail(message="start 不能晚于 end", code="invalid_param", http_status=400)
    if not start:
        start = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
    if not end:
        end = datetime.now().strftime("%Y-%m-%d")

    pool_size, err = _picker_int("stock_pool_size", 100, 50, 1000)
    if err:
        return err
    top_k, err = _picker_int("top_k", 5, 1, 20)
    if err:
        return err
    hold_days, err = _picker_int("hold_days", 1, 1, 10)
    if err:
        return err
    min_score, err = _picker_int("min_score", 40, 0, 100)
    if err:
        return err
    max_workers, err = _picker_int("max_workers", 4, 2, 16)
    if err:
        return err

    strategy = (request.args.get("strategy") or "multi_factor").strip()
    if strategy not in _DAILY_PICKER_STRATEGIES:
        return fail(message="strategy 非法（仅支持 multi_factor / dual_trend）",
                    code="invalid_param", http_status=400)

    params = {
        "start": start, "end": end, "stock_pool_size": pool_size, "top_k": top_k,
        "hold_days": hold_days, "min_score": min_score, "strategy": strategy,
        "max_workers": max_workers,
    }
    from modules.cache_utils import TTL_TIERS, cached_ttl

    try:
        data = cached_ttl(
            TTL_TIERS["fundamental"],
            _picker_cache_key(params),
            lambda: _build_daily_picker_payload(params),
            skip_empty=True,
        )
    except _PickerUnavailable as e:
        return ok(data=_sanitize(_daily_picker_unavailable(params, str(e))),
                  message="backtest-daily-picker")
    except Exception as e:  # noqa: BLE001 - 重计算失败诚实降级，不 500
        return ok(data=_sanitize(_daily_picker_unavailable(
            params, f"选股回测失败：{type(e).__name__}: {e}",
        )), message="backtest-daily-picker")

    return ok(data=_sanitize(data), message="backtest-daily-picker")


# ───────── 市场全景 / 状态机（G3：regime_report + shepherd 广度）─────────
# 契约（与 W4-B/C 同款红线）：@jwt_required + 统一 ok/fail 信封；k 经钳制（3~15）；
# 复用 modules.market_regime.regime_report（读 data/shepherd_history.json，离线零网）
# + modules.shepherd_history.get_shepherd_indicators（广度最新快照 + 不可用字段清单）。
# 该端点同时服务于 56 页「市场状态机」与 57 页「市场全景」（两页共用同一后端，不重复计算）。
# regime 不可用（广度历史缺失）→ 诚实 status=error（insufficient_data），不编造状态。
_MP_NOTE = (
    "市场状态五档=规则可解释分类（modules.market_regime，阈值由全样本分位定）；"
    "广度真值=本地历史快照（data/shepherd_history.json，离线零网）；历史相似 ≠ 预测。"
)


@bp.get("/market-panorama")
@jwt_required
def market_panorama():
    """市场全景 / 状态机（56 + 57 页共享后端）。

    GET /api/v2/read/market-panorama?k=8
    返回：
    - regime：regime_report 完整字典（latest 状态/置信/metrics、state_distribution、
      transition_matrix、analogs 历史相似日及后市表现）
    - shepherd_latest：广度最新快照行（红盘率/涨停/跌停/连板高度/炸板率…）
    - shepherd_series：广度历史宽表（折线图用，date 升序）
    - shepherd_unavailable：数据源缺失字段清单（诚实带出，不隐藏）
    - date：regime 最新真值日

    k 非法回落 8；regime 不可用 → 诚实 status=error（insufficient_data）。
    """
    k_raw = request.args.get("k")
    try:
        k = int(str(k_raw).strip()) if k_raw else 8
    except (TypeError, ValueError):
        k = 8
    k = max(3, min(15, k))

    try:
        from modules import market_regime as mr
        from modules.shepherd_history import get_shepherd_indicators
        regime = mr.regime_report(k=k)
        df, meta = get_shepherd_indicators(days=60)
    except Exception as e:  # noqa: BLE001 - 计算异常：诚实降级，不 500
        return fail(message=f"市场全景计算失败：{type(e).__name__}: {e}", code="compute_error", http_status=200)

    if not regime.get("available"):
        return fail(
            message=regime.get("reason", "广度历史缺失，无法判定市场状态"),
            code="insufficient_data", http_status=200,
        )

    def _row_to_record(row):
        rec = {}
        for c in df.columns:
            v = row[c]
            if pd.isna(v) if not isinstance(v, str) else False:
                rec[str(c)] = None
            elif isinstance(v, (int, float)):
                rec[str(c)] = float(v)
            else:
                rec[str(c)] = str(v)
        return rec

    shepherd_latest = {}
    shepherd_series = []
    if df is not None and not df.empty:
        shepherd_latest = _row_to_record(df.iloc[-1])
        shepherd_series = [_row_to_record(r) for _, r in df.iterrows()]

    unavailable = []
    if isinstance(meta, dict):
        unavailable = [[str(x[0]), str(x[1])] for x in meta.get("unavailable", []) if isinstance(x, (list, tuple))]

    data = {
        "k": k,
        "regime": regime,
        "shepherd_latest": shepherd_latest,
        "shepherd_series": shepherd_series,
        "shepherd_unavailable": unavailable,
        "date": (regime.get("latest") or {}).get("date"),
        "note": _MP_NOTE,
    }
    return ok(data=_sanitize(data), message="market-panorama")


# ───────── 持仓中心（G3：本地模拟持仓 + FIFO 盈亏 + 收益归因）─────────
# 契约（同款红线）：@jwt_required + 统一 ok/fail 信封；只读 data/portfolio.csv（本地模拟持仓）；
# 现价经 StockFetcher.get_daily 取最近收盘（离线静态样本，属「模拟/历史数据」口径）；
# 取数异常回落买入价并诚实标注 price_source='fallback'；净值是尽力而为的历史曲线，
# 取不到日线则 curve_available=False 而非补零；持仓文件缺失/为空 → insufficient_data。
_PF_NOTE = (
    "持仓为本地模拟/历史数据（data/portfolio.csv），仅供学习不构成投资建议；"
    "现价为最近可得收盘（离线口径可能为静态样本）；净值曲线为尽力而为的历史还原，缺失则如实标注。"
)
_PF_BENCH = "000300"  # 沪深300，收益归因素基准


def _flt(v):
    """转原生 float；None / 非数 / NaN / Inf → None（避免 numpy 类型与 JSON 序列化失败）。"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _int(v):
    """转原生 int；None / 非数 → None。"""
    try:
        return int(v)
    except (TypeError, ValueError):
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None


def _kline_dates(df) -> list:
    """日线 DataFrame 的日期轴（``YYYY-MM-DD`` 字符串列表）。

    T-1298 缺陷实证：``get_daily`` / ``get_index`` 返回的是「``date`` 列 + RangeIndex」
    形态，此前无条件取 ``df.index``，于是整条净值曲线的 date 变成 "0","1","2"…
    （前端 x 轴显示行号），多标的还按**行号**对齐（停牌/上市时间不同的持仓数据
    错位相加）。这里优先取 ``date`` 列，没有才退回索引。
    """
    cols = getattr(df, "columns", [])
    vals = df["date"].tolist() if "date" in cols else df.index.tolist()
    return [str(v)[:10] for v in vals]


def _build_portfolio_curve(pm, pnl, attr):
    """尽力而为的组合净值曲线（基准沪深300）。

    对每只仍有剩余持仓的标的取日线，按剩余股数加权还原组合市值序列，归一化到起点 100；
    基准同样归一化到 100。任一日线缺失 / 取不到公共日期 → 诚实返回 ([], False)。
    绝不以买入价线性外推编造曲线（诚实红线）。
    """
    try:
        remaining = {}
        for _, r in pnl.iterrows():
            t = str(r["ticker"])
            rs = _int(r.get("remaining_shares")) or 0
            if rs > 0:
                remaining[t] = rs
        if not remaining:
            return [], False, "no_open_positions"

        # 取数窗口：最早买入日往前 120 天 ~ 今
        earliest = None
        for _, r in pnl.iterrows():
            bd = str(r.get("buy_date") or "")
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", bd):
                earliest = bd if earliest is None else min(earliest, bd)
        start = (datetime.strptime(earliest, "%Y-%m-%d") - timedelta(days=120)).strftime("%Y-%m-%d") if earliest else "2024-01-01"

        series = {}
        for t, rs in remaining.items():
            df = pm.fetcher.get_daily(t, start=start, end=None)
            if df is None or df.empty or "close" not in df.columns:
                return [], False, f"daily_missing:{t}"
            df = df.copy()
            closes = df["close"].astype(float).tolist()
            if not closes or closes[0] == 0:
                return [], False, f"bad_close:{t}"
            dates = _kline_dates(df)
            if len(dates) != len(closes):
                # 日期轴与收盘价不等长 = 无法按日期对齐，宁可不给曲线也不给错位曲线
                return [], False, f"date_close_mismatch:{t}"
            base = closes[0]
            series[t] = {
                "dates": dates,
                "norm": [c / base * 100 for c in closes],
                "shares": rs,
            }

        # 对齐公共日期
        common = None
        for s in series.values():
            dset = set(s["dates"])
            common = dset if common is None else (common & dset)
        if not common or len(common) < 2:
            return [], False, "no_common_dates"

        common = sorted(common)
        idx = {d: i for i, d in enumerate(common)}
        # 组合加权净值
        combo = [0.0] * len(common)
        for s in series.values():
            pos = {d: v for d, v in zip(s["dates"], s["norm"], strict=False)}
            for d in common:
                combo[idx[d]] += pos[d] * s["shares"]
        total_shares = sum(s["shares"] for s in series.values())
        # 每只标的已归一到起点 100，故按股数加权后再除以总股数即回到 100 基准。
        # ⚠️ T-1298：此前多乘了一个 100，组合线起点是 10000 而基准线是 100，
        # 两条线同轴对比时基准被压成一条贴底直线（等于图不可读）。
        combo = [c / total_shares for c in combo]

        # 基准：沪深300 属**指数**，必须走 get_index（is_index 链路）。
        # ⚠️ T-1298 缺陷实证：此前用 get_daily("000300")，而个股映射规则是「6 开头=沪、
        # 其余=深」，000300 被当成深市股票（BaoStock sz.000300 / 东财 0.000300 / 新浪 sz000300），
        # 四个源全部取不到 → 基准线长期恒为 None（页面基准曲线一直空着），
        # 且每次请求都要重试退避（实测 1.7s 里 1.4s 是这段的 sleep）。
        # get_index 走 _market_data_io.fetch_index：akshare sh000300 / BaoStock sh.000300 /
        # 东财 1.000300，且结果落 index_cache（实测首次 175ms、之后 6ms）。
        bench = [None] * len(common)
        try:
            bdf = pm.fetcher.get_index(_PF_BENCH, start=start, end=None)
            if bdf is not None and not bdf.empty and "close" in bdf.columns:
                bcloses = bdf["close"].astype(float).tolist()
                bdates = _kline_dates(bdf)
                bbase = bcloses[0] if bcloses and bcloses[0] != 0 else None
                if bbase:
                    bmap = {d: c / bbase * 100 for d, c in zip(bdates, bcloses, strict=False)}
                    bench = [bmap.get(d) for d in common]
        except Exception:  # noqa: BLE001 - 基准缺失只影响基准线，不影响组合线
            bench = [None] * len(common)

        curve = [
            {"date": common[i], "portfolio": _flt(combo[i]), "benchmark": _flt(bench[i])}
            for i in range(len(common))
        ]
        return curve, True, None
    except Exception as e:  # noqa: BLE001 - 任何异常：诚实降级
        return [], False, f"{type(e).__name__}: {e}"


@bp.get("/portfolio")
@jwt_required
def portfolio():
    """持仓中心（45 页）。

    GET /api/v2/read/portfolio
    返回：
    - summary：total_cost / total_market_value / total_pnl / total_pnl_pct / position_count
    - positions：逐批持仓（ticker/name/buy_date/buy_price/shares/remaining_shares/cost/
      current_price/market_value/realized_pnl/pnl/pnl_pct）
    - attribution：按个股聚合的盈亏贡献（ticker/name/pnl/pnl_pct/contribution）
    - weights：市值占比（ticker/name/weight_pct）
    - curve：尽力而为的组合净值曲线（date/portfolio/benchmark，基准沪深300）
    - curve_available：bool（日线取不到则 False）
    - note / unavailable：诚实口径与缺失清单

    持仓文件缺失/为空 → 诚实 status=error（insufficient_data）。
    """
    try:
        from modules.portfolio import PortfolioManager
        pm = PortfolioManager()
        pnl = pm.calc_pnl()
        if pnl is None or (hasattr(pnl, "empty") and pnl.empty):
            return fail(message="本地持仓文件为空或缺失", code="insufficient_data", http_status=200)
        summary = pm.summary()
        attr = pm.pnl_attribution()
    except Exception as e:  # noqa: BLE001 - 计算异常：诚实降级，不 500
        return fail(message=f"持仓计算失败：{type(e).__name__}: {e}", code="compute_error", http_status=200)

    positions = []
    for _, r in pnl.iterrows():
        positions.append({
            "ticker": str(r["ticker"]),
            "name": str(r.get("name") or ""),
            "buy_date": str(r.get("buy_date") or ""),
            "buy_price": _flt(r.get("buy_price")),
            "shares": _int(r.get("shares")),
            "remaining_shares": _int(r.get("remaining_shares")),
            "cost": _flt(r.get("cost")),
            "current_price": _flt(r.get("current_price")),
            "market_value": _flt(r.get("market_value")),
            "realized_pnl": _flt(r.get("realized_pnl")),
            "pnl": _flt(r.get("pnl")),
            "pnl_pct": _flt(r.get("pnl_pct")),
        })

    attribution = []
    for _, r in attr.iterrows():
        attribution.append({
            "ticker": str(r["ticker"]),
            "name": str(r.get("name") or ""),
            "pnl": _flt(r.get("pnl")),
            "pnl_pct": _flt(r.get("pnl_pct")),
            "contribution": _flt(r.get("contribution")),
        })

    # 诚实口径：市值缺失的持仓不参与 total_mv 分母与权重，缺市值者 weight_pct=None
    # 而非补 0；缺失标注进入返回体 unavailable，绝不伪造占比。
    valued_positions = [p for p in positions if p["market_value"] is not None]
    total_mv = float(sum(p["market_value"] for p in valued_positions))
    missing_mv = len(valued_positions) != len(positions)
    weights = []
    if total_mv > 0:
        for p in positions:
            mv = p["market_value"]
            weights.append({
                "ticker": p["ticker"], "name": p["name"],
                "weight_pct": round(mv / total_mv * 100, 2) if mv is not None else None,
            })

    curve, curve_available, _ = _build_portfolio_curve(pm, pnl, attr)

    data = {
        "summary": {k: _flt(v) for k, v in (summary or {}).items()},
        "positions": positions,
        "attribution": attribution,
        "weights": weights,
        "curve": curve,
        "curve_available": curve_available,
        "date": None,
        "note": _PF_NOTE,
        "unavailable": (["market_value_missing"] if missing_mv else []),
    }
    return ok(data=_sanitize(data), message="portfolio")


# ───────── 仓位落地（98 页 V2 化）：市场仓位 × 个股评分 → 个股目标权重 ─────────
# 复用 modules.position_allocator（纯建议层：只读不写盘，建议 ≠ 交易）。
# 诚实红线：市场仓位不可得 / 评分源不可用 → status=error（unavailable），前端判空渲染；
# 评分缺失标的剔除不编造；等权＝明示降级。
_PA_NOTE = (
    "仓位落地为纯建议层：市场仓位×个股评分→个股目标权重，仅供学习；系统不会自动下单，"
    "也绝不写入持仓记录（portfolio.csv 只读不碰）。数据源=当日归档快照（data/daily_snapshot.json），"
    "无快照不实时臆算。"
)


@bp.get("/position-allocation")
@jwt_required
def position_allocation():
    """仓位落地（98 页）。

    GET /api/v2/read/position-allocation?source=recommend|user|equal
    包装 modules.position_allocator.build_allocation(source)：
    - recommend：荐股引擎综合分；user：用户 StockScore；equal：自选池均分（明示降级）。
    - 返回 status / meta / allocations / excluded / note / unavailable。
    - 市场仓位不可得或评分源不可用 → status=error（unavailable），前端诚实空态，不编造。
    """
    try:
        from modules import position_allocator as pa

        source = (request.args.get("source") or "recommend").strip()
        if source not in ("recommend", "user", "equal"):
            return fail(message=f"未知评分源：{source!r}（可选 recommend/user/equal）",
                        code="bad_param", http_status=200)

        result = pa.build_allocation(source)
        if result.get("status") != "ok":
            return fail(message=result.get("reason", "分配不可用"),
                        code="unavailable", http_status=200)

        data = {
            "status": "ok",
            "source": source,
            "meta": _sanitize(result.get("meta") or {}),
            "allocations": result.get("allocations") or [],
            "excluded": result.get("excluded") or [],
            "note": _PA_NOTE,
            "unavailable": [],
        }
        return ok(data=_sanitize(data), message="position-allocation")
    except Exception as e:  # noqa: BLE001 - 计算异常：诚实降级，不 500
        return fail(message=f"仓位分配失败：{type(e).__name__}: {e}",
                    code="compute_error", http_status=200)


# ───────── 自然语言选股 · 语义解析层（81 页 V2 化）─────────
# 复用 modules.nl_screen.parse_query（纯函数、确定性、不触网）：把大白话解析为
# 结构化 QuerySpec，透明展示「听懂了什么 / 没听懂的词」。
# ⚠️ 诚实红线：v2 **只做语义解析**，绝不执行联网筛选、绝不编造候选池。
#    筛选执行依赖联网行情（v1 32/81 页），v2 明确不做等价实现。
_NL_NOTE = (
    "v2 仅承接自然语言选股的「语义解析层」：把口语查询透明解析为结构化条件"
    "（板块/指标/排序/数量/概念/排除/未识别词）。本端点为纯函数、不触网，"
    "绝不返回或编造候选标的；筛选执行依赖联网行情，仅 v1 提供，v2 不做等价实现。"
)


@bp.get("/nl-screen")
@jwt_required
def nl_screen():
    """自然语言选股 · 语义解析（81 页 V2 化，解析层）。

    GET /api/v2/read/nl-screen?query=<口语选股条件>
    包装 modules.nl_screen.parse_query(query) → 结构化 QuerySpec。

    返回 status / query / spec / note；spec 含 boards/filters/sort/sort_dir/
    limit/concepts/exclude_boards/exclude_concepts/unparsed/errors。

    空查询/超长 → invalid_param + HTTP 400（必填参数，与 MSW 对齐）；
    解析异常 → compute_error（不 500）。
    """
    try:
        from modules import nl_screen as ns

        q = (request.args.get("query") or "").strip()
        if not q:
            # 必填参数缺失/非法 → 400，与 MSW invalidParam() 及既有需参端点同口径；
            # 否则诊断层会把本端点当成「可直接探测」，点开必假报接口故障。
            return fail(message="查询文本为空（不臆造解析结果）",
                        code="invalid_param", http_status=400)
        if len(q) > 200:
            return fail(message="查询文本过长（上限 200 字）",
                        code="invalid_param", http_status=400)

        spec = ns.parse_query(q)
        data = {
            "status": "ok",
            "query": q,
            "spec": {
                "boards": spec.boards,
                "filters": spec.filters,
                "sort": spec.sort,
                "sort_dir": spec.sort_dir,
                "limit": spec.limit,
                "concepts": spec.concepts,
                "exclude_boards": spec.exclude_boards,
                "exclude_concepts": spec.exclude_concepts,
                "unparsed": spec.unparsed,
                "errors": spec.errors,
            },
            "note": _NL_NOTE,
            "unavailable": [],
        }
        return ok(data=_sanitize(data), message="nl-screen")
    except Exception as e:  # noqa: BLE001 - 解析异常：诚实降级，不 500
        return fail(message=f"语义解析失败：{type(e).__name__}: {e}",
                    code="compute_error", http_status=200)


# ───────── 资金流向（35 页）─────────
# 分块诚实降级：北向 / 行业 / 大盘主力 / 融资融券 四块各自独立 available；
# 任一网络取数失败只影响该块（available=False + 空数据），不整页 500、不补 0；
# 金额统一折算为「亿元」（元 /1e8），缺失/未披露为 null；百分比保留原始百分数。
_FF_NOTE = (
    "资金流向数据来自东方财富/同花顺网络接口（fundflow / margin_trading 数据层），离线或接口受限时"
    "逐块诚实降级（该块显示「数据暂不可用」而非编造数值）。北向实时净买额自 2024-08-16 起停披露，"
    "模块以「最近一次真实披露」与「历史累计净买入」兜底；金额单位均为亿元，非实时、非投资建议。"
)


def _ff_yi(v):
    """元 -> 亿元；None/NaN/inf/非法 -> None（缺失即 null，绝不补 0）。"""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f / 1e8


def _ff_date(v):
    try:
        if v is None:
            return None
        if hasattr(v, "strftime"):
            return v.strftime("%Y-%m-%d")
        s = str(v)
        return s[:10] if s else None
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None


@bp.get("/fund-flow")
@jwt_required
def fund_flow():
    """资金流向（35 页）。分块诚实降级。

    GET /api/v2/read/fund-flow
    返回四块：northbound / industry / market / margin，每块独立 available 标志；
    网络取数失败 -> 该块 available=False + 空数据；全局 note / unavailable 诚实标注。
    """
    unavailable = []
    try:
        from modules.cache_utils import FUNDFLOW_ENDPOINT_TTL, cached_ttl
        from modules.fetch_parallel import fetch_many
        from modules.fundflow import (
            get_industry_fund_flow,
            get_market_fund_flow,
            get_northbound_fund_flow,
        )
        from modules.margin_trading import get_latest_margin_summary, get_margin_trading_data

        def _ff_cached(key, fn):
            """每块成功结果 TTL 10min 缓存（2026-11-22 修复：akshare 重试叠加 +
            5 任务并发竞争下，timeout=14s 内四块全超时 → 页面永远「暂不可用」。
            现成功结果缓存——深夜/弱网首次取到后 10 分钟内秒开；
            失败不缓存（skip_empty=True），下次请求重试。"""
            return cached_ttl(FUNDFLOW_ENDPOINT_TTL, f"fundflow_{key}", fn, skip_empty=True)

        tasks = [
            ("northbound", lambda: _ff_cached("northbound", get_northbound_fund_flow)),
            ("industry", lambda: _ff_cached("industry", get_industry_fund_flow)),
            ("market", lambda: _ff_cached("market", lambda: get_market_fund_flow(days=30))),
            ("margin", lambda: _ff_cached("margin", lambda: get_margin_trading_data(days=180))),
            ("margin_summary", lambda: _ff_cached("margin_summary", get_latest_margin_summary)),
        ]
        # 2026-11-22 真机取证：max_workers=5 并发下 stock_fund_flow_industry（同花顺）
        # 底层 py_mini_racer(V8) 多线程同时首次初始化 →
        # FATAL partition_address_space.cc IsConfigurablePoolInitialized → 整进程 abort。
        # 改 max_workers=1 串行消除 V8 并发初始化竞争（与 shepherd_reconstruct/market_cache
        # 的 V8 结论一致：同进程多线程并发必崩）；整批边界相应放宽到 45s，
        # 超块被硬切为 None → 该块诚实降级，缓存后下次秒开。
        res = fetch_many(tasks, max_workers=1, timeout=45)
    except Exception:  # noqa: BLE001 - 取数框架级异常：整页诚实降级
        res = {}
        unavailable.append("fetch_many")

    # ── 北向资金 ──
    nb_block = {
        "available": False, "trade_date": None, "total_inflow": None, "sh_inflow": None,
        "sz_inflow": None, "northbound_net_available": False, "boards": [],
        "last_net_buy": None, "last_net_buy_date": None, "cumulative": None,
        "cumulative_date": None,
    }
    nb = res.get("northbound")
    if nb is None:
        unavailable.append("northbound")
    else:
        try:
            nb_block["trade_date"] = nb.get("trade_date")
            nb_block["total_inflow"] = _ff_yi(nb.get("total_inflow"))
            nb_block["sh_inflow"] = _ff_yi(nb.get("sh_inflow"))
            nb_block["sz_inflow"] = _ff_yi(nb.get("sz_inflow"))
            nb_block["northbound_net_available"] = bool(nb.get("northbound_net_available"))
            nb_block["last_net_buy"] = _ff_yi(nb.get("last_net_buy"))
            nb_block["last_net_buy_date"] = nb.get("last_net_buy_date")
            nb_block["cumulative"] = _ff_yi(nb.get("cumulative"))
            nb_block["cumulative_date"] = nb.get("cumulative_date")
            boards = []
            for b in (nb.get("boards") or []):
                boards.append({
                    "board": b.get("板块"),
                    "direction": b.get("资金方向"),
                    "trade_net": _ff_yi(b.get("成交净买额")),
                    "net_inflow": _ff_yi(b.get("资金净流入")),
                    "up_count": _int(b.get("上涨数")),
                    "down_count": _int(b.get("下跌数")),
                    "index_chg_pct": _flt(b.get("指数涨跌幅")),
                })
            nb_block["boards"] = boards
            nb_block["available"] = bool(
                nb.get("trade_date") or boards
                or nb.get("last_net_buy") is not None or nb.get("cumulative") is not None
            )
        except Exception:  # noqa: BLE001
            nb_block["available"] = False
            unavailable.append("northbound")

    # ── 行业板块资金流向 ──
    ind_block = {"available": False, "rows": []}
    ind = res.get("industry")
    if ind is None:
        unavailable.append("industry")
    else:
        try:
            rows = []
            if ind is not None and not getattr(ind, "empty", True):
                # 2026-11-22 真机取证：get_industry_fund_flow -> ak.stock_fund_flow_industry()
                # （同花顺）「流入资金/流出资金/净额」列单位**已是亿**，直通不做 /1e8
                # （旧代码当元再除 1e8 → 保险 12.5 亿显示成 1.25e-07）。
                for _, r in ind.iterrows():
                    rows.append({
                        "industry": r.get("行业"),
                        "chg_pct": _flt(r.get("涨跌幅")),
                        "inflow": _flt(r.get("流入资金")),
                        "outflow": _flt(r.get("流出资金")),
                        "net": _flt(r.get("净额")),
                        "leader": r.get("领涨股"),
                        "leader_chg_pct": _flt(r.get("领涨股涨跌幅")),
                    })
            ind_block["rows"] = rows
            ind_block["available"] = bool(rows)
        except Exception:  # noqa: BLE001
            ind_block["available"] = False
            unavailable.append("industry")

    # ── 大盘主力资金净流入（近 30 日）──
    mkt_block = {"available": False, "rows": []}
    mk = res.get("market")
    if mk is None:
        unavailable.append("market")
    else:
        try:
            rows = []
            if mk is not None and not getattr(mk, "empty", True):
                for _, r in mk.iterrows():
                    rows.append({
                        "date": _ff_date(r.get("日期")),
                        "index_chg_pct": _flt(r.get("上证-涨跌幅")),
                        "main_net": _ff_yi(r.get("主力净流入-净额")),
                        "main_net_pct": _flt(r.get("主力净流入-净占比")),
                        "super_net": _ff_yi(r.get("超大单净流入-净额")),
                        "big_net": _ff_yi(r.get("大单净流入-净额")),
                        "mid_net": _ff_yi(r.get("中单净流入-净额")),
                    })
            mkt_block["rows"] = rows
            mkt_block["available"] = bool(rows)
        except Exception:  # noqa: BLE001
            mkt_block["available"] = False
            unavailable.append("market")

    # ── 融资融券 ──
    mg_block = {"available": False, "rows": [], "latest": None}
    mg = res.get("margin")
    if mg is None:
        unavailable.append("margin")
    else:
        try:
            rows = []
            if mg is not None and not getattr(mg, "empty", True):
                for _, r in mg.iterrows():
                    rows.append({
                        "date": _ff_date(r.get("日期")),
                        "sh_rzmr_yi": _ff_yi(r.get("sh_rzmr")),
                        "sz_rzmr_yi": _ff_yi(r.get("sz_rzmr")),
                        "total_rzmr_yi": _ff_yi(r.get("total_rzmr")),
                        "sh_rzye_yi": _ff_yi(r.get("sh_rzye")),
                        "sz_rzye_yi": _ff_yi(r.get("sz_rzye")),
                        "total_rzye_yi": _ff_yi(r.get("total_rzye")),
                        "sh000001": _flt(r.get("sh000001")),
                        "sz399001": _flt(r.get("sz399001")),
                        "sz399006": _flt(r.get("sz399006")),
                    })
            mg_block["rows"] = rows
            summary = res.get("margin_summary") or {}
            mg_block["latest"] = {
                "date": _ff_date(summary.get("date")),
                "total_rzmr_yi": _flt(summary.get("total_rzmr_yi")),
                "total_rzye_yi": _flt(summary.get("total_rzye_yi")),
                "sh_rzmr_yi": _flt(summary.get("sh_rzmr_yi")),
                "sz_rzmr_yi": _flt(summary.get("sz_rzmr_yi")),
                "rzmr_change_yi": _flt(summary.get("rzmr_change_yi")),
                "rzye_change_yi": _flt(summary.get("rzye_change_yi")),
                "rzmr_change_pct": _flt(summary.get("rzmr_change_pct")),
                "rzye_change_pct": _flt(summary.get("rzye_change_pct")),
            } if summary else None
            mg_block["available"] = bool(rows) or bool(summary)
        except Exception:  # noqa: BLE001
            mg_block["available"] = False
            unavailable.append("margin")

    data = {
        "northbound": nb_block,
        "industry": ind_block,
        "market": mkt_block,
        "margin": mg_block,
        "note": _FF_NOTE,
        "unavailable": unavailable,
    }
    return ok(data=_sanitize(data), message="fund-flow")


# ───────── 板块轮动（只读 / sector-rotation）─────────
@bp.get("/sector-rotation")
@jwt_required
def sector_rotation():
    """板块轮动热力图（12 页 V2 化）。复用 modules.fundflow.get_industry_fund_flow。

    返回行业级 涨跌幅 + 资金净额 + 领涨股，供前端热力图/排行榜/强弱象限渲染。
    取数空或解析异常 -> 诚实降级（items=[] + unavailable 标注），不 500、不补 0。
    （v1 的「行业资金流→板块涨跌列表」二级降级在 V2 收敛为单源行业资金流，
     网络失败时如实标注「行业资金流不可用」而非伪造板块列表。）
    """
    unavailable = []
    src_label = None
    items = []
    try:
        from modules.fundflow import get_industry_fund_flow
        df = get_industry_fund_flow()
    except Exception:  # noqa: BLE001 - 取数框架级异常：整页诚实降级
        df = None
    if df is None or getattr(df, "empty", True):
        unavailable.append("industry_flow_unavailable")
        src_label = "行业资金流不可用"
    else:
        try:
            src_label = "行业资金流(akshare)"
            for _, r in df.iterrows():
                items.append({
                    "name": r.get("行业"),
                    "chg_pct": _flt(r.get("涨跌幅")),
                    "net": _ff_yi(r.get("净额")),
                    "leader": r.get("领涨股"),
                    "leader_chg_pct": _flt(r.get("领涨股涨跌幅")),
                })
        except Exception:  # noqa: BLE001 - 解析异常：降级为空，不 500
            items = []
            unavailable.append("industry_flow_parse_failed")
            src_label = "行业资金流解析失败"
    data = {
        "items": items,
        "src_label": src_label,
        "unavailable": unavailable,
        "date": None,
    }
    return ok(data=_sanitize(data), message="sector-rotation")


# ───────── 智能盯盘（只读 / watch）─────────
# 诚实口径：V2 此处**只读**聚合，复用用户自选股（本地 Watchlist/Stock，JWT 隔离）+ 逐只实时行情
# （get_fetcher().get_realtime_quote，新浪；Flask 安全）+ 逐只主力资金流（get_individual_fund_flow）
# + 板块资金异动（get_industry_fund_flow）。行情/资金流逐只独立降级，缺失字段一律 null（前端「—」）。
# 行情为加载时点快照，非实时逐笔；资金流预警基于主力净流入占比阈值，非价格。
_WATCH_NOTE = (
    "本页为 V2 只读盯盘聚合：自选股（本地自选列表，按当前账号隔离）+ 逐只实时行情快照"
    "（现价/涨跌额/涨跌幅/振幅/成交量/成交额/数据日，逐只独立降级）+ 逐只主力资金流"
    "（真实优先、量价估算兜底）+ 板块资金异动（行业资金流）。行情为加载时点快照，非实时逐笔；"
    "资金流预警基于主力净流入占比阈值，非价格。非投资建议。"
)


@bp.get("/watch")
@jwt_required
def watch():
    """智能盯盘聚合（14 页 V2 化）。

    返回：watchlist（自选股 + 每只 quote 实时行情 + 每只主力资金流）、sector_items
    （行业资金流异动）、alerts（资金流阈值预警）、summary、src_labels、unavailable、note。
    任一取数失败 → 诚实降级（对应块为空 + unavailable 标注），不 500、不补 0。
    """
    unavailable: list[str] = []
    watchlist: list[dict] = []
    sector_items: list[dict] = []
    alerts: list[dict] = []

    # ── 1) 自选股（复用 config_routes 同款查询：Watchlist + Stock 名称反查）──
    wl: list[dict] = []
    try:
        from flask import g
        from sqlalchemy import select as _select

        from ..extensions import db
        from ..models import Stock, Watchlist

        rows = db.session.execute(
            _select(Watchlist)
            .where(Watchlist.user_id == g.current_user.id)
            .order_by(Watchlist.created_at.desc())
        ).scalars()
        for w in rows:
            stock = db.session.execute(
                _select(Stock).where(Stock.code == w.stock_code)
            ).scalar_one_or_none()
            wl.append({
                "code": w.stock_code,
                "name": stock.name if stock else w.stock_code,
                "note": w.note,
            })
    except Exception:  # noqa: BLE001 - DB 查询异常：降级为空，不 500
        wl = []
        unavailable.append("watchlist_query_failed")

    # ── 2) 逐只主力资金流 + 实时行情（Flask 安全；并行有界，整体超时 20s）──
    fund_by_code: dict[str, object] = {}
    quote_by_code: dict[str, object] = {}
    if wl:
        try:
            from modules.fetch_parallel import fetch_many
            from modules.fundflow import get_individual_fund_flow

            def _mk(code: str):
                return lambda: get_individual_fund_flow(code, use_estimate_fallback=True, timeout=12.0)

            tasks = []
            for w in wl:
                tasks.append((f"fund:{w['code']}", _mk(w["code"])))
                tasks.append((f"quote:{w['code']}", lambda c=w["code"]: _morning_quote(c)))
            res = fetch_many(tasks, max_workers=6, timeout=20) or {}
            fund_by_code = {w["code"]: res.get(f"fund:{w['code']}") for w in wl}
            quote_by_code = {w["code"]: res.get(f"quote:{w['code']}") for w in wl}
        except Exception:  # noqa: BLE001 - 取数框架级异常：整体降级，不 500
            unavailable.append("watchlist_fund_failed")
            unavailable.append("watchlist_quote_failed")

    for w in wl:
        code = w["code"]
        ff = fund_by_code.get(code)
        if isinstance(ff, dict):
            fund = {
                "source": ff.get("source"),
                "main_net": _ff_yi(ff.get("main_net")),          # 元 -> 亿元
                "main_net_pct": _flt(ff.get("main_net_pct")),     # 已是百分比，原样
                "big_net": _ff_yi(ff.get("big_net")),
                "super_net": _ff_yi(ff.get("super_net")),
                "latest_date": ff.get("latest_date"),
            }
        else:
            fund = {
                "source": None, "main_net": None, "main_net_pct": None,
                "big_net": None, "super_net": None, "latest_date": None,
            }
        watchlist.append({**w, "fund": fund, "quote": _quote_payload(quote_by_code.get(code))})

        # 资金流阈值预警（基于主力净流入占比，非价格）
        if isinstance(ff, dict) and ff.get("source") not in (None, "none"):
            pct = fund["main_net_pct"]
            if pct is not None:
                if pct >= 3.0:
                    level, reason = "强", f"主力净流入占比 +{pct:.2f}%（强）"
                elif pct <= -3.0:
                    level, reason = "弱", f"主力净流出占比 {pct:.2f}%（弱）"
                else:
                    level, reason = "中性", f"主力净流入占比 {pct:+.2f}%（中性）"
            else:
                level, reason = "中性", "主力净流入占比数据缺失"
        else:
            level, reason = "未知", "资金流数据缺失（来源不可用）"
        alerts.append({"code": code, "name": w["name"], "level": level, "reason": reason})

    # ── 3) 板块资金异动（复用 get_industry_fund_flow）──
    try:
        from modules.fundflow import get_industry_fund_flow

        idf = get_industry_fund_flow()
    except Exception:  # noqa: BLE001 - 取数框架级异常：降级为空，不 500
        idf = None
    if idf is None or getattr(idf, "empty", True):
        unavailable.append("sector_flow_unavailable")
    else:
        try:
            for _, r in idf.iterrows():
                sector_items.append({
                    "name": r.get("行业"),
                    "chg_pct": _flt(r.get("涨跌幅")),
                    "net": _ff_yi(r.get("净额")),
                    "leader": r.get("领涨股"),
                    "leader_chg_pct": _flt(r.get("领涨股涨跌幅")),
                })
        except Exception:  # noqa: BLE001 - 解析异常：降级为空，不 500
            sector_items = []
            unavailable.append("sector_flow_parse_failed")

    with_fund = sum(
        1 for w in watchlist
        if (w.get("fund") or {}).get("source") and (w["fund"]["source"] != "none")
    )
    with_quote = sum(1 for w in watchlist if (w.get("quote") or {}).get("price") is not None)
    strong_cnt = sum(1 for a in alerts if a["level"] == "强")
    weak_cnt = sum(1 for a in alerts if a["level"] == "弱")

    data = {
        "watchlist": watchlist,
        "sector_items": sector_items,
        "alerts": alerts,
        "summary": {
            "watch_count": len(watchlist),
            "with_fund": with_fund,
            "with_quote": with_quote,
            "strong_count": strong_cnt,
            "weak_count": weak_cnt,
            "sector_available": len(sector_items) > 0,
        },
        "src_labels": {
            "watchlist_fund": "个股主力资金流(akshare/估算)",
            "watchlist_quote": "个股实时行情(新浪)",
            "sector": "行业资金流(akshare)" if len(sector_items) > 0 else None,
        },
        "unavailable": unavailable,
        "note": _WATCH_NOTE,
    }
    return ok(data=_sanitize(data), message="watch")


# ───────── 实盘交易（只读概览 / trading-account）─────────
# 诚实口径：V2 此处**只读**，聚合本地模拟账本 data/paper_<user>.json（模拟撮合下的
# 账户/持仓/订单流水），**不暴露任何写接口**；实时下单与真实券商（QMT/同花顺）写能力
# 仅在 v1 实盘交易页 /api/trade/* 提供。缺账本 → 诚实返回空（不 500、不补 0）。
_TRADE_NOTE = (
    "本页为 V2 只读概览，读取本地模拟账本（data/paper_<user>.json），反映模拟撮合下的账户 / 持仓 / "
    "订单流水，非真实券商实盘；实时下单与真实券商（QMT / 同花顺）写能力仅在 v1 实盘交易页 /api/trade/* "
    "提供，V2 不暴露任何写接口。数据仅供参考，非投资建议。"
)


@bp.get("/trading-account")
@jwt_required
def trading_account():
    """实盘交易只读概览（43 页 V2 化）。聚合本地模拟账本，四态诚实降级。

    GET /api/v2/read/trading-account
    返回 account / positions / orders 三块；无账本则 available=False + 空数据。
    用户隔离（authz 修复 2026-11-29）：与 /paper-trades 同款——账本归属当前
    JWT 用户（旧实现缺省硬编码 admin，任何登录用户都能看到 admin 账本）。
    """
    user, err = _paper_user_param_or_jwt()
    if err is not None:
        return err
    path = _safe_file(_DATA_DIR, f"paper_{user}.json")
    if path is None:
        return fail(message="非法路径", code="validation_error", http_status=400)

    status, raw = _read_json(path)
    if status != "ok" or not isinstance(raw, dict):
        # 无账本：诚实返回空（不 500、不补 0）
        data = {
            "account": {
                "broker_type": "sim", "mode": "模拟", "init_cash": None, "cash": None,
                "position_cost": None, "total_assets": None, "available": False,
            },
            "positions": [], "orders": [], "note": _TRADE_NOTE, "unavailable": ["ledger_missing"],
        }
        return ok(data=_sanitize(data), message="trading-account")

    try:
        init_cash = _flt(raw.get("init_cash"))
        cash = _flt(raw.get("cash"))

        positions: list[dict] = []
        position_cost = 0.0
        positions_raw = raw.get("positions") or {}
        if isinstance(positions_raw, dict):
            for code, p in positions_raw.items():
                if not isinstance(p, dict):
                    continue
                qty = _flt(p.get("qty"))
                avg_cost = _flt(p.get("avg_cost"))
                cost_basis = (qty * avg_cost) if (qty is not None and avg_cost is not None) else None
                if cost_basis is not None:
                    position_cost += cost_basis
                positions.append({
                    "code": code,
                    "name": p.get("name"),
                    "qty": qty,
                    "avg_cost": avg_cost,
                    "cost_basis": cost_basis,
                })

        orders: list[dict] = []
        trades = raw.get("trades") or []
        if isinstance(trades, list):
            for t in trades:
                if not isinstance(t, dict):
                    continue
                orders.append({
                    "time": t.get("time"),
                    "code": t.get("code"),
                    "name": t.get("name"),
                    "side": t.get("side"),  # 买 / 卖
                    "price": _flt(t.get("price")),
                    "qty": _flt(t.get("qty")),
                    "amount": _flt(t.get("amount")),
                })

        total_assets = (cash + position_cost) if (cash is not None and position_cost is not None) else None
        data = {
            "account": {
                "broker_type": "sim", "mode": "模拟",
                "init_cash": init_cash, "cash": cash,
                "position_cost": position_cost or None,
                "total_assets": total_assets,
                "available": True,
            },
            "positions": positions,
            "orders": orders,
            "note": _TRADE_NOTE,
            "unavailable": [],
        }
        return ok(data=_sanitize(data), message="trading-account")
    except Exception:  # noqa: BLE001 - 账本解析异常：诚实降级
        data = {
            "account": {"broker_type": "sim", "mode": "模拟", "init_cash": None, "cash": None,
                        "position_cost": None, "total_assets": None, "available": False},
            "positions": [], "orders": [], "note": _TRADE_NOTE, "unavailable": ["ledger_parse"],
        }
        return ok(data=_sanitize(data), message="trading-account")


@bp.get("/macro-data")
@jwt_required
def macro_data():
    """宏观数据只读聚合（84 页 V2 化）。复用 modules.macro_data.fetch_all +
    global_regime_score；各指标独立降级（取不到→None），绝不补 0。

    GET /api/v2/read/macro-data
    返回 indicators(各指标字典或 None) + regime(全球风险评分或 None) + unavailable。
    """
    try:
        from modules import macro_data as md
        indicators = md.fetch_all()
        # T-1299：把刚取到的指标直接交给评分，别再回源一遍（同一请求里
        # usd_cny 579ms 曾被白跑两次、us_treasury_10y 三次）。
        regime = md.global_regime_score(indicators)
    except Exception:  # noqa: BLE001 - 取数整体异常：诚实返回空，不 500
        indicators = None
        regime = None

    if indicators is None:
        data = {
            "indicators": {},
            "regime": None,
            "unavailable": ["macro_fetch_failed"],
        }
        return ok(data=_sanitize(data), message="macro-data")

    # 逐指标诚实降级：None 即取不到；unavailable 列出缺失 key，页面如实标注、不编造。
    missing = [k for k, v in indicators.items() if v is None]
    data = {
        "indicators": indicators,
        "regime": regime,
        "unavailable": missing,
    }
    return ok(data=_sanitize(data), message="macro-data")


# ───────── 龙虎榜（85 页 V2 化）─────────
def _lhb_yi(v):
    """净买额（元）→ 亿元，非有限值→None。"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f / 1e8


def _lhb_str(v):
    if v is None:
        return None
    try:
        if isinstance(v, float) and math.isnan(v):
            return None
    except TypeError:
        # ui_audit_exempt: 已知静默跳过 — 该分支无可用数据，不产出伪造结果
        pass
    s = str(v)
    if s in ("", "nan", "None", "NaN"):
        return None
    return s


def _lhb_normalize(part):
    """summarize 产出的 buy_top/sell_top DataFrame → [{code,name,net_yi}]；空→None。"""
    if part is None or not hasattr(part, "empty") or part.empty:
        return None
    from modules import lhb as _lhb
    code_col = _lhb.find_col(part, _lhb.CODE_CANDS)
    name_col = _lhb.find_col(part, _lhb.NAME_CANDS)
    rows = []
    for _, r in part.iterrows():
        rows.append({
            "code": _lhb_str(r[code_col]) if code_col else None,
            "name": _lhb_str(r[name_col]) if name_col else None,
            "net_yi": _lhb_yi(r.get("净买额")),
        })
    return rows


def _lhb_records(df, cap=200):
    """原始明细 → list[dict]（to_json 已把 NaN 转 null，且产出原生数值类型）。"""
    if df is None or not hasattr(df, "empty") or df.empty:
        return None
    try:
        import json
        return json.loads(df.head(cap).to_json(orient="records"))
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None


def _to_float(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _to_int(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return int(round(f))


def _safe_str(v):
    if v is None:
        return None
    try:
        if isinstance(v, float) and math.isnan(v):
            return None
    except TypeError:
        # ui_audit_exempt: 已知静默跳过 — 该分支无可用数据，不产出伪造结果
        pass
    s = str(v)
    if s in ("", "nan", "None", "NaN"):
        return None
    return s


@bp.get("/dragon-tiger")
@jwt_required
def dragon_tiger():
    """龙虎榜只读聚合（85 页 V2 化）。复用 modules.lhb.fetch_lhb(date) + summarize(df)。

    红线（与 modules.lhb 一致）：
    - 取不到（akshare 缺失 / 网络失败 / 非交易日）→ 仍 200、unavailable=['lhb_fetch_failed']，不 500。
    - summarize 返回 None（净买额列识别不到）→ 不猜列编资金方向，buy_top/sell_top 降级为 None，
      但诚实保留原始明细（detail），让用户自己看。
    - 所有数值后端已把 NaN/Inf 清洗为 null，前端不补 0。
    - **date 必须是真实数据日**：由明细自带的日期列解析（modules.lhb.data_date），
      与实际返回内容一致；解析不出 → date=null + data_date_available=false，
      绝不用 now()/today() 冒充数据日。请求日（date 入参）只是"向数据源要哪一天"
      的技术参数，与数据日是两回事（见 modules.lhb docstring）。

    date 参数：YYYYMMDD；**缺省时自动回退最近一个交易日**（2026-11-22 老板需求：
    此前缺省用今天，周末/节假日/盘前必空数据，页面永远「暂不可用」——现在
    周末打开默认显示上一交易日的龙虎榜）。用户显式传 date 则按用户值查（查不到
    照旧诚实降级，绝不悄悄换日期冒充）。
    GET /api/v2/read/dragon-tiger?date=YYYYMMDD[&fallback=1]
    返回 date/data_date_available/count/net_col/net_sum_yi/buy_top/sell_top(各 [code,name,net_yi])/
    detail(每条含 heat 派生热度)/source/unavailable。
    A3-E6：fallback=1 显式开启东财主源→新浪备源双源兜底（7 日回看）并逐条标真实 source；
    缺省维持原单源取数语义。source=None 表示来源未知，绝不冒充主源。
    """
    date = (request.args.get("date") or "").strip() or None
    # T-1361：显式传 date 必须是 8 位形状且为真实日历日期（YYYYMMDD），非法 400——
    # 此前 ?date=abc 被当成「那天没有明细」返回 200 空表，把参数错误伪装成无数据。
    if date is not None:
        try:
            datetime.strptime(date, "%Y%m%d")
        except ValueError:
            return fail(message="date 非法（须为 YYYYMMDD 的真实日期，如 20261231）",
                        code="invalid_param", http_status=400)
    # A3-E6：?fallback=1 显式开启东财→新浪双源兜底（7 日回看）；缺省维持原单源路径，
    # 避免改变既有调用方的取数语义。两条路径都给明细加 heat（v1 热股榜公式）。
    fallback = (request.args.get("fallback") or "").strip().lower() in ("1", "true", "yes")
    df = None
    data_date = None
    source = None
    try:
        from modules import lhb
        fetch_fn = lhb.fetch_lhb_dual_source if fallback else lhb.fetch_lhb
        if date is None:
            # 缺省自动回退：按 [今天(若为交易日), 上一交易日] 顺序探测，
            # 取第一个有明细的日期（周末/节假日/盘中未披露不再永远空页）。
            from datetime import date as _date

            from modules.trading_calendar import is_trading_day, prev_trading_day
            today = _date.today()
            candidates = []
            if is_trading_day(today):
                candidates.append(today.strftime("%Y%m%d"))
            candidates.append(prev_trading_day(today).strftime("%Y%m%d"))
            for cand in candidates:
                df = fetch_fn(cand)
                if df is not None and len(df) > 0:
                    date = cand
                    break
            if df is None or len(df) == 0:
                date = date or candidates[-1]
        else:
            df = fetch_fn(date)
        if df is not None:
            # 数据日：从明细自带的日期列解析（真实数据日），解析不出 → None（不冒充）
            data_date = lhb.data_date(df)
            if "source" in getattr(df, "columns", ()) and len(df):
                raw = df["source"].iloc[0]
                source = str(raw) if raw is not None and str(raw) not in ("", "nan", "None") else None
            if "heat" not in getattr(df, "columns", ()):
                try:
                    df = df.copy()
                    df["heat"] = lhb.compute_heat(df).values
                except Exception as exc:  # noqa: BLE001 - 热度派生失败不毁主明细
                    logging.getLogger(__name__).warning("[dragon-tiger] heat 计算失败: %s", exc)
    except Exception as exc:  # noqa: BLE001 - 取数异常：诚实降级，不 500
        logging.getLogger(__name__).warning(
            "[dragon-tiger] 取数失败: %s", exc, exc_info=True)
        df = None
        data_date = None

    if df is None:
        data = {
            "date": None,
            "data_date_available": False,
            "count": None,
            "net_col": None,
            "net_sum_yi": None,
            "buy_top": None,
            "sell_top": None,
            "detail": None,
            "unavailable": ["lhb_fetch_failed"],
            "source": None,
        }
        return ok(data=_sanitize(data), message="dragon-tiger")

    summary = lhb.summarize(df)
    if summary is None:
        # 明细取到，但净买列识别不到：不显示排名（宁缺毋滥），诚实给原始明细。
        data = {
            "date": data_date,
            "data_date_available": data_date is not None,
            "count": None,
            "net_col": None,
            "net_sum_yi": None,
            "buy_top": None,
            "sell_top": None,
            "detail": _lhb_records(df, cap=200),
            "unavailable": ["net_col_missing"],
            "source": source,
        }
        return ok(data=_sanitize(data), message="dragon-tiger")

    data = {
        "date": data_date,
        "data_date_available": data_date is not None,
        "count": summary["count"],
        "net_col": summary["net_col"],
        "net_sum_yi": _lhb_yi(summary["net_sum"]),
        "buy_top": _lhb_normalize(summary["buy_top"]),
        "sell_top": _lhb_normalize(summary["sell_top"]),
        "detail": _lhb_records(df, cap=200),
        "unavailable": [],
        "source": source,
    }
    return ok(data=_sanitize(data), message="dragon-tiger")


# ───────── 题材热点（75 页 V2 化）─────────
@bp.get("/theme")
@jwt_required
def theme():
    """题材/概念热度只读聚合（75 页 V2 化）。复用 modules.theme_heat.load_concepts()。

    返回概念板块快照的派生字段（name/chg/turnover_p/lifecycle/mv/turnover/up/down/leader）+
    汇总（概念数/上涨/下跌/领涨题材）+ 生命周期分布计数。

    东财受限时 modules.theme_heat 会切同花顺概念资金流真实源，本端点用 source/note/unavailable
    显式标出 fallback 口径；生命周期为启发式分类，非预测。

    红线：两源都取不到→仍 200、unavailable=['theme_concepts_unavailable']、concepts=[]，不 500、不编数据。
    """
    try:
        from modules import theme_heat as th
        df = th.load_concepts()
    except Exception:  # noqa: BLE001
        df = None

    if df is None or getattr(df, "empty", True):
        data = {
            "concepts": [],
            "summary": None,
            "lifecycle_counts": {},
            "unavailable": ["theme_concepts_unavailable"],
        }
        return ok(data=_sanitize(data), message="theme")

    source = None
    heat_basis = None
    if "_source" in df.columns and len(df):
        source = _safe_str(df.iloc[0].get("_source")) or None
        heat_basis = _safe_str(df.iloc[0].get("_heat_basis")) or None
    source_ths = getattr(th, "SOURCE_THS", "ths_fund_flow")
    source_sina = getattr(th, "SOURCE_SINA", "sina_concept")
    note = None
    unavailable = []
    if source == source_ths:
        note = (
            "东财概念板块快照本次不可用，已切换同花顺概念资金流真实源；涨跌幅/净额/领涨股均为原始字段，"
            f"热度={heat_basis or '资金净额绝对值分位'}启发式代理（非换手率、非总市值），生命周期非预测。"
        )
        unavailable = ["theme_eastmoney_unavailable"]
    elif source == source_sina:
        note = (
            "东财/同花顺概念板块快照本次均不可用，已切换新浪概念板块真实源；涨跌幅/领涨股/公司家数均为原始字段，"
            f"热度={heat_basis or '公司家数分位'}启发式代理（非换手率、非总市值、非净额），生命周期非预测。"
        )
        unavailable = ["theme_eastmoney_unavailable", "theme_ths_unavailable"]

    name_c = th.col_of(df, "name")
    chg = df["_chg"]
    life = df["_life"]
    mv_c = th.col_of(df, "mv")
    turnover_c = th.col_of(df, "turnover")
    up_c = th.col_of(df, "up")
    down_c = th.col_of(df, "down")
    leader_c = th.col_of(df, "leader")

    if name_c is None:
        # 缺板块名称字段：无法绘制热力图/排名，诚实降级
        data = {
            "concepts": [],
            "summary": None,
            "lifecycle_counts": {},
            "unavailable": ["theme_name_field_missing"],
        }
        return ok(data=_sanitize(data), message="theme")

    concepts = []
    for _, r in df.iterrows():
        concepts.append({
            "name": _safe_str(r.get(name_c)),
            "chg": _to_float(r["_chg"]),
            "turnover_p": _to_float(r["_turnover_p"]),
            "lifecycle": _safe_str(r.get("_life")),
            "mv": _to_float(r.get(mv_c)) if mv_c else None,
            "turnover": _to_float(r.get(turnover_c)) if turnover_c else None,
            "up": _to_int(r.get(up_c)) if up_c else None,
            "down": _to_int(r.get(down_c)) if down_c else None,
            "leader": _safe_str(r.get(leader_c)) if leader_c else None,
            "net_yi": _to_float(r["_net_yi"]) if "_net_yi" in df.columns else None,
        })

    n_up = int((chg > 0).sum())
    n_down = int((chg < 0).sum())
    life_counts = {str(k): int(v) for k, v in life.value_counts().items()}

    summary = {
        "count": int(len(df)),
        "n_up": n_up,
        "n_down": n_down,
        "top_name": None,
        "top_chg": None,
    }
    if len(df):
        try:
            top_idx = chg.idxmax()
            summary["top_name"] = _safe_str(df.loc[top_idx, name_c])
            summary["top_chg"] = _to_float(chg.loc[top_idx])
        except Exception as e:  # noqa: BLE001 - 解析失败留痕，不静默吞
            logging.getLogger(__name__).warning(
                "[theme] 领涨题材解析失败，top_name/top_chg 诚实保持 None: %s", e)

    data = {
        "concepts": concepts,
        "summary": summary,
        "lifecycle_counts": life_counts,
        "source": source,
        "note": note,
        "unavailable": unavailable,
    }
    return ok(data=_sanitize(data), message="theme")


def _theme_transmission_unavailable(reason: str) -> dict:
    """题材传导的统一不可用信封体（取不到标题 / 异常共用，绝不编臆造题材表）。"""
    return {
        "status": "unavailable",
        "reason": reason,
        "entries": [], "concepts_hit": [], "members_unavailable": [],
        "n_titles": 0, "n_concepts": 0,
    }


def _theme_transmission_titles(limit: int) -> list | None:
    """抓近期新闻标题（去空串）。取不到 → ``None``（**不缓存**，下次请求重试）。

    T-1297：这一步是端点的大头——``EventMiner.mine_events`` 每次新建实例都会重抓
    东财网页 + 财新（实测 0.8s），并对每条标题跑 SnowNLP 情感分析（49 条约 0.7s）。
    新闻按分钟级变化，交给调用方按 ``TTL_TIERS["sentiment"]``（5 分钟）缓存。
    懒 import 保留：调用方 monkeypatch 才生效。
    """
    from modules.news import EventMiner

    df = EventMiner().mine_events(limit=limit, auto_save=False)
    if df is None or getattr(df, "empty", True):
        return None
    titles = []
    for _, r in df.iterrows():
        title = str(r.get("title") or "").strip()
        if title:
            titles.append(title)
    return titles or None


def _theme_transmission_index(titles: list) -> dict | None:
    """标题 → 概念成分股索引（拉真实概念名称 + 命中概念的成分股）。

    取不到 → ``None``（不缓存）。与标题同档缓存，上游概念接口最多每 5 分钟打一次，
    避免每次请求都回源把接口打到限流。
    """
    from modules import event_graph as evg

    return evg.build_index_for_titles(titles) or None


@bp.get("/theme-transmission")
@jwt_required
def theme_transmission():
    """题材事件传导图谱（75 页 ④，按需触发）。抓取近期新闻标题 → 命中概念 → 展开成分股共现排序。

    复用 modules.news.EventMiner + modules.event_graph。取不到标题/概念→status='unavailable'，
    不编臆造题材表；任何异常→仍 200、status='unavailable'，不 500。

    性能（T-1297）：两段有 I/O 的取数（新闻标题 / 概念成分股索引）各自按
    ``TTL_TIERS["sentiment"]``（5 分钟）缓存，键含 limit；共现打分是纯计算，每次照跑。
    任一段取不到都**不缓存**并如实说明是哪一段（失败不锁 5 分钟）。
    """
    from modules.cache_utils import TTL_TIERS, cached_ttl

    from ..utils.params import parse_limit_param

    try:
        from modules import event_graph as evg

        # 统一走有界 helper（lo=1 / hi=200），防 ?limit=-1 绕过条数上限
        limit = parse_limit_param("limit", default=60, hi=200)
        titles = cached_ttl(
            TTL_TIERS["sentiment"],
            f"theme_transmission:titles:limit={limit}",
            lambda: _theme_transmission_titles(limit),
            skip_empty=True,
        )
        if not titles:
            return ok(data=_sanitize(_theme_transmission_unavailable(
                "未取到任何新闻标题（网络不可用或新闻接口异常）",
            )), message="theme-transmission")
        idx = cached_ttl(
            TTL_TIERS["sentiment"],
            f"theme_transmission:index:limit={limit}",
            lambda: _theme_transmission_index(titles),
            skip_empty=True,
        )
        if not idx:
            return ok(data=_sanitize(_theme_transmission_unavailable(
                "概念成分股索引不可用（未取到真实概念数据）",
            )), message="theme-transmission")

        res = evg.build_transmission(titles, idx)
        data = {
            "status": res.get("status", "empty"),
            "basis": res.get("basis"),
            "disclaimer": res.get("disclaimer"),
            "entries": res.get("entries") or [],
            "concepts_hit": res.get("concepts_hit") or [],
            "members_unavailable": res.get("members_unavailable") or [],
            "n_titles": len(titles),
            "n_concepts": len(idx),
        }
        return ok(data=_sanitize(data), message="theme-transmission")
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning("[theme] transmission failed: %s", e)
        return ok(data=_sanitize(_theme_transmission_unavailable(
            f"生成失败：{e}",
        )), message="theme-transmission")


# ───────────────────────── 政策事件传导工作台（只读三层）─────────────────────────
def _policy_sector_name_hits(title: str, body: str) -> list[dict]:
    """本地关键词命中政策「影响方面」（行业名），供列表层直接标注。

    匹配语义与 /policy-transmission 完全一致：标题优先（name → keyword），
    标题零命中时用正文（调用方截前 3000 字）补充（body_name → body_keyword）。
    纯本地、不触网、不 resolve_sector 展开成分股（列表层保持轻量）；
    全部 derived=True 标注，零命中返回 []，不编造行业。
    """
    hits: list[dict] = []
    for s in (sector_map.list_sectors() or []):
        if not isinstance(s, dict):
            continue
        name = str(s.get("board_name") or "").strip()
        if not name:
            continue
        keywords = [k.strip() for k in str(s.get("keywords") or "").split(",")]
        matched_by = None
        if name in title:
            matched_by = "name"
        else:
            for kw in keywords:
                if len(kw) >= 2 and kw in title:
                    matched_by = "keyword"
                    break
        if not matched_by and body:
            if name in body:
                matched_by = "body_name"
            else:
                for kw in keywords:
                    if len(kw) >= 2 and kw in body:
                        matched_by = "body_keyword"
                        break
        if matched_by:
            hits.append({"name": name, "matched_by": matched_by, "derived": True})
    return hits


@bp.get("/policy-documents")
@jwt_required
def policy_documents():
    """政策原文清单（data/policy.db）。列表**不返回完整 body_text**，只给派生 200 字摘录。

    诚实红线：publish_date 原样透出（缺失为 None，绝不 now()/crawled_at 兜底）；
    is_fresh 按数据原文日期判定（派生）；sectors_hit 为本地关键词命中派生的影响方面
    （行业名列表，纯本地不触网）；空库 items=[] + unavailable=['policy_db_empty']，不 500。
    """
    try:
        from ..utils.params import parse_limit_param

        limit = parse_limit_param("limit", default=20, hi=100)
        rows = policy_store.read_recent(limit)
        stats = policy_store.policy_store_stats()
        items = []
        for d in (rows or []):
            if not isinstance(d, dict):
                continue
            body = d.get("body_text")
            excerpt = body[:200] if isinstance(body, str) else ""
            t = d.get("title")
            title = t.strip() if isinstance(t, str) else ""
            body_for_match = body[:3000] if isinstance(body, str) else ""
            items.append({
                "policy_id": d.get("policy_id"),
                "title": d.get("title"),
                "issuing_body": d.get("issuing_body"),
                "doc_number": d.get("doc_number"),
                "publish_date": d.get("publish_date"),
                "source": d.get("source"),
                "source_url": d.get("source_url"),
                "body_source": d.get("body_source"),
                "content_hash": d.get("content_hash"),
                "crawled_at": d.get("crawled_at"),
                "body_excerpt": excerpt,
                "sectors_hit": _policy_sector_name_hits(title, body_for_match),
                "is_fresh": bool(policy_store.is_fresh(d.get("publish_date"))),
            })
        unavailable = []
        if not items:
            unavailable.append("policy_db_empty")
        data = {
            "items": items,
            "stats": stats if isinstance(stats, dict) else {},
            "unavailable": unavailable,
            "note": "body_excerpt 为正文前 200 字截断（派生，非完整原文）；sectors_hit 为政策标题与正文前 3000 字"
                    "对本地行业映射 name/keywords 关键词命中派生的影响方面列表（纯本地、未触网、未编造行业，"
                    "matched_by 标注命中来源）；is_fresh 为按数据原文 publish_date 判定的派生布尔值，"
                    "与 crawled_at 抓取时间语义分离；列表不返回完整 body_text。",
        }
        return ok(data=_sanitize(data), message="policy-documents")
    except Exception as e:  # noqa: BLE001 - 读库异常仍 200 降级，不 500
        logging.getLogger(__name__).warning("[policy] documents failed: %s", e)
        return ok(data=_sanitize({
            "items": [], "stats": {}, "unavailable": ["policy_store_error"],
            "note": f"政策库读取失败，已诚实降级：{e}",
        }), message="policy-documents")


@bp.get("/policy-transmission")
@jwt_required
def policy_transmission():
    """单条政策的本地传导链：标题 × 行业映射 → 标的关联度（纯本地，绝不触网）。

    policy_id 严格 32 位小写 hex 白名单，非法 → 400 validation_error（先于取数）。
    不调用 event_graph.build_index_for_titles（它会触网），只用 sector_map 的本地
    name/keywords 命中 + resolve_sector 的 stock_codes 建临时索引。
    fetch_status=failed / member_count=0 的命中行业列 members_unavailable，不展开成分股、不显示成 0 只。
    """
    pid = request.args.get("policy_id", "")
    if not (isinstance(pid, str) and _POLICY_ID_RE.fullmatch(pid)):
        return fail(message="policy_id 非法（须为 32 位小写 hex）", code="validation_error", http_status=400)
    try:
        from modules import event_graph as evg

        rows = policy_store.read_recent(limit=200)
        doc = None
        for d in (rows or []):
            if isinstance(d, dict) and d.get("policy_id") == pid:
                doc = d
                break
        if doc is None:
            return ok(data=_sanitize({
                "status": "unavailable",
                "policy": None,
                "sectors": [], "entries": [], "concepts_hit": [], "members_unavailable": [],
                "basis": None, "disclaimer": None, "derived_note": None,
                "unavailable": ["policy_not_found"],
            }), message="policy-transmission")

        title = str(doc.get("title") or "").strip()
        # 正文补充命中：仅取正文前 3000 字，避免超长全文拖慢匹配；
        # 缺失或非字符串时不构造正文，诚实跳过（无正文就无法补充）。
        body_text = doc.get("body_text")
        body = body_text[:3000] if isinstance(body_text, str) else ""
        sectors_out = []
        members_unavailable = []
        idx = {}
        for s in (sector_map.list_sectors() or []):
            if not isinstance(s, dict):
                continue
            name = str(s.get("board_name") or "").strip()
            if not name:
                continue
            keywords = [k.strip() for k in str(s.get("keywords") or "").split(",")]
            matched_by = None
            # 标题优先：标题命中即定案，不再用正文重复添加同一行业。
            if name in title:
                matched_by = "name"
            else:
                for kw in keywords:
                    if len(kw) >= 2 and kw in title:
                        matched_by = "keyword"
                        break
            # 标题零命中 → 正文补充（本地关键词共现，非 LLM 判定）。
            if not matched_by and body:
                if name in body:
                    matched_by = "body_name"
                else:
                    for kw in keywords:
                        if len(kw) >= 2 and kw in body:
                            matched_by = "body_keyword"
                            break
            if not matched_by:
                continue
            resolved = sector_map.resolve_sector(name)
            if not isinstance(resolved, dict):
                continue
            codes = [c.strip() for c in str(resolved.get("stock_codes") or "").split(",") if c.strip()]
            sname = str(resolved.get("name") or name)
            sector_info = {
                "name": sname,
                "source": resolved.get("source"),
                "member_count": resolved.get("member_count"),
                "stock_codes_count": len(codes),
                "derived": True,
                "matched_by": matched_by,
            }
            sectors_out.append(sector_info)

            fetch_status = str(resolved.get("fetch_status") or "")
            mc = resolved.get("member_count")
            # 可用性判定只认「真实落库的成分股代码」：精编 sectors 表没有
            # member_count 字段（resolve_sector 返回 None），但持有真实成分股代码，
            # 此前 None→0 会把它们整段误丢弃，还说成「member_count=0」，是假不可用。
            # member_count 仅供展示，缺失显 None，不参与判定。
            if fetch_status == "failed" or not codes:
                unavailable_reason = (
                    "命中行业成分股抓取失败，未展开成分股、未编造标的"
                    if fetch_status == "failed"
                    else "命中行业无可用成分股代码，未展开成分股、未编造标的"
                )
                members_unavailable.append({
                    "name": sname,
                    "fetch_status": fetch_status or None,
                    "member_count": mc,
                    "stock_codes_count": len(codes),
                    "matched_by": matched_by,
                    "derived": True,
                    "reason": unavailable_reason,
                })
                continue
            # 纯本地索引：name 用 code 占位（derived，非真实证券简称）
            idx[sname] = [{"code": c, "name": c} for c in codes]

        # idx 的键就是「标题/正文已命中且有真实成分股的行业名」，即外部已匹配概念。
        # 政策标题多为党建/民生类，不含行业词；把它作为 pre_matched_concepts 传入，
        # 让 build_transmission 不再因标题无行业词而漏掉标的（方向/证据仍取标题，保持诚实）。
        res = evg.build_transmission([title], idx, pre_matched_concepts=set(idx.keys())) if idx else {
            "status": "empty", "entries": [], "concepts_hit": [], "members_unavailable": [],
        }
        entries = evg.display_rows(res)
        for miss in (res.get("members_unavailable") or []):
            members_unavailable.append({
                "name": miss, "fetch_status": None, "derived": True,
                "reason": "命中行业成分股取不到，未展开成分股",
            })

        policy_out = dict(doc)
        policy_out["publish_date"] = doc.get("publish_date")  # 原文缺失为 None，绝不 now() 兜底
        policy_out["is_fresh"] = bool(policy_store.is_fresh(doc.get("publish_date")))
        data = {
            "status": res.get("status", "empty"),
            "policy": policy_out,
            "sectors": sectors_out,
            "entries": entries,
            "concepts_hit": res.get("concepts_hit") or [],
            "members_unavailable": members_unavailable,
            "basis": res.get("basis"),
            "disclaimer": res.get("disclaimer"),
            "derived_note": "行业由政策标题与 list_sectors 的 name/keywords 本地关键词命中派生；"
                            "标题零命中时用政策正文前 3000 字补充匹配（matched_by 标注为 body_name/body_keyword）；"
                            "命中来源包含「标题」与「政策正文前 3000 字」，均为本地关键词共现、非 LLM 判定、非收益预测；"
                            "成分股来自 resolve_sector 的 stock_codes，展示 name 以代码占位（非原文证券简称，derived）；"
                            "关联度 = 文本共现。build_index_for_titles 会触网，本端点不调用。",
            "unavailable": [],
        }
        return ok(data=_sanitize(data), message="policy-transmission")
    except Exception as e:  # noqa: BLE001 - 计算异常仍 200 降级，不 500
        logging.getLogger(__name__).warning("[policy] transmission failed: %s", e)
        return ok(data=_sanitize({
            "status": "unavailable", "policy": None, "sectors": [], "entries": [],
            "concepts_hit": [], "members_unavailable": [],
            "basis": None, "disclaimer": None, "derived_note": None,
            "unavailable": ["policy_transmission_failed"],
            "reason": f"生成失败：{e}",
        }), message="policy-transmission")


@bp.get("/sector-map")
@jwt_required
def policy_sector_map():
    """行业映射覆盖（data/news.db 的 sector_entity_map + sectors 精编表）。status 非法 → 400。"""
    status = request.args.get("status")
    if status is not None and status not in ("ok", "failed", "stale"):
        return fail(message="status 非法（仅 ok|failed|stale）", code="validation_error", http_status=400)
    try:
        items = sector_map.list_sectors(status=status or None) or []
        stats = sector_map.sector_map_stats()
        data = {
            "items": items,
            "stats": stats if isinstance(stats, dict) else {},
            "note": "行业映射来自 data/news.db 的 sector_entity_map（L0 板块名 / L1 少量同义词，规则派生）与 "
                    "sectors 精编表；keywords 非 LLM 全量精编。fetch_status=failed / member_count=0 的行业未展开成分股，未编造标的。",
        }
        return ok(data=_sanitize(data), message="sector-map")
    except Exception as e:  # noqa: BLE001 - 读库异常仍 200 降级，不 500
        logging.getLogger(__name__).warning("[policy] sector-map failed: %s", e)
        return ok(data=_sanitize({
            "items": [], "stats": {},
            "note": f"行业映射读取失败，已诚实降级：{e}",
        }), message="sector-map")


# 强势榜二道闸的单次时间预算（秒）。六维排雷逐股要抓 5 份数据（约 1.5s/只），
# 200 只候选 × 4~6 并发远超 fetch_many 的 12s 整批边界，旧行为是「等满 12.2s 再把
# 除前几只外的结果全部丢弃」。改为小预算 + 逐股缓存累积，见 strong()。
_STRONG_GATE_BUDGET_S = 3.0


@bp.get("/strong")
@jwt_required
def strong():
    """实时强势榜只读聚合（76 页 V2 化）。复用 modules.spot_rank.load_spot_with_source + strong_score。

    返回全市场多因子强势评分（涨幅 0.40 + 量比 0.30 + 换手 0.20 + 成交额 0.10，启发式加权、非预测）；
    按 score 降序输出全部已评分标的（前端再按 top_n / 仅上涨 过滤）。二道闸（scan_and_gate 六维排雷）
    仅对评分 Top 200 候选排雷（控制六维扫描成本，与 v1 全量排雷略有差异），失败→kicked=[] 降级放行。

    红线：取不到快照→仍 200、unavailable=['spot_unavailable']、items=[]，不 500、不编数据；
    计算异常→仍 200、unavailable=['strong_compute_failed']。date=null（实时快照无历史数据日，绝不 now()）。
    """
    try:
        from modules import spot_rank as sr
        raw, src_label = sr.load_spot_with_source()
    except Exception:  # noqa: BLE001 - 取数层已内部降级，这里兜底
        raw, src_label = None, "不可用"

    if raw is None or getattr(raw, "empty", True):
        data = {
            "items": [],
            "src_label": "不可用",
            "kicked": [],
            "unavailable": ["spot_unavailable"],
            "date": None,
        }
        return ok(data=_sanitize(data), message="strong")

    try:
        scored = sr.strong_score(raw)
        code_c = sr._col(scored, "code")
        name_c = sr._col(scored, "name")
        price_c = sr._col(scored, "price")
        chg_c = sr._col(scored, "chg")
        amount_c = sr._col(scored, "amount")
        turnover_c = sr._col(scored, "turnover")
        vr_c = sr._col(scored, "vol_ratio")

        # 二道闸：六维排雷（仅评分 Top 200 候选，控制扫描成本；失败降级放行）
        kicked_codes: set = set()
        kicked_names: list = []
        gate_partial = False
        try:
            from modules.risk_gate import scan_and_gate
            cand = scored.sort_values("_score", ascending=False).head(200)
            cand_list = [
                {"code": str(r.get(code_c, "")), "name": str(r.get(name_c, ""))}
                for _, r in cand.iterrows()
                if code_c
            ]
            if cand_list:
                # T-1301：六维排雷每只候选要抓 5 份逐股数据（实测约 1.5s/只），
                # 200 只远超 fetch_many 的 12s 整批边界 → 旧行为是「等 12.2s，
                # 然后除前几只外结果全被丢弃」。改为小预算：按评分降序先扫可见段，
                # 扫完的结果会进 stock_risk 逐股缓存，下次请求接着推进；
                # 没扫到的按 not_scanned 如实降级，并在 unavailable 里明示「只扫了一部分」。
                _gated, summary = scan_and_gate(
                    cand_list, top_k=len(cand_list),
                    scan_timeout=_STRONG_GATE_BUDGET_S, scan_workers=4)
                for k in (summary.get("kicked") or []):
                    kicked_codes.add(str(k.get("code")))
                    kicked_names.append(_safe_str(k.get("name")))
                gate_partial = (int(summary.get("scanned_real") or 0)
                                < int(summary.get("gate_size") or 0))
        except Exception:  # noqa: BLE001 - 二道闸失败：降级放行，不阻断榜单
            kicked_codes = set()
            kicked_names = []
            gate_partial = False

        items = []
        rank = 0
        for _, r in scored.sort_values("_score", ascending=False).iterrows():
            code = str(r.get(code_c, "")) if code_c else ""
            if code in kicked_codes:
                continue
            rank += 1
            items.append({
                "rank": rank,
                "code": _safe_str(r.get(code_c)) if code_c else None,
                "name": _safe_str(r.get(name_c)) if name_c else None,
                "price": _to_float(r.get(price_c)) if price_c else None,
                "chg": _to_float(r.get(chg_c)) if chg_c else None,
                "amount": _to_float(r.get(amount_c)) if amount_c else None,
                "turnover": _to_float(r.get(turnover_c)) if turnover_c else None,
                "vol_ratio": _to_float(r.get(vr_c)) if vr_c else None,
                "score": _to_float(r.get("_score")),
                "s_chg": _to_float(r.get("_s_chg")),
                "s_vr": _to_float(r.get("_s_vr")),
                "s_to": _to_float(r.get("_s_to")),
                "s_amt": _to_float(r.get("_s_amt")),
            })

        data = {
            "items": items,
            "src_label": _safe_str(src_label) if src_label else "不可用",
            "kicked": kicked_names,
            "unavailable": (["risk_gate_partial"] if gate_partial else []),
            "date": None,
        }
        return ok(data=_sanitize(data), message="strong")
    except Exception as e:  # noqa: BLE001 - 计算异常：诚实降级，不 500
        logging.getLogger(__name__).warning("[strong] 计算失败: %s", e)
        return ok(data=_sanitize({
            "items": [],
            "src_label": _safe_str(src_label) if src_label else "不可用",
            "kicked": [],
            "unavailable": ["strong_compute_failed"],
            "date": None,
        }), message="strong")


# ───────── 行情看板（只读 / quote-board）─────────
# 诚实口径：V2 只读聚合，复用 _w4x_index_quote（akshare 日线已走独立解释器子进程隔离 V8）
# + get_industry_fund_flow（Flask 安全）+ 市场状态（基于服务器北京时间，真实 now，非伪造数据日）。
# 指数/板块数据缺失 → 诚实降级为 null/[]，不 500、不补 0；市场状态基于服务器时间真实计算。
_QUOTE_BOARD_NOTE = (
    "本页为 V2 只读行情看板：主要指数（akshare 日线，离线返回确定性静态样例）+ 行业板块涨跌榜"
    "（行业资金流，含涨跌幅/净额/领涨股）+ 市场状态（基于服务器北京时间）。"
    "指数为页面加载时点快照（日线级），非实时逐笔；板块数据来自行业资金流快照。"
    "数据为加载时点快照，非实时，非投资建议。"
)


def _market_session():
    """基于服务器北京时间的交易时段判定（Flask 安全，复用 time_utils.now_cst_naive）。

    返回 (is_open, text, refresh_ms)。这是「当前交易时段」的真实计算（不是数据日），
    与其它端点「绝不 now()」的口径不冲突——后者约束的是数据日字段，而非市场状态本身。
    """
    from datetime import time as _dt_time
    try:
        from modules.time_utils import now_cst_naive
        now = now_cst_naive()
    except Exception:  # noqa: BLE001
        return (False, "⚪ 行情状态未知", 0)
    wd = now.weekday()
    t = now.time()
    am_start, am_end = (_dt_time(9, 30), _dt_time(11, 30))
    pm_start, pm_end = (_dt_time(13, 0), _dt_time(15, 0))
    after_close = _dt_time(16, 0)
    if wd >= 5:
        return (False, "⚪ 已休市（周末）", 0)
    if am_start <= t <= am_end:
        return (True, "🟢 上午交易中", 60 * 1000)
    if am_end < t < pm_start:
        return (False, "🟡 午间休市", 60 * 1000)
    if pm_start <= t <= pm_end:
        return (True, "🟢 下午交易中", 60 * 1000)
    if pm_end < t <= after_close:
        return (False, "🔵 已收盘", 0)
    return (False, "⚪ 已休市", 0)


@bp.get("/quote-board")
@jwt_required
def quote_board():
    """行情看板只读聚合（10 页 V2 化）。

    返回：indices（主要指数报价）、sectors（行业板块涨跌榜）、market_status（交易时段）、
    summary、src_labels、unavailable、note。
    指数/板块取数失败 → 诚实降级（对应项缺失/null），不 500、不补 0。
    """
    unavailable: list[str] = []
    indices: list[dict] = []
    sectors: list[dict] = []

    # ── 1) 主要指数（复用 _w4x_index_quote；日线取数在子进程，逐指数独立降级）──
    try:
        from modules.fetch_parallel import fetch_many
        tasks = [(code, lambda c=code, n=name: _w4x_index_quote(c, n)) for code, name in _INDEX_DEFS]
        res = fetch_many(tasks, max_workers=min(len(tasks), 5)) or {}
    except Exception:  # noqa: BLE001 - 取数框架级异常：整体降级，不 500
        res = {}
    for code, name in _INDEX_DEFS:
        q = res.get(code)
        if not isinstance(q, dict):
            q = {"code": code, "name": name, "current": None, "prev_close": None,
                 "change": None, "change_pct": None, "date": None}
        indices.append({
            "code": q.get("code", code),
            "name": q.get("name", name),
            "current": _flt(q.get("current")),
            "prev_close": _flt(q.get("prev_close")),
            "change": _flt(q.get("change")),
            "change_pct": _flt(q.get("change_pct")),
            "date": q.get("date"),
        })

    index_available = sum(1 for x in indices if x.get("current") is not None)
    # 子进程整体失败 / 全部指数降级时，必须在 unavailable 里标注数据源不可用：
    # 前端 QuoteBoard 会渲染该列表，不能让「5 张暂无数据卡」变成静默故障。
    if index_available == 0:
        unavailable.append("index_quotes_unavailable")

    # ── 2) 行业板块涨跌榜（复用 get_industry_fund_flow，Flask 安全）──
    try:
        from modules.fundflow import get_industry_fund_flow
        idf = get_industry_fund_flow()
    except Exception:  # noqa: BLE001 - 取数框架级异常：降级为空，不 500
        idf = None
    if idf is None or getattr(idf, "empty", True):
        unavailable.append("sector_flow_unavailable")
    else:
        try:
            for _, r in idf.iterrows():
                sectors.append({
                    "name": r.get("行业"),
                    "chg_pct": _flt(r.get("涨跌幅")),
                    "net": _ff_yi(r.get("净额")),
                    "leader": r.get("领涨股"),
                    "leader_chg_pct": _flt(r.get("领涨股涨跌幅")),
                })
        except Exception:  # noqa: BLE001 - 解析异常：降级为空，不 500
            sectors = []
            unavailable.append("sector_flow_parse_failed")

    # ── 3) 市场状态（服务器北京时间，真实 now，非数据日）──
    try:
        is_open, status_text, refresh_ms = _market_session()
    except Exception:  # noqa: BLE001
        is_open, status_text, refresh_ms = False, "⚪ 行情状态未知", 0

    data = {
        "indices": indices,
        "sectors": sectors,
        "market_status": {
            "is_open": is_open,
            "text": status_text,
            "refresh_ms": refresh_ms,
        },
        "summary": {
            "index_count": len(indices),
            "index_available": index_available,
            "sector_count": len(sectors),
            "sector_available": len(sectors) > 0,
        },
        "src_labels": {
            "indices": "主要指数(akshare 日线)" if index_available > 0 else None,
            "sectors": "行业资金流(akshare)" if len(sectors) > 0 else None,
        },
        "unavailable": unavailable,
        "note": _QUOTE_BOARD_NOTE,
    }
    return ok(data=_sanitize(data), message="quote-board")


# ───────── 数据源 / 接口检测（diagnostics）─────────
# 与 W4-B/W4-C/W4-X 同款红线：@jwt_required + 统一 ok() 信封；只读、绝不写任何数据文件；
# 各检测项独立降级（任一失败只影响该项，不整页 500、不连带其它项）；缺失为 null、绝不补 0；
# 默认**零网络请求**（秒回，离线可用），仅 probe=1 时显式真实探网（旧版 93 页同款口径）。
#
# ⚠️ 刻意不用 data_health.health_rows_enriched()：其 detect_stall() 内部会
#    _ensure_health_table() → CREATE TABLE / CREATE INDEX（写库），违反本蓝图只读契约，
#    且会与在跑的后端服务抢 SQLite 锁。这里改用纯读的 health_rows()。
#
# 接口清单不硬编码：从 current_app.url_map 动态枚举 /api/v2/read/* 的 GET 规则，
# 保证新增/下线端点时清单自动同步（前端据此逐个真实 GET 探测，端到端验证）。
_DIAG_NOTE = (
    "数据源检测只读本地文件与缓存库（默认不触网）；接口检测由前端对真实注册端点逐个发起 "
    "GET 请求并记录 HTTP 状态与耗时。任一检测失败如实标注，不做成功假定、不补 0。"
)


def _diag_source_health():
    """依赖可用性 + 本地缓存表/行数：复用 fetcher 的 data_source_health()（静态、零网络）。

    失败整项降级为 {'available': False, ...}，绝不编造「全部可用」。
    """
    try:
        from ..api.market_routes import get_fetcher
        report = get_fetcher().data_source_health()
    except Exception as e:  # noqa: BLE001
        return {
            "available": False,
            "summary": None,
            "checked_at": None,
            "items": [],
            "reason": f"{type(e).__name__}: {e}"[:200],
        }
    items = []
    for key, info in (report.get("sources") or {}).items():
        if not isinstance(info, dict):
            continue
        items.append({
            "key": key,
            "label": info.get("label") or key,
            "ok": bool(info.get("ok")),
            "detail": info.get("detail"),
            "tables": info.get("tables"),
        })
    return {
        "available": True,
        "summary": report.get("summary"),
        "checked_at": report.get("timestamp"),
        "items": items,
        "reason": None,
    }


def _diag_freshness():
    """各决策数据源真实数据截止日 / 滞后天数 / 状态（纯读本地文件，不写库）。"""
    try:
        from modules.data_health import health_rows
        rows = health_rows()
    except Exception as e:  # noqa: BLE001
        return {
            "available": False,
            "rows": [],
            "reason": f"{type(e).__name__}: {e}"[:200],
        }
    return {"available": True, "rows": rows, "reason": None}


def _diag_refresh_plan():
    """陈旧/停更源「怎么修」——只展示命令与依赖，**绝不自动执行**（T-1289）。

    v1 `82_数据时效性看板` 早就有这块（原样调 modules.data_health.build_refresh_plan），
    v2 只搬了时效表、没搬刷新指引，于是出现「页面告诉你陈旧，却不告诉你怎么修」。

    返回语义区分三态，前端必须分开渲染：
      - 列表（可能为空）：`[]` = 当前没有陈旧/停更源，无需刷新；
      - `None`：计划生成失败（读不到健康数据），前端显「不可得」，不冒充「无需刷新」。
    命令里出现的都是仓内相对路径（scripts/*.py），不含本机绝对路径。
    """
    try:
        from modules.data_health import build_refresh_plan
        return build_refresh_plan(stale_only=True)
    except Exception as e:  # noqa: BLE001
        logging.getLogger(__name__).warning("[diagnostics] 刷新计划生成失败: %s", e)
        return None


# 这些只读 GET 端点缺少必填 query 参数会直接 400（validation_error / invalid_param）。
# 早期 _diag_endpoints 只按 "<" 判断参数需求，把它们当成「可直接探测」，
# 接真实后端时接口检测约 10 个端点假报 HTTP 400、数据浏览器一选就报错。
# 单一真理源：新增需参端点必须登记在这里（tests/test_diagnostics_endpoint_contract.py 会扫）。
# paper-trades 已于 authz ①（2026-11-29）改为 JWT 归属、无参可读，不再属于「缺参即 400」；
# 它归入 tests/test_diagnostics_endpoint_contract.py::_VALIDATION_ONLY_400。
_DIAG_REQUIRED_QUERY = {
    "/api/v2/read/review-notes": {"date": "2026-09-21"},
    "/api/v2/read/six-dim": {"code": "600519"},
    "/api/v2/read/stock-profile": {"code": "600519"},
    # 个股事件追踪：code 必填，缺参即 400（invalid_param），登记以免诊断探测假报故障。
    "/api/v2/read/stock-events": {"code": "600519"},
    # 个股事件因子：code 须为 6 位数字，缺参即 400（invalid_param）；
    # 事件因子端点批次新增，此前未单跑守卫，漏登记 2026-11-30 补齐。
    "/api/v2/read/event-factor": {"code": "600519"},
    "/api/v2/read/technical-score": {"code": "600519"},
    "/api/v2/read/fundamentals": {"code": "600519"},
    "/api/v2/read/financials": {"code": "600519"},
    "/api/v2/read/stock-kline": {"code": "600519"},
    "/api/v2/read/compare-one": {"code": "600519"},
    "/api/v2/read/research-deep": {"code": "600519"},
    "/api/v2/read/stock-intraday": {"code": "600519"},
    "/api/v2/read/index-kline": {"code": "sh000001"},
    # backtest 缺 ticker 即 fail(400, invalid_param)；必须登记，否则诊断探测会假报 400。
    "/api/v2/read/backtest": {"ticker": "600519"},
    # 68 页 z-score 轨迹：缺 dim 即 400；window 可选（缺省 250）。
    "/api/v2/read/breadth-zseries": {"dim": "up_count"},
    # 81 页语义解析层：缺 query 即 400。不登记会被 _diag_endpoints() 当成
    # 「可直接探测」，诊断页点开必拿到 invalid_param 而假报接口故障。
    "/api/v2/read/nl-screen": {"query": "创业板"},
    # 政策传导：缺 policy_id 即 400（32 位小写 hex 白名单，先于取数校验）。
    # 由政策上下文批次新增，此前未单跑本守卫，漏登记漂移 2026-11-20 补齐。
    "/api/v2/read/policy-transmission": {"policy_id": "0123456789abcdef0123456789abcdef"},
    # 51 页晨报相关新闻：缺 keyword 即 400（invalid_param）；不登记会被诊断探测假报故障。
    "/api/v2/read/news": {"keyword": "茅台"},
    # A3 批次 E3/E4/E5：三个新增只读端点缺参即 400，登记以免诊断探测假报故障。
    "/api/v2/read/health-scan": {"codes": "600519"},
    "/api/v2/read/industry-pe": {"industry": "白酒"},
    "/api/v2/read/valuation-drill": {"code": "600519"},
}


def _diag_endpoints():
    """从 Flask url_map 动态枚举只读 GET 端点。

    needs_params 覆盖路径参数（<...>）与必填 query 参数两类；需参端点
    probe_path=None（不自动探测），并带 required_query / sample_query 供
    数据浏览器生成输入框与合法示例值（示例值不是真实业务数据，UI 会标注）。
    """
    from flask import current_app
    out = []
    for rule in current_app.url_map.iter_rules():
        path = rule.rule
        if not path.startswith("/api/v2/read/") or "GET" not in (rule.methods or set()):
            continue
        params = _DIAG_REQUIRED_QUERY.get(path, {})
        has_path_param = "<" in path
        required = (["<path>"] if has_path_param else []) + sorted(params)
        needs_params = bool(required)
        sample_query = "&".join(f"{k}={v}" for k, v in params.items()) if params else None
        out.append({
            "path": path,
            "needs_params": needs_params,
            "probe_path": None if needs_params else path,
            "required_query": required,
            "sample_query": sample_query,
        })
    return sorted(out, key=lambda x: x["path"])


def _diag_network_probe():
    """四源真实网络探测：仅 probe=1 显式触发，复用 fetcher 的 realtime_probe 能力。"""
    try:
        from ..api.market_routes import get_fetcher
        report = get_fetcher().data_source_health(realtime_probe=True)
    except Exception as e:  # noqa: BLE001
        return {"available": False, "levels": [],
                "reason": f"{type(e).__name__}: {e}"[:200]}
    probe = report.get("probe") or {}
    if probe.get("status") == "unavailable":
        return {"available": False, "levels": [], "reason": probe.get("reason")}
    levels = [
        {"level": lv, "ok": bool((info or {}).get("ok")),
         "detail": (info or {}).get("detail"),
         "latency_ms": (info or {}).get("latency_ms")}
        for lv, info in probe.items()
    ]
    return {"available": True, "levels": levels, "reason": None}


def _diag_shepherd_history():
    """牧羊人历史主档完整性 + 最近一次漂移检出（纯只读，不写库、不触网）。

    T-1286：T-1282 让「历史值漂移」可告警，但结果只写日志等于没人看；
    这里把主档/镜像一致性与漂移记录整理成面板可读字段。
    任一子项不可读 -> 对应字段为 null / synced=None，不谎报「一致」。
    """
    try:
        from modules.data_health import shepherd_history_health
        return shepherd_history_health()
    except Exception as e:  # noqa: BLE001
        return {
            "available": False, "csv": None, "mirror": None,
            "synced": None, "drift": None,
            "reason": f"{type(e).__name__}: {e}"[:200],
        }


def _diag_trading_calendar():
    """交易日历覆盖状态（只读、零网络）。

    T-1320：日历只内置到 2027 年，缺失年份会退化成「工作日」近似——法定节假日被当成
    交易日，决策/新鲜度判定随之失真。该退化此前完全无声，这里让运维在面板上看得见。
    """
    try:
        from modules.trading_calendar import calendar_status
        return calendar_status()
    except Exception as e:  # noqa: BLE001 - 诊断字段本身失败不得拖垮整个 diagnostics
        return {"available": False, "reason": f"{type(e).__name__}: {e}"[:200]}


@bp.get("/diagnostics")
@jwt_required
def diagnostics():
    """数据源 + 接口检测数据。GET /api/v2/read/diagnostics[?probe=1]。

    默认零网络（秒回）；probe=1 时额外对四源各发一次真实日线请求（约数秒），
    结果放在 probe 字段，与旧版 93 页「真实网络探测」按钮同款口径。
    """
    want_probe = request.args.get("probe", "") in ("1", "true", "True")
    data = {
        "sources": _diag_source_health(),
        "freshness": _diag_freshness(),
        "refresh_plan": _diag_refresh_plan(),
        "shepherd_history": _diag_shepherd_history(),
        "trading_calendar": _diag_trading_calendar(),
        "endpoints": _diag_endpoints(),
        "probe": _diag_network_probe() if want_probe else None,
        "note": _DIAG_NOTE,
    }
    return ok(data=_sanitize(data), message="diagnostics")


# ───────── 决策闭环健康度（v2 全局停摆告警）─────────
# 真值源唯一在 modules.decision.assess_decision_loop_health()（与 v1 54 页同源）。
# 端点只透传：不重写分级、不补零、不把「调度停摆」洗成接口 error，也不伪装成 ok 数据。
@bp.get("/decision-loop-health")
@jwt_required
def decision_loop_health():
    """决策闭环是否仍在运行（供 v2 AppShell 全局横幅判定）。

    业务状态 ok/warn/stale/dead/unknown 在 data.status；信封 status=ok 只表示接口本身可用。
    快照缺失时 assess() 已如实返回 dead + null 字段，此处不做任何兜底或美化。
    """
    from modules.decision import assess_decision_loop_health

    return ok(data=assess_decision_loop_health(), message="decision-loop-health")


# ───────── Parity B 批次：广度分化 / 温度回测 / 看板偏好 / 复盘笔记写入 ─────────
# 本批四个端点均为新增；校验失败统一 422 validation_error（既有只读端点仍为 400，互不改动）。
# v2 看板组件稳定 id（frontend-v2/src/features/dashboard/DashboardCustom.tsx:37-43），
# 顺序即默认展示顺序；与 v1 Streamlit 页的 widget key 无关。
_DASHBOARD_WIDGETS = frozenset({
    "snapshot", "recommendation", "breadth", "event", "backtest",
    # 2026-12-05 B4：补齐 v1 73 的三块（市场状态机 / 连板梯队 / 涨停炸板统计），
    # 复用既有只读端点 market-panorama / ladder-detail / breadth-history。
    "regime", "ladder", "limit_stats",
})
_REVIEW_MAX_CHARS = 500_000


def _bb_float(raw, default, lo, hi, name):
    """解析 query 浮点：缺省取 default；非法/越界返回 (None, 错误信息)。"""
    if raw is None or raw == "":
        return default, None
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None, f"{name} 必须是数值"
    if not math.isfinite(v) or v < lo or v > hi:
        return None, f"{name} 必须在 {lo}~{hi} 之间"
    return v, None


def _bb_int(raw, default, lo, hi, name):
    """解析 query 整数：缺省取 default（可为 None 表示全历史）；非法/越界返回 (None, 错误信息)。"""
    if raw is None or raw == "":
        return default, None
    try:
        v = int(raw)
    except (TypeError, ValueError):
        return None, f"{name} 必须是整数"
    if v < lo or v > hi:
        return None, f"{name} 必须在 {lo}~{hi} 之间"
    return v, None


@bp.get("/breadth-divergence")
@jwt_required
def breadth_divergence():
    """61 广度结构分化：透传 modules.breadth_divergence 三段纯函数，不重算、不补零。

    任一数据源缺失时对应分段 available=false 原样透出；顶层 available=任一分段可用。
    具体哪段可用看各分段自身的 available（calendar/divergence/trend）。

    健壮性：模块 import / 计算异常 → 仍 200、available=false + unavailable 标注，
    绝不 500（异常一律落日志，不静默吞掉）。
    """
    red_thresh, err = _bb_float(request.args.get("red_thresh"), 50.0, 0.0, 100.0, "red_thresh")
    if err:
        return fail(message=err, code="validation_error", http_status=422)
    ld_quantile, err = _bb_float(request.args.get("ld_quantile"), 0.9, 0.01, 0.99, "ld_quantile")
    if err:
        return fail(message=err, code="validation_error", http_status=422)
    window_days, err = _bb_int(request.args.get("window_days"), 750, 1, 5000, "window_days")
    if err:
        return fail(message=err, code="validation_error", http_status=422)

    try:
        from modules import breadth_divergence as _bd

        cal = _bd.breadth_calendar()
        div = _bd.divergence_episodes(red_thresh=red_thresh, ld_quantile=ld_quantile)
        trend = _bd.breadth_trend(window_days=window_days)
        data = {
            "available": any(bool(x.get("available")) for x in (cal, div, trend)),
            "calendar": cal,
            "divergence": div,
            "trend": trend,
        }
    except Exception as exc:  # noqa: BLE001 - 计算异常：诚实降级，不 500
        logging.getLogger(__name__).warning(
            "[breadth-divergence] 计算失败: %s", exc, exc_info=True)
        data = {
            "available": False,
            "calendar": {"available": False, "years": [], "months": list(range(1, 13)),
                         "z": [], "latest_year": None},
            "divergence": {"available": False, "threshold_red": red_thresh, "ld_p90": None,
                           "episodes": [], "current": None, "n_episodes": 0},
            "trend": {"available": False, "dates": [], "red_ratio": [], "limit_down": []},
            "reason": f"{type(exc).__name__}: {exc}",
            "unavailable": ["breadth_divergence_failed"],
        }
    return ok(data=data, message="breadth-divergence")


@bp.get("/temperature-backtest")
@jwt_required
def temperature_backtest():
    """63 全温度档历史回测：原样透出 modules.temperature_backtest.band_backtest。

    window_days 缺省（None）= 全历史；合法 1~5000，仅取最近 N 个交易日，口径不变。
    与单标的策略回测 /api/v2/read/backtest 无关，不要复用。

    健壮性：模块 import / 计算异常 → 仍 200、available=false + reason + unavailable，
    绝不 500（异常一律落日志，不静默吞掉）。
    """
    window_days, err = _bb_int(request.args.get("window_days"), None, 1, 5000, "window_days")
    if err:
        return fail(message=err, code="validation_error", http_status=422)

    try:
        from modules import temperature_backtest as _tb

        data = _tb.band_backtest(window_days=window_days)
    except Exception as exc:  # noqa: BLE001 - 计算异常：诚实降级，不 500
        logging.getLogger(__name__).warning(
            "[temperature-backtest] 计算失败: %s", exc, exc_info=True)
        data = {
            "available": False,
            "reason": f"{type(exc).__name__}: {exc}",
            "unavailable": ["temperature_backtest_failed"],
        }
    return ok(data=data, message="temperature-backtest")


@bp.put("/user-dashboard")
@jwt_required
def save_user_dashboard():
    """写入 v2 看板偏好（data/user_dashboard.json），保留用户输入顺序。

    合法 id 白名单为 v2 组件稳定 id（DashboardCustom.tsx WIDGETS）：snapshot /
    recommendation / breadth / event / backtest / regime / ladder / limit_stats；
    widgets 必须是 1~8 项、全合法且不重复，否则 422 validation_error。
    写入走 atomic_json_dump，杜绝半写。
    GET /api/v2/read/user-dashboard 读同一文件（_FILE_WHITELIST["user_dashboard"]）。
    """
    from modules.atomic_io import atomic_json_dump

    body = request.get_json(silent=True)
    widgets = body.get("widgets") if isinstance(body, dict) else None
    if not isinstance(widgets, list) or not (1 <= len(widgets) <= 8):
        return fail(message="widgets 必须是 1~8 项的数组", code="validation_error", http_status=422)
    if any(not isinstance(w, str) or w not in _DASHBOARD_WIDGETS for w in widgets):
        return fail(message="widgets 含非法 key", code="validation_error", http_status=422)
    if len(set(widgets)) != len(widgets):
        return fail(message="widgets 不允许重复", code="validation_error", http_status=422)

    atomic_json_dump({"widgets": widgets}, str(_FILE_WHITELIST["user_dashboard"]))
    return ok(data={"widgets": widgets}, message="user-dashboard saved")


@bp.put("/review-notes")
@jwt_required
def save_review_notes():
    """写入指定日期复盘笔记（data/review_notes_<date>.md），UTF-8 全文覆盖。

    date 复用 _valid_date（形状 + 真实日历）；content 必须是 ≤500000 字符的字符串，
    空串允许（空白笔记，文件仍写入）；校验失败 422 validation_error。
    路径经 _safe_file 防穿越，写入走 atomic_write_text；GET /review-notes?date= 读同一文件。
    """
    from modules.atomic_io import atomic_write_text

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return fail(message="body 必须是 JSON 对象", code="validation_error", http_status=422)
    date = body.get("date")
    if not _valid_date(date):
        return fail(message="date 非法（须为真实 YYYY-MM-DD）", code="validation_error", http_status=422)
    content = body.get("content")
    if not isinstance(content, str) or len(content) > _REVIEW_MAX_CHARS:
        return fail(message="content 必须是 ≤500000 字符的字符串", code="validation_error", http_status=422)

    path = _safe_file(_DATA_DIR, f"review_notes_{date}.md")
    if path is None:
        return fail(message="非法路径", code="validation_error", http_status=422)
    atomic_write_text(content, str(path))
    return ok(data={"date": date, "content": content}, message="review-notes saved")


# ───────── 市场温度计（59 页迁移：温度合成 + 极端区信号 + 历史情境类比）─────────
# 契约（同款红线）：@jwt_required + 统一 ok/fail 信封；聚合 modules.market_temperature
# 三块能力（temperature / extreme_signal / analogs），全部透传不重算、不补零。
# 实时快照来自 modules.shepherd.get_shepherd_today；快照不可用 → 三块诚实降级
# （available=false + 中文 reason），绝不编造温度、绝不用 now() 兜底日期。
# hist_days 为白名单参数（60/250/2000，对应近一季/近一年/全历史），非法 → 422。
_MT_HIST_DAYS_WHITELIST = frozenset({60, 250, 2000})


def _mt_parse_hist_days(raw):
    """hist_days 白名单校验：缺省 2000；非整数 / 不在白名单 → (None, 错误文案)。"""
    if raw is None or raw == "":
        return 2000, None
    try:
        v = int(raw)
    except (TypeError, ValueError):
        return None, "hist_days 必须是整数（可选 60/250/2000）"
    if v not in _MT_HIST_DAYS_WHITELIST:
        return None, "hist_days 仅支持 60/250/2000（近一季/近一年/全历史）"
    return v, None


def _mt_indicators_meta(meta):
    """把 shepherd meta 透传为 JSON 友好结构：available 键名清单 + unavailable [k, reason] 对。"""
    if not isinstance(meta, dict):
        return [], []
    avail = [str(x) for x in (meta.get("available") or [])]
    unavail = [
        [str(x[0]), str(x[1])]
        for x in (meta.get("unavailable") or [])
        if isinstance(x, (list, tuple)) and len(x) >= 2
    ]
    return avail, unavail


@bp.get("/market-temperature")
@jwt_required
def market_temperature():
    """59 市场温度计：温度合成 + 极端区信号 + 历史情境类比，三块聚合透传。

    GET /api/v2/read/market-temperature?hist_days=2000
    hist_days 白名单 {60, 250, 2000}（v1 侧栏三档语义；>=2000 走 CSV 长历史路径），
    缺省 2000；非法值 → 422 validation_error。

    取数红线：实时快照来自 modules.shepherd.get_shepherd_today（今日 dict 自带 date
    键时透出为 data_as_of，缺失则省略该键，禁止 now()/today() 生成日期）；快照不可用
    → 三块全部 available=false + 中文 reason + temp=None + contributions=[]，绝不补 0。
    任一块计算异常 → 仍 200 + 该块诚实降级 + 落日志（不静默吞）。
    温度无可用指标时 temp=None + available=False + unavailable=['no_indicators']，绝不补 0
    （标量 shepherd_temperature 的 50.0 仅为决策链占位，不对外展示）。
    """
    hist_days, err = _mt_parse_hist_days(request.args.get("hist_days"))
    if err:
        return fail(message=err, code="validation_error", http_status=422)

    try:
        from modules import market_temperature as _mt
        from modules import shepherd as _shepherd

        today, meta = _shepherd.get_shepherd_today()
        if not (isinstance(meta, dict) and meta.get("available")):
            today = None
    except Exception as exc:  # noqa: BLE001 - 快照获取失败：三块诚实降级，不 500
        logging.getLogger(__name__).warning(
            "[market-temperature] shepherd 今日快照获取失败: %s", exc, exc_info=True)
        today, meta = None, None

    ind_avail, ind_unavail = _mt_indicators_meta(meta)

    # ── 1. 温度合成 + 各指标贡献明细（透传 shepherd_temperature_detail）──
    if today is not None:
        try:
            detail = _mt.temperature_contributions(today, hist_days=hist_days)
            # 诚实口径：detail 的 available 决定端点 available；无指标时 temp=None，
            # 绝不拿标量函数的 50.0 占位冒充真实温度。
            available = bool(detail.get('available'))
            temperature = {
                "available": available,
                "temp": detail.get("temp"),
                "contributions": detail.get("contributions") or [],
                "reason": None if available else "无可用情绪指标，无法计算市场温度",
                "indicators_available": ind_avail,
                "indicators_unavailable": ind_unavail,
                "unavailable": detail.get('unavailable') or [],
            }
        except Exception as exc:  # noqa: BLE001 - 计算异常：诚实降级，不 500
            logging.getLogger(__name__).warning(
                "[market-temperature] 温度计算失败: %s", exc, exc_info=True)
            temperature = {
                "available": False, "temp": None, "contributions": [],
                "reason": f"温度计算失败：{type(exc).__name__}: {exc}",
                "indicators_available": ind_avail,
                "indicators_unavailable": ind_unavail,
                "unavailable": [],
            }
    else:
        temperature = {
            "available": False, "temp": None, "contributions": [],
            "reason": "实时广度快照不可用，无法计算市场温度",
            "indicators_available": ind_avail,
            "indicators_unavailable": ind_unavail,
            "unavailable": [],
        }

    # ── 2. 极端区信号（sentiment_edge.panic_reversal 完整透传）──
    if today is not None:
        try:
            extreme = _mt.extreme_zone_signal(today)
        except Exception as exc:  # noqa: BLE001 - 内部已兜底，此处纯防御
            logging.getLogger(__name__).warning(
                "[market-temperature] 极端区信号失败: %s", exc, exc_info=True)
            extreme = {
                "available": False, "evaluated": False, "triggered": False,
                "hits": [], "prob": None, "base_rate": None, "edge_pp": None,
                "strength_hint": None,
                "statement": f"极端区信号计算异常：{exc}",
                "abstain": True, "reason": f"{type(exc).__name__}: {exc}",
            }
    else:
        extreme = {
            "available": False, "evaluated": False, "triggered": False,
            "hits": [], "prob": None, "base_rate": None, "edge_pp": None,
            "strength_hint": None,
            "statement": "实时广度快照不可用，无法评估极端区信号",
            "abstain": True, "reason": "实时广度快照不可用",
        }

    # ── 3. 历史情境类比（无前视检索，historical_analogs 完整透传）──
    if today is not None:
        try:
            analogs = _mt.historical_analogs(today, k=8)
        except Exception as exc:  # noqa: BLE001 - 计算异常：诚实降级，不 500
            logging.getLogger(__name__).warning(
                "[market-temperature] 历史类比计算失败: %s", exc, exc_info=True)
            analogs = {"available": False, "today_metrics": None, "analogs": [],
                       "reason": f"{type(exc).__name__}: {exc}"}
    else:
        analogs = {"available": False, "today_metrics": None, "analogs": [],
                   "reason": "实时广度快照不可用"}

    data = {
        "hist_days": hist_days,
        "temperature": temperature,
        "extreme_signal": extreme,
        "analogs": analogs,
    }
    # 真实数据日仅在快照自带 date 键时透出；禁止 now()/today() 兜底生成日期
    if isinstance(today, dict) and today.get("date") is not None:
        data["data_as_of"] = today["date"]

    return ok(data=_sanitize(data), message="market-temperature")


# ───────── 复盘笔记图片上传 / 读取（51 每日晨报 v2 迁移）─────────
# 契约（与前端 v2 上传 UI 逐字对齐）：
#   POST /api/v2/read/review-images  multipart/form-data，字段 file + date(YYYY-MM-DD)
#     成功 200：ok(data={filename, url, date})，url=/api/v2/read/review-images/<date>/<filename>
#     失败 4xx：fail 结构化错误 + 中文 message
#   GET  /api/v2/read/review-images/<date>/<filename>：回显图片字节，Content-Type 白名单映射
# 安全红线：扩展名白名单 + magic bytes 双重校验（防扩展名伪装）；≤5MB；
#   文件名服务端生成（禁止原文件名直拼，v1 的 review_<date>_<原名> 有穿越/注入风险）；
#   存储落 data/review_images/；GET 路径参数经 _safe_file 防穿越。
import os as _os  # noqa: E402
import secrets as _secrets  # noqa: E402

_REVIEW_IMG_MAX_BYTES = 5 * 1024 * 1024  # 5MB
_REVIEW_IMG_MIMES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}


def _review_img_dir():
    """图片存储目录：data/review_images/（请求时求值，便于测试 monkeypatch _DATA_DIR）。"""
    return _DATA_DIR / "review_images"


def _review_img_magic_ok(ext: str, head: bytes) -> bool:
    """magic bytes 白名单校验（防扩展名伪装）：head 需 ≥12 字节。"""
    if ext == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == "gif":
        return head.startswith((b"GIF87a", b"GIF89a"))
    if ext == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return False


@bp.post("/review-images")
@jwt_required
def upload_review_image():
    """上传复盘笔记图片（multipart），落 data/review_images/review_u<uid>_<date>_<12hex>.<ext>。

    校验链（任一失败 422 validation_error + 中文 message，落日志）：
      1. file 字段存在且 date 经 _valid_date（形状 + 真实日历）；
      2. 扩展名 ∈ {png,jpg,jpeg,gif,webp}（小写化后校验，取自原文件名仅用于定扩展，
         最终文件名服务端生成，不含任何用户输入）；
      3. ≤5MB（先看 content_length 早拒，再读流超限兜底）；
      4. magic bytes 与声称扩展一致。
    写入走 modules.atomic_io.unique_tmp_path + os.replace（二进制版无现成函数，
    唯一 tmp 名保证并发写互不干扰，os.replace 原子落盘）。
    """
    log = logging.getLogger(__name__)
    f = request.files.get("file")
    if f is None or not f.filename:
        return fail(message="缺少 file 字段", code="validation_error", http_status=422)
    date = request.form.get("date")
    if not _valid_date(date):
        return fail(message="date 非法（须为真实 YYYY-MM-DD）", code="validation_error", http_status=422)

    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in _REVIEW_IMG_MIMES:
        log.warning("[review-images] 拒绝非白名单扩展: %r", f.filename)
        return fail(
            message="仅支持 png/jpg/jpeg/gif/webp 图片",
            code="validation_error", http_status=422,
        )

    # 大小限制：content_length 已知时先早拒；否则读流至上限+1 兜底
    if request.content_length is not None and request.content_length > _REVIEW_IMG_MAX_BYTES:
        log.warning("[review-images] 请求体超限: %s bytes", request.content_length)
        return fail(message="图片大小不能超过 5MB", code="validation_error", http_status=422)
    data = f.stream.read(_REVIEW_IMG_MAX_BYTES + 1)
    if len(data) > _REVIEW_IMG_MAX_BYTES:
        log.warning("[review-images] 图片超限: filename=%r ext=%s", f.filename, ext)
        return fail(message="图片大小不能超过 5MB", code="validation_error", http_status=422)

    head = data[:16]
    if not _review_img_magic_ok(ext, head):
        log.warning("[review-images] magic bytes 与扩展不符: ext=%s head=%r", ext, head[:12])
        return fail(message="图片内容与扩展名不符", code="validation_error", http_status=422)

    # 服务端生成文件名：review_u<uid>_<date>_<12位随机hex>.<ext>，不含任何用户输入
    # （uid 取自 JWT 认证后的 g.current_user.id，是服务端可信值。2026-12-04 起文件带
    #  用户私有维度：GET 按归属放行——修复「任何登录用户拿到 URL 即可读他人图片」。）
    final_name = f"review_u{g.current_user.id}_{date}_{_secrets.token_hex(6)}.{ext}"
    target_dir = _review_img_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / final_name
    from modules.atomic_io import unique_tmp_path
    tmp = unique_tmp_path(str(target))
    try:
        with open(tmp, "wb") as out:
            out.write(data)
        _os.replace(tmp, str(target))
    except OSError:
        try:
            _os.remove(tmp)
        except OSError as e:
            # tmp 清理失败不影响主流程（落盘失败已由外层 log.exception 留痕）；
            # 留 debug 便于排查残留 tmp，最终由磁盘维护路径兜底。
            log.debug("[review-images] 临时文件清理失败（%s）：%s", tmp, e)
        log.exception("[review-images] 写入失败: %s", target)
        return fail(message="图片保存失败", code="internal_error", http_status=500)

    log.info("[review-images] 上传成功: %s (%d bytes)", target.name, len(data))
    return ok(
        data={
            "filename": final_name,
            "url": f"/api/v2/read/review-images/{date}/{final_name}",
            "date": date,
        },
        message="图片上传成功",
    )


@bp.get("/review-images/<date>/<filename>")
@jwt_required
def get_review_image(date, filename):
    """回显复盘图片字节。存储为扁平布局 data/review_images/<filename>（与 v1 页 51
    的 review_images/ 链接兼容），故 date 仅用于前缀一致性校验；filename 经 _safe_file
    防穿越；mimetype 按白名单映射，扩展不在白名单/文件不存在 → 404（不泄露存在性）。

    归属校验（2026-12-04）：新命名 review_u<uid>_<date>_<hex>.<ext> 带用户私有维度，
    非本人且非 admin → 404「资源不存在」（反枚举口径，与不存在/穿越同文案）；
    旧命名 review_<date>_<hex>.<ext>（2026-11-20 ~ 2026-12-04 期间产出）为遗留兼容
    放行——归属不可考，不编造不迁移，待磁盘维护路径自然淘汰。"""
    if not _valid_date(date):
        return fail(message="date 非法", code="not_found", http_status=404)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    mime = _REVIEW_IMG_MIMES.get(ext)
    if mime is None:
        return fail(message="资源不存在", code="not_found", http_status=404)
    if filename.startswith("review_u"):
        # 新命名：review_u<uid>_<date>_<hex>.<ext> —— 先验归属再验 date 前缀
        uid_part, _, after_uid = filename[len("review_u"):].partition("_")
        owner_ok = (
            uid_part.isdigit()
            and (int(uid_part) == g.current_user.id or g.current_user.role == "admin")
            and after_uid.startswith(f"{date}_")
        )
        if not owner_ok:
            return fail(message="资源不存在", code="not_found", http_status=404)
    elif not filename.startswith(f"review_{date}_"):
        # 遗留命名：review_<date>_<hex>.<ext> —— date 前缀一致性校验，不一致 → 404
        return fail(message="资源不存在", code="not_found", http_status=404)
    path = _safe_file(_review_img_dir(), filename)
    if path is None:
        return fail(message="资源不存在", code="not_found", http_status=404)
    if not path.is_file():
        return fail(message="图片不存在", code="not_found", http_status=404)
    from flask import Response
    # 内联图片字节：Content-Disposition: inline 标明这是文件型响应（图片回显），
    # 与会话导出下载同属信封契约的文件型豁免，不走 ok()/fail() JSON 信封。
    return Response(
        path.read_bytes(),
        mimetype=mime,
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


# ───────────────────────── 个股事件追踪（v1 pages/23 → React v2，只读）────────────────────────
_STOCK_EVENTS_NOTE = (
    "个股事件来自公开公告与新闻，情感判定为词典/SnowNLP 启发式结果，仅供参考、"
    "未经因果验证，不构成投资建议；数据缺失时字段为 null 未做任何填充。"
)
_STOCK_EVENTS_LIMITS = {10, 20, 30, 50}


def _se_date(v):
    """事件/数据日期 -> 'YYYY-MM-DD' | None；非真实日期一律 null，禁 now()/today() 兜底。"""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        # ui_audit_exempt: 非标量输入不可判空，交由后续形状校验处理
        pass
    s = str(v).strip()[:10]
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else None


def _se_str(v):
    """字符串字段 -> str|None；None/NaN/NaT/空串一律 null。

    pandas 构造 DataFrame 时会把 None 在同列字符串间转成 NaN，若直接 str() 会
    产出 'nan' 假值，违反「缺失一律 null、不做填充」的诚实红线。
    """
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):  # ui_audit_exempt: pd.isna 对非标量不可判空，跳过 NaN 判断后照常走 _w4b_str 转字符串，非静默吞异常
        pass
    return _w4b_str(v)


@bp.get("/stock-events")
@jwt_required
def stock_events():
    """GET /api/v2/read/stock-events?code=600519&limit=50 —— 个股事件爬取/排序/好坏判定。

    data 字段全集逐字约定：code/name/date/available/events/distribution/count/note；
    events[] 字段：date/title/source/url/sentiment/level/score/is_major。
    取数复用 NewsFetcher.fetch_stock_events（东财公告 + 板块新闻，按 date 降序）与
    SentimentAnalyzer.batch_analyze（五档来自 modules/event_levels.py::level_from_score），
    不新造爬虫、不臆造事件；异常/空结果一律空态 200，绝不 500。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    raw_limit = request.args.get("limit")
    if raw_limit is None or raw_limit == "":
        limit = 50
    else:
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            return fail(message="limit 非法（仅支持 10/20/30/50）",
                        code="invalid_param", http_status=400)
        if limit not in _STOCK_EVENTS_LIMITS:
            return fail(message="limit 非法（仅支持 10/20/30/50）",
                        code="invalid_param", http_status=400)

    dist = {"正面": 0, "负面": 0, "中性": 0}
    data = {
        "code": code,
        "name": None,
        "date": None,
        "available": False,
        "events": [],
        "distribution": dist,
        "count": 0,
        "note": _STOCK_EVENTS_NOTE,
    }
    try:
        from urllib.parse import urlparse

        from modules._news_io import NewsFetcher
        from modules._news_nlp import SentimentAnalyzer

        try:
            name = _sp_name_from_pool(code)
        except Exception:  # noqa: BLE001 - 名称水合失败仅让 name=null，不影响事件抓取
            logging.getLogger(__name__).warning("[stock-events] 名称水合失败: %s", code)
            name = None
        data["name"] = _w4b_str(name)

        df = NewsFetcher().fetch_stock_events(
            stock_code=code, stock_name=name, keywords=None, limit=limit
        )
        if df is None or getattr(df, "empty", True):
            return ok(data=_sanitize(data), message="stock-events")

        events_df = df.reset_index(drop=True)
        # batch_analyze 返回列含 date/title，但不含 source/url：按行位置从原 df 合并回，
        # 绝不丢字段；其行序与 events_df.iterrows() 一一对应。
        analyzed = SentimentAnalyzer().batch_analyze(events_df)
        events = []
        dates = []
        for i in range(len(events_df)):
            row = events_df.iloc[i]
            ev_date = _se_date(row.get("date"))
            if ev_date is not None:
                dates.append(ev_date)
            raw_url = _se_str(row.get("url"))
            # 非 http(s) 链接一律 null，禁止透出相对路径/javascript: 等无效地址
            url = raw_url if raw_url and urlparse(raw_url).scheme in ("http", "https") else None
            arow = analyzed.iloc[i] if i < len(analyzed) else None
            sentiment = _se_str(arow.get("sentiment") if arow is not None else None)
            level = _se_str(arow.get("level") if arow is not None else None)
            if sentiment is None or level is None:
                # 分析结果缺失不臆造档位：整条链降级为空态（外层 except 收口）
                raise ValueError("情感分析结果缺失")
            score = _w4b_num(arow.get("score") if arow is not None else None)
            is_major = bool(arow.get("is_major")) if arow is not None else False
            if sentiment in dist:
                dist[sentiment] += 1
            events.append({
                "date": ev_date,
                "title": _se_str(row.get("title")) or "",
                "source": _se_str(row.get("source")),
                "url": url,
                "sentiment": sentiment,
                "level": level,
                "score": score,
                "is_major": is_major,
            })
        data["events"] = events
        data["count"] = len(events)
        data["available"] = bool(events)
        # 数据日期 = 最新一条真实事件日期（取 max，不依赖上游排序），无事件则 null
        data["date"] = max(dates) if dates else None
    except Exception as exc:  # noqa: BLE001 - 取数链整体降级，不把异常抛成 500
        logging.getLogger(__name__).warning("[stock-events] 取数失败，走空态: %s", exc)
        # 异常可能发生在 dist 已部分累加之后：空态必须整体复位，绝不残留半个分布。
        dist.update({"正面": 0, "负面": 0, "中性": 0})
        # name 来自本地股票池、与抓取链独立，取到了就保留；其余字段整体复位为空态。
        data.update({"date": None, "available": False,
                     "events": [], "count": 0, "distribution": dist})
    return ok(data=_sanitize(data), message="stock-events")


# ───────────────────── 事件因子五源适配器（v2 个股事件 / 事件池，只读）─────────────────────
_EVENT_FACTOR_LIMITS = {10, 20, 30, 50}


@bp.get("/event-factor")
@jwt_required
def event_factor():
    """GET /api/v2/read/event-factor?code=600519 —— 个股真实事件因子（五源融合）。

    复用 modules.event_factor.get_event_factor（P1 EV / 新闻情感 / 龙虎榜 / 事件主表 /
    用户语音五源兜底），不新造爬虫、不造合成数据。字段逐字：
    available/symbol/score/signal/rank/date/source/horizon/hard_logic/reason。
    失败/异常一律 200 + available=False + reason，绝不 500；缺失数值由适配器保持 None，
    本层不补 0、不伪造评分。默认不传 voice_user（隐私闸门）、不带 macro（不触发联网）。
    """
    code = request.args.get("code", "")
    if not re.fullmatch(r"\d{6}", code or ""):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)

    fields = ("available", "symbol", "score", "signal", "rank",
              "date", "source", "horizon", "hard_logic", "reason")
    try:
        from modules.event_factor import get_event_factor
        data = get_event_factor(symbol=code)
        if not isinstance(data, dict):
            raise ValueError("事件因子适配器返回非 dict")
    except Exception as exc:  # noqa: BLE001 - 取数链整体降级，不把异常抛成 500
        logging.getLogger(__name__).warning("[event-factor] 取数失败，走降级态: %s", exc)
        data = {"available": False, "symbol": code,
                "reason": f"事件因子暂不可用：{exc}"}
    # 契约字段补齐：缺失一律 None，不补 0、不臆造（诚实红线）。
    for key in fields:
        data.setdefault(key, None)
    return ok(data=_sanitize(data), message="event-factor")


@bp.get("/event-long-list")
@jwt_required
def event_long_list():
    """GET /api/v2/read/event-long-list?limit=20 —— 事件驱动看多榜（P1 EV top_long）。

    复用 modules.event_factor.event_driven_long_list，来源即真实 P1 top_long 信号，
    不重排全市场、不补 0。每项字段逐字：symbol/score/raw_rank/raw_pred/signal/source/
    horizon/hard_logic。空榜 items=[] + count=0 仍 200；异常降级为空榜，绝不 500。
    """
    raw_limit = request.args.get("limit")
    if raw_limit is None or raw_limit == "":
        limit = 20
    else:
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            return fail(message="limit 非法（仅支持 10/20/30/50）",
                        code="invalid_param", http_status=400)
        if limit not in _EVENT_FACTOR_LIMITS:
            return fail(message="limit 非法（仅支持 10/20/30/50）",
                        code="invalid_param", http_status=400)

    try:
        from modules.event_factor import event_driven_long_list
        rows = event_driven_long_list(top_n=limit)
        if not isinstance(rows, list):
            raise ValueError("看多榜适配器返回非 list")
    except Exception as exc:  # noqa: BLE001 - 榜单取数失败降级为空榜，绝不 500
        logging.getLogger(__name__).warning("[event-long-list] 取数失败，走空榜: %s", exc)
        rows = []
    data = {
        "items": rows,
        "count": len(rows),
        "note": "事件驱动看多榜来自 P1 EV 模型真实 top_long 信号；无信号即空榜，未做任何填充",
    }
    return ok(data=_sanitize(data), message="event-long-list")


# ───────── 每日晨报（51 页 v2 补全）：自选股快照 + 个股相关新闻 ─────────
# v1 pages/51 的晨报主体含「自选股快照（现价/涨跌/振幅/PE/负债率）」与「相关新闻」，
# v2 /morning 此前只有复盘笔记读取。这里补两个只读端点，口径与 v1 一致：
#   - morning-watchlist：当前账号自选股 + 实时行情 + 市盈率TTM + 资产负债率；
#   - news：按关键词聚合资讯（东财搜索 / 财新 / 央视），取不到如实 available=false。
_MORNING_WL_LIMITS = (10, 20, 30, 50)
_MORNING_NEWS_LIMITS = (10, 15, 20, 30)
_MORNING_WL_NOTE = (
    "自选股快照 = 当前账号自选列表 + 实时行情（新浪）+ 市盈率TTM（东财/akshare）"
    "+ 资产负债率（资产负债表最新报告期）。任一字段取不到为 null，前端显示「—」，绝不补 0；"
    "行情为加载时点快照，非实时逐笔，非投资建议。"
)
_MORNING_NEWS_NOTE = (
    "相关新闻来自资讯源自动聚合（东财搜索 + 财新 + 央视），按关键词过滤；"
    "源不可用 / 超时时 available=false 并带出原因，绝不编造条目。"
)


def _morning_quote(code: str):
    from ..api.market_routes import get_fetcher
    try:
        # T-1306：晨报自选股是个股上下文，必须 as_index=False（否则 000001 取到上证指数）
        return get_fetcher().get_realtime_quote(code, as_index=False)
    except Exception as exc:  # noqa: BLE001 - 单只行情失败只让该行缺失，不 500
        logging.getLogger(__name__).debug("[morning-watchlist] %s 行情失败: %s", code, exc)
        return None


def _morning_fund(code: str):
    from ..api.market_routes import get_fetcher
    try:
        d = get_fetcher().get_fundamentals(code)
        return d if isinstance(d, dict) else None
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).debug("[morning-watchlist] %s 基本面失败: %s", code, exc)
        return None


def _morning_alr(code: str):
    try:
        from modules.fundamental_helpers import calc_alr

        from ..api.market_routes import get_fetcher
        return calc_alr(code, get_fetcher())
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).debug("[morning-watchlist] %s 资产负债率失败: %s", code, exc)
        return None


def _quote_payload(qd) -> dict:
    """实时行情 dict → 契约 quote（缺失全 null，不补 0；date 取行情自带时间戳）。"""
    if not isinstance(qd, dict):
        qd = None
    price = _flt(qd.get("current")) if qd else None
    prev = _flt(qd.get("prev_close")) if qd else None
    high = _flt(qd.get("high")) if qd else None
    low = _flt(qd.get("low")) if qd else None
    change_amt = None
    change_pct = None
    amplitude = None
    if price is not None and prev not in (None, 0):
        change_amt = round(price - prev, 4)
        change_pct = round((price - prev) / prev * 100, 2)
    if prev not in (None, 0) and high is not None and low is not None:
        amplitude = round((high - low) / prev * 100, 2)
    dt = qd.get("datetime") if qd else None
    return {
        "price": price,
        "prev_close": prev,
        "change_amt": change_amt,
        "change_pct": change_pct,
        "amplitude": amplitude,
        "volume": _flt(qd.get("volume")) if qd else None,
        "amount": _flt(qd.get("amount")) if qd else None,
        "date": (str(dt)[:10] or None) if dt else None,
    }


def _run_with_timeout(fn, seconds: float):
    """在守护线程内执行 fn，超时抛 TimeoutError（新闻抓取兜底，避免请求线程被网络挂死）。"""
    result: dict = {}

    def _worker():
        try:
            result["v"] = fn()
        except BaseException as exc:  # noqa: BLE001 - 原样回传给调用线程
            result["e"] = exc

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise TimeoutError(f"资讯源超时（>{seconds:.0f}s）")
    if "e" in result:
        raise result["e"]
    return result.get("v")


def _morning_news_items(df, limit: int) -> list[dict]:
    """DataFrame[date,title,content,source,url] → 契约 items（缺失为 null，不编造）。"""
    if df is None or getattr(df, "empty", True):
        return []
    out: list[dict] = []
    for _, r in df.head(limit).iterrows():
        title = r.get("title")
        if title is None or (isinstance(title, float) and math.isnan(title)):
            continue
        raw_date = r.get("date")
        date_s = None
        if raw_date is not None and not pd.isna(raw_date):
            date_s = str(raw_date)[:10] or None
        src = r.get("source")
        url = r.get("url") or r.get("link")
        out.append({
            "title": str(title),
            "url": str(url) if url not in (None, "") else None,
            "date": date_s,
            "source": str(src) if src not in (None, "") else None,
        })
    return out


@bp.get("/morning-watchlist")
@jwt_required
def morning_watchlist():
    """GET /api/v2/read/morning-watchlist?limit=30 —— 51 页晨报自选股快照。

    返回 items[]（code/name/price/change_amt/change_pct/amplitude/volume/amount/
    pe/alr/date）+ count + unavailable + note。逐只行情 / 基本面 / 负债率独立降级，
    任一缺失为 null（前端「—」），绝不补 0；无自选股返回 items=[] 而非报错。
    """
    raw_limit = request.args.get("limit")
    if raw_limit is None or raw_limit == "":
        limit = 30
    else:
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            return fail(message="limit 非法（仅支持 10/20/30/50）",
                        code="invalid_param", http_status=400)
        if limit not in _MORNING_WL_LIMITS:
            return fail(message="limit 非法（仅支持 10/20/30/50）",
                        code="invalid_param", http_status=400)

    unavailable: list[str] = []
    wl: list[dict] = []
    try:
        from sqlalchemy import select as _select

        from ..extensions import db
        from ..models import Stock, Watchlist

        rows = db.session.execute(
            _select(Watchlist)
            .where(Watchlist.user_id == g.current_user.id)
            .order_by(Watchlist.created_at.desc())
        ).scalars()
        for w in rows:
            stock = db.session.execute(
                _select(Stock).where(Stock.code == w.stock_code)
            ).scalar_one_or_none()
            wl.append({
                "code": w.stock_code,
                "name": (stock.name if stock else None) or w.stock_code,
            })
    except Exception as exc:  # noqa: BLE001 - DB 查询异常：降级为空，不 500
        logging.getLogger(__name__).warning("[morning-watchlist] 自选股查询失败: %s", exc)
        wl = []
        unavailable.append("watchlist_query_failed")

    codes = [w["code"] for w in wl[:limit] if w.get("code")]
    quotes: dict = {}
    basics: dict = {}
    alrs: dict = {}
    if codes:
        try:
            from modules.fetch_parallel import fetch_many

            tasks = []
            for c in codes:
                tasks.append((f"q:{c}", lambda c=c: _morning_quote(c)))
                tasks.append((f"b:{c}", lambda c=c: _morning_fund(c)))
                tasks.append((f"a:{c}", lambda c=c: _morning_alr(c)))
            res = fetch_many(tasks, max_workers=6, timeout=25) or {}
            for c in codes:
                quotes[c] = res.get(f"q:{c}")
                basics[c] = res.get(f"b:{c}")
                alrs[c] = res.get(f"a:{c}")
        except Exception as exc:  # noqa: BLE001 - 并行取数整体失败：全部字段留空
            logging.getLogger(__name__).warning("[morning-watchlist] 并行取数失败: %s", exc)
            unavailable.append("morning_quote_failed")

    items: list[dict] = []
    for w in wl[:limit]:
        code = w["code"]
        basic = basics.get(code) if isinstance(basics.get(code), dict) else None
        pe = _flt(basic.get("pe_ttm")) if basic else None
        alr = _flt(alrs.get(code)) if alrs.get(code) is not None else None
        items.append({
            "code": code,
            "name": w.get("name"),
            **_quote_payload(quotes.get(code)),
            "pe": pe,
            "alr": alr,
        })

    data = {
        "items": items,
        "count": len(items),
        "unavailable": unavailable,
        "note": _MORNING_WL_NOTE,
    }
    return ok(data=_sanitize(data), message="morning-watchlist")


@bp.get("/news")
@jwt_required
def news():
    """GET /api/v2/read/news?keyword=贵州茅台&limit=15 —— 个股相关新闻（51 页）。

    keyword 必填（≤30 字）；limit 白名单 10/15/20/30，缺省 15。抓取走
    modules.news.NewsFetcher（东财搜索 + 财新 + 央视），进程内 5 分钟缓存 +
    25s 超时兜底。源不可用 / 超时返回 available=false + reason，绝不编造条目。
    """
    keyword = (request.args.get("keyword") or "").strip()
    if not keyword:
        return fail(message="keyword 不能为空", code="invalid_param", http_status=400)
    if len(keyword) > 30:
        return fail(message="keyword 过长（≤30 字）", code="invalid_param", http_status=400)

    raw_limit = request.args.get("limit")
    if raw_limit is None or raw_limit == "":
        limit = 15
    else:
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            return fail(message="limit 非法（仅支持 10/15/20/30）",
                        code="invalid_param", http_status=400)
        if limit not in _MORNING_NEWS_LIMITS:
            return fail(message="limit 非法（仅支持 10/15/20/30）",
                        code="invalid_param", http_status=400)

    available = True
    reason = None
    items: list[dict] = []
    try:
        from modules.cache_utils import TTL_TIERS, cached_ttl

        def _fetch():
            from modules.news import NewsFetcher
            return _run_with_timeout(
                lambda: NewsFetcher().fetch(keyword=keyword, source="auto", limit=limit),
                25,
            )

        df = cached_ttl(
            TTL_TIERS["sentiment"], f"v2_morning_news_{keyword}_{limit}",
            _fetch, skip_empty=True,
        )
        items = _morning_news_items(df, limit)
    except Exception as exc:  # noqa: BLE001 - 资讯源失败：如实降级，不 500
        logging.getLogger(__name__).warning("[news] 取数失败: %s", exc)
        available = False
        reason = f"资讯源暂不可用：{exc}"

    data = {
        "keyword": keyword,
        "items": items,
        "count": len(items),
        "available": available,
        "reason": reason,
        "note": _MORNING_NEWS_NOTE,
    }
    return ok(data=_sanitize(data), message="news")


# ───────────────────── 毕设证据（v2 /thesis 只读聚合，v1 冻结不迁）──────────────────────
_THESIS_CH6_METRICS = (_ROOT / "thesis" / "素材" / "ch6_eval" / "metrics.json").resolve()


@bp.get("/thesis-evidence")
@jwt_required
def thesis_evidence():
    """GET /api/v2/read/thesis-evidence —— 毕设三算法/评估/归因/非对称发现聚合（只读）。

    数据逻辑层全部复用现成函数与已落盘评估文件，本层只做聚合，不重算、不训练、
    不把实验证据接入生产决策链（test_decision_model_adj 守卫锁死）。字段逐字：
      - findings: summarize_findings()（三算法 KNOWN_FINDINGS + 非对称发现 + 闭环锚 +
        core_innovation + honest_redline），负向 verdict 原样透出不美化；
      - ch6_metrics: thesis/素材/ch6_eval/metrics.json（41 快照 / 37.5%=9/24，样本量小如实标注）；
      - shap_attribution: 当日快照经 derive_position(explain=True) 的加性归因三段式，
        baseline + adjustments_total == final_running；快照缺失/异常 → available=False + null，
        绝不补 0、不臆造。
    任何子块失败只影响该块，整端点恒 200（绝不 500）。
    """
    # ① 三算法 + 非对称 + 闭环锚：复用单一真理源函数
    try:
        from modules.experiment_improvements import summarize_findings
        findings = summarize_findings()
    except Exception as exc:  # noqa: BLE001 - 证据块降级不影响其余块
        logging.getLogger(__name__).warning("[thesis-evidence] findings 聚合失败: %s", exc)
        findings = {"available": False, "reason": f"实验证据加载失败：{exc}"}

    # ② 第6章评估指标：读已落盘 JSON，文件缺失诚实标注
    ch6_available = False
    ch6_metrics = None
    try:
        if _THESIS_CH6_METRICS.is_file():
            ch6_metrics = json.loads(_THESIS_CH6_METRICS.read_text(encoding="utf-8"))
            ch6_available = isinstance(ch6_metrics, dict) and bool(ch6_metrics)
    except Exception as exc:  # noqa: BLE001 - 评估文件损坏降级
        logging.getLogger(__name__).warning("[thesis-evidence] ch6 metrics 读取失败: %s", exc)
        ch6_metrics = None
    ch6 = {
        "available": ch6_available,
        "metrics": ch6_metrics,
        "note": None if ch6_available else "第6章评估文件缺失或不可解析，未做任何填充",
    }

    # ③ SHAP 加性归因：从当日快照现成字段实时派生 contributions（不改决策链）
    shap = {"available": False, "baseline": None, "adjustments": {},
            "adjustments_total": None, "final_running": None, "reason": None}
    try:
        _status, snap = _read_json(_FILE_WHITELIST["daily_snapshot"])
        if not isinstance(snap, dict) or not snap.get("date"):
            raise ValueError("决策快照缺失")
        from modules.decision import derive_position
        from modules.experiment_improvements import shap_style_attribution
        pos = derive_position(
            snap.get("temperature"),
            score=snap.get("score"),
            bias=snap.get("bias"),
            cycle_name=snap.get("cycle"),
            overall_promo=snap.get("promo_overall"),
            explain=True,
        )
        detail = shap_style_attribution(pos.get("contributions") or [], baseline_split=True)
        shap.update({
            "available": detail.get("final_running") is not None,
            "baseline": detail.get("baseline"),
            "adjustments": detail.get("adjustments") or {},
            "adjustments_total": detail.get("adjustments_total"),
            "final_running": detail.get("final_running"),
            "as_of": snap.get("date"),
        })
    except Exception as exc:  # noqa: BLE001 - 归因块降级为诚实空态
        logging.getLogger(__name__).warning("[thesis-evidence] SHAP 归因失败: %s", exc)
        shap["reason"] = f"归因不可用：{exc}"

    data = {
        "findings": findings,
        "ch6": ch6,
        "shap_attribution": shap,
        "note": "三算法为对照实验证据而非生产信号；modest/负向结果如实记录，不包装为碾压式领先。缺失数据 null 不补 0。",
    }
    return ok(data=_sanitize(data), message="thesis-evidence")


# ───────── A3 批次：E3 健康评分 / E4 同行业 PE / E5 估值分位深钻 ─────────
@bp.get("/health-scan")
@jwt_required
def health_scan():
    """GET /api/v2/read/health-scan?codes=600519,000001 —— 四维健康评分批量扫描。

    E3 迁移自 v1 pages/34_体检扫描.py（技术30/资金25/财务25/估值20 + HIGH/WATCH/
    ATTENTION 分类），算法实现在 modules.health_score.py（无 streamlit 依赖）。
    缺数维度 None + unavailable_dims 标注，绝不补 0/50；codes 白名单 6 位数字，
    最多 50 只（防滥用）。取数失败按条目诚实降级，不把失败伪装成完整评分。
    """
    raw = (request.args.get("codes") or "").strip()
    codes = [c.strip() for c in raw.split(",") if c.strip()]
    if not codes or len(codes) > 50 or any(not re.fullmatch(r"\d{6}", c) for c in codes):
        return fail(message="codes 非法（逗号分隔 6 位代码，最多 50 只）",
                    code="invalid_param", http_status=400)
    try:
        from modules.health_score import run_health_scan

        from ..api.market_routes import get_fetcher

        items = run_health_scan(codes, fetcher=get_fetcher())
    except Exception as exc:  # noqa: BLE001 - 取数异常诚实降级，不 500 不伪造评分
        logging.getLogger(__name__).warning("[health-scan] 扫描失败: %s", exc)
        items = [{
            "code": code, "name": None, "patterns": [], "main_net": None,
            "dims": {"技术面": None, "资金面": None, "财务健康": None, "估值": None},
            "composite": None, "pe": None, "roe": None, "rev_yoy": None,
            "priority": None, "names": [], "unavailable_dims": ["取数失败"],
            "complete": False, "error": f"扫描失败：{exc}",
        } for code in codes]
    data = {
        "items": items,
        "count": len(items),
        "note": "四维健康评分（技术30/资金25/财务25/估值20），缺数维度 null 不补 0；v1 pages/34 同款口径。",
    }
    return ok(data=_sanitize(data), message="health-scan")


@bp.get("/industry-pe")
@jwt_required
def industry_pe():
    """GET /api/v2/read/industry-pe?industry=白酒 —— 同行业 PE 中位数。

    E4 迁移自 v1 pages/22_基本面分析.py:143/:187，实现在 modules/valuation.py。
    样本不足（默认 <3）→ median=null + status=unavailable + reason，绝不补 0 或造样本。
    """
    industry = (request.args.get("industry") or "").strip()
    if not industry or len(industry) > 40:
        return fail(message="industry 非法（1~40 字符）",
                    code="invalid_param", http_status=400)
    try:
        from modules.valuation import industry_pe_median

        from ..api.market_routes import get_fetcher

        data = industry_pe_median(industry, fetcher=get_fetcher())
    except Exception as exc:  # noqa: BLE001 - 取数异常诚实降级为 unavailable，不伪造中位数
        logging.getLogger(__name__).warning("[industry-pe] 取数失败: %s", exc)
        data = {"industry": industry, "n": 0, "median": None,
                "status": "unavailable", "reason": f"同行业 PE 取数失败：{exc}"}
    return ok(data=_sanitize(data), message="industry-pe")


@bp.get("/valuation-drill")
@jwt_required
def valuation_drill():
    """GET /api/v2/read/valuation-drill?code=600519 —— 估值分位深钻装配。

    E5 迁移自 v1 pages/22_基本面分析.py:221/:230，装配层在 modules/valuation.py
    （复用既有纯函数 band_stats / industry_relative / peer_matrix / dupont）。
    返回 code/industry/band/ind/peers/dupont/cur_pb；每块自带 status/reason，
    缺数不补 0、日期取自真实序列不用 now() 兜底。
    """
    code = (request.args.get("code") or "").strip()
    if not re.fullmatch(r"\d{6}", code):
        return fail(message="code 非法（须为 6 位数字股票代码）",
                    code="invalid_param", http_status=400)
    try:
        from modules.valuation import collect_valuation

        from ..api.market_routes import get_fetcher

        data = collect_valuation(code, fetcher=get_fetcher())
    except Exception as exc:  # noqa: BLE001 - 装配异常诚实降级，不 500 不伪造估值
        logging.getLogger(__name__).warning("[valuation-drill] 装配失败: %s", exc)
        data = {"code": code, "industry": None, "band": None,
                "ind": {"status": "unavailable", "reason": f"估值装配失败：{exc}"},
                "peers": {"status": "unavailable", "reason": f"估值装配失败：{exc}"},
                "dupont": {"status": "unavailable", "reason": f"估值装配失败：{exc}"},
                "cur_pb": None}
    return ok(data=_sanitize(data), message="valuation-drill")
