"""modules/event_graph.py — 事件传导图谱（H3）。

**从「一条新闻」走到「谁可能受影响」**：识别标题里的**概念/题材**，把概念展开成真实
成分股，再按「文本共现强度」给受益标的排序——对标财联社题材雷达、芝麻 AI 的产业链受益股。

━━━━━━━━━━━━━━━━━━━━━━━━━━━ 口径（务必看清） ━━━━━━━━━━━━━━━━━━━━━━━━━━━
本模块给出的是**关联度**，不是收益预测。打分只有两个来源：

1. **直接点名（权重 3）**：个股名与概念同时出现在同一标题里；
2. **概念外溢（权重 1）**：标题命中概念，但未点名该股。

所以「分高」只说明**这条消息在文本上更贴近它**，不代表它一定受益，更不代表会涨。
页面必须显示 ``basis`` 与 ``disclaimer``。

**方向为五档判定（T-286）**：大利好 / 小利好 / 中性 / 小利空 / 大利空——方向取情绪词
净命中多数决（平局中性不硬猜），幅度看胜方一线强词（涨停/跌停/暴涨/暴跌/爆雷/退市等）
或净命中是否 ≥2；多条标题按 +2/+1/-1/-2 加权合成标的级方向。同为文本启发式，非收益预测。

━━━━━━━━━━━━━━━━━━━━━━━━━━━ 诚实红线 ━━━━━━━━━━━━━━━━━━━━━━━━━━━
- 纯计算函数不触网；概念名单与成分股是**真实数据**（东财概念板块），不手工编造产业链；
- 概念名单取不到 → ``status="unavailable"``，**不退回内置的臆造题材表**；
- 命中的概念若拿不到成分股 → 该概念单列 ``members_unavailable``，不猜成员。
"""

from __future__ import annotations  # noqa: I001

import logging

# 五档标准单一真理源（T-287）：标签/权重/配色定义在 modules/event_levels.py，此处 re-export
from modules.event_levels import (  # noqa: F401
    BEARISH, BIG_BEARISH, BIG_BULLISH, BULLISH, DIR_COLOR, NEUTRAL,
    SMALL_BEARISH, SMALL_BULLISH, STRENGTH_ORDER, STRENGTH_WEIGHT,
    dir_color, strength_label as _strength_label,
)

__all__ = [
    "NEUTRAL", "BULLISH", "BEARISH",
    "BIG_BULLISH", "SMALL_BULLISH", "SMALL_BEARISH", "BIG_BEARISH",
    "STRENGTH_ORDER", "STRENGTH_WEIGHT",
    "MIN_NAME_LEN", "DIR_COLOR", "EVIDENCE_LEN",
    "event_direction", "match_concepts", "build_transmission",
    "dir_color", "display_rows",
    "fetch_concept_names", "fetch_concept_members",
]

logger = logging.getLogger(__name__)

# 五档标签/权重/配色为全站单一真理源（modules/event_levels.py，T-287），re-export 见文件头；
# 一线强词（高冲击词，命中即倾向「大」）为本模块词表幅度口径，保持本地：
# 其中「跌停」「闪崩」不在 _news_io 负面表 → event_direction 里做保底计数
_STRONG_BULLISH = ("暴涨", "涨停", "翻倍", "业绩大增", "供不应求")
_STRONG_BEARISH = ("暴跌", "跌停", "爆雷", "退市", "闪崩", "业绩暴雷", "财务造假")

# 个股名短于该长度时不参与「直接点名」判定（「东」「方」这类子串会制造大量假命中）
MIN_NAME_LEN = 3

# 认不出方向时的兜底词表；优先复用项目既有词库（modules._news_io）
_FALLBACK_BULLISH = ("中标", "涨停", "扭亏", "预增", "突破", "签约", "获批", "提价",
                     "增持", "回购", "订单", "放量", "创新高", "涨价", "量产")
_FALLBACK_BEARISH = ("立案", "处罚", "亏损", "预减", "下滑", "跌停", "退市", "违规",
                     "减持", "质押", "违约", "降薪", "裁员", "召回", "闪崩", "创新低")


def _word_lists():
    """优先用项目既有情绪词库，取不到再用内置兜底（不联网、不抛）。"""
    try:
        from modules._news_io import NEGATIVE_WORDS, POSITIVE_WORDS
        pos = tuple(str(w) for w in POSITIVE_WORDS) if POSITIVE_WORDS else ()
        neg = tuple(str(w) for w in NEGATIVE_WORDS) if NEGATIVE_WORDS else ()
        if pos and neg:
            return pos, neg
    except Exception as e:  # 项目词库导入失败时回退内置兜底词表，函数设计即容忍
        logger.debug("[event_graph] 项目情绪词库导入失败，回退内置词表：%s", e)
    return _FALLBACK_BULLISH, _FALLBACK_BEARISH


def event_direction(text) -> str:
    """标题情感强度五档：大利好 / 小利好 / 中性 / 小利空 / 大利空（T-286）。

    方向 = 情绪词净命中多数决（平局 → 中性，不硬猜）；
    幅度 = 胜方命中一线强词（涨停/跌停/暴涨/暴跌/爆雷/退市等）或净命中 ≥ 2 → 「大」，
          单命中且无强词 → 「小」。纯文本启发式，口径随 ``basis`` 对用户披露，非收益预测。
    """
    s = str(text or "")
    if not s:
        return NEUTRAL
    pos, neg = _word_lists()
    n_pos = sum(1 for w in pos if w and w in s)
    n_neg = sum(1 for w in neg if w and w in s)
    strong_pos = any(w and w in s for w in _STRONG_BULLISH)
    strong_neg = any(w and w in s for w in _STRONG_BEARISH)
    if strong_pos and n_pos == 0:
        n_pos = 1  # 强词保底计 1：词表可能漏收该词（如「跌停」不在 _news_io 负面表）
    if strong_neg and n_neg == 0:
        n_neg = 1
    if n_pos > n_neg:
        return BIG_BULLISH if (strong_pos or n_pos - n_neg >= 2) else SMALL_BULLISH
    if n_neg > n_pos:
        return BIG_BEARISH if (strong_neg or n_neg - n_pos >= 2) else SMALL_BEARISH
    return NEUTRAL


def match_concepts(text, concept_names) -> list:
    """在文本里找出命中的概念名（**长串优先**，重叠的不重复计）。

    先按长度降序匹配，命中后把该片段从待匹配文本里「挖掉」，避免
    「半导体设备」命中后「半导体」再次命中同一次提及。
    """
    s = str(text or "")
    if not s:
        return []
    names = sorted({str(n) for n in (concept_names or []) if n and len(str(n)) >= 2},
                   key=len, reverse=True)
    hits = []
    remaining = s
    for n in names:
        if n in remaining:
            hits.append(n)
            remaining = remaining.replace(n, "\u3000")
    return hits


def build_transmission(titles, concept_index, pre_matched_concepts=None) -> dict:
    """把一批标题 + 概念成分股索引 → 受益标的排行。

    ``concept_index``：``{概念名: [{"code","name"}, ...]}``。
    ``titles``：``[(标题, 日期)]`` 或 ``[标题]``。
    ``pre_matched_concepts``：可选，外部已匹配的概念名集合（如政策正文/标题的本地行业命中）。
        提供时优先用它和索引键求交，标题是否含概念词不再作为命中前提；未提供时行为完全不变。

    返回 ``{"status","basis","disclaimer","entries":[...],"members_unavailable":[...]}``。
    """
    if not isinstance(concept_index, dict) or not concept_index:
        return {"status": "unavailable",
                "reason": "概念成分股索引不可用（未取到真实概念数据）",
                "entries": [], "members_unavailable": []}

    norm = []
    for t in (titles or []):
        if isinstance(t, (list, tuple)):
            norm.append((str(t[0] or ""), str(t[1]) if len(t) > 1 and t[1] else ""))
        elif t:
            norm.append((str(t), ""))
    if not norm:
        return {"status": "unavailable", "reason": "没有可分析的标题",
                "entries": [], "members_unavailable": []}

    names = list(concept_index.keys())
    acc: dict = {}
    missing_members: set = set()
    hit_concepts: set = set()

    # 外部预匹配（如政策正文/标题的本地行业命中）：与索引键求交后直接作为命中概念。
    # 去重且保留传入顺序；不在 names 里的概念被忽略（不编造标的、不进 hit_concepts）。
    # 未提供时仍走原 match_concepts(title, names)，默认零回归。
    pre_matched = None
    if pre_matched_concepts is not None:
        pre_matched = list(dict.fromkeys(
            str(c) for c in pre_matched_concepts if c and str(c).strip()
        ))

    for title, date in norm:
        if pre_matched is not None:
            matched = [c for c in pre_matched if c in names]
        else:
            matched = match_concepts(title, names)
        if not matched:
            continue
        direction = event_direction(title)
        for c in matched:
            hit_concepts.add(c)
            members = concept_index.get(c)
            if not members:
                missing_members.add(c)
                continue
            for m in members:
                if not isinstance(m, dict):
                    continue
                code = str(m.get("code") or "").strip()
                mname = str(m.get("name") or "").strip()
                if not code:
                    continue
                direct = bool(mname) and len(mname) >= MIN_NAME_LEN and mname in title
                rec = acc.setdefault(code, {"code": code, "name": mname or code,
                                            "score": 0, "concepts": set(),
                                            "evidence": [], "direct": False,
                                            "strength_sum": 0})
                rec["score"] += 3 if direct else 1
                rec["direct"] = rec["direct"] or direct
                rec["concepts"].add(c)
                rec["strength_sum"] += STRENGTH_WEIGHT.get(direction, 0)
                if title not in rec["evidence"]:
                    rec["evidence"].append(title[:80])
                if date and date not in (rec.get("dates") or []):
                    rec.setdefault("dates", []).append(date)

    entries = []
    for rec in acc.values():
        rec["direction"] = _strength_label(rec.pop("strength_sum"))
        rec["concepts"] = sorted(rec["concepts"])
        rec["evidence"] = rec["evidence"][:3]
        entries.append(rec)
    entries.sort(key=lambda r: (-r["score"], r["code"]))

    basis = (
        "关联度 = 文本共现（概念命中 ×1；个股与概念同标题点名 ×3）；"
        "方向 = 情绪词净强度五档（大/小 × 利好/利空：一线强词或净命中 ≥2 记「大」，"
        "单命中记「小」，多条标题按 +2/+1/-1/-2 加权合成）"
    )
    if pre_matched_concepts is not None:
        basis += "；概念命中来自政策正文/标题的本地行业命中（外部预匹配）"

    return {
        "status": "ok" if entries else "empty",
        "reason": "" if entries else "标题里没有命中任何已知概念",
        "basis": basis,
        "disclaimer": "关联度仅为文本统计，不代表受益程度，更不是收益预测；请自行判断。",
        "n_titles": len(norm),
        "concepts_hit": sorted(hit_concepts),
        "members_unavailable": sorted(missing_members),
        "entries": entries,
    }


# ───────────────────── 展示层（纯函数：配色/拼接/截断可单测） ─────────────────────
# A 股习惯配色 DIR_COLOR / dir_color 来自 event_levels 单一真理源（勿在此重定义）

# 证据标题在界面上的截断长度
EVIDENCE_LEN = 64


def display_rows(res, limit: int = 30, evidence_len: int = EVIDENCE_LEN) -> list:
    """把 ``build_transmission`` 的结果转成**展示行**（纯函数，无副作用、不触网）。

    只做呈现——配色 / 概念拼接 / 标题截断 / 缺字段兜底；**不改分数、不新增标的信息**。
    非 dict 的行直接跳过（不猜）；``evidence`` 取第一条并截断。
    """
    out = []
    for r in ((res or {}).get("entries") or []):
        if not isinstance(r, dict):
            continue
        code = str(r.get("code") or "")
        d = str(r.get("direction") or NEUTRAL)
        ev = r.get("evidence") or []
        first = str(ev[0]) if ev else ""
        out.append({
            "name": str(r.get("name") or code or "—"),
            "code": code,
            "score": r.get("score", 0),
            "direction": d,
            "dir_color": dir_color(d),
            "concepts": "、".join(str(c) for c in (r.get("concepts") or [])) or "—",
            "evidence": first[:evidence_len],
            "direct": bool(r.get("direct")),
        })
        if len(out) >= limit:
            break
    return out


# ─────────────────────────── 取数层（best-effort） ───────────────────────────
def fetch_concept_names():
    """东财概念板块**名称列表**；失败返回 ``None``（不退回内置题材表）。"""
    try:
        from modules.fetcher import StockFetcher
        df = StockFetcher().get_concept_list()
    except Exception as e:  # noqa: BLE001
        logger.info("[event_graph] 概念列表取数失败: %s", e)
        return None
    if df is None or getattr(df, "empty", True):
        return None
    col = None
    for c in df.columns:
        if "名称" in str(c) or str(c).lower() in ("name", "concept", "板块名称"):
            col = c
            break
    if col is None:
        return None
    return [str(v).strip() for v in df[col].tolist() if str(v).strip()]


def fetch_concept_members(concept: str):
    """概念成分股 → ``[{"code","name"}, ...]``；失败返回 ``None``（不等于「无成分股」）。"""
    try:
        from modules.fetcher import StockFetcher
        df = StockFetcher().get_concept_stocks(concept)
    except Exception as e:  # noqa: BLE001
        logger.info("[event_graph] 概念成分取数失败(%s): %s", concept, e)
        return None
    if df is None:
        return None
    if getattr(df, "empty", True):
        return []
    c_code = next((c for c in df.columns if "代码" in str(c) or str(c).lower() == "code"), None)
    c_name = next((c for c in df.columns if "名称" in str(c) or str(c).lower() == "name"), None)
    if c_code is None:
        return None
    out = []
    for _, r in df.iterrows():
        code = str(r.get(c_code) or "").strip()
        if not code:
            continue
        out.append({"code": code.zfill(6) if code.isdigit() else code,
                    "name": (str(r.get(c_name)).strip() if c_name else "")})
    return out


def build_index_for_titles(titles, max_concepts: int = 8, fetch_members=None) -> dict:
    """只对**标题里真正命中**的概念去拉成分股（避免把几百个概念全拉一遍）。

    ``fetch_members`` 可注入（默认 ``fetch_concept_members``），便于离线测试。
    """
    fn = fetch_members or fetch_concept_members
    names = fetch_concept_names()
    if not names:
        return {}
    probe = [str(t[0] if isinstance(t, (list, tuple)) else t or "") for t in (titles or [])]
    hit: list = []
    for t in probe:
        for c in match_concepts(t, names):
            if c not in hit:
                hit.append(c)
    idx: dict = {}
    for c in hit[:max_concepts]:
        members = fn(c)
        if members:
            idx[c] = members
    return idx
