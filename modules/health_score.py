# -*- coding: utf-8 -*-
"""v1 ``pages/34_体检扫描.py`` 四维健康评分的纯函数实现（无 Streamlit 依赖）。

算法逐字迁移自 v1（weights、阈值、分类边界完全保留）：
- ``_tech_score``        : 趋势(0.4)+动量(0.3)+量能(0.3)
- ``_valuation_score``   : PE(0.55)+PB(0.25)+股息率(0.20)
- ``_finance_score``     : ROE(0.4)+营收同比(0.3)+净利同比(0.3)
- ``_fund_score``        : 主力净流入（亿元分档）
- ``_composite``         : 技术30/资金25/财务25/估值20，对已获取维度按权重归一化
- ``classify``           : HIGH / WATCH / ATTENTION

依赖注入：
- ``health_score(code, fetcher=None, data=None)`` 不自行联网、不访问 session_state；
  行情/资金/估值/财务数据全部来自 ``data`` dict 或调用方传入的 ``fetcher`` 对象。
- ``run_health_scan(codes, fetcher=None, data=None)`` 批量执行并按 v1 排序。

缺失数据诚实：任一维度缺数即为 ``None``，并列入 ``unavailable_dims``；
绝不用 0 或 50 分冒充真实数据。
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# ─────────────────────── 与 v1 逐字一致的常量 ───────────────────────
BULLISH_KW = ["金叉", "突破", "买入", "底背离", "多头", "看涨", "锤子", "吞没", "上穿"]
BEARISH_KW = ["死叉", "跌破", "顶背离", "空头", "看跌", "上吊"]

PRIORITY_RANK = {"HIGH": 0, "WATCH": 1, "ATTENTION": 2}
PRIORITY_LABEL = {"HIGH": "高优先级", "WATCH": "关注", "ATTENTION": "警惕"}

_DIM_WEIGHTS = {"技术面": 0.30, "资金面": 0.25, "财务健康": 0.25, "估值": 0.20}
DIM_WEIGHTS = _DIM_WEIGHTS
DIMENSIONS = tuple(_DIM_WEIGHTS.keys())


# ─────────────────────── 多维打分（0-100，越高越健康） ───────────────────────
def _tech_score(analysis) -> float | None:
    """技术面：趋势(0.4)+动量(0.3)+量能(0.3) 加权。"""
    if not isinstance(analysis, dict):
        return None
    t = (analysis.get("trend") or {}).get("trend_score")
    m = (analysis.get("momentum") or {}).get("momentum_score")
    v = (analysis.get("volume") or {}).get("volume_price_score")
    num = den = 0.0
    for val, w in ((t, 0.4), (m, 0.3), (v, 0.3)):
        if isinstance(val, (int, float)):
            num += float(val) * w
            den += w
    return round(num / den, 1) if den else None


def _valuation_score(pe, pb, dv) -> float | None:
    """估值：PE 越低越好(0.55)+PB(0.25)+股息率(0.20)。全缺失返 None。"""
    parts = []
    if isinstance(pe, (int, float)) and pe > 0:
        s = 90 if pe <= 15 else 75 if pe <= 25 else 60 if pe <= 40 else 45 if pe <= 60 else 30 if pe <= 100 else 20
        parts.append((s, 0.55))
    if isinstance(pb, (int, float)) and pb > 0:
        s = 90 if pb <= 1.5 else 72 if pb <= 3 else 55 if pb <= 5 else 40 if pb <= 8 else 25
        parts.append((s, 0.25))
    if isinstance(dv, (int, float)) and dv >= 0:
        s = 95 if dv >= 5 else 80 if dv >= 3 else 65 if dv >= 1.5 else 55 if dv > 0 else 45
        parts.append((s, 0.20))
    if not parts:
        return None
    num = sum(s * w for s, w in parts)
    den = sum(w for _, w in parts)
    return round(num / den, 1)


def _finance_score(roe, rev_yoy, profit_yoy) -> float | None:
    """财务健康：ROE(0.4)+营收同比(0.3)+净利同比(0.3)。全缺失返 None。"""
    parts = []
    if isinstance(roe, (int, float)):
        s = 95 if roe >= 20 else 85 if roe >= 15 else 70 if roe >= 10 else 55 if roe >= 5 else 40 if roe >= 0 else 20
        parts.append((s, 0.4))
    for v, w in ((rev_yoy, 0.3), (profit_yoy, 0.3)):
        if isinstance(v, (int, float)):
            s = 90 if v >= 30 else 78 if v >= 15 else 65 if v >= 5 else 52 if v >= 0 else 38 if v >= -10 else 22
            parts.append((s, w))
    if not parts:
        return None
    num = sum(s * w for s, w in parts)
    den = sum(w for _, w in parts)
    return round(num / den, 1)


def _fund_score(main_net) -> float | None:
    """资金面：主力净流入(元)。缺失返 None。"""
    if not isinstance(main_net, (int, float)):
        return None
    yi = float(main_net) / 1e8
    if yi >= 3:
        return 90.0
    if yi >= 1:
        return 78.0
    if yi >= 0.2:
        return 65.0
    if yi > -0.2:
        return 50.0
    if yi >= -1:
        return 38.0
    if yi >= -3:
        return 25.0
    return 12.0


def _composite(dims: dict) -> float | None:
    """综合体检分：对已获取的维度按权重归一化。全缺失返 None。"""
    num = den = 0.0
    for k, w in _DIM_WEIGHTS.items():
        v = dims.get(k)
        if isinstance(v, (int, float)):
            num += float(v) * w
            den += w
    return round(num / den, 1) if den else None


def classify(patterns, main_net, composite=None):
    has_bull = False
    has_bear = False
    names = []
    try:
        for p in patterns:
            if isinstance(p, dict):
                n = str(p.get("name", ""))
                b = str(p.get("bias", ""))
            else:
                n = str(p)
                b = ""
            if n:
                names.append(n)
            if b == "看涨" or any(k in n for k in BULLISH_KW):
                has_bull = True
            if b == "看跌" or any(k in n for k in BEARISH_KW):
                has_bear = True
    except Exception as e:
        # 形态命中项为 best-effort 解析，单项异常跳过；留痕便于排查上游形态数据结构异常。
        logger.debug("[health_score] 形态命中项解析失败，已跳过该项：%s", e)

    mn = None
    try:
        if main_net is not None:
            mn = float(main_net)
    except Exception as e:
        logger.debug("[health_score] main_net 转换失败：%s", e)
        mn = None

    # 有综合分时以其为主，形态/资金作为增强信号
    if isinstance(composite, (int, float)):
        if composite >= 68 or has_bull:
            return "HIGH", names, mn
        if composite < 45 or has_bear:
            return "ATTENTION", names, mn
        return "WATCH", names, mn

    if has_bull or (mn is not None and mn > 0):
        return "HIGH", names, mn
    if has_bear or (mn is not None and mn < 0):
        return "ATTENTION", names, mn
    return "WATCH", names, mn


def fmt_money(v):
    """把元格式化为 亿/万 字符串，无符号。失败返回 None。"""
    try:
        v = float(v)
    except Exception:  # ui_audit_exempt: 格式化失败按 None，不伪造金额
        return None
    if v == 0:
        return "0"
    if abs(v) >= 1e8:
        return f"{v / 1e8:.2f}亿"
    if abs(v) >= 1e4:
        return f"{v / 1e4:.2f}万"
    return f"{v:.2f}"


# ─────────────────────── 依赖注入取数辅助 ───────────────────────
def _pick(d: dict, *keys, default=None):
    """从 dict 中按优先级取第一个非 None 值。"""
    if not isinstance(d, dict):
        return default
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def _call_fetcher(fetcher, method_names, *args, errors=None, **kwargs):
    """按候选方法名依次调用注入的 fetcher；不存在的方法跳过，异常记入日志与 errors。"""
    if fetcher is None:
        return None
    for name in method_names:
        fn = getattr(fetcher, name, None)
        if callable(fn):
            try:
                return fn(*args, **kwargs)
            except Exception as e:
                msg = f"fetcher.{name} 调用失败: {e}"
                logger.warning("[health_score] %s", msg)
                if errors is not None:
                    errors.append(msg)
                return None
    return None


def _analysis_from_daily(daily):
    """对注入的行情 DataFrame 执行 v1 同款 DataCleaner.full_pipeline → full_analysis。"""
    if daily is None:
        return None
    if hasattr(daily, "empty") and daily.empty:
        return {"_empty_daily": True}
    try:
        from modules.cleaner import DataCleaner
        from modules.technical import full_analysis

        return full_analysis(DataCleaner.full_pipeline(daily))
    except Exception as e:
        logger.warning("[health_score] 技术面分析失败: %s", e)
        return None


# ─────────────────────── 公开 API ───────────────────────
def health_score(code, fetcher=None, data=None) -> dict | None:
    """单只股票四维健康体检（纯计算，不自行联网）。

    :param code: 股票代码（6 位，自动 zfill）
    :param fetcher: 可选依赖注入对象，可实现
        ``get_daily(code, start, end)`` / ``get_analysis(code)`` /
        ``get_fund_flow(code)`` / ``get_individual_fund_flow(code)`` /
        ``get_fundamentals(code)`` / ``get_valuation(code)`` /
        ``get_financial_indicators(code)`` / ``get_name_only(code)``
    :param data: 可选数据 dict，键可为 ``analysis`` / ``daily`` / ``patterns`` /
        ``main_net`` / ``pe``（或 ``pe_ttm``） / ``pb`` / ``dv`` /
        ``roe`` / ``rev_yoy`` / ``profit_yoy`` / ``name``，
        亦可为 ``fundamentals`` / ``valuation`` / ``financial`` / ``fund_flow`` 子 dict
    :return: 结果 dict；非法代码返回 None
    """
    if code is None or not str(code).strip():
        return None
    code = str(code).strip().zfill(6)
    data = data if isinstance(data, dict) else {}
    errors = []

    fundamentals = data.get("fundamentals") if isinstance(data.get("fundamentals"), dict) else {}
    if not fundamentals and fetcher is not None:
        got = _call_fetcher(fetcher, ("get_fundamentals",), code, errors=errors)
        if isinstance(got, dict):
            fundamentals = got

    valuation = data.get("valuation") if isinstance(data.get("valuation"), dict) else {}
    if not valuation and fetcher is not None:
        got = _call_fetcher(fetcher, ("get_valuation",), code, errors=errors)
        if isinstance(got, dict):
            valuation = got

    fund_flow = data.get("fund_flow") if isinstance(data.get("fund_flow"), dict) else {}
    if not fund_flow and fetcher is not None:
        got = _call_fetcher(fetcher, ("get_fund_flow", "get_individual_fund_flow"), code, errors=errors)
        if isinstance(got, dict):
            fund_flow = got

    financial = data.get("financial") if isinstance(data.get("financial"), dict) else {}
    if not financial and fetcher is not None:
        got = _call_fetcher(fetcher, ("get_financial_indicators", "get_financials"), code, errors=errors)
        if isinstance(got, dict):
            financial = got

    name = _pick(data, "name", default=None)
    if name is None and fetcher is not None:
        name = _call_fetcher(fetcher, ("get_name_only",), code)

    # 技术面：v1 用近 180 天日线 + DataCleaner.full_pipeline + full_analysis
    analysis = data.get("analysis")
    if not isinstance(analysis, dict):
        analysis = _call_fetcher(fetcher, ("get_analysis", "analyze"), code, errors=errors)
    daily = data.get("daily")
    if not isinstance(analysis, dict) and daily is None and fetcher is not None:
        today = datetime.now()
        start = (today - timedelta(days=180)).strftime("%Y-%m-%d")
        end = today.strftime("%Y-%m-%d")
        daily = _call_fetcher(fetcher, ("get_daily",), code, errors=errors, start=start, end=end)
    if not isinstance(analysis, dict) and daily is not None:
        analysis = _analysis_from_daily(daily)
        if isinstance(analysis, dict) and analysis.pop("_empty_daily", False):
            errors.append("无行情数据")
    if not isinstance(analysis, dict):
        analysis = {}

    patterns = data.get("patterns")
    if patterns is None:
        patterns = analysis.get("patterns") or []
    patterns = patterns if isinstance(patterns, list) else []

    main_net = _pick(data, "main_net", default=None)
    if main_net is None:
        main_net = _pick(fund_flow, "main_net", "main_net_yi")

    pe = _pick(data, "pe", "pe_ttm", default=None)
    if pe is None:
        pe = _pick(valuation, "pe", "pe_ttm", default=None)
    if pe is None:
        pe = _pick(fundamentals, "pe_ttm", "pe", default=None)

    pb = _pick(data, "pb", default=None)
    if pb is None:
        pb = _pick(valuation, "pb", "pb_mrq", default=None)
    if pb is None:
        pb = _pick(fundamentals, "pb", "pb_mrq", default=None)

    dv = _pick(data, "dv", "dividend_yield", default=None)
    if dv is None:
        dv = _pick(valuation, "dv", "dv_ttm", "dividend_yield", default=None)
    if dv is None:
        dv = _pick(fundamentals, "dv", "dv_ttm", "dividend_yield", default=None)

    roe = _pick(data, "roe", default=None)
    if roe is None:
        roe = _pick(financial, "roe", default=None)
    if roe is None:
        roe = _pick(fundamentals, "roe", default=None)

    rev_yoy = _pick(data, "rev_yoy", default=None)
    if rev_yoy is None:
        rev_yoy = _pick(financial, "rev_yoy", "revenue_yoy", default=None)
    if rev_yoy is None:
        rev_yoy = _pick(fundamentals, "rev_yoy", "revenue_yoy", default=None)

    profit_yoy = _pick(data, "profit_yoy", default=None)
    if profit_yoy is None:
        profit_yoy = _pick(financial, "profit_yoy", "net_profit_yoy", default=None)
    if profit_yoy is None:
        profit_yoy = _pick(fundamentals, "profit_yoy", "net_profit_yoy", default=None)

    dims = {
        "技术面": _tech_score(analysis),
        "资金面": _fund_score(main_net),
        "财务健康": _finance_score(roe, rev_yoy, profit_yoy),
        "估值": _valuation_score(pe, pb, dv),
    }
    composite = _composite(dims)
    prio, names, mn = classify(patterns, main_net, composite)
    unavailable = [k for k in DIMENSIONS if dims.get(k) is None]

    return {
        "code": code,
        "name": name,
        "patterns": patterns,
        "main_net": mn,
        "dims": dims,
        "composite": composite,
        "pe": pe,
        "roe": roe,
        "rev_yoy": rev_yoy,
        "priority": prio,
        "names": names,
        "unavailable_dims": unavailable,
        "complete": not unavailable,
        "error": "; ".join(errors) if errors else None,
    }


def _sort_key(r):
    """与 v1 run_scan 一致的排序键：综合分优先降序，其次按优先级。"""
    comp = r.get("composite")
    comp_rank = -comp if isinstance(comp, (int, float)) else 999
    return (PRIORITY_RANK.get(r.get("priority"), 9), comp_rank, r.get("code", ""))


def run_health_scan(codes, fetcher=None, data=None) -> list[dict]:
    """批量体检；不联网（除注入的 fetcher 外），结果按 v1 规则排序。

    ``data`` 可为：
    - ``{code: row_dict}``（按代码索引的批量数据）
    - ``[{code: ..., ...}, ...]``（含 ``code`` 键的列表）
    - 单个 code 的扁平 dict（仅当 ``codes`` 只有一个代码时生效）
    """
    code_list = [str(c).strip().zfill(6) for c in codes if c is not None and str(c).strip()]
    code_set = set(code_list)
    data_by_code = {}
    flat_data = None
    if isinstance(data, dict):
        if any(str(k).strip().zfill(6) in code_set for k in data):
            data_by_code = {str(k).strip().zfill(6): v for k, v in data.items()}
        elif len(code_list) == 1:
            flat_data = data
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and item.get("code") is not None:
                data_by_code[str(item["code"]).strip().zfill(6)] = item

    entries = []
    for code in code_list:
        row = data_by_code.get(code, flat_data)
        try:
            entry = health_score(code, fetcher=fetcher, data=row)
            if entry is not None:
                entries.append(entry)
        except Exception as e:
            logger.warning("[health_score] %s 体检失败: %s", code, e)
            entries.append({
                "code": code,
                "name": None,
                "patterns": [],
                "main_net": None,
                "dims": {k: None for k in DIMENSIONS},
                "composite": None,
                "pe": None,
                "roe": None,
                "rev_yoy": None,
                "priority": "WATCH",
                "names": [],
                "unavailable_dims": list(DIMENSIONS),
                "complete": False,
                "error": f"体检失败: {e}",
            })
    entries.sort(key=_sort_key)
    return entries
