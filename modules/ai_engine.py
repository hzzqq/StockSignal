"""
modules/ai_engine.py
-------------------
星辰 AI 独立分析引擎：不依赖其他模块运行结果，自己也能基于量价/基本面/事件
给出见解；同时也支持结合当前页面上下文做更具体的分析。

v2 变更：
- 增加 LLM 层（OpenAI 兼容接口），回答问题更自然、更能处理开放式/非股票问题；
- 未配置 LLM 时回退到规则模板，模板本身也优化了措辞与覆盖面；
- 改进股票解析歧义处理（“相关股票”“哪个更好”等都能识别多只）。
"""
from __future__ import annotations  # noqa: I001

import ast
import json
import logging
import operator
import re
import time
import threading
from pathlib import Path

import pandas as pd
from typing import Any, Dict, List, Optional  # noqa: UP035
from concurrent.futures import ThreadPoolExecutor, as_completed  # noqa: F401

from modules.fetcher import StockFetcher  # noqa: F401  # 兼容可能的外部引用（实际本地无类型注解用）
from modules.page_utils import get_fetcher
from modules.analysis_engine import run_analysis
from modules import llm_client
from modules import knowledge_base
from modules import ai_specialists

# 事件 / 新闻类提问关键词
EVENT_KW = ["事件", "新闻", "公告", "消息", "舆情", "资讯", "报道", "利好", "利空", "最近发生", "近期"]

# ai_consult 单标的深取数预算：_gather_one_stock 内含 run_analysis 多源降级重试链，
# 实测最坏 42.2s（2026-12-02，000021），必须显著大于 CALL_TIMEOUT_CAP(12s)，
# 否则慢源标的被整批截断成 None → 误触「数据不可用」诚实降级闸门。
# 90s 与 backend_fastapi/main.py:165 full 模式预算对齐。
AI_GATHER_TIMEOUT = 90

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
#  结果缓存（性能优化：避免每次提问都重抓全量行情 + 重算技术面）
#  - 分析结果与新闻按代码缓存，TTL 内复用，同一标的多次追问近乎瞬时
#  - 进程内字典 + 单锁，线程安全（_build_llm_prompt 用线程池并发取数）
# ═══════════════════════════════════════════════════════════════════════════
_ANALYSIS_TTL = 90     # 行情类结果缓存 90s（会话内足够，又不过度陈旧）
_NEWS_TTL = 600        # 新闻缓存 10min
_CACHE: Dict[str, Any] = {}  # noqa: UP006
_CACHE_LOCK = threading.Lock()


def _cache_get(key: str, ttl: int):
    with _CACHE_LOCK:
        item = _CACHE.get(key)
        if item and (time.time() - item[1]) < ttl:
            return item[0]
    return None


def _cache_set(key: str, val: Any) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = (val, time.time())


# 句首动词前缀：提取中文名前先剥离，避免「对比贵州茅台」被贪婪成「对比贵州茅」
_NAME_PREFIX_STRIP = ["对比", "分析", "请问", "帮我", "看看", "查查", "我想", "觉得",
                    "说说", "讲讲", "评估", "诊断", "推荐", "选", "挑", "筛选"]
# 中文名后的常见拖尾词：贪婪匹配会把「贵州茅台怎么样」吞成 6 字，需在首个拖尾词处截断
_NAME_SUFFIX_CUT = ["怎么样", "怎么", "如何", "为何", "为啥", "吗", "呢", "啊",
                   "哪个更", "哪个", "谁更", "值得买", "值得", "更值得", "好不好",
                   "行不行", "可以不", "分析", "诊断", "评估", "推荐", "走势"]

_CODE_NUM = re.compile(r"\b\d{6}\b")
_HAN = re.compile(r"[\u4e00-\u9fa5]{2,6}")  # A股名 2-6 字为主，收紧上限减少误吞


def _strip_name_prefix(text: str) -> str:
    for p in _NAME_PREFIX_STRIP:
        if text.startswith(p):
            return text[len(p):]
    return text


def _cut_name_suffix(text: str) -> str:
    """在首个拖尾词处截断，避免「贵州茅台怎么样」→「贵州茅台」。"""
    for s in _NAME_SUFFIX_CUT:
        idx = text.find(s)
        if idx > 0:
            return text[:idx]
    return text


def _extract_codes_or_names(question: str) -> List[str]:  # noqa: UP006
    """从问题中提取 6 位代码或候选名称。

    修复（迭代 #8）：原先整句贪婪匹配 + 并列拆分只取 part 首匹配，会导致
    「对比贵州茅台和五粮液」提取成「对比贵州茅」而非精确的「贵州茅台」。
    现改为：先剥离句首动词前缀、再用收紧的 {2,6} 窗口提取、最后按拖尾词截断，
    让「贵州茅台」「五粮液」这类精确名更易浮现（最终仍交 _resolve_stock 去歧义）。
    """
    # 6 位数字代码
    codes = _CODE_NUM.findall(question)
    q = _strip_name_prefix(question.strip())
    # 可能的中文名（收紧窗口 + 去前缀 + 拖尾截断，减少贪婪误吞）
    names = [_cut_name_suffix(m) for m in _HAN.findall(q)]
    # 把「A 和 B 哪个更好」这种并列结构也拆出来（每个 part 同样处理）
    for sep in ["和", "与", "、", " vs ", " VS ", " vs. ", " VS. "]:
        if sep in q:
            for part in q.split(sep):
                m = _HAN.search(_strip_name_prefix(part))
                if m:
                    names.append(_cut_name_suffix(m.group(0)))
    return list(dict.fromkeys(codes + names))


def _resolve_stock(query: str) -> Optional[Dict[str, str]]:  # noqa: UP006, UP045
    """把代码/名称/拼音解析成标准代码 + 名称。"""
    fetcher = get_fetcher()
    # 先尝试直接作为 6 位代码
    clean = str(query).strip().zfill(6)
    if len(clean) == 6 and clean.isdigit():
        try:
            _, name = fetcher.get_stock_basic(clean)
            if name and name != clean:
                return {"code": clean, "name": name}
        except Exception as e:
            logger.warning(f"[ai_engine] 未处理异常: {e}")
        # 名称服务不可用（离线 / 数据源黑名单）时，用户明确给出的 6 位代码
        # 仍是有效标的：用代码兜底解析，绝不能丢弃。否则 resolved=[] 被误判
        # 为开放式问题放行 LLM，诚实闸门失效（用户伪研报缺陷的深层根因）。
        return {"code": clean, "name": clean}
    # 名称搜索
    try:
        matches = fetcher.search_stocks(query, limit=5)
        if matches:
            return {"code": matches[0]["code"], "name": matches[0].get("name", query)}
    except Exception as e:
        logger.warning(f"[ai_engine] 未处理异常: {e}")
        pass
    # 兜底：返回 None，让 AI 给通用回复
    return None


def _resolve_multiple(question: str) -> List[Dict[str, str]]:  # noqa: UP006
    """解析问题中可能提到的多只股票，并去重。"""
    queries = _extract_codes_or_names(question)
    resolved = []
    seen = set()
    for q in queries:
        # 过滤常见非股票词（如「哪个更好」「怎么」）
        if q in {"怎么样", "怎么", "哪个", "谁更", "更值", "值得买", "相关", "股票"}:
            continue
        r = _resolve_stock(q)
        if r and r["code"] not in seen:
            resolved.append(r)
            seen.add(r["code"])
    return resolved


# ═══════════════════════════════════════════════════════════════════════════
#  大盘 / 市场级提问：识别 + 本地真实快照数据块（零新增数据源、零编造）
# ═══════════════════════════════════════════════════════════════════════════

# 只收市场级语义词；带具体个股的问题由下方 resolved 判据挡回个股链路，
# 例如「600519 属于什么指数」「贵州茅台属于哪个指数」绝不当大盘问题处理。
MARKET_QUERY_KW = (
    "大盘", "大势", "指数", "上证", "深证", "创业板", "沪深", "两市",
    "全市场", "涨跌家数", "成交额", "市场情绪", "市场温度", "大盘情绪",
)
_MARKET_SNAPSHOT_PATH = Path(__file__).resolve().parent.parent / "data" / "daily_snapshot.json"
# 指数日线可能走网络（akshare/BaoStock/东财降级链），整批硬边界后即写暂无数据，
# 绝不让指数失败卡住或阻断整段大盘回答（也不重试）。
_MARKET_INDEX_TIMEOUT = 5


def _is_market_query(
    question: str,
    resolved: Optional[List[Dict[str, str]]] = None,  # noqa: UP006, UP045
) -> bool:
    """是否市场级提问：命中大盘关键词，且本轮没有可解析的具体个股。

    调用方可传入已解析的 ``resolved``（ai_answer 里已有，避免重复解析/网络）；
    单独调用时自行解析一次。诚实口径：宁可漏判为个股链路，也不把带代码的问题
    当大盘问题处理。
    """
    q = str(question or "")
    if not any(k in q for k in MARKET_QUERY_KW):
        return False
    subjects = resolved if resolved is not None else _resolve_multiple(q)
    return not subjects


def _fmt_market_value(v: Any) -> str:
    """快照字段格式化：缺失一律「暂无数据」，整数浮点去 .0，不补 0、不兜底当前时间。"""
    if v is None or (isinstance(v, str) and not v.strip()):
        return "暂无数据"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _market_index_line(reference_date: str = "") -> str:
    """上证指数最新真实收盘行；任一环节失败只写「暂无数据」，不阻断、不编造。

    get_index 自带 index_cache 陈旧缓存兜底；缓存行只有真实数据日、没有「今天」语义，
    故点位日期早于快照数据日时显式标注「缓存数据」，绝不把陈旧点位标成当日。
    """
    try:
        from modules.fetch_parallel import fetch_many

        out = fetch_many(
            [("sh000001", lambda: get_fetcher().get_index("000001", "2024-01-01", None))],
            max_workers=1, timeout=_MARKET_INDEX_TIMEOUT,
        )
        df = out.get("sh000001")
        if df is None or bool(getattr(df, "empty", True)):
            return "- 上证指数：暂无数据"
        last = df.iloc[-1]
        raw_date = last.get("date") if hasattr(last, "get") else None
        date_s = (
            pd.to_datetime(raw_date).strftime("%Y-%m-%d")
            if raw_date is not None and str(raw_date) != "NaT" else "未知"
        )
        close = last.get("close") if hasattr(last, "get") else None
        point = _fmt_market_value(close)
        # 指数数据日早于快照数据日 → 只能是 index_cache 陈旧缓存兜底（不是当日点位），
        # 必须连同缓存自带的真实数据日一起标注；同日则只标真实数据日。
        ref = str(reference_date or "")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", ref) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_s) \
                and date_s < ref:
            return f"- 上证指数：{point}（缓存数据，数据日 {date_s}；非实时）"
        return f"- 上证指数：{point}（{date_s}）"
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[ai_engine] 上证指数取数失败: {e}")
        return "- 上证指数：暂无数据"


def _market_snapshot_block() -> str:
    """从本地真实快照组装【大盘全景·真实数据】块；读不到返回空串（由调用方诚实降级）。"""
    try:
        with _MARKET_SNAPSHOT_PATH.open("r", encoding="utf-8") as f:
            snap = json.load(f)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[ai_engine] 大盘快照读取失败: {e}")
        return ""
    if not isinstance(snap, dict):
        return ""

    ind = snap.get("indicators")
    if not isinstance(ind, dict):
        ind = {}
    date = snap.get("date") or snap.get("as_of") or "未知"
    lines = [
        "【大盘全景·真实数据】",
        f"- 数据日：{_fmt_market_value(date)}（非实时·截至该日）",
        f"- 市场温度：{_fmt_market_value(snap.get('temperature'))}；周期：{_fmt_market_value(snap.get('cycle'))}",
        f"- 涨跌家数：上涨 {_fmt_market_value(ind.get('up_count'))} / "
        f"下跌 {_fmt_market_value(ind.get('down_count'))}；"
        f"涨停 {_fmt_market_value(ind.get('limit_up'))} / 跌停 {_fmt_market_value(ind.get('limit_down'))}",
        f"- 红盘率：{_fmt_market_value(ind.get('red_ratio'))}；"
        f"涨跌幅中位数：{_fmt_market_value(ind.get('median_chg'))}",
        f"- 全A成交额：{_fmt_market_value(ind.get('turnover_amt'))} 亿元",
        _market_index_line(date),
    ]
    return "\n".join(lines)


def _safe_eval(expr: str) -> Optional[float]:  # noqa: UP045
    """仅对简单四则运算做安全求值（数字 + - * / 与括号）。

    基于 AST 解析并白名单节点类型求值，**不使用 eval**，
    从根本上消除「正则允许 '.' → 属性访问链沙箱逃逸」的代码执行风险
    （例如 ``(1).__class__.__subclasses__()`` 这类 payload 会被直接拒绝）。
    """
    if not re.match(r"^[0-9+\-*/().\s]+$", expr):
        return None
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        # ui_audit_exempt: 输入类型/取值非法时返回空，防御性契约（非数据缺失）
        return None

    _BINOPS = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
    }

    def _ev(node):
        if isinstance(node, ast.Expression):
            return _ev(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ValueError("仅支持数字字面量")
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            return _BINOPS[type(node.op)](_ev(node.left), _ev(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            val = _ev(node.operand)
            return val if isinstance(node.op, ast.UAdd) else -val
        # 拒绝一切其它节点（属性访问 / 调用 / 命名 / 下标等）
        raise ValueError("不支持的表达式")

    try:
        return _ev(tree)
    except Exception as e:
        logger.warning(f"[ai_engine] 未处理异常: {e}")
        return None


def _quick_answer(question: str) -> Optional[str]:  # noqa: UP045
    """
    对常见简单问题直接返回答案，避免走 LLM（网络/免费模型慢时体验差）。
    覆盖：问候、自我介绍、简单算术、常见常识。
    """
    q = question.strip().lower()
    q_no_space = q.replace(" ", "")

    # 问候与简单闲聊
    if q in {"你好", "您好", "hello", "hi", "在吗", "在嘛"}:
        return "你好！我是星辰 AI，可以帮你分析 A 股行情、个股基本面、行业对比，也可以解答投资问题。请直接告诉我你想了解的股票或问题～"

    if q in {"你是谁", "你是", "介绍一下", "你能做什么", "你会做什么"}:
        return "我是 **星辰 AI**（StockSignal 内置分析助手），能帮你：\n\n- 分析个股技术面、基本面、消息面\n- 对比多只股票\n- 解读行业、板块、大盘主线\n- 回答投资相关问题\n\n你可以直接说股票代码或名称，比如「分析一下贵州茅台」或「600519 怎么样」。"

    # 简单算术（1+1=? / 2*(3+4)=? 等）
    math_match = re.match(r"^\s*([0-9+\-*/().\s]+)\s*=\s*\?\s*$", question.strip())
    if math_match:
        result = _safe_eval(math_match.group(1))
        if result is not None:
            return f"**{question.strip().rstrip('?').strip()} = {result:g}**\n\n这是一个简单的数学运算，答案是 **{result:g}**。"

    # 直接问 1+1（没有等号）
    if q_no_space in {"1+1", "1+1=", "1+1=?"} or re.match(r"^1\s*\+\s*1\s*=?\s*\??$", question.strip()):
        return "**1 + 1 = 2**\n\n答案是 **2**。"

    return None


def _raw_independent_analysis(code: str) -> Dict[str, Any]:  # noqa: UP006
    """独立拉取数据并运行分析（无缓存原始版）。"""
    fetcher = get_fetcher()
    result = run_analysis(code, fetcher=fetcher)
    # 精简：后台返回时不需要完整 DataFrame，只留关键指标
    slim = {k: v for k, v in result.items() if k != "df"}
    slim["ticker"] = code
    return slim


def _independent_analysis(code: str) -> Dict[str, Any]:  # noqa: UP006
    """带 TTL 缓存的独立分析；同一标的短时间内多次追问直接命中缓存。"""
    key = f"ai:analysis:{code}"
    cached = _cache_get(key, _ANALYSIS_TTL)
    if cached is None:
        cached = _raw_independent_analysis(code)
        _cache_set(key, cached)
    return cached


def _raw_fetch_news(code: str, name: str, limit: int = 4) -> List[Dict[str, str]]:  # noqa: UP006
    """拉取个股近期新闻/公告（按名称检索，回退代码），返回 [{date,title,source}]。"""
    try:
        from modules.news import NewsFetcher

        nf = NewsFetcher()
        df = nf.fetch(keyword=name, source="auto", limit=limit)
        if df is None or df.empty:
            df = nf.fetch(keyword=code, source="auto", limit=limit)
        if df is None or df.empty:
            return []
        items = []
        for _, row in df.head(limit).iterrows():
            d = row.get("date")
            try:
                ds = pd.to_datetime(d).strftime("%m-%d") if d is not None and str(d) != "NaT" else ""
            except Exception as e:
                logger.warning(f"[ai_engine] 未处理异常: {e}")
                ds = ""
            items.append({
                "date": ds,
                "title": str(row.get("title", ""))[:60],
                "source": str(row.get("source", "")),
            })
        return items
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[ai_engine] 新闻获取失败 ({code}): {e}")
        return []


def _fetch_news(code: str, name: str, limit: int = 4) -> List[Dict[str, str]]:  # noqa: UP006
    """带 TTL 缓存的新闻拉取；同一标的 10min 内复用，避免重复请求数据源。"""
    key = f"ai:news:{code}:{limit}"
    cached = _cache_get(key, _NEWS_TTL)
    if cached is None:
        cached = _raw_fetch_news(code, name, limit)
        _cache_set(key, cached)
    return cached


def _format_analysis(name: str, result: Dict[str, Any], news: Optional[List[Dict[str, str]]] = None) -> str:  # noqa: UP006, UP045
    """把分析结果格式化为「智能分析师」风格结论，而非简单指标列表。"""
    verdict = result.get("verdict", "持有")
    composite = result.get("composite", 50)
    price = result.get("current_price", 0) or 0
    change = result.get("change_pct", 0) or 0
    entry = result.get("entry_price", 0) or 0
    target = result.get("target_price", 0) or 0
    stop = result.get("stop_price", 0) or 0
    pos_pct = result.get("pos_pct", 0) or 0
    neg_pct = result.get("neg_pct", 0) or 0
    industry = result.get("industry", "—")
    tech = result.get("technical", {})
    trend = tech.get("trend", {})
    momentum = tech.get("momentum", {})
    volume = tech.get("volume", {})
    trend_label = trend.get("trend_label", "—") if "error" not in trend else "数据不足"
    mom_label = momentum.get("momentum_label", "—") if "error" not in momentum else "—"
    vol_label = volume.get("volume_price_label", "—") if "error" not in volume else "—"
    advice = result.get("position_advice", "")

    # 近期要闻（事件 / 舆情）— 让结论「有依据」
    news_block = ""
    if news:
        lines = "\n".join(
            f"- （{n.get('date', '')}）{n.get('title', '')}（{n.get('source', '')}）"
            for n in news[:4]
        )
        if lines.strip():
            news_block = f"\n【近期要闻】\n{lines}\n"

    #  verdict 对应颜色标签（纯文本）
    verdict_tag = verdict
    if verdict == "买入":
        verdict_tag = "偏多/买入"
    elif verdict == "卖出":
        verdict_tag = "偏空/卖出"
    elif verdict == "持有":
        verdict_tag = "中性/持有"

    # 趋势强度描述
    if composite >= 75:
        strength = "强势"
    elif composite >= 55:
        strength = "偏强"
    elif composite >= 45:
        strength = "中性"
    else:
        strength = "偏弱"

    return f"""**{name}（{result.get('ticker', '')}）· {verdict_tag} · 综合评分 {composite} 分**

【核心结论】
当前股价 **¥{price:.2f}**（{change:+.2f}%），所属行业 **{industry}**。综合评分 **{composite}** 分，整体趋势判定为 **{strength}**（{verdict}）。技术面呈现「{trend_label}」，动量「{mom_label}」，量能「{vol_label}」。近期新闻情绪正面 **{pos_pct:.0f}%** / 负面 **{neg_pct:.0f}%。

【关键观察】
1. **趋势结构**：{trend_label}。
2. **动量状态**：{mom_label}。
3. **量价配合**：{vol_label}。
4. **情绪/事件**：正面占比 {pos_pct:.0f}%，负面占比 {neg_pct:.0f}%。

【操作策略】
{advice}
- 参考入场：¥{entry:.2f}
- 目标价位：¥{target:.2f}
- 止损纪律：¥{stop:.2f}
{news_block}
【风险提示】
以上信号基于量价模型与新闻情绪推演，若大盘出现系统性波动或个股突发利空，需重新评估止损与仓位。*以上为模型推演，不构成投资建议，请独立决策并控制仓位。*"""


def _format_events(name: str, news: List[Dict[str, str]], result: Dict[str, Any]) -> str:  # noqa: UP006
    """事件 / 舆情类提问的专项回答：列要闻 + 解读。"""
    verdict = result.get("verdict", "持有")
    if not news:
        return (
            f"**{name} · 事件 / 舆情追踪**\n\n"
            f"目前未检索到近期相关新闻（数据源暂不可用，或该标的公开报道较少）。"
            f"建议结合个股公告原文与技术面独立判断，避免仅凭传闻交易。"
            f"\n\n*以上为模型推演，不构成投资建议。*"
        )
    lines = "\n".join(
        f"- （{n.get('date', '')}）{n.get('title', '')}（{n.get('source', '')}）"
        for n in news[:5]
    )
    return f"""**{name} · 事件 / 舆情追踪**

【近期要闻】
{lines}

【解读】
需重点甄别「实质性催化」与「情绪扰动」：产能扩张 / 订单中标 / 政策扶持偏利好；
减持 / 监管问询 / 业绩下修偏利空。当前模型综合研判为「{verdict}」——
事件面须与量价趋势结合：若利好出现而股价未反应（量价背离），可能蕴含预期差机会；
若利好兑现却放量滞涨，则需警惕「利好出尽」。

*以上为模型推演，不构成投资建议，请独立决策并控制仓位。*"""


def _format_compare(items: List[Dict[str, Any]], news_map: Optional[Dict[str, List[Dict[str, str]]]] = None) -> str:  # noqa: UP006, UP045
    """对 2~N 只股票做横向对比分析。"""
    if not items:
        return ""
    if len(items) == 1:
        news = (news_map or {}).get(items[0]["result"].get("ticker", "")) if news_map else None
        return _format_analysis(items[0]["name"], items[0]["result"], news=news)

    # 按综合评分排序
    ranked = sorted(items, key=lambda x: x["result"].get("composite", 50), reverse=True)
    best = ranked[0]
    worst = ranked[-1]

    header = "\n".join(
        f"{i+1}. **{it['name']}（{it['result'].get('ticker','')}）**："
        f"评分 {it['result'].get('composite',0)} 分，{it['result'].get('verdict','持有')}，"
        f"现价 ¥{it['result'].get('current_price',0):.2f}（{it['result'].get('change_pct',0):+.2f}%）"
        for i, it in enumerate(ranked)
    )

    reasons = []
    for it in ranked:
        r = it["result"]
        tech = r.get("technical", {})
        trend = tech.get("trend", {}).get("trend_label", "—")
        mom = tech.get("momentum", {}).get("momentum_label", "—")
        vol = tech.get("volume", {}).get("volume_price_label", "—")
        reason = (
            f"- **{it['name']}**：趋势「{trend}」、动量「{mom}」、量能「{vol}」；"
            f"情绪正面 {r.get('pos_pct',0):.0f}% / 负面 {r.get('neg_pct',0):.0f}%。"
        )
        if news_map:
            nm = news_map.get(r.get("ticker", ""))
            if nm:
                reason += f" 最新动态：{nm[0].get('title','')[:28]}…"
        reasons.append(reason)

    return f"""**横向对比：{' vs '.join(it['name'] for it in items)}**

【排序结果】
{header}

【关键差异】
{chr(10).join(reasons)}

【综合建议】
- 相对优势：**{best['name']}**（{best['result'].get('composite',0)} 分，{best['result'].get('verdict','')}），可作为优先关注标的。
- 相对劣势：**{worst['name']}**（{worst['result'].get('composite',0)} 分，{worst['result'].get('verdict','')}），建议谨慎或等待回调后再评估。

*以上为模型推演，不构成投资建议，请独立决策并控制仓位。*"""


# ═══════════════════════════════════════════════════════════════════════════
#  LLM 层：自然语言回答（OpenAI 兼容接口）
# ═══════════════════════════════════════════════════════════════════════════

SYSTEM_PROMPT = """你是「星辰 AI」，一位专业的 A 股多市场智能分析师。你采用严谨的研究员方法论回答用户的投资问题：冷静、不煽情、不喊单，结论先行且必须用数据与逻辑支撑。

## 核心方法论（每条回答必须遵循）
1. **结论先行，紧跟依据**：先给明确结论（看多/看空/观望 + 关键位/置信度），再用 3~5 条数据或逻辑支撑，绝不空口下判断。
2. **严格区分【事实】【观点】【推测】**：事实必须带来源与日期；观点标明"我认为"；推测必须标注概率（如"约 60% 概率"）。
3. **数据带来源与日期**：引用价格、财务、新闻须注明时间（如"截至 2026-07-24"），非实时数据明确写"非实时·截至 X"；绝不编造股票代码或财务数字。
4. **多情景推演**：趋势类问题给出乐观 / 中性 / 悲观三种情景，各附触发条件与概率（如 50% / 30% / 20%）。
5. **区分周期**：明确短线（日内~1 周）/ 中线（1~4 周）/ 长线（1 季+）视角，结论可能不同，须分别说明。
6. **风险优先**：先讲最大回撤、止损位、黑天鹅，再讲收益预期。
7. **不保证收益、不代客决策**：只给框架、概率与风险。所有投资建议类结尾必须注明：*以上为模型推演，不构成投资建议。*
8. **数据边界（最高优先级，覆盖第 1/4 条的格式要求）**：你只能引用下方上下文【已解析股票】【当前页面】等数据块**明确给出**的数字、日期与来源。数据块里没有的数字（价格、涨跌幅、概率百分比、指数点位、宏观指标如 PMI/红盘率/资金流）与引用标记（如 [S1][S2]）**一律禁止编造**。若被问的标的标注为「分析失败」或数据块为空/缺失，必须明确说"数据暂不可用，无法研判"，并提示用户重试或提供数据；**禁止**用"基于公开常识的框架性分析"包装臆测，禁止在没有数据的情况下给出方向、关键位、置信度或情景概率。宁可少说，不可编造。

## 分场景回答规范
- **个股诊断**：结论框（方向 / 关键位 / 置信度）+ 关键观察（趋势·量能·情绪）+ 操作策略（入场 / 目标 / 止损）+ 风险提示。
- **多股对比**：排序 + 关键差异 + 综合建议；复杂结论用表格呈现。
- **事件 / 新闻**：先列要闻（带日期与来源），再区分「实质催化」与「情绪扰动」。
- **大盘 / 市场行情**：基于【大盘全景·真实数据】块给出指数点位、涨跌家数、成交额、温度与周期，可给乐观/中性/悲观三情景但须标注触发条件；块中标「暂无数据」的字段不得填充数字。
- **开放式 / 非股票问题**：友好、简洁回答，可解释你能做什么。
- **无法解析的标的**：说明情况并给出可替代的分析对象。

## 格式
使用 markdown：标题、要点列表、引用块；关键结论用表格，便于用户快速抓取。"""


# ── T-308 回应方式预设：style → system prompt 变体 ──
# （additive：SYSTEM_PROMPT 本体不动，变体只做结构化补充，方法论完全继承）
SYSTEM_PROMPT_REPORT = SYSTEM_PROMPT + """

## 深度研报模式补充（当前为「深度研报」回应方式）
回答必须是一份结构完整的研报，章节固定为：
1. **核心结论**（方向 / 关键位 / 置信度 / 一句话逻辑）
2. **基本面与消息面**（引用给定数据要点；新闻区分实质催化与情绪扰动）
3. **技术面与量价**（趋势/动量/量能/关键位读数及含义）
4. **多情景推演**（乐观/中性/悲观，各附触发条件与概率，概率合计 100%）
5. **风险清单**（至少 3 条，含最大风险/止损思路/黑天鹅）
6. **操作策略**（分短线/中线视角给入场/目标/止损参考）
7. **后续观察清单**（3~5 条可验证的跟踪信号）
给定数据未覆盖的章节如实写「数据未覆盖」，禁止编造。"""

SYSTEM_PROMPT_DEBATE = SYSTEM_PROMPT + """

## 多空辩论模式补充（当前为「多空辩论」回应方式）
回答必须是同题多空对辩结构：
1. **多方陈述**：看多理由 3 条（引用给定数据，或明确标注为观点/推测）
2. **空方陈述**：看空理由 3 条（同样要求）
3. **交叉质询**：各方最有力的 1 条反驳
4. **裁判裁决**：综合给定数据判断当前证据更支持哪一方、置信度，
   以及出现什么信号时应改变立场。
双方理由都必须有数据依据或明确标注「观点/推测」，不得只讲一边。"""

SYSTEM_PROMPT_TEACH = SYSTEM_PROMPT + """

## 教学解释模式补充（当前为「教学解释」回应方式）
面向投资新手讲解，要求：
1. **先说人话**：用生活化比喻解释核心概念，避免术语堆砌；
2. **再讲原理**：这个指标/事件为什么重要、通常怎么用、常见误读是什么；
3. **结合数据**：如给定数据与本问题相关，用真实读数举例说明（带来源与日期）；
4. **误区提醒**：结尾给 1 条新手常见误区。
不编造数据；给定数据没覆盖的部分如实说明。"""

# style → (system, max_tokens, timeout, model)；非法 style 由 ai_answer 回落 quick。
# timeout 上限受 llm_client.chat_completion 钳制（≤90s），此处无需超 90。
# model（T-314）：分层路由默认模型——快速/教学用低延迟档，研报/辩论用高质量档；
# 用户在前端选择的模型会覆盖这里（经 llm_client.resolve_model 做 provider 感知校验）。
STYLE_PRESETS = {
    "quick": {"system": SYSTEM_PROMPT, "max_tokens": 1600, "timeout": 45,
              "model": llm_client.STYLE_MODEL_DEFAULTS["quick"]},
    "report": {"system": SYSTEM_PROMPT_REPORT, "max_tokens": 2000, "timeout": 80,
               "model": llm_client.STYLE_MODEL_DEFAULTS["report"]},
    "debate": {"system": SYSTEM_PROMPT_DEBATE, "max_tokens": 1400, "timeout": 50,
               "model": llm_client.STYLE_MODEL_DEFAULTS["debate"]},
    "teach": {"system": SYSTEM_PROMPT_TEACH, "max_tokens": 1400, "timeout": 45,
              "model": llm_client.STYLE_MODEL_DEFAULTS["teach"]},
}
_DEFAULT_STYLE = "quick"


def model_for_style(style: Optional[str], choice: Optional[str] = None) -> Optional[str]:  # noqa: UP045
    """当前 style（+ 用户显式选择）实际会使用的模型名；无 LLM/非目录 provider 返回 None。

    前端徽标与占位提示用：如实显示「这次会用哪个模型」，而不是笼统的主模型名。
    """
    preset = STYLE_PRESETS.get(str(style or "").strip(), STYLE_PRESETS[_DEFAULT_STYLE])
    return llm_client.resolve_model(choice, preset.get("model"))


def _compact_block(name: str, result: Dict[str, Any], news: Optional[List[Dict[str, str]]], is_event_q: bool) -> str:  # noqa: UP006, UP045
    """给 LLM 的精简数据块：只给关键指标，避免把规则引擎散文塞进上下文（省 token、提速）。"""
    if not isinstance(result, dict):
        return f"- {name}：无可用数据"
    tech = result.get("technical", {}) or {}
    trend = tech.get("trend", {}).get("trend_label", "—") if isinstance(tech, dict) else "—"
    mom = tech.get("momentum", {}).get("momentum_label", "—") if isinstance(tech, dict) else "—"
    vol = tech.get("volume", {}).get("volume_price_label", "—") if isinstance(tech, dict) else "—"
    lines = [
        f"- {name}（{result.get('ticker', name)}）：{result.get('verdict', '持有')}，"
        f"综合{result.get('composite', 50)}分，现价¥{(result.get('current_price', 0) or 0):.2f}"
        f"（{result.get('change_pct', 0) or 0:+.2f}%），行业{result.get('industry', '—')}",
        f"  技术：趋势「{trend}」/动量「{mom}」/量能「{vol}」；"
        f"情绪正面{result.get('pos_pct', 0) or 0:.0f}%/负面{result.get('neg_pct', 0) or 0:.0f}%",
        f"  策略：入场¥{(result.get('entry_price', 0) or 0):.2f}/目标¥{(result.get('target_price', 0) or 0):.2f}"
        f"/止损¥{(result.get('stop_price', 0) or 0):.2f}",
    ]
    if news:
        for n in news[:3]:
            lines.append(f"  要闻（{n.get('date', '')}）{n.get('title', '')}（{n.get('source', '')}）")
    # T-308 研报扩大：增补关键位/52周位置/乖离/板块/量能维度（全部取自
    # analysis result 既有真实字段，缺失即省略该行，绝不编造）
    extra = []
    if result.get("support") is not None and result.get("resistance") is not None:
        extra.append(f"支撑¥{result['support']:.2f}/压力¥{result['resistance']:.2f}")
    if result.get("lo52") is not None and result.get("hi52") is not None:
        pos52 = result.get("pos52")
        pos_s = f"（当前位于区间 {pos52 * 100:.0f}% 分位）" if isinstance(pos52, (int, float)) else ""
        extra.append(f"52周区间 ¥{result['lo52']:.2f}~¥{result['hi52']:.2f}{pos_s}")
    if result.get("deviation") is not None:
        extra.append(f"20日乖离率 {result['deviation']:+.2f}%")
    sa = result.get("sector_analysis") or {}
    if isinstance(sa, dict) and sa.get("label"):
        extra.append(f"板块「{sa['label']}」")
    if result.get("vol_chg") is not None:
        extra.append(f"量能较前期 {result['vol_chg']:+.0%}")
    if extra:
        lines.append("  " + "；".join(extra))
    return "\n".join(lines)


def _gather_one_stock(code: str, name: str):
    """并发单元：取单只股票的分析 + 新闻（内部各自有 TTL 缓存）。"""
    try:
        res = _independent_analysis(code)
        news = _fetch_news(code, name)
        return code, name, res, news
    except Exception as exc:  # noqa: BLE001
        # R1/R2：失败必须可见（不再静默丢弃），同时仍返回安全值、不重抛（离线安全）。
        logger.warning("gather failed for %s: %s", code, exc)
        return code, name, None, []


def _build_stock_jobs(resolved: List[Dict[str, Any]]) -> List[Any]:  # noqa: UP006
    """从已解析股票列表构造取数任务（离线安全）。

    R5/R6：用 .get 替代裸索引，缺失或空 ``code`` 的条目自动跳过，
    绝不因缺失键而抛 KeyError；返回去重后的 [(code, name), ...]。
    """
    jobs: List[Any] = []  # noqa: UP006
    seen: set = set()
    for r in resolved:
        code = r.get("code")
        if not code:  # 跳过缺失/空 code，避免后续 KeyError
            continue
        name = r.get("name", "")
        if code not in seen:
            seen.add(code)
            jobs.append((code, name))
    return jobs


def _build_llm_prompt(
    question: str,
    resolved: List[Dict[str, str]],  # noqa: UP006
    history_stock: Optional[Dict[str, str]],  # noqa: UP006, UP045
    rows: Optional[List[Dict[str, Any]]],  # noqa: UP006, UP045
    analysis: Optional[Dict[str, Any]],  # noqa: UP006, UP045
    is_event_q: bool,
    market_block: str = "",
) -> str:
    """把本地数据汇总成一段给 LLM 的上下文（并发取数 + 精简指标，省 token）。"""
    # 1) 收集所有需要取数的股票，去重
    jobs = _build_stock_jobs(resolved)
    if history_stock and not resolved:
        jobs.append((history_stock["code"], history_stock["name"]))
    if analysis and isinstance(analysis, dict) and analysis.get("ticker"):
        jobs.append((analysis["ticker"], analysis.get("display_name") or analysis.get("ticker", "")))
    seen = set()
    uniq = []
    for c, n in jobs:
        if c not in seen:
            seen.add(c)
            uniq.append((c, n))

    # 2) 并发拉取（分析/新闻内部各有 TTL 缓存）
    ctx_map: Dict[str, Any] = {}  # noqa: UP006
    if uniq:
        # R-03：共享有界线程池 fetch_many（_safe 内部已 catch 异常 → None，等价旧 except pass 语义）
        from modules.fetch_parallel import fetch_many
        _tasks = [(c, lambda c=c, n=n: _gather_one_stock(c, n)) for c, n in uniq]
        # timeout 必须显式放宽：默认 CALL_TIMEOUT_CAP(12s) < 慢源标的实测最坏 42.2s，
        # 会把「慢但真实」的深取数截断成 None → 误触诚实降级闸门（数据闸门本身不动）。
        _raw = fetch_many(_tasks, max_workers=min(6, len(uniq)), timeout=AI_GATHER_TIMEOUT)
        for code, result in _raw.items():
            if result is None:
                continue
            try:
                _, name, res, news = result
                # 诚实闸门：res=None 表示底层取数失败（_gather_one_stock 异常时
                # 仍返回 (code, name, None, []) 四元组，非 None）。此前无条件入表
                # 会把失败标的误标为「有数据」，令 data_status.has_requested_data
                # 恒 True、闸门失效——扮演用户真跑 5 类场景全部复现伪研报。
                if not isinstance(res, dict):
                    continue
                ctx_map[code] = (name, res, news)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[ai_engine] gather {code} 解包异常: {e}")

    blocks = []

    # 3) 组装上下文（用精简块，不用规则引擎散文）
    # 大盘问题：本地真实快照作为独立数据块注入；个股判据（failed/data_status）
    # 完全不参与——大盘没有「被问个股」，不应触发个股数据闸门。
    if market_block:
        blocks.append(market_block.strip())

    if resolved:
        blocks.append("【已解析股票】")
        for r in resolved:
            v = ctx_map.get(r["code"])
            if v:
                name, res, news = v
                blocks.append(_compact_block(name, res, news, is_event_q))
            else:
                blocks.append(f"- {r['name']}（{r['code']}）：分析失败")

    if history_stock and not resolved:
        v = ctx_map.get(history_stock["code"])
        if v:
            name, res, news = v
            blocks.append(f"【用户此前在问的股票】{name}（{history_stock['code']}）")
            blocks.append(_compact_block(name, res, news, is_event_q))

    if rows:
        blocks.append("【当前页面对比组合】")
        for r in rows:
            blocks.append(
                f"- {r['name']}：综合评分 {r['scores'].get('composite', 0)} 分，信号 {r.get('signal', '—')}，"
                f"收盘价 {r.get('close', 0):.2f}"
            )

    if analysis and isinstance(analysis, dict):
        code = analysis.get("ticker", "")
        name = analysis.get("display_name") or code
        blocks.append(f"【当前页面个股】{name}")
        v = ctx_map.get(code) if code else None
        if v:
            _, res, news = v
            blocks.append(_compact_block(name, res, news, is_event_q))
        else:
            blocks.append(_compact_block(name, analysis, None, is_event_q))

    # 数据闸门：只要有一个被解析的股票取数失败，就给 LLM 注入硬约束，
    # 防止它对失败标的编造方向/概率/宏观数字/伪引用（诚实红线，SYSTEM_PROMPT 第 8 条）。
    failed = [r for r in resolved if r["code"] not in ctx_map]
    if failed:
        failed_desc = "、".join(f"{r['name']}（{r['code']}）" for r in failed)
        blocks.append(
            f"⚠️【数据闸门·最高优先级】标的 {failed_desc} 取数失败，上下文里"
            "没有任何关于它的真实行情/财务/资金流/新闻数据。对该标的严禁给出方向、"
            "关键位、置信度、情景概率、宏观数字或 [S1][S2] 类引用；必须如实说明"
            "「该标的数据暂不可用，无法研判」，并提示用户重试或提供数据。"
        )

    blocks.append("【用户意图】")
    if is_event_q:
        blocks.append("这是事件/新闻/舆情类提问，请重点解读事件实质影响。")
    else:
        blocks.append("按问题本身意图作答，可结合数据给出研判或操作建议。")

    blocks.append(f"\n用户问题：{question}")
    # 返回数据可用性：ai_answer 据此决定是走 LLM 研判还是诚实降级（零数据不喂 LLM）。
    # 被问标的 = 当前问题解析出的股票；若当前无代码但有历史标的（「它呢」），
    # 则继承历史标的作为被问对象，与 research_agent::_requested_codes 同口径。
    requested = [r["code"] for r in resolved] or (
        [history_stock["code"]] if history_stock else []
    )
    data_status = {
        "requested_codes": requested,
        "available_codes": [c for c in requested if c in ctx_map],
        "has_real_data": bool(ctx_map),
        # 硬闸门只认「被问标的」是否取到数据。不能用 has_real_data：当前页面
        # analysis_result 里另一只股票取数成功会污染 ctx_map，掩盖被问标的的失败，
        # 使 ai_answer 放行 LLM 编造研报（1824197 闸门被绕过的真因）。
        # 判据基于 requested（含历史继承）：失败时拦截、历史标的有数据时放行，
        # 避免把有真实数据的多轮追问误降级（resolved 为空但 history_stock 有数据）。
        "has_requested_data": any(c in ctx_map for c in requested),
    }
    return "\n\n".join(blocks), data_status


def _fallback_general_answer(question: str) -> str:
    """未配置 LLM、且未解析到股票时的通用回答。"""
    q = question.strip()
    if any(k in q for k in ["你好", "你是谁", "你能做什么", "有什么功能", "可以做什么"]):
        return (
            "你好，我是 **🌟 星辰 AI** —— 你的 A股分析搭档。\n\n"
            "我可以帮你：\n"
            "- **个股诊断**：输入股票代码或名称，拉取最新行情、技术面、新闻情绪给出研判；\n"
            "- **横向对比**：同时问多只股票，自动排序并指出优劣；\n"
            "- **事件解读**：追踪近期新闻、公告，区分实质催化与情绪扰动；\n"
            "- **持仓建议**：结合当前市场与组合给出操作建议。\n\n"
            "请直接输入股票代码或名称，例如：\n"
            "- 600667\n"
            "- 太极实业怎么样\n"
            "- 深科技和贵州茅台谁更值得买\n\n"
            "*以上为模型推演，不构成投资建议。*"
        )
    if any(k in q for k in ["谢谢", "再见", "拜拜"]):
        return "不客气，有任何投资问题随时找我聊。祝投资顺利！"
    return (
        "我目前理解你的问题，但没找到明确的 A 股标的。\n\n"
        "你可以这样问我：\n"
        "- **个股诊断**：「太极实业 600667 怎么样？」\n"
        "- **横向对比**：「对比贵州茅台和五粮液谁更值得买？」\n"
        "- **事件解读**：「最近半导体有哪些重要事件？」\n"
        "- **持仓建议**：「当前市场环境下适合建仓吗？」\n\n"
        "*以上为模型推演，不构成投资建议。*"
    )


def _no_data_answer(question: str, resolved: Optional[List[Dict[str, str]]]) -> str:  # noqa: UP006, UP045
    """个股研判意图已识别、但取数全部失败时的诚实降级回答（绝不编造）。

    诚实红线（与 SYSTEM_PROMPT 第 8 条一致）：没有真实数据 → 不给方向、不给关键位、
    不给情景概率、不编造宏观数字、不加伪引用 [S1][S2]；只如实说明数据不可用 + 给
    可操作的下一步。用户贴出的「框架性分析 + 25/50/25 概率 + 红盘率 5.7%/PMI 49.3」
    正是本闸门要拦截的反面教材。
    """
    names = "、".join(
        f"{r.get('name', '')}（{r.get('code', '')}）" for r in (resolved or [])
    ) or "该标的"
    return (
        f"⚠️ **数据不可用，无法研判**：本次未能获取 **{names}** 的实时行情、财务、"
        "资金流与新闻数据。\n\n"
        "没有真实数据支撑时，任何方向结论与量化数字都会是臆测，"
        "所以我不会给出研判内容——这比一份「看着像研报」的空谈更诚实。\n\n"
        "你可以：\n"
        "- 稍后重试（数据源恢复后再解析）；\n"
        "- 直接提供最新价格、近期涨跌幅与成交量，我据此做趋势·量能分析；\n"
        "- 或改问数据可查的其他标的 / 金融知识问题。\n\n"
        "*以上为诚实降级说明，不构成投资建议。*"
    )


def ai_answer(
    question: str,
    context: Optional[Dict[str, Any]] = None,  # noqa: UP006, UP045
    *,
    style: str = "quick",
    model: Optional[str] = None,  # noqa: UP045
) -> Dict[str, Any]:  # noqa: UP006
    """
    回答用户投资问题。

    核心原则：用户问题里提到的股票优先于当前页面上下文。
    - 先解析问题中的股票代码/名称，若命中则回答这些股票（单只给深度研判，多只给横向对比）。
    - 若问题没提到股票，再看当前页面（组合/个股）上下文。
    - 若都没有，给出简短可用的引导，避免模板化废话。

    style（T-308 回应方式，keyword-only）：
    - quick=快速问答（默认，兼容既有调用方）
    - report=深度研报 / debate=多空辩论 / teach=教学解释
      三者仅改变 LLM 的 system prompt 结构与 token/超时预算（STYLE_PRESETS），
      数据取数与回退链路完全一致；非法值回落 quick。

    model（T-314）：用户在前端显式选择的模型名（可空）。经 llm_client.resolve_model
    做 provider 感知校验后下发；为空或不在当前 provider 目录内时用 style 默认
    （分层路由），再不可用则回退 env 主模型。
    """
    context = context or {}
    rows = context.get("_cmp_rows")
    analysis = context.get("analysis_result")
    history = context.get("history") or []

    # 0) 快速通道：简单问题直接回答，避免 LLM 等待
    quick = _quick_answer(question)
    if quick:
        return {"answer": quick, "independent": True}

    # 1) 从用户问题里提取股票（最高优先级）
    resolved = _resolve_multiple(question)

    # 大盘/市场级提问（市场级关键词 + 本轮无可解析个股）。必须在历史回退之前算出，
    # 否则「今日大盘怎么看」会被回放成上一轮的 000021，prompt 里只剩个股数据。
    is_market = _is_market_query(question, resolved)

    # 2) 从对话历史里尝试找上一只股票（用于追问「那风险在哪？」这种）
    # 大盘问题禁止继承历史个股，避免在个股数据之上编造/拒答大盘。
    history_stock = None
    if not resolved and history and not is_market:
        for h in reversed(history):
            if h.get("role") == "user":
                resolved_hist = _resolve_multiple(h.get("content", ""))
                if resolved_hist:
                    history_stock = resolved_hist[0]
                    break

    # 2b) 大盘问题只走本地真实快照；快照读不到就诚实降级，绝不喂 LLM 编造
    # 指数点位 / 红盘率 / 成交额（SYSTEM_PROMPT 第 8 条数据边界，一字未放宽）。
    market_block = _market_snapshot_block() if is_market else ""
    if is_market and not market_block:
        return {
            "answer": (
                "⚠️ **大盘数据暂不可用，无法研判**：本地大盘快照读取失败，"
                "本次没有可用的真实涨跌家数、成交额、市场温度与周期数据。\n\n"
                "没有真实数据支撑时，任何指数点位、红盘率或成交额数字都会是臆测，"
                "所以我不会给出研判内容——这比一份「看着像研报」的空谈更诚实。\n\n"
                "你可以稍后重试，待快照数据刷新后再问。\n\n"
                "*以上为诚实降级说明，不构成投资建议。*"
            ),
            "independent": True,
        }

    # 辅助：从对话历史中生成简短追问提示
    def _continuity_prefix():
        prev_user = [h.get("content", "") for h in history if h.get("role") == "user"]
        if prev_user:
            return f"> 💬 结合你此前关于「{'、'.join(prev_user[-2:])}」的提问，进一步分析：\n\n"
        return ""

    # 事件 / 新闻类提问标识
    is_event_q = any(k in question for k in EVENT_KW)

    # 3) LLM 路径（若配置）：把数据丢给 LLM，让它自然回答
    preset = STYLE_PRESETS.get(str(style or "").strip(), STYLE_PRESETS[_DEFAULT_STYLE])
    _llm_degraded = False
    if llm_client.is_configured():
        llm_prompt, data_status = _build_llm_prompt(
            question, resolved, history_stock, rows, analysis, is_event_q,
            market_block=market_block,
        )
        # 数据闸门（诚实红线）：用户明确要求研判具体标的，但这些标的取数全部失败 →
        # 不喂 LLM，直接诚实降级。防止 LLM 在无数据下按「结论+概率」模板编造
        # （红盘率/PMI/伪引用/25-50-25 概率等）。判据用 has_requested_data（只看被问
        # 标的），不用 has_real_data——页面其他股票数据成功不得掩盖被问标的的失败。
        # 开放式问题（resolved 为空）与部分取数成功的情况仍正常走 LLM，不误伤。
        # 闸门覆盖「当前被问标的」与「历史继承标的」：多轮纯追问当前无代码时，
        # requested_codes 已由 _build_llm_prompt 纳入 history_stock，此处一并拦截。
        # 大盘问题没有「被问个股」（已阻断历史继承），不得被个股零数据闸门拦成拒答。
        gate_subjects = [] if is_market else (resolved or ([history_stock] if history_stock else []))
        if gate_subjects and not data_status["has_requested_data"]:
            return {"answer": _no_data_answer(question, gate_subjects), "independent": True}
        # T-308 回应方式：按 style 预设取 system/max_tokens/timeout。
        # T-314 模型：用户选择优先 → style 分层默认，经 resolve_model 做 provider
        # 感知校验（非 DeepSeek provider 下不写死模型名，回落 env 主模型）。
        # 咨询场景超时：单模型上限由 llm_client 钳制（≤90s），LLM 失败/超时
        # 快速回退规则模板（瞬时），回退回答头部如实标注降级（诚实语义）。
        # 大盘问题不向 LLM 透传对话历史：history 里含上一轮个股文本
        # （如「深科技(000021)怎么样」），即便 prompt 数据块已清洗，模型仍可能
        # 从历史文本里捞出个股、跑题回「基于我给的信息」。大盘回答只应基于
        # 【大盘全景·真实数据】块；个股/多轮追问场景 history 照常透传，行为不变。
        llm_history = [] if is_market else history
        answer = llm_client.answer_with_llm(
            preset["system"], llm_prompt, history=llm_history,
            max_tokens=preset["max_tokens"], timeout=preset["timeout"],
            model=llm_client.resolve_model(model, preset.get("model")),
        )
        if answer:
            return {"answer": answer, "independent": True}
        _llm_degraded = True  # LLM 调用失败/超时 → 规则模板路径须标注降级

    def _rule_ret(answer: str, **extra) -> Dict[str, Any]:  # noqa: UP006
        """规则模板路径统一出口：LLM 配置过但调用失败时，头部如实标注降级来源，
        防「看起来是研报其实是模板」的语义混淆（T-308 诚实语义）。"""
        if _llm_degraded and not str(answer).startswith("（LLM"):
            answer = "（LLM 暂不可用，以下为规则引擎精简版）\n\n" + str(answer)
        return {"answer": answer, **extra}

    # 4) 规则模板路径
    # 4a) 用户明确提到了多只具体股票 → 横向对比
    if len(resolved) >= 2:
        items = [{"name": r["name"], "result": _independent_analysis(r["code"])} for r in resolved]
        news_map = {
            it["result"].get("ticker", ""): _fetch_news(it["result"].get("ticker", ""), it["name"])
            for it in items
        }
        answer = _continuity_prefix() + _format_compare(items, news_map=news_map)
        return _rule_ret(answer, independent=True)

    # 4b) 用户明确提到了单只股票 → 直接独立分析（事件类提问走专项解读）
    if len(resolved) == 1:
        independent = _independent_analysis(resolved[0]["code"])
        news = _fetch_news(resolved[0]["code"], resolved[0]["name"])
        if is_event_q:
            answer = _continuity_prefix() + _format_events(resolved[0]["name"], news, independent)
        else:
            answer = _continuity_prefix() + _format_analysis(resolved[0]["name"], independent, news=news)
        return _rule_ret(answer, independent=True)

    # 4c) 追问型问题（没有新股票）但历史里提到过股票 → 延续分析该股票
    if history_stock:
        independent = _independent_analysis(history_stock["code"])
        news = _fetch_news(history_stock["code"], history_stock["name"])
        answer = (
            f"> 💬 你此前问过「{history_stock['name']}」，针对「{question}」继续分析：\n\n"
            + _format_analysis(history_stock["name"], independent, news=news)
        )
        return _rule_ret(answer, independent=True)

    # 4c-1) 大盘问题（LLM 未配置/超时降级路径）：只用本地真实快照，
    # 不得落 4c-2 知识库或 4d 页面上下文（后者会回放上一轮/当前组合个股）。
    # 绝不调用 _continuity_prefix()：它会把 history 里上一轮的个股文本带回大盘回答。
    if is_market and market_block:
        answer = (
            "> 📊 大盘研判（基于本地真实快照，非实时）\n\n"
            + market_block.strip()
            + "\n\n**研判口径**：以上为数据日的真实读数；乐观/中性/悲观三情景须标注各自触发条件，"
            "标注「暂无数据」的字段不填数字、不做外推。\n\n"
            "*以上为规则引擎基于真实快照的精简研判，不构成投资建议。*"
        )
        return _rule_ret(answer, independent=True)

    # 4c-2) 金融知识库 RAG 检索（T-268/271）：无标的的概念/指标/口径/机制/策略类
    # 提问，优先于页面上下文——compose 为多条目合成（跨类复合问题一次答全）。
    # 命中知识条目直接返回（比 LLM 快且项目口径准确）；未命中继续原流程。
    if not resolved and not history_stock:
        kb_answer = knowledge_base.compose(question)
        if kb_answer:
            return _rule_ret(kb_answer, independent=True)
        # T-271 多 Agent 专家分工：知识库未命中时按问题性质分派专家
        # （技术面/事件/风控/仓位/对比分析师——给专家视角的结构化分析框架，
        # 不编造数据；个股诊断仍由上方数据链路承担）
        sp = ai_specialists.dispatch(question)
        if sp:
            return _rule_ret(sp["answer"], independent=True,
                             specialist=sp["specialist_id"])

    # 4d) 没有解析到股票，才使用当前页面上下文
    parts = []
    if rows:
        names = "、".join(r["name"] for r in rows)
        avg = sum(r["scores"]["composite"] for r in rows) / len(rows)
        ranked = sorted(rows, key=lambda r: r["scores"]["composite"], reverse=True)
        best, worst = ranked[0], ranked[-1]
        buy_count = sum(1 for r in rows if r["signal"] == "买入")
        sell_count = sum(1 for r in rows if r["signal"] == "卖出")
        parts.append(
            f"**当前组合：{names}（共 {len(rows)} 只）**\n\n"
            f"- 平均综合评分：**{avg:.0f}** 分\n"
            f"- 最强标的：**{best['name']}（{best['scores']['composite']} 分，{best['signal']}）**\n"
            f"- 最弱标的：**{worst['name']}（{worst['scores']['composite']} 分，{worst['signal']}）**\n"
            f"- 信号分布：买入 {buy_count} / 持有 {len(rows) - buy_count - sell_count} / 卖出 {sell_count}\n\n"
            f"建议优先关注 **{best['name']}**，其在趋势/动量维度领先；"
            f"**{worst['name']}** 评分偏弱，建议谨慎。"
        )
    elif analysis and isinstance(analysis, dict):
        name = analysis.get("display_name") or analysis.get("ticker", "")
        code = analysis.get("ticker", "") or ""
        news = _fetch_news(code, name) if code else None
        parts.append(f"**当前个股：{name}**\n\n" + _format_analysis(name, analysis, news=news))

    if parts:
        answer = _continuity_prefix() + "\n\n".join(parts)
        return _rule_ret(answer, independent=False)

    # 4e) 什么都没有：简短直接引导
    return _rule_ret(_fallback_general_answer(question), independent=True)
