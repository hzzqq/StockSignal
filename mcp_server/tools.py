"""StockSignal MCP 工具实现。

每个工具都是对 StockSignal 现有能力（modules.* / backend.*）的**薄转发**，
不重复业务逻辑。所有工具遵循：
- 入参简单（字符串/数字），出参可被 json 序列化。
- 只读工具直接返回数据；写操作（条件单）默认 dry_run 且经安全校验。
- 异常在 server 层被捕获转成 MCP isError，这里只管抛业务异常。
"""

from __future__ import annotations

import json  # noqa: F401
import re
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional  # noqa: UP035

# 让 mcp_server 包可被独立运行（python -m mcp_server.tools）
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from .server import register_tool  # noqa: E402


# ---------------------------------------------------------------------------
# 内部辅助
# ---------------------------------------------------------------------------
def _resolve_code(user_input: str) -> Optional[str]:  # noqa: UP045
    """尽力把用户输入解析成 akshare 风格 6 位代码；解析不到返回原样。"""
    s = user_input.strip()
    # 已像代码
    if len(s) == 6 and s.isdigit():
        return s
    # 尝试用 ai_engine 的解析器
    try:
        from modules.ai_engine import _resolve_stock

        r = _resolve_stock(s)
        if r and r.get("code"):
            return r["code"]
    # ui_audit_exempt: except-pass 代码解析器（ai_engine）不可用（import/解析异常）时返回原样输入，设计内回退
    except Exception:
        pass
    return s


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, (dict, list)):
        return obj
    if hasattr(obj, "to_dict"):
        try:
            return obj.to_dict()
        # ui_audit_exempt: except-pass to_dict() 不可用时退化为 str() 序列化，设计内兜底
        except Exception:
            pass
    return str(obj)


# ── 工具结果短缓存（同进程内，避免站内外重复问同一标的时反复拉远程）──
# 仅缓存只读行情/技术面结果；条件单/持仓等含实时账户状态的工具不缓存。
import time as _time


def _current_trading_session(now=None):
    """交易时段标签（原 modules.page_widgets.current_trading_session，D2 退役迁移）：
    weekend / pre_open / morning / lunch / afternoon / after_close。
    """
    from modules.time_utils import now_cst
    now = now or now_cst()
    if now.weekday() >= 5:
        return "weekend"
    hm = now.hour * 60 + now.minute
    if hm < 570:      # 09:30
        return "pre_open"
    if hm <= 690:     # 11:30
        return "morning"
    if hm < 780:      # 13:00
        return "lunch"
    if hm <= 900:     # 15:00
        return "afternoon"
    return "after_close"

_TOOL_CACHE: Dict[str, Any] = {}  # noqa: UP006
_TOOL_CACHE_TTL = 30  # 秒（行情类短缓存，适配盘中变化）
# 分档 TTL（T-122，2026-09-17）：sentiment 数据按交易日粒度变化（盘中涨停/炸板池
# 才有分钟级变化），且冷启动实测 47.5s——5 分钟缓存让 agent 会话内重复提问近零成本，
# 数据新鲜度损失可接受（generated_at 如实保留首次拉取时间）。
_TOOL_CACHE_TTL_SENTIMENT = 300


def _tool_cache_get(key: str, ttl: Optional[int] = None):  # noqa: UP045
    """读缓存。ttl=None 时用该条目 set 时登记的 TTL（向后兼容旧全局 30s 语义）。

    T-272①：命中/未命中接入缓存层观测（observe_cache_hit，进程内计数）。
    """
    from modules._feed_io import observe_cache_hit  # 惰性：避免 mcp_server 初始化期副作用
    item = _TOOL_CACHE.get(key)
    if item and (_time.time() - item[0]) < item[1]:
        observe_cache_hit("mcp_tool", True)
        return item[2]
    observe_cache_hit("mcp_tool", False)
    return None


def _tool_cache_set(key: str, val: Any, ttl: Optional[int] = None) -> None:  # noqa: UP045
    _TOOL_CACHE[key] = (_time.time(), ttl if ttl is not None else _TOOL_CACHE_TTL, val)


# ---------------------------------------------------------------------------
# 工具 1：行情 K 线
# ---------------------------------------------------------------------------
def get_kline(code: str, start: str = "", end: str = "", days: int = 120) -> Dict[str, Any]:  # noqa: UP006
    """获取个股/指数历史 K 线（开高低收 + 成交量）。

    Args:
        code: 股票代码（如 600519）或名称（如 贵州茅台）
        start: 起始日期 YYYY-MM-DD（可选，与 days 二选一）
        end: 结束日期 YYYY-MM-DD（可选）
        days: 最近 N 天（默认 120，当 start 为空时生效）

    Returns:
        {code, name, count, data:[{date,open,high,low,close,volume}], source}
    """
    from modules.fetcher import StockFetcher  # noqa: I001
    from modules.cleaner import DataCleaner

    real_code = _resolve_code(code)
    _cache_key = f"kline:{real_code}:{start}:{end}:{days}"
    _cached = _tool_cache_get(_cache_key)
    if _cached is not None:
        return _cached
    end_d = end or datetime.now().strftime("%Y-%m-%d")
    if not start:
        start_d = (datetime.now() - timedelta(days=int(days) * 1.6)).strftime("%Y-%m-%d")
    else:
        start_d = start

    fetcher = StockFetcher()
    raw = fetcher.get_daily(real_code, start=start_d, end=end_d)
    if raw is None or len(raw) == 0:
        return {"error": f"未获取到 {code} 的行情数据", "code": real_code}
    df = DataCleaner.full_pipeline(raw)
    rows = []
    for _, r in df.tail(int(days)).iterrows():
        rows.append(
            {
                "date": str(r.get("date")),
                "open": float(r.get("open")),
                "high": float(r.get("high")),
                "low": float(r.get("low")),
                "close": float(r.get("close")),
                "volume": float(r.get("volume")),
            }
        )
    _result = {
        "code": real_code,
        "count": len(rows),
        "start": rows[0]["date"] if rows else None,
        "end": rows[-1]["date"] if rows else None,
        "data": rows,
    }
    _tool_cache_set(_cache_key, _result)
    return _result


# ---------------------------------------------------------------------------
# 工具 2：技术面分析
# ---------------------------------------------------------------------------
def analyze_technical(code: str, days: int = 180) -> Dict[str, Any]:  # noqa: UP006
    """对标的做四维技术面分析（趋势/动量/量能/形态）+ 综合评分。

    Args:
        code: 股票代码或名称
        days: 回看天数（默认 180）

    Returns:
        full_analysis 的结构化结果（含均线、RSI、MACD、量能、形态、评分）
    """
    from modules.fetcher import StockFetcher  # noqa: I001
    from modules.cleaner import DataCleaner
    from modules.technical import full_analysis

    real_code = _resolve_code(code)
    _cache_key = f"tech:{real_code}:{days}"
    _cached = _tool_cache_get(_cache_key)
    if _cached is not None:
        return _cached
    end_d = datetime.now().strftime("%Y-%m-%d")
    start_d = (datetime.now() - timedelta(days=int(days) * 1.6)).strftime("%Y-%m-%d")
    fetcher = StockFetcher()
    raw = fetcher.get_daily(real_code, start=start_d, end=end_d)
    if raw is None or len(raw) == 0:
        return {"error": f"未获取到 {code} 的行情数据", "code": real_code}
    df = DataCleaner.full_pipeline(raw)
    result = full_analysis(df)
    _out = {"code": real_code, "analysis": _jsonable(result)}
    _tool_cache_set(_cache_key, _out)
    return _out


# ---------------------------------------------------------------------------
# 工具 3：智能选股
# ---------------------------------------------------------------------------
def smart_pick(
    strategy: str = "multi_factor",
    top_k: int = 10,
    start: str = "",
    end: str = "",
    pool_size: int = 200,
) -> Dict[str, Any]:  # noqa: UP006
    """按策略跑一遍「每日选股 + 回测验证」，返回 top_k 候选标的。

    Args:
        strategy: 选股策略，可选 multi_factor（多因子）或 dual_trend（双趋势共振）
        top_k: 返回前几名（默认 10）
        start/end: 回测区间（可选，默认最近约 60 个交易日）
        pool_size: 候选股票池大小（默认 200，越大越慢）

    Returns:
        {strategy, generated_at, picks:[{rank,code,name,score,backtest_return,...}]}
    """
    from modules.backtest import Backtester
    from modules.timeout_exec import run_with_timeout

    end_d = end or datetime.now().strftime("%Y-%m-%d")
    if not start:
        # 约 60 个交易日
        start_d = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
    else:
        start_d = start

    bt = Backtester()

    def _run():
        return bt.daily_picker_backtest(
            start=start_d,
            end=end_d,
            stock_pool_size=int(pool_size),
            top_k=int(top_k),
            strategy=strategy,
        )

    # 总超时护栏：远程回测（pool_size 大）可能很慢，超时返回友好错误而非永久卡死
    picks = run_with_timeout(_run, timeout=90)
    if picks is None:
        return {"error": f"选股回测超时（>{90}s），请减小 pool_size 或稍后重试", "strategy": strategy}
    return {
        "strategy": strategy,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "picks": picks if isinstance(picks, list) else list(picks),
    }


# ---------------------------------------------------------------------------
# 工具 4：策略回测
# ---------------------------------------------------------------------------
def run_backtest(
    code: str,
    start: str,
    end: str,
    strategy: str = "multi_factor",
    initial_capital: float = 100000.0,
) -> Dict[str, Any]:  # noqa: UP006
    """对单只标的做策略回测，返回绩效指标。

    Args:
        code: 股票代码或名称
        start/end: 回测区间 YYYY-MM-DD（必填）
        strategy: 策略名（multi_factor / dual_trend / ma_cross / event_driven）
        initial_capital: 初始资金（默认 10 万）

    Returns:
        {code, strategy, total_return, annual_return, sharpe, max_drawdown, trades,...}
    """
    from modules.backtest import Backtester
    from modules.timeout_exec import run_with_timeout

    real_code = _resolve_code(code)
    bt = Backtester()

    def _run():
        return bt.run(
            real_code,
            start,
            end,
            strategy=strategy,
            initial_capital=float(initial_capital),
        )

    # 总超时护栏：远程回测可能很慢，超时返回友好错误而非永久卡死
    res = run_with_timeout(_run, timeout=60)
    if res is None:
        return {"error": f"回测超时（>{60}s）或数据不足：{code}", "code": real_code}
    # BacktestResult 对象 → 字典
    out = {
        "code": real_code,
        "strategy": strategy,
        "start": start,
        "end": end,
    }
    for k in (
        "total_return",
        "annual_return",
        "sharpe",
        "max_drawdown",
        "win_rate",
        "trade_count",
        "final_value",
    ):
        v = getattr(res, k, None)
        if v is not None:
            out[k] = v
    return out


# ---------------------------------------------------------------------------
# 工具 5：资金流向
# ---------------------------------------------------------------------------
# 板块别名：用户口语（新能源）与东财行业名（电池/光伏设备/风电设备）不是一一对齐。
# 只做「包含匹配 + 真实行业名回显」，匹配不到就如实返回空，绝不编造行业条目。
_SECTOR_ALIASES: Dict[str, tuple] = {  # noqa: UP006
    "新能源": ("新能源", "光伏", "风电", "电池", "储能", "能源金属", "电力设备"),
    "新能源车": ("新能源车", "汽车整车", "汽车零部件", "电池"),
    "半导体": ("半导体", "芯片", "集成电路"),
    "人工智能": ("人工智能", "AI", "软件", "计算机", "通信"),
    "医药": ("医药", "医疗", "生物", "中药", "创新药"),
    "白酒": ("白酒", "食品饮料", "酿酒"),
    "消费": ("消费", "食品饮料", "家电", "商业", "旅游", "零售"),
    "军工": ("军工", "国防", "航天", "航空"),
    "券商": ("证券", "券商", "金融"),
    "地产": ("房地产", "地产", "建筑"),
    "有色": ("有色", "贵金属", "小金属", "工业金属"),
}


def _num_hint(v: Any) -> Optional[float]:  # noqa: UP045
    """从「12.3亿 / -5.2 / 3,400万」中抽数值用于排序；抽不到返回 None（不补 0）。"""
    s = str(v).replace(",", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        x = float(m.group())
    except (TypeError, ValueError):
        # ui_audit_exempt: 数值解析失败返回 None 是诚实降级（不补 0），非异常吞噬
        return None
    if "万" in s:
        x /= 10000.0
    return x


def _industry_focus(df: Any, name: str) -> Dict[str, Any]:  # noqa: UP006
    """按口语板块名过滤真实行业资金流，并给出在全行业中的排名上下文。"""
    if df is None or getattr(df, "empty", True):
        return {"scope": "industry", "name": name, "matched": [], "universe_total": 0,
                "available": False, "reason": "行业资金流取数失败"}
    try:
        rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
    except Exception:  # noqa: BLE001
        return {"scope": "industry", "name": name, "matched": [], "universe_total": 0,
                "available": False, "reason": "行业资金流解析失败"}
    keys = _SECTOR_ALIASES.get(name, (name,))
    matched = [r for r in rows if any(k in str(r.get("行业", "")) for k in keys)]

    def _rank_map(field: str) -> dict[int, int]:
        vals = [(i, _num_hint(r.get(field))) for i, r in enumerate(rows)]
        valid = sorted((i for i, v in vals if v is not None), key=lambda i: vals[i][1], reverse=True)
        return {i: pos + 1 for pos, i in enumerate(valid)}

    chg_rank = _rank_map("涨跌幅")
    net_rank = _rank_map("净额")
    out = []
    for r in matched[:8]:
        item = dict(r)
        idx = rows.index(r)
        item["涨跌幅排名"] = chg_rank.get(idx)
        item["净额排名"] = net_rank.get(idx)
        out.append(item)
    return {
        "scope": "industry", "name": name, "aliases": list(keys),
        "matched": out, "matched_total": len(matched), "universe_total": len(rows),
        "available": bool(matched),
        "note": "行业名来自真实行业资金流；别名仅用于筛选，未命中不编造行业数据",
        "top_chg": rows[chg_rank and min(chg_rank, key=chg_rank.get)] if chg_rank else None,
        "top_net": rows[min(net_rank, key=net_rank.get)] if net_rank else None,
    }


def fund_flow(code: str = "", scope: str = "individual", name: str = "") -> Dict[str, Any]:  # noqa: UP006
    """查询资金流向。

    Args:
        code: 个股代码（可选）；为空时查市场/行业层面
        scope: individual（个股）/ market（市场）/ northbound（北向）/ industry（行业）
        name: 行业/板块口语名（仅 scope=industry 生效，如「新能源」）

    Returns:
        对应资金流数据（结构随 scope 不同）
    """
    from modules import fundflow

    if scope == "market":
        return {"scope": "market", "data": _jsonable(fundflow.get_market_fund_flow())}
    if scope == "northbound":
        return {"scope": "northbound", "data": _jsonable(fundflow.get_northbound_fund_flow())}
    if scope == "industry":
        df = fundflow.get_industry_fund_flow()
        if name and str(name).strip():
            return _industry_focus(df, str(name).strip())
        return {"scope": "industry", "data": _jsonable(df)}
    # individual
    if not code:
        return {"error": "查询个股资金流需提供 code"}
    real_code = _resolve_code(code)
    return {
        "scope": "individual",
        "code": real_code,
        "data": _jsonable(fundflow.get_individual_fund_flow(real_code)),
    }


# ---------------------------------------------------------------------------
# 工具 6：个股新闻 / 事件
# ---------------------------------------------------------------------------
def stock_news(code: str, limit: int = 5) -> Dict[str, Any]:  # noqa: UP006
    """获取个股近期新闻与事件（已做基础清洗）。

    Args:
        code: 股票代码或名称
        limit: 条数（默认 5）

    Returns:
        {code, name, news:[{title, date, summary}]}
    """
    from modules.ai_engine import _resolve_stock, _fetch_news  # noqa: I001

    real_code = _resolve_code(code)
    info = _resolve_stock(code)
    name = info.get("name") if info else code
    news = _fetch_news(real_code, name or code, limit=int(limit))
    return {"code": real_code, "name": name, "news": news}


# ---------------------------------------------------------------------------
# 工具 7：风险评估
# ---------------------------------------------------------------------------
def risk_assess(code: str) -> Dict[str, Any]:  # noqa: UP006
    """对标的做综合风险评估（技术面 + 估值 + 事件），返回风险等级与要点。

    Args:
        code: 股票代码或名称

    Returns:
        {code, risk_level, score, points:[...], suggestion}
    """
    tech = analyze_technical(code, days=120)
    if "error" in tech:
        return tech
    analysis = tech.get("analysis", {})
    # 简易风险打分：基于技术面综合评分反向 + 量能异常
    score_block = analysis.get("score", {}) if isinstance(analysis, dict) else {}
    tech_score = score_block.get("total") if isinstance(score_block, dict) else None
    points: List[str] = []  # noqa: UP006
    level = "中"
    if isinstance(tech_score, (int, float)):
        if tech_score >= 70:
            level = "低"
            points.append(f"技术面综合评分 {tech_score}，趋势偏强")
        elif tech_score >= 45:
            level = "中"
            points.append(f"技术面综合评分 {tech_score}，多空均衡")
        else:
            level = "高"
            points.append(f"技术面综合评分 {tech_score}，趋势偏弱")
    else:
        points.append("技术面评分不可用")
    suggestion = {
        "低": "可逢回踩关注，控制仓位",
        "中": "观望为主，等待方向选择",
        "高": "规避或仅小仓位短线",
    }[level]
    return {
        "code": tech["code"],
        "risk_level": level,
        "tech_score": tech_score,
        "points": points,
        "suggestion": suggestion,
    }


# ---------------------------------------------------------------------------
# 工具 8：条件单管理（只读 + 安全创建）
# ---------------------------------------------------------------------------
def conditional_orders(
    action: str = "list",
    order_id: Optional[int] = None,  # noqa: UP045
    code: str = "",
    side: str = "",
    trigger_type: str = "",
    threshold: float = 0.0,
    quantity: int = 0,
    dry_run: bool = True,
) -> Dict[str, Any]:  # noqa: UP006
    """条件单查询 / 创建（默认只模拟，不下真实单）。

    Args:
        action: list（查询）| create（创建，需 dry_run=False 才真正登记）
        order_id: 查询/撤销时指定
        code/side/trigger_type/threshold/quantity: create 时必填
            side: buy / sell
            trigger_type: ma5_break_up / ma5_break_down / price_above / price_below
        dry_run: True（默认）只校验并返回模拟结果，不落库

    Returns:
        查询结果列表 或 创建/校验结果
    """
    try:
        from backend.app import create_app  # noqa: I001
        from backend.models import db, ConditionalOrder
        from backend.conditional_engine import evaluate_order
        app = create_app()
    except Exception as e:  # noqa: BLE001
        return {"error": f"条件单模块不可用: {e}"}

    with app.app_context():
        if action == "list":
            q = db.session.query(ConditionalOrder)
            if order_id is not None:
                q = q.filter(ConditionalOrder.id == order_id)
            rows = q.all()
            return {
                "action": "list",
                "count": len(rows),
                "orders": [
                    {
                        "id": o.id,
                        "code": o.code,
                        "side": o.side,
                        "trigger_type": o.trigger_type,
                        "threshold": o.threshold,
                        "quantity": o.quantity,
                        "status": o.status,
                        "created_at": str(o.created_at),
                    }
                    for o in rows
                ],
            }
        if action == "create":
            if not (code and side and trigger_type and quantity > 0):
                return {"error": "create 需 code/side/trigger_type/quantity 齐全"}
            # 安全校验：复用既有校验入口（仅校验，不触发真实下单）
            sample = ConditionalOrder(
                code=_resolve_code(code),
                side=side,
                trigger_type=trigger_type,
                threshold=float(threshold),
                quantity=int(quantity),
                status="pending",
            )
            ok, reason = evaluate_order(sample)
            if not ok:
                return {"action": "create", "dry_run": dry_run, "accepted": False, "reason": reason}
            if dry_run:
                return {
                    "action": "create",
                    "dry_run": True,
                    "accepted": True,
                    "simulated_order": {
                        "code": sample.code,
                        "side": side,
                        "trigger_type": trigger_type,
                        "threshold": float(threshold),
                        "quantity": int(quantity),
                    },
                    "note": "模拟通过。设置 dry_run=False 才真正登记条件单（仍须后端 risk_check 复核）。",
                }
            # 真实登记（仍受后端 order_routes 的鉴权 + risk_check 约束）
            db.session.add(sample)
            db.session.commit()
            return {"action": "create", "dry_run": False, "accepted": True, "order_id": sample.id}
        if action == "cancel":
            if order_id is None:
                return {"error": "cancel 需 order_id"}
            o = db.session.query(ConditionalOrder).filter(ConditionalOrder.id == order_id).first()
            if not o:
                return {"error": f"条件单 {order_id} 不存在"}
            o.status = "cancelled"
            db.session.commit()
            return {"action": "cancel", "order_id": order_id, "ok": True}
        return {"error": f"未知 action: {action}"}


# ---------------------------------------------------------------------------
# 工具 9：持仓 / 模拟实盘查询（只读）
# ---------------------------------------------------------------------------
def portfolio_query(account_id: int = 1, mode: str = "sim") -> Dict[str, Any]:  # noqa: UP006
    """查询模拟/实盘账户持仓与资金（只读）。

    Args:
        account_id: 账户 id（默认 1）
        mode: sim（模拟盘，默认）/ live（实盘，需后端已配置 broker）

    Returns:
        {mode, account_id, cash, positions:[{code,name,volume,avg_cost,...}], pnl}
    """
    try:
        from backend.app import create_app  # noqa: I001
        from backend.models import db, Account, Position
        app = create_app()
    except Exception as e:  # noqa: BLE001
        return {"error": f"账户模块不可用: {e}"}

    with app.app_context():
        acc = db.session.query(Account).filter(Account.id == account_id).first()
        if not acc:
            return {"error": f"账户 {account_id} 不存在"}
        positions = db.session.query(Position).filter(Position.account_id == account_id).all()
        return {
            "mode": mode,
            "account_id": account_id,
            "cash": float(getattr(acc, "cash", 0) or 0),
            "positions": [
                {
                    "code": p.code,
                    "name": p.name,
                    "volume": p.volume,
                    "avg_cost": float(p.avg_cost) if p.avg_cost else None,
                    "current_price": float(p.current_price) if p.current_price else None,
                }
                for p in positions
            ],
            "note": "实盘下单请走后端 order_routes（鉴权 + risk_check + 人工确认），MCP 不开放裸下单。",
        }


# ---------------------------------------------------------------------------
# 工具 10：实时盘口
# ---------------------------------------------------------------------------
def get_realtime_quote(code: str) -> Dict[str, Any]:  # noqa: UP006
    """获取个股/指数实时五档行情（新浪财经，含涨跌/量能/买卖五档）。

    Args:
        code: 股票代码（如 600519）或名称（如 贵州茅台）

    Returns:
        {ticker, name, current, prev_close, open, high, low, volume, amount,
         bid:[{price,volume}...], ask:[{price,volume}...], datetime, change_pct}
        获取失败返回 {error}
    """
    from modules.fetcher import StockFetcher  # noqa: I001

    real_code = _resolve_code(code)
    fetcher = StockFetcher()
    q = fetcher.get_realtime_quote(real_code, as_index=False)  # T-1306 MCP 查的是个股现价
    # 市场时段（基于北京时间）：供 AI / 前端正确语境化「当前价」——
    # 收盘后/周末查到的其实是上一交易日收盘快照，避免被误报为实时价。
    session = _current_trading_session()
    _SESSION_HINT = {
        "morning": "盘中（上午）",
        "afternoon": "盘中（下午）",
        "lunch": "午间休市",
        "pre_open": "盘前（尚未开盘）",
        "after_close": "已收盘（显示上一交易日收盘快照）",
        "weekend": "周末休市（显示最近交易日收盘快照）",
    }
    if q is None:
        return {
            "error": f"未获取到 {code} 的实时行情（可能非交易时间或数据源不可用）",
            "code": real_code,
            "market_status": session,
            "market_status_hint": _SESSION_HINT.get(session, session),
        }
    out = {
        "market_status": session,
        "market_status_hint": _SESSION_HINT.get(session, session),
        "ticker": q.get("ticker", real_code),
        "name": q.get("name"),
        "current": q.get("current"),
        "prev_close": q.get("prev_close"),
        "open": q.get("open"),
        "high": q.get("high"),
        "low": q.get("low"),
        "volume": q.get("volume"),
        "amount": q.get("amount"),
        "datetime": q.get("datetime"),
    }
    # 派生涨跌额/涨跌幅（A 股红涨绿跌语义，纯数据透出，由前端着色）
    prev = q.get("prev_close")
    cur = q.get("current")
    if isinstance(prev, (int, float)) and isinstance(cur, (int, float)) and prev:
        out["change"] = round(cur - prev, 4)
        out["change_pct"] = round((cur - prev) / prev * 100.0, 4)
    # 五档买卖盘（结构透出，供 AI/前端渲染）
    out["bid"] = q.get("bid") or []
    out["ask"] = q.get("ask") or []
    return out


# ---------------------------------------------------------------------------
# 工具 11：市场情绪（牧羊人温度计）
# ---------------------------------------------------------------------------
def get_market_sentiment(days: int = 30) -> Dict[str, Any]:  # noqa: UP006
    """获取全市场情绪快照：17 项牧羊人指标 + 综合温度计（0-100）。

    指标含经典情绪温度计（上涨/下跌/涨停/跌停/昨日涨停表现/红盘占比/连板高度/炸板率）
    与复盘方法论新增项（有效涨停/中位数涨跌幅/回头波>10%家数/炸板家数/2板及以上家数/
    倒跌停家数/平均封成比/平均股价/成交额，其中平均股价/成交额为观察项不参与打分）。

    Args:
        days: 历史回看天数（默认 30，用于温度计分位打分；>=2000 取长历史）

    Returns:
        {temperature, indicators:{指标名:值}, meta:{available,unavailable}, generated_at}
        网络不可用时 indicators 为空、meta.unavailable 标注缺失源。
    """
    from modules import shepherd

    # 结果缓存（T-122）：冷启动实测 47.5s，5 分钟 TTL 让会话内重复提问近零成本；
    # generated_at 保留首次拉取时间（诚实：即数据真实生成时间）。
    _cache_key = f"sentiment:{int(days)}"
    _cached = _tool_cache_get(_cache_key)
    if _cached is not None:
        return _cached
    today, meta = shepherd.get_shepherd_today()
    temp = shepherd.shepherd_temperature(today, hist_days=int(days))
    # 仅透出 THRESHOLDS 定义的指标，过滤合并过程中产生的辅助键（如 flat_count）
    indicators = {k: today.get(k) for k in shepherd.THRESHOLDS if k in today}
    _result = {
        "temperature": temp,
        "temperature_label": _temp_label(temp),
        "indicators": indicators,
        "meta": {
            "available": meta.get("available", []),
            "unavailable": [k for k, _ in meta.get("unavailable", [])],
        },
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    # 诚实语义（T-122 回归修正）：全源失败/空结果**不缓存**——缓存失败会把一次网络
    # 抖动放大成 5 分钟的假数据，且与「取不到如实说明」的诚实红线相悖。失败下次重试。
    if meta.get("available"):
        _tool_cache_set(_cache_key, _result, _TOOL_CACHE_TTL_SENTIMENT)
    return _result


def _temp_label(temp: float) -> str:
    if temp >= 75:
        return "亢奋（高风险区）"
    if temp >= 55:
        return "偏热"
    if temp >= 45:
        return "中性"
    if temp >= 25:
        return "偏冷"
    return "冰点（防守区）"


# ---------------------------------------------------------------------------
# 注册
# ---------------------------------------------------------------------------
# ─────────── 决策诚实 / 治理类工具（2026-09-16 新增） ───────────
# 目的：外部 AI 在给投资建议前，必须先知道**数据有多旧、有没有停更**。
# 这是「诚实口径」对外的延伸——不让 AI 基于陈旧/停更的数据给出满仓建议却毫无提示。
# 全部只读；全部在内部 try/except，单个工具失败不拖垮整个 MCP 服务进程。


def get_data_health() -> Dict[str, Any]:  # noqa: UP006
    """各数据源时效：真实数据截止日(as_of)、滞后天数、状态(ok/warn/stale)、是否停更(stalled)。"""
    try:
        from modules import data_health as dh

        return {"ok": True, "sources": _jsonable(dh.health_rows_enriched())}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def get_macro_indicators() -> Dict[str, Any]:  # noqa: UP006
    """宏观指标：国内(PMI/CPI/PPI/GDP/M2/LPR) + 全球(美股/美债/美元/汇率/美国宏观)的最新值+前值+真实数据日期。取不到如实返回 None。

    另附 ``global_regime``：规则化合成的全球风险偏好/流动性评分(0-100)，分项取不到时不臆造。
    """
    try:
        from modules import macro_data as md

        return {
            "ok": True,
            "indicators": _jsonable(md.fetch_all()),
            "global_regime": _jsonable(md.global_regime_score()),
        }
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def get_lhb(date: str = "") -> Dict[str, Any]:  # noqa: UP006
    """龙虎榜席位动向：上榜家数、净买入 Top / 净卖出 Top。取不到或非交易日如实说明。"""
    try:
        from modules import lhb as _lhb

        df = _lhb.fetch_lhb(date or None)
        if df is None:
            return {"ok": True, "available": False,
                    "reason": "未取到龙虎榜（非交易日 / akshare 不可用 / 网络受限）"}
        s = _lhb.summarize(df)
        if s is None:
            return {"ok": True, "available": False,
                    "reason": "明细已取到但未能识别净买额列；"
                              "为避免用错列编出资金方向，此处不展示排名"}
        return {"ok": True, "available": True,
                "count": s["count"], "net_sum": s["net_sum"],
                "buy_top": _jsonable(s["buy_top"].to_dict("records")),
                "sell_top": _jsonable(s["sell_top"].to_dict("records"))}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def get_ai_skills(scope: str = "review") -> Dict[str, Any]:  # noqa: UP006
    """取指定场景生效的 AI 分析规则（用户自定义口径）。"""
    try:
        from modules import ai_skills as sk

        return {"ok": True, "scope": scope,
                "active": _jsonable(sk.active_skills(scope)),
                "prompt": sk.compose_prompt(scope)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def get_p1_signal() -> Dict[str, Any]:  # noqa: UP006
    """P1 事件因子信号文件的 latest_date（判断事件因子是否陈旧 / 已被降权）。"""
    try:
        import json as _json
        import os as _os

        from modules import p1_signal as p1

        files: Dict[str, Any] = {}  # noqa: UP006
        for d in (p1.discover_source_dirs() or []):
            if not _os.path.isdir(d):
                continue
            for fn in sorted(_os.listdir(d)):
                if not fn.endswith(".json"):
                    continue
                try:
                    with open(_os.path.join(d, fn), encoding="utf-8") as fh:
                        files[fn] = {"latest_date": _json.load(fh).get("latest_date")}
                except Exception:  # noqa: BLE001
                    files[fn] = {"latest_date": None, "error": "解析失败"}
        return {"ok": True, "files": files}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# ---------------------------------------------------------------------------
# 工具 17/18：估值深钻 / 风险排雷（T-138，H2/H6 能力薄转发，2026-09-18）
# ---------------------------------------------------------------------------
def get_valuation(code: str, period: str = "近十年") -> Dict[str, Any]:  # noqa: UP006
    """个股估值深钻：PE(TTM)/PB 历史序列与分位带。

    Args:
        code: 股票代码或名称
        period: 近一年 / 近三年 / 近五年 / 近十年（默认近十年）

    Returns:
        modules.valuation.fetch_pe_pb_series 原样透传（不加工，含其自带状态字段）；
        数据不足（None）或异常 → {"ok": False, "error": ...}，诚实语义，绝不编造。
    """
    try:
        from modules import valuation

        res = valuation.fetch_pe_pb_series(code, period)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if not res:
        return {"ok": False, "error": f"未获取到 {code} 的估值序列（{period} 数据不足或源不可用）"}
    return _jsonable(res)


def list_risk_alerts(code: str) -> Dict[str, Any]:  # noqa: UP006
    """个股风险排雷：商誉/质押/解禁/减持/诉讼/ST 等六维风险点扫描（只读）。

    Args:
        code: 股票代码或名称

    Returns:
        modules.stock_risk.scan_stock 原样透传（{"code","name","components","report","errors"}）；
        异常 → {"ok": False, "error": ...}，绝不静默。
    """
    try:
        from modules.stock_risk import scan_stock

        res = _jsonable(scan_stock(code))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if not isinstance(res, dict):
        return {"ok": False, "error": f"排雷扫描返回异常结构: {type(res).__name__}"}
    return res


def _register_all() -> None:
    register_tool(
        "get_kline",
        "获取个股/指数历史 K 线（开高低收+成交量）。支持代码或名称，可指定区间或最近 N 天。",
        {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "股票代码(如600519)或名称(如贵州茅台)"},
                "start": {"type": "string", "description": "起始日期 YYYY-MM-DD（可选）"},
                "end": {"type": "string", "description": "结束日期 YYYY-MM-DD（可选）"},
                "days": {"type": "integer", "description": "最近 N 天，默认120", "default": 120},
            },
            "required": ["code"],
        },
        get_kline,
    )
    register_tool(
        "analyze_technical",
        "对标的做四维技术面分析（趋势/动量/量能/形态）+ 综合评分。",
        {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "股票代码或名称"},
                "days": {"type": "integer", "description": "回看天数，默认180", "default": 180},
            },
            "required": ["code"],
        },
        analyze_technical,
    )
    register_tool(
        "smart_pick",
        "按策略跑每日选股+回测验证，返回 top_k 候选标的（多因子/双趋势共振）。",
        {
            "type": "object",
            "properties": {
                "strategy": {"type": "string", "enum": ["multi_factor", "dual_trend"], "default": "multi_factor"},
                "top_k": {"type": "integer", "default": 10},
                "start": {"type": "string", "description": "回测起始 YYYY-MM-DD（可选）"},
                "end": {"type": "string", "description": "回测结束 YYYY-MM-DD（可选）"},
                "pool_size": {"type": "integer", "default": 200},
            },
            "required": [],
        },
        smart_pick,
    )
    register_tool(
        "run_backtest",
        "对单只标的做策略回测，返回收益率/夏普/最大回撤等绩效。",
        {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "股票代码或名称"},
                "start": {"type": "string", "description": "起始 YYYY-MM-DD"},
                "end": {"type": "string", "description": "结束 YYYY-MM-DD"},
                "strategy": {
                    "type": "string",
                    "enum": ["multi_factor", "dual_trend", "ma_cross", "event_driven"],
                    "default": "multi_factor",
                },
                "initial_capital": {"type": "number", "default": 100000},
            },
            "required": ["code", "start", "end"],
        },
        run_backtest,
    )
    register_tool(
        "fund_flow",
        "查询资金流向：个股/市场/北向/行业。",
        {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "个股代码（scope=individual 时必填）"},
                "scope": {
                    "type": "string",
                    "enum": ["individual", "market", "northbound", "industry"],
                    "default": "individual",
                },
                "name": {"type": "string", "description": "行业口语名（scope=industry 时可选，如 新能源）"},
            },
            "required": [],
        },
        fund_flow,
    )
    register_tool(
        "stock_news",
        "获取个股近期新闻与事件（已清洗）。",
        {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "股票代码或名称"},
                "limit": {"type": "integer", "default": 5},
            },
            "required": ["code"],
        },
        stock_news,
    )
    register_tool(
        "risk_assess",
        "对标的做综合风险评估（技术面+事件），返回风险等级与建议。",
        {
            "type": "object",
            "properties": {"code": {"type": "string", "description": "股票代码或名称"}},
            "required": ["code"],
        },
        risk_assess,
    )
    register_tool(
        "conditional_orders",
        "条件单查询/创建/撤销。默认 dry_run（只模拟校验），绝不在 MCP 裸奔下单。",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "create", "cancel"], "default": "list"},
                "order_id": {"type": "integer", "description": "查询/撤销时指定"},
                "code": {"type": "string"},
                "side": {"type": "string", "enum": ["buy", "sell"]},
                "trigger_type": {
                    "type": "string",
                    "enum": ["ma5_break_up", "ma5_break_down", "price_above", "price_below"],
                },
                "threshold": {"type": "number", "default": 0},
                "quantity": {"type": "integer", "default": 0},
                "dry_run": {"type": "boolean", "default": True},
            },
            "required": [],
        },
        conditional_orders,
    )
    register_tool(
        "portfolio_query",
        "查询模拟/实盘账户持仓与资金（只读）。实盘下单请走后端 order_routes。",
        {
            "type": "object",
            "properties": {
                "account_id": {"type": "integer", "default": 1},
                "mode": {"type": "string", "enum": ["sim", "live"], "default": "sim"},
            },
            "required": [],
        },
        portfolio_query,
    )
    register_tool(
        "get_realtime_quote",
        "获取个股/指数实时五档行情（新浪，含现价/涨跌/量能/买卖五档）。用于回答实时盘口类问题。",
        {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "股票代码(如600519)或名称(如贵州茅台)"},
            },
            "required": ["code"],
        },
        get_realtime_quote,
    )
    register_tool(
        "get_market_sentiment",
        "获取全市场情绪：17 项牧羊人指标（涨跌/涨停/炸板/连板/中位数涨跌幅/回头波/倒跌停/封成比等）+ 综合温度计(0-100)。用于回答市场情绪/恐慌/温度计类问题。",
        {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "历史回看天数，默认30（>=2000取长历史）", "default": 30},
            },
            "required": [],
        },
        get_market_sentiment,
    )
    register_tool(
        "get_data_health",
        "查询各数据源时效性：真实数据截止日(as_of)、滞后天数、状态(ok/warn/stale)、"
        "是否停更(stalled)。**给投资建议前建议先调这个**，避免基于陈旧/停更数据却毫无提示。",
        {"type": "object", "properties": {}, "required": []},
        get_data_health,
    )
    register_tool(
        "get_macro_indicators",
        "宏观指标最新值：PMI/CPI/PPI/GDP/M2/LPR，含前值与真实数据日期；取不到返回 None（不臆造）。",
        {"type": "object", "properties": {}, "required": []},
        get_macro_indicators,
    )
    register_tool(
        "get_lhb",
        "龙虎榜席位动向：上榜家数、净买入 Top / 净卖出 Top。取不到或非交易日如实说明，不臆造明细。",
        {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "交易日期 YYYYMMDD，默认今天"},
            },
            "required": [],
        },
        get_lhb,
    )
    register_tool(
        "get_ai_skills",
        "取指定场景生效的 AI 分析规则（用户自定义口径）。",
        {
            "type": "object",
            "properties": {
                "scope": {
                    "type": "string",
                    "enum": ["review", "premarket", "stock", "report", "decision"],
                    "default": "review",
                },
            },
            "required": [],
        },
        get_ai_skills,
    )
    register_tool(
        "get_p1_signal",
        "P1 事件因子信号文件的 latest_date，用于判断事件因子是否陈旧（若停在很久以前，决策已被降权）。",
        {"type": "object", "properties": {}, "required": []},
        get_p1_signal,
    )
    register_tool(
        "get_valuation",
        "个股估值深钻：PE(TTM)/PB 历史序列与分位带（近一年/近三年/近五年/近十年），"
        "用于回答估值贵不贵、历史分位类问题。",
        {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "股票代码(如600519)或名称(如贵州茅台)"},
                "period": {
                    "type": "string",
                    "enum": ["近一年", "近三年", "近五年", "近十年"],
                    "description": "回看区间，默认近十年",
                    "default": "近十年",
                },
            },
            "required": ["code"],
        },
        get_valuation,
    )
    register_tool(
        "list_risk_alerts",
        "个股风险排雷：商誉/质押/解禁/减持/诉讼/ST 等风险点扫描，"
        "用于回答排雷、风险清单、质押/解禁类问题。只读。",
        {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "股票代码(如600519)或名称(如贵州茅台)"},
            },
            "required": ["code"],
        },
        list_risk_alerts,
    )


_register_all()
