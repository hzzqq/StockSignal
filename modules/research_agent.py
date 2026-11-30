"""H1 AI 研究智能体（research_agent）。

把「星辰 AI」从单轮问答升级为**多步工具调用研究智能体**：
用户问题 → 规划工具调用（LLM 可用则 LLM 规划，否则确定性规划器）→ 逐工具执行
（真实数据，经 mcp_server.gateway 的统一超时护栏）→ 带引用的综合回答。

核心差异化（对标报告 H1，老板 2026-09-17 批准）：
- **引用溯源**：每个数据要点都带 [S#] 引用，可追溯到具体工具调用与数据时点（as_of）；
  这是「诚实数据治理」的产品化——别的工具告诉你结论，我们还能告诉你结论怎么来的、可不可信。
- **诚实降级**：工具失败/超时绝不编造数据补位；全失败 → status="unavailable" 并如实说明。
- **有界执行**：max_steps clamp 1..8 + budget_s 时间预算，绝不永久挂死。
- **只读红线**：conditional_orders 仅允许 action="list"，任何写操作直接拒绝执行。

Spec：``.workbuddy/specs/ai_research_agent_contract.md``（AC1–AC8）；
T-138 增量（多轮记忆 / 估值与排雷路由）：``.workbuddy/specs/h1_increments_contract.md``。
测试：``tests/test_research_agent.py``（tools/planner/synthesizer 全依赖注入，离线零网络）。

与 modules/quantagent/（单标的深度研报流水线）互补不重叠：本模块面向任意问题的
轻量工具调用编排，复用 MCP 18 工具注册表，不重复角色流水线。
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional  # noqa: UP035

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 常量 / 红线
# ---------------------------------------------------------------------------
_MAX_STEPS_CAP = 8
_DEFAULT_MAX_STEPS = 6

# 只读红线：智能体对 conditional_orders 唯一放行的 action（写操作禁入）
_ALLOWED_CONDITIONAL_ACTIONS = {"list"}

# 数据时点提取键（按优先级取首个非空，AC7）
_AS_OF_KEYS = ("as_of", "generated_at", "datetime", "date", "end", "latest_date")

# 治理词：命中即首步强制 get_data_health（先知道数据多旧，再谈结论，AC7/AC8）
_GOVERNANCE_WORDS = (
    "情绪", "温度", "恐慌", "贪婪", "冰点",
    "宏观", "PMI", "CPI", "PPI", "GDP", "M2", "LPR",
    "龙虎榜", "事件因子", "数据源", "新鲜",
)

_ROUTE_WORDS: List[tuple] = [  # noqa: UP006
    # (工具, 触发词, 是否需要代码)
    ("get_realtime_quote", ("实时", "现价", "盘口", "最新价", "五档", "现在多少钱",
                            "现在涨", "现在跌", "现在价格"), True),
    ("analyze_technical", ("技术", "均线", "MACD", "KDJ", "趋势", "技术指标", "走势"), True),
    ("stock_news", ("新闻", "消息", "公告", "资讯", "最近有什么事"), True),
    ("fund_flow", ("资金流", "主力", "北向", "净流入", "资金", "大单"), True),
    ("risk_assess", ("风险", "会不会跌", "安不安全", "危险", "兜底"), True),
    ("get_valuation", ("估值", "PE", "PB", "市盈", "市净", "分位"), True),
    ("list_risk_alerts", ("排雷", "风险清单", "商誉", "质押", "解禁", "减持"), True),
    ("get_market_sentiment", ("市场情绪", "温度计", "市场温度", "大盘情绪", "市场怎么样"), False),
    ("get_macro_indicators", ("宏观", "PMI", "CPI", "PPI", "GDP", "M2", "LPR"), False),
    ("get_lhb", ("龙虎榜",), False),
    ("portfolio_query", ("持仓", "账户", "我买了什么", "仓位", "资产", "盈亏"), False),
]

_PICK_WORDS = ("选股", "挑股票", "找股票", "推荐股票", "筛选", "选几只", "选几支", "帮我选")

# 板块/行业问题路由（2026-11-21）：旧规划器只认「资金」二字，用户问
# 「新能源板块后市怎么走」被兜底成市场情绪 + 数据健康，答不出板块方向。
# 这里识别板块语境与常见赛道名，把问题导向 fund_flow(scope=industry) + 市场环境。
_SECTOR_CONTEXT_WORDS = ("板块", "行业", "赛道", "概念股")
_SECTOR_OUTLOOK_WORDS = (
    "后市", "怎么走", "走势", "方向", "前景", "未来", "机会", "还能", "能不能买",
    "强不强", "强弱", "怎么看", "值得", "配置", "参与", "拐点", "空间",
)
_SECTOR_NAMES = (
    "新能源", "光伏", "风电", "储能", "电池", "锂电", "能源金属", "电力设备",
    "半导体", "芯片", "集成电路", "人工智能", "AI", "机器人", "低空经济",
    "医药", "医疗", "生物医药", "中药", "创新药", "白酒", "食品饮料", "消费",
    "军工", "国防", "汽车", "新能源车", "银行", "证券", "券商", "保险",
    "地产", "房地产", "煤炭", "钢铁", "有色", "化工", "家电", "传媒", "游戏",
    "通信", "计算机", "数字经济", "环保", "农业", "旅游",
)


def _detect_sector(question: str) -> Optional[str]:  # noqa: UP045
    """识别问题里的赛道名；仅在板块语境或后市语境下返回，避免个股问题误路由。"""
    q = str(question or "")
    if not any(w in q for w in _SECTOR_CONTEXT_WORDS + _SECTOR_OUTLOOK_WORDS):
        return None
    for name in _SECTOR_NAMES:
        if name in q:
            return name
    return None

_CODE_RE = re.compile(r"\b\d{6}\b")

# 多轮历史规范化上限（T-138 M1）：内容截断 / 条数上限 / 合法角色
_HISTORY_MAX_ITEMS = 6
_HISTORY_CONTENT_CAP = 200
_HISTORY_ROLES = ("user", "assistant")


def normalize_history(history: Any) -> List[Dict[str, str]]:  # noqa: UP006
    """规范化多轮对话历史（T-138 M1）。

    - 非 list → 无历史；条目非 dict 或缺 ``role``/``content`` 键 → 整体视为无历史
      （结构垃圾不可信任，降级单轮执行）；
    - role ∉ {user, assistant} 或 content 为空 → 剔除该条目；
    - content 截断 ≤200 字符；最多保留最近 6 条。
    任何情况下不抛错——历史只是规划/措辞上下文，绝不能让研究主流程失败。
    """
    if not isinstance(history, list):
        return []
    cleaned: List[Dict[str, str]] = []  # noqa: UP006
    for item in history:
        if not isinstance(item, dict) or "role" not in item or "content" not in item:
            return []
        role = item.get("role")
        content = item.get("content")
        if role not in _HISTORY_ROLES or not isinstance(content, str) \
                or not content.strip():
            continue
        cleaned.append(
            {"role": str(role), "content": content.strip()[:_HISTORY_CONTENT_CAP]}
        )
    return cleaned[-_HISTORY_MAX_ITEMS:]


def _requested_codes(question: str, history: Any = None) -> set[str]:  # noqa: UP006
    """提取「被问标的」的 6 位代码，供诚实闸门判定。

    与 plan_steps 的 T-138 M3 代码继承同口径：当前问题有代码则只认当前问题；
    多轮纯追问（当前无代码）时继承最近 2 条历史里离当前最近的一条代码。
    不扩张到历史里全部代码——那会把无关旧标的误判为被问标的、误伤正常追问。
    """
    codes = set(_CODE_RE.findall(str(question)))
    if not codes:
        for item in reversed(normalize_history(history)[-2:]):
            inherited = _CODE_RE.findall(item["content"])
            if inherited:
                codes.add(inherited[0])
                break
    return codes


# ---------------------------------------------------------------------------
# 确定性规划器（AC8，纯正则关键词，零 LLM / 零网络）
# ---------------------------------------------------------------------------
def plan_steps(question: str, history: Any = None) -> List[Dict[str, Any]]:  # noqa: UP006
    """把自然语言问题映射为工具调用计划 [{tool, args, why}]。

    规则（spec AC8 钉死，mutation 目标）：
    - 治理词命中 → 首步固定 ``get_data_health``（先看数据健康再取数）；
    - 各路由词按表命中；「仅代码无关键词」→ 研究三件套（quote+tech+news）；
    - 选股词 → ``smart_pick`` 置末位（慢任务）；
    - 全未命中 → 诚实兜底 ``[get_data_health, get_market_sentiment]``；
    - 工具去重、总量 ≤8；
    - T-138 M3 代码继承：当前问题无 6 位代码且最近 2 条历史出现代码 → 继承
      离当前问题最近的一条（路由词判定仍只看当前问题，继承不产生新路由）。
    """
    q = str(question or "")
    codes = _CODE_RE.findall(q)
    code = codes[0] if codes else ""
    if not code:
        for item in reversed(normalize_history(history)[-2:]):
            inherited = _CODE_RE.findall(item["content"])
            if inherited:
                code = inherited[0]
                break
    plan: List[Dict[str, Any]] = []  # noqa: UP006

    def _add(tool: str, args: Optional[Dict[str, Any]] = None, why: str = "") -> None:  # noqa: UP006, UP045
        if any(p["tool"] == tool for p in plan):
            return
        plan.append({"tool": tool, "args": dict(args or {}), "why": why})

    lowered_hit = False
    if any(w in q for w in _GOVERNANCE_WORDS):
        _add("get_data_health", {}, "治理词命中：先查数据源时效，避免基于陈旧数据下结论")
        lowered_hit = True

    for tool, words, needs_code in _ROUTE_WORDS:
        if not any(w in q for w in words):
            continue
        if needs_code and not code:
            continue
        args = {"code": code} if needs_code else {}
        _add(tool, args, f"关键词命中：{tool}")
        lowered_hit = True

    sector_name = _detect_sector(q)
    if sector_name:
        _add("fund_flow", {"scope": "industry", "name": sector_name},
             f"板块问题：取 {sector_name} 行业资金流与涨跌排名")
        _add("get_market_sentiment", {}, "板块问题：补市场环境（整体强弱与情绪位置）")
        lowered_hit = True

    if any(w in q for w in _PICK_WORDS):
        _add("smart_pick", {"top_k": 5}, "选股意图：慢任务置末位")
        lowered_hit = True  # noqa: F841

    if not plan:
        if code:
            # 仅代码、无关键词 → 默认研究三件套
            _add("get_realtime_quote", {"code": code}, "默认三件套：实时盘口")
            _add("analyze_technical", {"code": code}, "默认三件套：技术面")
            _add("stock_news", {"code": code}, "默认三件套：近期消息")
        else:
            # 全未命中 → 诚实兜底：给市场现状 + 数据健康，不硬答
            _add("get_data_health", {}, "兜底：数据健康")
            _add("get_market_sentiment", {}, "兜底：市场情绪")
    return plan[:_MAX_STEPS_CAP]


# ---------------------------------------------------------------------------
# 工具结果摘要（AC4：溯源用结构化摘要，防巨型 payload）
# ---------------------------------------------------------------------------
def summarize_tool_result(
    result: Any, max_items: int = 5, max_scalar_len: int = 120
) -> Optional[Dict[str, Any]]:  # noqa: UP006, UP045
    """把工具原始结果压成可溯源、可渲染的摘要 dict。

    - 标量键全保留（str 截断到 max_scalar_len）；
    - 列表截断到前 max_items 条，并注 ``_total_<key>`` 总数；
    - 嵌套 dict → 压缩 JSON 字符串（≤300 字符）；
    - 非 dict 结果 → ``{"_repr": ...}``。
    """
    if result is None:
        return None
    if not isinstance(result, dict):
        try:
            return {"_repr": str(result)[:300]}
        except Exception:  # noqa: BLE001
            return {"_repr": "<不可序列化结果>"}
    out: Dict[str, Any] = {}  # noqa: UP006
    for k, v in result.items():
        if v is None or isinstance(v, (int, float, bool)):
            out[str(k)] = v
        elif isinstance(v, str):
            s = v
            if len(s) > max_scalar_len:
                s = s[:max_scalar_len] + "…"
            out[str(k)] = s
        elif isinstance(v, list):
            out[str(k)] = v[:max_items]
            if len(v) > max_items:
                out[f"_total_{k}"] = len(v)
        elif isinstance(v, dict):
            try:
                out[str(k)] = json.dumps(v, ensure_ascii=False, default=str)[:300]
            except Exception:  # noqa: BLE001
                out[str(k)] = "<不可序列化>"
        else:
            out[str(k)] = str(v)[:max_scalar_len]
    return out


def _extract_as_of(data: Any) -> Optional[str]:  # noqa: UP045
    """从工具结果提取数据时点（AC7：按 _AS_OF_KEYS 优先级取首个非空）。"""
    if not isinstance(data, dict):
        return None
    for key in _AS_OF_KEYS:
        v = data.get(key)
        if v:
            return str(v)
    return None


def _safe_args(args: Dict[str, Any]) -> Dict[str, Any]:  # noqa: UP006
    """步骤留痕用的 args 快照（长字符串截断，防溯源记录本身巨型化）。"""
    out: Dict[str, Any] = {}  # noqa: UP006
    for k, v in (args or {}).items():
        if isinstance(v, str) and len(v) > 120:
            out[str(k)] = v[:120] + "…"
        else:
            out[str(k)] = v
    return out


# ---------------------------------------------------------------------------
# LLM 可插拔层（AC6：零 LLM 也必须可用）
# ---------------------------------------------------------------------------
def _resolve_llm(use_llm: Any):
    """use_llm: False=强制关 / True=强制用 / None=自动探测 / 模块对象=注入（测试）。"""
    if use_llm is False:
        return None
    if isinstance(use_llm, bool) or use_llm is None:
        try:
            import modules.llm_client as llm_client

            if use_llm is True or llm_client.is_configured():
                return llm_client
        except Exception:  # noqa: BLE001
            return None  # ui_audit_exempt(T-239R2): except 内优雅降级哨兵-已审
        return None
    return use_llm  # 注入点


def _plan_with_llm(
    question: str, available: List[str], llm: Any, history: Any = None  # noqa: UP006
) -> Optional[List[Dict[str, Any]]]:  # noqa: UP006, UP045
    """LLM 规划：问题 + 工具目录 + 最近对话 → 计划 JSON。任何失败返回 None（回退确定性规划器）。"""
    if llm is None:
        return None
    try:
        catalog = "\n".join(f"- {n}" for n in available)
        norm_history = normalize_history(history)
        history_block = ""
        if norm_history:
            lines = "\n".join(f"- {h['role']}: {h['content']}" for h in norm_history)
            history_block = f"最近对话：\n{lines}\n"
        prompt = (
            "你是 A 股研究助手。根据用户问题，从下列工具中挑选 ≤6 个做一次研究：\n"
            f"{catalog}\n"
            '只输出 JSON：{"steps":[{"tool":"工具名","args":{...},"why":"一句话"}]}，'
            "不要输出其它文字。args 只能用工具支持的简单参数；code 只能是当前问题或"
            "历史里出现过的 6 位代码。\n"
            "板块/行业/赛道问题（如「新能源板块后市怎么走」）必须调用 "
            "fund_flow 且 args={\"scope\":\"industry\",\"name\":\"板块口语名\"}，"
            "并同时调用 get_market_sentiment 判断整体环境；不要把板块问题只规划成数据健康或宏观。\n"
            f"{history_block}"
            f"用户问题：{question}"
        )
        parsed = llm.chat_completion_json(
            [{"role": "user", "content": prompt}], temperature=0.2, max_tokens=600, timeout=20
        )
        if not isinstance(parsed, dict):
            return None
        raw_steps = parsed.get("steps")
        if not isinstance(raw_steps, list):
            return None
        plan: List[Dict[str, Any]] = []  # noqa: UP006
        for s in raw_steps:
            if not isinstance(s, dict):
                continue
            tool = s.get("tool")
            if not isinstance(tool, str) or tool not in available:
                continue
            args = s.get("args")
            plan.append({
                "tool": tool,
                "args": args if isinstance(args, dict) else {},
                "why": str(s.get("why") or "")[:100],
            })
        return plan or None
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[research_agent] LLM 规划失败，回退确定性规划器: {e}")
        return None


def _synthesize_with_llm(
    question: str, steps: List[Dict[str, Any]], citations: List[Dict[str, Any]],  # noqa: UP006
    llm: Any, history: Any = None, style: str = "report",
) -> Optional[str]:  # noqa: UP045
    """LLM 合成：只许基于步骤摘要措辞，数据事实必须带 [S#] 引用。失败返回 None。

    T-308 研报扩大：max_tokens 900→2000、timeout 30→75（llm_client 钳值已同步
    上调至 90s，否则长研报必被掐断后静默回退）；prompt 增研报结构要求
    （执行摘要/分维度解读/多情景/风险清单/观察清单），[S#] 溯源红线不变。
    """
    if llm is None or not citations:
        return None
    try:
        digest_lines = []
        for s in steps:
            if s.get("status") != "ok":
                continue
            digest_lines.append(
                f"[S{s['idx']}] {s['tool']}（数据截至 {s.get('data_as_of') or '未知'}）："
                f"{json.dumps(s.get('summary') or {}, ensure_ascii=False, default=str)[:600]}"
            )
        norm_history = normalize_history(history)
        history_block = ""
        if norm_history:
            lines = "\n".join(f"- {h['role']}: {h['content']}" for h in norm_history)
            history_block = (
                "\n\n最近对话（仅措辞参考；数据事实仍只来自上方工具返回，"
                "不得从历史中取任何数字充当数据点）：\n" + lines
            )
        _style = str(style or "report").strip().lower()
        sector_req = (
            "\n\n若用户问的是板块/行业/赛道方向：仅在行业资金流真实结果可用时给出"
            "**倾向性判断**（偏强/中性/偏弱 + 依据：行业涨跌/净额排名、相对全市场的位置、"
            "市场情绪环境），并附 3~5 条可验证的后续观察信号。行业资金流 available=False "
            "或数据缺失时如实说明缺什么、给「需要哪些数据才能判断」的清单，"
            "不给方向结论——此约束服从下方【数据边界·最高优先级】。"
            if _detect_sector(question) else ""
        )
        structure_req = (
            "\n\n回答按完整研报结构组织：**执行摘要**（结论先行）→ **分维度解读**"
            "（对每个工具数据维度展开，逐条带 [S#] 引用）→ **多情景推演**"
            "（乐观/中性/悲观，各附触发条件；纯数据归纳可给倾向性，不给编造概率）"
            "→ **风险清单**（数据可见的风险点，无则如实说明）→ **后续观察清单**"
            "（3~5 条可验证的跟踪信号）。数据没覆盖的部分如实说明，禁止编造。"
            if _style == "report" else
            "\n\n回答简洁直接，每个数据点带 [S#] 引用，数据没覆盖的部分如实说明。"
        )
        # 数据边界硬条款（与 ai_engine.SYSTEM_PROMPT 第 8 条同口径）：
        # 研报结构要求（结论先行/多情景/风险清单）在弱数据下会反向施加编造压力，
        # 本条最高优先级覆盖之——无数据必须说无法研判，禁编造方向/概率/宏观数字/[S#]。
        data_boundary = (
            "\n\n【数据边界·最高优先级，覆盖上方一切格式与结构要求】你只能引用上面 "
            "[S#] 工具数据块明确给出的数字、日期与来源。数据块里没有的数字（价格、涨跌幅、"
            "概率百分比、指数点位、宏观指标如 PMI/红盘率）与 [S#] 之外的引用标记一律禁止编造。"
            "若被问标的的工具结果显示取数失败、available=false 或无数据，必须明确说"
            "「该标的数据暂不可用，无法研判」，禁止用「基于公开常识的框架性分析」包装臆测。"
        )
        prompt = (
            "你是严谨的 A 股研究员。只依据下列工具返回的真实数据回答用户问题，"
            "每个数据点必须标注 [S#] 引用（S 编号见各条目前缀）；数据没覆盖的部分如实说明，"
            "禁止编造或外推。"
            + structure_req
            + sector_req
            + data_boundary
            + f"\n\n用户问题：{question}\n\n工具数据：\n" + "\n".join(digest_lines) + history_block
        )
        text = llm.chat_completion(
            [{"role": "user", "content": prompt}], temperature=0.4, max_tokens=2000, timeout=75
        )
        return text or None
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[research_agent] LLM 合成失败，回退规则合成器: {e}")
        return None


# ---------------------------------------------------------------------------
# 规则合成器（AC4：每条数据要点必须带 [S#] 引用）
# ---------------------------------------------------------------------------
_STATUS_LABEL = {"ok": "完成", "partial": "部分完成", "unavailable": "数据不可用"}


def _as_number(v: Any) -> Optional[float]:  # noqa: UP045
    """从数值/「12.5亿」「3,400万」中抽数值；抽不到返回 None（不补 0）。"""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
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


def _sector_bias(rows: List[Dict[str, Any]]) -> str:  # noqa: UP006
    """基于真实行业行的涨跌/净额符号给方向判断，缺项明确说明，不编造。"""
    chg = [x for x in (_as_number(r.get("涨跌幅")) for r in rows) if x is not None]
    net = [x for x in (_as_number(r.get("净额")) for r in rows) if x is not None]
    if not chg and not net:
        return "中性（涨跌幅与净额数值缺失，不据缺失数据下方向结论）"
    up, down = sum(1 for x in chg if x > 0), sum(1 for x in chg if x < 0)
    inflow, outflow = sum(1 for x in net if x > 0), sum(1 for x in net if x < 0)
    if not net:
        if up and not down:
            return "偏强（样本行业普涨；资金净额缺失，未做资金确认）"
        if down and not up:
            return "偏弱（样本行业普跌；资金净额缺失，未做资金确认）"
        return "中性（样本行业涨跌分化；资金净额缺失）"
    if not chg:
        if inflow > outflow:
            return "偏强（资金净流入占优；涨跌幅缺失，未做价格确认）"
        if outflow > inflow:
            return "偏弱（资金净流出占优；涨跌幅缺失，未做价格确认）"
        return "中性（资金方向分化；涨跌幅缺失）"
    if up and not down and inflow > outflow:
        return "偏强（样本行业普涨且资金净流入占优）"
    if down and not up and outflow > inflow:
        return "偏弱（样本行业普跌且资金净流出占优）"
    if down and inflow > outflow:
        return "分化（样本行业下跌但资金逆势净流入占优，偏止跌观察）"
    if up and outflow > inflow:
        return "分化（样本行业上涨但资金净流出占优，警惕冲高回落）"
    return "中性（样本行业涨跌与资金方向不一致，等待进一步确认）"


def _step_evidence_line(s: Dict[str, Any]) -> str:  # noqa: UP006
    """证据行：行业资金流用可读摘要，避免把整段 JSON 原文丢给客户。"""
    sm = s.get("summary") or {}
    if s.get("tool") == "fund_flow" and isinstance(sm.get("matched"), list) and sm["matched"]:
        bits = []
        for row in sm["matched"][:3]:
            if not isinstance(row, dict):
                continue
            bits.append(
                f"{row.get('行业') or '未命名行业'} "
                f"净额{row.get('净额', '—') if row.get('净额') is not None else '—'}"
                f"/排名{row.get('净额排名', '—') if row.get('净额排名') is not None else '—'}"
            )
        core = f"{sm.get('name') or '行业'} 资金流聚焦：{'，'.join(bits)}"
        if sm.get("_total_matched"):
            core += f" 等 {sm['_total_matched']} 个行业"
    elif s.get("tool") == "get_market_sentiment" and sm.get("temperature_label"):
        temp = sm.get("temperature")
        temp_text = f"{temp:.1f}" if isinstance(temp, (int, float)) else str(temp if temp is not None else "—")
        core = f"市场温度 {temp_text}（{sm['temperature_label']}）"
        ind = sm.get("indicators")
        if isinstance(ind, str):
            try:
                parsed = json.loads(ind)
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, dict):
                up, down = parsed.get("up_count"), parsed.get("down_count")
                zt, dt = parsed.get("limit_up"), parsed.get("limit_down")
                if up is not None and down is not None:
                    if isinstance(up, (int, float)) and isinstance(down, (int, float)):
                        core += f"；涨 {up:g} / 跌 {down:g}"
                    else:
                        core += f"；涨 {up} / 跌 {down}"
                if zt is not None and dt is not None:
                    core += f"，涨停 {zt} / 跌停 {dt}"
    else:
        core = json.dumps(sm, ensure_ascii=False, default=str)
        if len(core) > 200:
            core = core[:200] + "…"
    as_of = f"（数据截至 {s['data_as_of']}）" if s.get("data_as_of") else ""
    return f"- [S{s['idx']}] `{s['tool']}`：{core}{as_of}"


def _rule_synthesize(
    question: str, steps: List[Dict[str, Any]], citations: List[Dict[str, Any]],  # noqa: UP006
    limitations: List[str],  # noqa: UP006
) -> str:
    ok_steps = [s for s in steps if s.get("status") == "ok"]
    if not ok_steps:
        reason = "；".join(limitations[:4]) if limitations else "全部工具调用失败"
        return (
            f"⚠️ **未能获取任何有效数据**，无法回答「{question}」。\n\n"
            f"原因：{reason}\n\n"
            "本智能体只基于工具真实返回作答，取不到数据时不会编造结论。请稍后重试，"
            "或换个问法（例如带上 6 位股票代码）。"
        )
    lines = [f"### 研究结论（{_STATUS_LABEL.get('ok', '完成')}，共 {len(ok_steps)} 项有效数据）", ""]
    for s in ok_steps:
        lines.append(_step_evidence_line(s))

    # 零 LLM 兜底也要给板块问题一个基于真实数据的方向，而不是只丢原始 JSON。
    sector = _detect_sector(question)
    if sector:
        focus = next((s for s in ok_steps if s["tool"] == "fund_flow"
                      and (s.get("summary") or {}).get("name") == sector), None)
        if focus:
            sm = focus.get("summary") or {}
            matched = [r for r in (sm.get("matched") or []) if isinstance(r, dict)]
            if matched:
                lines.append("")
                lines.append(f"### {sector} 板块方向（基于真实行业资金流）")
                for row in matched[:3]:
                    industry = row.get("行业") or "未命名行业"
                    chg = row.get("涨跌幅", "—")
                    net = row.get("净额", "—")
                    rank = row.get("净额排名", "—")
                    lines.append(
                        f"- [S{focus['idx']}] {industry}：涨跌幅 {chg}，净额 {net}，"
                        f"全行业净额排名 {rank}。"
                    )
                env_step = next((s for s in ok_steps if s["tool"] == "get_market_sentiment"), None)
                env_label = (env_step.get("summary") or {}).get("temperature_label") if env_step else None
                env = f"；大盘环境：{env_label}" if env_label else ""
                lines.append(
                    f"- 综合判断：{sector} 板块 **{_sector_bias(matched)}**{env}。"
                    "仅为行业层面短周期资金与涨跌观察，不代表个股收益承诺。"
                )
            elif sm.get("available") is False:
                lines.append("")
                lines.append(f"### {sector} 板块方向")
                lines.append(f"- [S{focus['idx']}] 行业资金流未取到该赛道数据，按诚实红线不给方向结论。")

    if limitations:
        lines.append("")
        lines.append("> ⚠️ " + "；".join(limitations[:5]))
    lines.append("")
    lines.append("### 引用溯源")
    for c in citations:
        lines.append(f"- [S{c['step']}] `{c['tool']}` — 数据时点 {c.get('as_of') or '未知'}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 工具调用通道（真实路径走 gateway，测试路径注入 tools 表）
# ---------------------------------------------------------------------------
def _available_tool_names(tools: Optional[Dict[str, Callable]]) -> List[str]:  # noqa: UP006, UP045
    if tools is not None:
        return list(tools.keys())
    try:
        from mcp_server.gateway import available_tools

        return available_tools()
    except Exception:  # noqa: BLE001
        return []


def _call_tool(
    name: str, args: Dict[str, Any], tools: Optional[Dict[str, Callable]]  # noqa: UP006, UP045
) -> Dict[str, Any]:  # noqa: UP006
    """统一调用入口：tools=None 走 gateway（12s 超时护栏）；否则调注入表。"""
    if tools is not None:
        fn = tools.get(name)
        if fn is None:
            return {"ok": False, "error": f"未知工具: {name}"}
        try:
            return {"ok": True, "data": fn(**args)}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    try:
        from mcp_server.gateway import call_tool

        res = call_tool(name, **args)
        if res.get("ok"):
            return {"ok": True, "data": res.get("data")}
        return {"ok": False, "error": str(res.get("error") or "工具调用失败")}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _tool_exists(name: str, tools: Optional[Dict[str, Callable]]) -> bool:  # noqa: UP006, UP045
    if tools is not None:
        return name in tools
    return name in _available_tool_names(None)


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------
def run_research(
    question: str,
    *,
    history: Any = None,
    tools: Optional[Dict[str, Callable]] = None,  # noqa: UP006, UP045
    planner: Optional[Callable[[str, List[str]], List[Dict[str, Any]]]] = None,  # noqa: UP006, UP045
    synthesizer: Optional[  # noqa: UP045
        Callable[[str, List[Dict[str, Any]], List[Dict[str, Any]], List[str]], str]  # noqa: UP006
    ] = None,
    max_steps: int = _DEFAULT_MAX_STEPS,
    budget_s: float = 90.0,
    use_llm: Any = None,
    on_step: Optional[Callable[[str], None]] = None,  # noqa: UP045
    style: str = "report",
) -> Dict[str, Any]:  # noqa: UP006
    """执行一轮研究：规划 → 有界执行 → 带引用综合。契约见 spec AC1–AC8。

    style（T-308）：仅作用于 LLM 合成 prompt 的结构要求（report=完整研报结构 /
    其他=简洁版）；规划、执行、只读红线、引用溯源全部不变。非法值按非 report
    处理（回落简洁结构）。
    """
    t0 = time.time()
    question = str(question or "").strip()
    norm_history = normalize_history(history)
    _style = str(style or "report")
    limitations: List[str] = []  # noqa: UP006

    def _emit(msg: str) -> None:
        """字符串 emit（向后兼容，步骤完成摘要）。"""
        if on_step is None:
            return
        try:
            on_step(msg)
        except Exception:  # ui_audit_exempt: except-pass on_step 字符串回调为 UI 可选注入，失败不中断研究主流程
            pass

    def _emit_event(event: Dict[str, Any]) -> None:  # noqa: UP006
        """结构化 dict emit（批次8 timeline：tool_start / tool_end）。"""
        if on_step is None:
            return
        try:
            on_step(event)
        except Exception:  # ui_audit_exempt: except-pass on_step 结构化事件回调同上，失败不中断研究主流程
            pass

    def _envelope(status: str, steps: List[Dict[str, Any]],  # noqa: UP006
                  answer: str, citations: List[Dict[str, Any]]) -> Dict[str, Any]:  # noqa: UP006
        return {
            "question": question,
            "status": status,
            "steps": steps,
            "answer": answer,
            "citations": citations,
            "limitations": limitations,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "elapsed_s": round(time.time() - t0, 2),
        }

    if not question:
        limitations.append("问题为空")
        return _envelope("unavailable", [], "问题为空，无法开展研究。", [])

    max_steps = max(1, min(int(max_steps or _DEFAULT_MAX_STEPS), _MAX_STEPS_CAP))
    llm = _resolve_llm(use_llm)
    available = _available_tool_names(tools)

    # ── 1) 规划 ──
    plan: Optional[List[Dict[str, Any]]] = None  # noqa: UP006, UP045
    if planner is not None:
        try:
            plan = planner(question, available)
        except Exception as e:  # noqa: BLE001
            limitations.append(f"注入规划器失败（{e}），已回退确定性规划器")
            plan = None
    if plan is None:
        plan = (
            _plan_with_llm(question, available, llm, history=norm_history)
            or plan_steps(question, norm_history)
        )

    # 规范化 + 截断（AC2）
    norm: List[Dict[str, Any]] = []  # noqa: UP006
    for s in plan or []:
        if isinstance(s, dict) and isinstance(s.get("tool"), str) and s["tool"]:
            norm.append({
                "tool": s["tool"],
                "args": s.get("args") if isinstance(s.get("args"), dict) else {},
                "why": str(s.get("why") or ""),
            })
    if len(norm) > max_steps:
        limitations.append(
            f"计划包含 {len(norm)} 个步骤，超出 max_steps={max_steps}，已截断"
        )
        norm = norm[:max_steps]
    if not norm:
        limitations.append("未生成任何可用研究步骤")
        synth = synthesizer or _rule_synthesize
        return _envelope("unavailable", [], synth(question, [], [], limitations), [])

    # ── 2) 有界执行（AC2 预算 / AC3 红线 / AC5 隔离）──
    steps: List[Dict[str, Any]] = []  # noqa: UP006
    stopped_by_budget = False
    for i, entry in enumerate(norm, start=1):
        if time.time() - t0 > budget_s:
            remain = len(norm) - i + 1
            limitations.append(
                f"已达时间预算 {budget_s:.0f}s，剩余 {remain} 步未执行"
            )
            stopped_by_budget = True
            break
        tool = entry["tool"]
        args = entry["args"]
        step: Dict[str, Any] = {  # noqa: UP006
            "idx": i,
            "tool": tool,
            "args": _safe_args(args),
            "status": "ok",
            "duration_ms": 0,
            "summary": None,
            "data_as_of": None,
            "reason": "",
        }
        # 批次8：结构化 timeline 事件 —— tool_start（预算检查后、实际执行前）
        _emit_event({
            "type": "tool_start",
            "tool": tool,
            "idx": i,
            "total": len(norm),
            "args": _safe_args(args),
        })
        s0 = time.time()
        # 只读红线（AC3）：写操作禁入，不执行
        if tool == "conditional_orders" and \
                str(args.get("action", "list")).lower() not in _ALLOWED_CONDITIONAL_ACTIONS:
            step["status"] = "rejected"
            step["reason"] = "智能体只读红线：conditional_orders 仅允许 action=list"
        elif not _tool_exists(tool, tools):
            step["status"] = "rejected"
            step["reason"] = f"未知工具: {tool}"
        else:
            res = _call_tool(tool, args, tools)
            if res.get("ok"):
                data = res.get("data")
                step["summary"] = summarize_tool_result(data)
                step["data_as_of"] = _extract_as_of(data)
                # 工具自身约定的业务失败：返回 dict 含 error 键
                if isinstance(data, dict) and data.get("error"):
                    step["status"] = "error"
                    step["reason"] = str(data.get("error"))[:200]
            else:
                step["status"] = "error"
                step["reason"] = str(res.get("error"))[:200]
        step["duration_ms"] = int((time.time() - s0) * 1000)
        # 批次8：结构化 timeline 事件 —— tool_end（含耗时/状态/摘要/数据时点）
        # 批次10：追加 data_as_of（每个 tool 结果的真实数据截止日）
        _emit_event({
            "type": "tool_end",
            "tool": tool,
            "idx": i,
            "total": len(norm),
            "elapsed_s": round(step["duration_ms"] / 1000, 3),
            "status": step["status"],
            "summary": step.get("summary"),
            "reason": step.get("reason", ""),
            "data_as_of": step.get("data_as_of"),     # 批次10：真实数据日
        })
        steps.append(step)
        _emit(f"步骤 {i}/{len(norm)} · {tool} → {step['status']}")

    # ── 3) 汇总状态（AC1/AC5）──
    ok_steps = [s for s in steps if s["status"] == "ok"]
    # T-273B 评测驱动修复（诚实语义）：error/rejected 步**绝不能静默消失**——
    # 失败原因必须进 limitations（→ 合成器 answer 的 ⚠️ 行），否则用户拿到的
    # 部分结果看不出哪个数据源挂了、为什么缺一块（吞失败缺陷族）。
    for s in steps:
        if s["status"] in ("error", "rejected") and s.get("reason"):
            limitations.append(
                f"步骤 {s['idx']} {s['tool']} {s['status']}：{s['reason']}")
    citations = [
        {"step": s["idx"], "tool": s["tool"], "as_of": s.get("data_as_of")}
        for s in ok_steps
    ]

    # 数据健康溯源（AC7）：health 结果中的劣化源 → limitations
    for s in steps:
        if s["tool"] == "get_data_health" and s["status"] == "ok" \
                and isinstance(s.get("summary"), dict):
            for src in s["summary"].get("sources") or []:
                if not isinstance(src, dict):
                    continue
                st_val = src.get("status")
                if st_val in ("warn", "stale") or src.get("stalled"):
                    # 源名兼容真实 data_health 行（name/key）与早期假设（source）
                    src_name = src.get("source") or src.get("name") or src.get("key") or "?"
                    limitations.append(
                        f"数据源 {src_name} 状态 {st_val or 'stalled'}"
                    )

    if not ok_steps:
        status = "unavailable"
    elif stopped_by_budget or len(ok_steps) < len(steps):
        status = "partial"
    else:
        status = "ok"

    # ── 4) 合成（AC4/AC6：LLM 优先措辞、规则兜底，数据只来自工具真实返回）──
    if synthesizer is not None:
        try:
            answer = synthesizer(question, steps, citations, limitations)
        except Exception as e:  # noqa: BLE001
            limitations.append(f"注入合成器失败（{e}），已回退规则合成器")
            answer = _rule_synthesize(question, steps, citations, limitations)
    else:
        # 被问标的硬闸门（与 ai_engine::has_requested_data 同口径）：用户点名 6 位代码时，
        # 必须该代码自身取到数据才算可研判。其他无代码工具（数据健康/市场情绪/行业资金流）
        # 成功不足以支撑个股研判——否则 LLM 会拿旁支数据编造方向/概率/宏观数字/[S#] 引用。
        # 纯追问（「它呢」）当前问题无代码，但历史标的仍是被问对象——复用
        # plan_steps 的 M3 继承口径，否则历史标的取数失败会被旁支数据掩盖。
        requested_codes = _requested_codes(question, norm_history)
        # 同源闸门（扮演用户实证）：ok_step 只代表工具调用成功，不代表取到了真实数据。
        # 生产工具（get_lhb/fund_flow 等）存在 {"available": False, "reason": ...} 形态：
        # gateway 透传为 ok=True → step=ok，但业务无数据。若仅按 args 含代码判有数据，
        # 会放行 LLM 对被问标的编造研报（5.7%/49.3/[S1][S2]/25-50-25）。
        # 与 ai_engine 的 res=None 仍进 ctx_map 是同一缺陷族，必须排除 available=False。
        def _step_has_real_data(s):
            summary = s.get("summary")
            if not isinstance(summary, dict):
                return False
            return summary.get("available") is not False

        has_requested_data = any(
            requested_codes & set(_CODE_RE.findall(json.dumps(s.get("args") or {}, ensure_ascii=False)))
            for s in ok_steps if _step_has_real_data(s)
        )
        if requested_codes and not has_requested_data:
            limitations.append("被问标的取数失败，已按诚实口径降级为规则合成（未调用 LLM）")
            answer = _rule_synthesize(question, steps, citations, limitations)
        else:
            answer = (
                _synthesize_with_llm(
                    question, steps, citations, llm,
                    history=norm_history, style=str(_style),
                )
                or _rule_synthesize(question, steps, citations, limitations)
            )
    if status == "unavailable" and not limitations:
        limitations.append("全部工具调用失败")

    return _envelope(status, steps, answer, citations)
