"""
modules/analysis_engine.py
------------------------
个股深度分析的「纯逻辑」层：不依赖 Streamlit，可被前端页面和后台任务同时调用。

所有耗时操作（行情、新闻、信号）都包在 try/except 中；失败时把提示写入
result["_warnings"] 而不是直接 st.warning，保证在 CLI/后台/Streamlit 三种环境都能跑。
"""
from __future__ import annotations  # noqa: I001

from datetime import datetime, timedelta  # noqa: F401
from typing import Any, Dict, List, Tuple  # noqa: UP035

import numpy as np
import pandas as pd

from modules.time_utils import now_cst
from modules.fetcher import StockFetcher
from modules.page_utils import get_fetcher
from modules.cleaner import DataCleaner
from modules.technical import full_analysis as technical_full_analysis
from modules.signal import SignalEngine
from modules.news import NewsFetcher, SentimentAnalyzer
from modules.colors import RED, GREEN, AMBER
from modules.format_helpers import to_float, clamp
from concurrent.futures import ThreadPoolExecutor  # noqa: F401


# 分析结果 TTL 缓存：避免重复抓取行情/新闻，显著提速（默认 90 秒）
import time as _time
import logging

logger = logging.getLogger(__name__)

_ANALYSIS_CACHE: Dict[str, Any] = {}  # noqa: UP006
_ANALYSIS_TTL = 90.0


def _verdict_color(composite: float):
    """根据综合评分返回 (信号文案, 颜色, css_class)。"""
    if composite >= 70:
        return "看多", RED, "win"
    elif composite <= 40:
        return "看空", GREEN, "weak"
    return "持有", AMBER, "mid"


def _calc_trade_levels(current_price: float, df: pd.DataFrame, support: float, resistance: float):
    """基于 ATR 与支撑/压力计算入场/目标/止损价。

    实现统一维护在 ``modules.stock_analysis_helpers._calc_trade_levels``（单一来源），
    本函数仅做委托，避免两份逻辑漂移（R3 / DRY）。
    """
    from modules.stock_analysis_helpers import _calc_trade_levels as _impl
    return _impl(current_price, df, support, resistance)


def _board(code: str) -> str:
    """由代码派生板块。委托统一判定 modules.market_utils.board_name（DRY）。"""
    from modules.market_utils import board_name
    return board_name(code)


def _sector_analysis(industry_kws: str, fetcher: StockFetcher, ticker: str | None = None) -> Dict[str, Any]:  # noqa: UP006
    """判断个股主板块及走势，并给出同板块个股对比，供「板块分析」模块。

    返回 {
      name, full_name, change_pct, label, rank, total,
      peer_rank, peer_total, peer_avg_change, peer_median_change,
      top_peers, better_peers, is_leader, sector_leader,
    }：
      - name/full_name  主板块名（清理后/原始）
      - change_pct      该板块实时涨跌幅（%）
      - label           领涨/走强/走弱/领跌
      - rank/total      该板块在全市场板块中的涨幅排名
      - peer_rank       目标股在板块内涨幅排名（1-based）
      - peer_total      板块成分股总数
      - peer_avg_change 板块成分股平均涨跌幅
      - peer_median_change 板块成分股涨跌幅中位数
      - top_peers       板块涨幅前 5（{code,name,change_pct,market_cap}）
      - better_peers    涨幅比目标股高的前 5 只个股
      - is_leader       目标股是否为板块涨幅第一
      - sector_leader   板块涨幅第一的成分股
    网络不可用时返回基础占位，不抛异常。
    """
    def _clean_industry(name: str) -> str:
        """清理东方财富行业名中的罗马数字后缀，使其与板块名对齐。"""
        if not name:
            return name
        # 去掉 Ⅱ、Ⅲ、Ⅰ 等后缀，以及"及其他"
        for suffix in ["Ⅲ", "Ⅱ", "Ⅰ", "及其他"]:
            if name.endswith(suffix):
                name = name[: -len(suffix)]
        return name.strip()

    kws = [k.strip() for k in (industry_kws or "").split(",") if k.strip()]
    industry = _clean_industry(kws[0]) if kws else ""
    out: Dict[str, Any] = {  # noqa: UP006
        "name": industry or "—",
        "full_name": industry or "—",
        "change_pct": None,
        "label": "—",
        "rank": None,
        "total": None,
        "peer_rank": None,
        "peer_total": None,
        "peer_avg_change": None,
        "peer_median_change": None,
        "top_peers": [],
        "better_peers": [],
        "is_leader": False,
        "sector_leader": None,
        "board_type": "行业",
    }
    if not kws:
        return out
    try:
        sectors = fetcher.get_sector_list()
        if sectors is None or (hasattr(sectors, "empty") and sectors.empty):
            return out
        name_col = "sector" if "sector" in sectors.columns else sectors.columns[0]
        chg_col = next((c for c in sectors.columns if "change" in c.lower()), None)
        if chg_col is None:
            return out

        # 1) 精确匹配（清理后）
        cleaned = sectors[name_col].astype(str).apply(_clean_industry)
        sec = sectors[cleaned == industry]
        # 2) 包含匹配
        if sec.empty:
            sec = sectors[sectors[name_col].astype(str).str.contains(industry, na=False, regex=False)]
        # 3) 关键词任一包含
        if sec.empty:
            sec = sectors[sectors[name_col].astype(str).str.contains("|".join(kws), na=False, regex=True)]
        if sec.empty:
            sec = sectors[sectors[name_col].astype(str).apply(
                lambda x: any(k in x for k in kws))]
        # 行业板块未命中 → 退而求其次匹配概念板块（提升「板块数据获取不到」场景的命中率）
        use_concept = False
        if sec.empty:
            try:
                concepts = fetcher.get_concept_list()
                if concepts is not None and not concepts.empty:
                    c_name = "sector" if "sector" in concepts.columns else concepts.columns[0]
                    c_cleaned = concepts[c_name].astype(str).apply(_clean_industry)
                    csec = concepts[c_cleaned == industry]
                    if csec.empty:
                        csec = concepts[concepts[c_name].astype(str).str.contains(industry, na=False, regex=False)]
                    if csec.empty:
                        csec = concepts[concepts[c_name].astype(str).str.contains("|".join(kws), na=False, regex=True)]
                    if csec.empty:
                        csec = concepts[concepts[c_name].astype(str).apply(lambda x: any(k in x for k in kws))]
                    if not csec.empty:
                        sec = csec
                        sectors = concepts
                        name_col = c_name
                        chg_col = next((c for c in concepts.columns if "change" in c.lower()), None)
                        if chg_col is None:
                            # 概念列表无涨跌幅列时无法排名，直接返回占位，避免 sec.iloc[0][None] 抛 KeyError
                            return out
                        cleaned = c_cleaned
                        use_concept = True
                        out["board_type"] = "概念"
            except Exception as e:
                logger.warning(f"[analysis_engine] 处理异常: {e}")
                pass
        if sec.empty:
            return out

        chg = float(sec.iloc[0][chg_col])
        out["change_pct"] = chg
        out["label"] = ("领涨" if chg >= 1.5 else "走强" if chg >= 0
                        else "走弱" if chg > -1.5 else "领跌")
        ranked = sectors.sort_values(chg_col, ascending=False).reset_index(drop=True)
        sector_full_name = str(sec.iloc[0][name_col])
        out["full_name"] = sector_full_name
        # 排名按清理后的名或全名匹配 —— 必须在 ranked 上重算清理名，
        # 否则 cleaned 保留原 sectors 索引、ranked 是 reset_index 后的新索引，
        # 按标签对齐会选到「原始位置」匹配行而非「排序位置」匹配行，导致排名错乱（锐评 R9）。
        ranked_clean = ranked[name_col].astype(str).apply(_clean_industry)
        idx = ranked_clean[ranked_clean == _clean_industry(sector_full_name)].index
        if len(idx) == 0:
            idx = ranked[ranked[name_col].astype(str).str.contains(industry, na=False)].index
        if len(idx):
            out["rank"] = int(idx[0]) + 1
            out["total"] = len(ranked)

        # 2) 同板块成分股对比（需要目标代码）
        if ticker:
            try:
                peers = (fetcher.get_concept_stocks(sector_full_name)
                         if use_concept else fetcher.get_sector_stocks(sector_full_name))
                if peers is not None and not peers.empty:
                    peers = peers.copy()
                    peers["change_pct"] = pd.to_numeric(peers["change_pct"], errors="coerce")
                    peers["market_cap"] = pd.to_numeric(peers["market_cap"], errors="coerce")
                    peers = peers.dropna(subset=["change_pct"])
                    peers = peers.sort_values("change_pct", ascending=False).reset_index(drop=True)
                    out["peer_total"] = len(peers)
                    if len(peers):
                        out["peer_avg_change"] = float(peers["change_pct"].mean())
                        out["peer_median_change"] = float(peers["change_pct"].median())
                        out["top_peers"] = [
                            {
                                "code": str(p.get("code", "")).zfill(6),
                                "name": str(p.get("name", "")),
                                "change_pct": float(p.get("change_pct", 0)),
                                "market_cap": (float(p.get("market_cap", 0)) if pd.notna(p.get("market_cap")) else None),
                            }
                            for p in peers.head(5).to_dict("records")
                        ]
                        leader = peers.iloc[0]
                        out["sector_leader"] = {
                            "code": str(leader.get("code", "")).zfill(6),
                            "name": str(leader.get("name", "")),
                            "change_pct": float(leader.get("change_pct", 0)),
                        }
                        # 目标股在板块内排名
                        t = str(ticker).strip().zfill(6)
                        match = peers[peers["code"].astype(str).str.strip().str.zfill(6) == t]
                        if not match.empty:
                            rank = int(match.index[0]) + 1
                            out["peer_rank"] = rank
                            out["is_leader"] = rank == 1
                            if rank > 1:
                                out["better_peers"] = [
                                    {
                                        "code": str(p.get("code", "")).zfill(6),
                                        "name": str(p.get("name", "")),
                                        "change_pct": float(p.get("change_pct", 0)),
                                        "market_cap": (float(p.get("market_cap", 0)) if pd.notna(p.get("market_cap")) else None),
                                    }
                                    for p in peers.iloc[:rank - 1].head(5).to_dict("records")
                                ]
            except Exception as e:
                logger.warning(f"[analysis_engine] 处理异常: {e}")
                # 成分股获取失败不阻塞主板块分析返回
                pass
    except Exception as e:
        logger.warning(f"[analysis_engine] 处理异常: {e}")
        pass
    return out


def _sentiment_counts(news_df: pd.DataFrame, sa: SentimentAnalyzer, limit: int = 12) -> Tuple[List[Dict[str, Any]], float, float]:  # noqa: UP006
    """对新闻做情绪分析，返回 (news_rows, pos_pct, neg_pct)。"""
    news_rows: List[Dict[str, Any]] = []  # noqa: UP006
    pos_n = neg_n = neu_n = 0
    if news_df is not None and not news_df.empty:
        for _, row in news_df.head(limit).iterrows():
            title = str(row.get("title", ""))
            sent = sa.analyze_news(title, str(row.get("content", "")))
            lab = sent.get("sentiment", "中性")
            if lab == "正面":
                pos_n += 1
            elif lab == "负面":
                neg_n += 1
            else:
                neu_n += 1
            news_rows.append({
                "date": row.get("date"),
                "title": title,
                "sentiment": lab,
                "score": sent.get("score", 0),
            })
        total_n = max(1, pos_n + neg_n + neu_n)
        return news_rows, pos_n / total_n * 100, neg_n / total_n * 100
    return news_rows, 0.0, 0.0


def run_analysis(ticker: str, fetcher: StockFetcher | None = None, _use_cache: bool = True) -> Dict[str, Any]:  # noqa: UP006
    """个股深度分析核心逻辑（纯 Python，无 Streamlit）。"""
    ticker = str(ticker).strip().zfill(6)
    # TTL 缓存：同一 ticker 90 秒内直接返回，避免重复抓取（提速关键）
    if _use_cache:
        _hit = _ANALYSIS_CACHE.get(ticker)
        if _hit is not None and (_time.time() - _hit[0]) < _ANALYSIS_TTL:
            return _hit[1]

    if fetcher is None:
        fetcher = get_fetcher()

    messages: List[str] = []  # noqa: UP006
    ticker = str(ticker).strip().zfill(6)

    # 基础信息
    stock_name = fetcher.get_stock_name(ticker) or ticker
    _code, _name = fetcher.get_stock_basic(ticker)
    display_name = _name or stock_name or ticker

    # 与板块列表对齐的清理后行业名（去掉"Ⅱ"/"Ⅲ"/"Ⅰ"/"及其他"）
    def _clean_industry_name(name: str) -> str:
        if not name:
            return name
        for suffix in ["Ⅲ", "Ⅱ", "Ⅰ", "及其他"]:
            if name.endswith(suffix):
                name = name[: -len(suffix)]
        return name.strip()

    # 并行抓取：基本面 / 行业关键词 / 实时行情 / 日线（互不依赖，并发提速）
    today = now_cst().date()
    start_str = (today - timedelta(days=365)).strftime("%Y-%m-%d")
    end_str = today.strftime("%Y-%m-%d")

    def _fetch_fund():
        try:
            return fetcher.get_fundamentals(ticker)
        except Exception as e:
            logger.warning(f"[analysis_engine] 处理异常: {e}")
            messages.append(f"基本面获取失败：{str(e)[:80]}")
            return {}
    def _fetch_kws():
        try:
            return fetcher.get_stock_keywords(ticker, top_k=3)
        except Exception as e:
            logger.warning(f"[analysis_engine] 处理异常: {e}")
            messages.append(f"行业关键词获取失败：{str(e)[:80]}")
            return ""
    def _fetch_rt():
        try:
            return fetcher.get_realtime_quote(ticker, as_index=False)  # T-1306 个股行情
        except Exception as e:
            logger.warning(f"[analysis_engine] 处理异常: {e}")
            messages.append(f"实时行情获取失败：{str(e)[:80]}")
            return None
    def _fetch_daily():
        try:
            return fetcher.get_daily(ticker, start=start_str, end=end_str)
        except Exception as e:
            logger.warning(f"[analysis_engine] 处理异常: {e}")
            messages.append(f"行情获取失败：{str(e)[:80]}")
            return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])

    # R88：改用共享有界线程池 fetch_many（4 个 fetch 均已内部 try/except 兜底，
    # 异常项 fetch_many 置 None 不影响语义；消除每次调用新建 ThreadPoolExecutor）
    from modules.fetch_parallel import fetch_many
    _batch = fetch_many(
        [
            ("fund", _fetch_fund),
            ("kws", _fetch_kws),
            ("rt", _fetch_rt),
            ("daily", _fetch_daily),
        ],
        max_workers=4,
        # timeout 不传：默认 CALL_TIMEOUT_CAP(12)，恒 > 底层网络超时(10)，线程回池不泄漏
    )
    _fundamentals = _batch.get("fund") or {}
    _kws = _batch.get("kws") or ""
    _rt = _batch.get("rt")
    _raw_df = _batch.get("daily") if _batch.get("daily") is not None else pd.DataFrame(
        columns=["date", "open", "high", "low", "close", "volume"]
    )

    fundamentals = _fundamentals
    industry = (fundamentals.get("industry") or "").strip() or "—"
    industry_for_sector = _clean_industry_name(industry) if industry != "—" else ""
    industry_kws = _kws

    # 实时行情（本地 fetcher 直接拉取，避免后台调用 session.api_quote）
    quote_src = "新浪财经" if _rt else "本地 fetcher"
    rt = _rt
    if isinstance(rt, dict) and rt.get("current"):
        # NaN / None 安全：行情接口的 current / prev_close 可能是 NaN 或缺失，
        # 裸 float() + 减法会把 NaN 泄漏进 change_pct（页面显示 "nan%"）。
        current_price = to_float(rt["current"], default=None)
        prev_close = to_float(rt.get("prev_close"), default=current_price)
        if current_price is None or prev_close in (None, 0):
            change_pct = 0.0
        else:
            change_pct = (current_price - prev_close) / prev_close * 100
    else:
        rt = None
        current_price = None
        prev_close = None
        change_pct = 0.0

    # 日线行情（本地 fetcher 直接拉取）
    data_src = "本地四级降级链"
    df = DataCleaner.full_pipeline(_raw_df)

    # 技术面
    technical = technical_full_analysis(df)
    trend = technical.get("trend", {})
    momentum = technical.get("momentum", {})
    volume_info = technical.get("volume", {})
    patterns = technical.get("patterns", []) or []

    # 信号引擎
    keywords = [k.strip() for k in (industry_kws or "").split(",") if k.strip()] or [display_name]
    signal = SignalEngine().evaluate(
        ticker, keywords, date=None,
        sector_name=(industry_for_sector if industry_for_sector else None),
        df=df,
    )

    tech_score = float(signal.get("price_score", 50))
    news_score = float(signal.get("event_score", 50))
    macro_score = float(signal.get("macro_score", 50))
    vol_score = float(volume_info.get("volume_price_score", 50)) if "error" not in volume_info else 50.0

    sector_score = float(signal.get("sector_score", 55))
    tech_profile = signal.get("technical_profile",
                                {"short": 50, "mid": 50, "long": 50, "trend": 50, "composite": 50})
    # 五维加权：技术0.25 / 情绪0.22 / 量能0.18 / 宏观0.15 / 板块0.20
    # NaN 安全：clamp 必须在 int(round) 之前——任一维度为 NaN 时旧写法
    # `int(round(nan))` 会抛 "cannot convert float NaN to integer" 崩溃整页。
    composite = int(round(clamp(
        tech_score * 0.25 + news_score * 0.22 + vol_score * 0.18
        + macro_score * 0.15 + sector_score * 0.20, 0, 100)))
    verdict, verdict_color, verdict_cls = _verdict_color(composite)

    # 新闻 / 情绪
    try:
        news_df = NewsFetcher().fetch(keyword=display_name, source="auto", limit=50)
    except Exception as e:
        logger.warning(f"[analysis_engine] 处理异常: {e}")
        messages.append(f"新闻抓取失败：{str(e)[:80]}")
        news_df = pd.DataFrame(columns=["date", "title", "content", "source", "url"])

    sa = SentimentAnalyzer()
    news_rows, pos_pct, neg_pct = _sentiment_counts(news_df, sa)

    # 支撑 / 压力（重写：不再用 60 日绝对最低/最高，而是真实可交易区间）
    if current_price is None:
        current_price = float(df.iloc[-1]["close"])
    recent20 = df.tail(20)
    recent60 = df.tail(60)
    swing_low_20 = float(recent20["low"].min())
    swing_high_20 = float(recent20["high"].max())
    # ATR（真实波动率）
    _hi = df["high"]; _lo = df["low"]; _cl = df["close"]  # noqa: E702
    _tr = pd.concat([
        (_hi - _lo),
        (_hi - _cl.shift(1)).abs(),
        (_lo - _cl.shift(1)).abs(),
    ], axis=1).max(axis=1)
    _atr = float(_tr.rolling(14).mean().iloc[-1]) if len(_tr) >= 14 else current_price * 0.025
    if np.isnan(_atr) or _atr <= 0:
        _atr = current_price * 0.025
    # 关键均线（仅取低于现价的，作为支撑参考）
    _ma20v = float(df["close"].rolling(20).mean().iloc[-1]) if len(df) >= 20 else current_price
    _ma60v = float(df["close"].rolling(60).mean().iloc[-1]) if len(df) >= 60 else current_price
    _sup_cands = [swing_low_20, current_price - 1.2 * _atr]
    if _ma20v < current_price:
        _sup_cands.append(_ma20v)
    if _ma60v < current_price:
        _sup_cands.append(_ma60v)
    support = max(_sup_cands)
    support = min(support, current_price * 0.98)  # 安全护栏：支撑必须低于现价
    # 压力：近期摆动高点 / ATR 上沿 / 60 日高点（取最高者，且不低于现价 2%）
    _res_cands = [swing_high_20, current_price + 1.2 * _atr, float(recent60["high"].max())]
    resistance = max(_res_cands)
    resistance = max(resistance, current_price * 1.02)
    entry_price, target_price, stop_price, atr14 = _calc_trade_levels(current_price, df, support, resistance)

    last = df.iloc[-1]
    ma20 = float(last.get("ma20", last["close"])) if "ma20" in df.columns else float(last["close"])
    deviation = (last["close"] - ma20) / ma20 * 100 if ma20 else 0.0

    lo52 = float(df["low"].min())
    hi52 = float(df["high"].max())
    pos52 = (last["close"] - lo52) / (hi52 - lo52) * 100 if hi52 > lo52 else 50.0

    ma5v = float(df["close"].rolling(5).mean().iloc[-1]) if len(df) >= 5 else float(last["close"])
    ma10v = float(df["close"].rolling(10).mean().iloc[-1]) if len(df) >= 10 else float(last["close"])
    ma20v = float(df["close"].rolling(20).mean().iloc[-1]) if len(df) >= 20 else float(last["close"])
    trapped = float(df["high"].tail(120).max()) if len(df) >= 20 else float(hi52)

    vol_now = float(df["volume"].iloc[-1])
    vol_prev = float(df["volume"].iloc[-2]) if len(df) >= 2 else vol_now
    vol_avg = float(df["volume"].tail(20).mean())
    vol_chg = (vol_now - vol_prev) / vol_prev * 100 if vol_prev else 0.0

    q_open = float(rt["open"]) if isinstance(rt, dict) and rt.get("open") else None
    q_high = float(rt["high"]) if isinstance(rt, dict) and rt.get("high") else None
    q_low = float(rt["low"]) if isinstance(rt, dict) and rt.get("low") else None
    q_prev = float(rt["prev_close"]) if isinstance(rt, dict) and rt.get("prev_close") else None
    q_amount = float(rt["amount"]) if isinstance(rt, dict) and rt.get("amount") else None

    board = _board(ticker)
    # 板块分析：主板块 + 实时走势 + 全市场排名 + 同板块个股对比（用真实行业名匹配）
    sector_analysis = _sector_analysis(
        industry_for_sector if industry_for_sector else industry_kws, fetcher, ticker=ticker
    )

    if verdict == "看多":
        position_advice = (
            f"分批低吸，建议首仓在现价附近，回踩 ¥{entry_price:.2f} 补第二笔；"
            f"目标 ¥{target_price:.2f} 分批兑现，止损 ¥{stop_price:.2f}"
        )
    elif verdict == "看空":
        position_advice = (
            f"轻仓观望，等待企稳；若已持仓建议逢高减仓，"
            f"反弹目标 ¥{target_price:.2f} 附近减仓，止损 ¥{stop_price:.2f}"
        )
    else:
        position_advice = (
            f"区间波段，半仓操作；回踩 ¥{entry_price:.2f} 可低吸，"
            f"目标 ¥{target_price:.2f} 分批兑现，跌破止损 ¥{stop_price:.2f} 纪律离场"
        )

    result = {
        "ticker": ticker,
        "display_name": display_name,
        "industry": industry,
        "current_price": current_price,
        "prev_close": prev_close,
        "change_pct": change_pct,
        "df": df,
        "technical": technical,
        "trend": trend,
        "momentum": momentum,
        "volume_info": volume_info,
        "patterns": patterns,
        "signal": signal,
        "tech_score": tech_score,
        "news_score": news_score,
        "macro_score": macro_score,
        "vol_score": vol_score,
        "composite": composite,
        "verdict": verdict,
        "verdict_color": verdict_color,
        "verdict_cls": verdict_cls,
        "news_rows": news_rows,
        "pos_pct": pos_pct,
        "neg_pct": neg_pct,
        "support": support,
        "resistance": resistance,
        "entry_price": entry_price,
        "target_price": target_price,
        "stop_price": stop_price,
        "atr14": atr14,
        "deviation": deviation,
        "lo52": lo52,
        "hi52": hi52,
        "pos52": pos52,
        "ma5v": ma5v,
        "ma10v": ma10v,
        "ma20v": ma20v,
        "trapped": trapped,
        "vol_now": vol_now,
        "vol_prev": vol_prev,
        "vol_avg": vol_avg,
        "vol_chg": vol_chg,
        "q_open": q_open,
        "q_high": q_high,
        "q_low": q_low,
        "q_prev": q_prev,
        "q_amount": q_amount,
        "board": board,
        "sector_score": sector_score,
        "sector_analysis": sector_analysis,
        "technical_profile": tech_profile,
        "position_advice": position_advice,
        "data_src": data_src,
        "quote_src": quote_src,
        "_warnings": messages,
    }
    if _use_cache:
        if len(_ANALYSIS_CACHE) > 300:
            _ANALYSIS_CACHE.clear()
        _ANALYSIS_CACHE[ticker] = (_time.time(), result)
    return result