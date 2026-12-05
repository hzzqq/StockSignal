"""modules/market_strength.py — 13 市场强弱一览的数据装配与信号口径。

v1 `pages/13_市场强弱.py` 把三大指数与三路资金面统一归一化到起点=100 叠加，
顶部用信号灯把多线压缩成一个直觉结论。本模块把该页的取数与判定口径抽成
后端可复用的纯数据层，供 v2 `/api/v2/read/market-strength` 使用。

红线：
- 单路取数失败 → 该列缺失（NaN），不影响其余维度；四路全失败返回空表。
- 信号阈值与 v1 一致：综合偏离 > +2 强势 / < -2 弱势 / 其余震荡。
- 信号灯语义与价格色一致（A 股红涨绿跌）：强=红、弱=绿、震荡=琥珀。
- 归一化基线取区间内首个有效值；无有效值返回 None，绝不补 100/0。
"""
from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)

INDEX_KEYS = ("sh000001", "sz399001", "sz399006")
FLOW_KEYS = ("margin_balance", "north_cum", "main_cum")

# 序列元信息（顺序即前端默认展示顺序）
SERIES: tuple[dict, ...] = (
    {"key": "sh000001", "name": "上证指数", "unit": "点"},
    {"key": "sz399001", "name": "深证成指", "unit": "点"},
    {"key": "sz399006", "name": "创业板指", "unit": "点"},
    {"key": "margin_balance", "name": "融资余额", "unit": "亿元"},
    {"key": "north_cum", "name": "北向累计净买额", "unit": "亿元"},
    {"key": "main_cum", "name": "大盘主力累计净流入", "unit": "亿元"},
)
SERIES_META = {s["key"]: s for s in SERIES}
ALL_KEYS = tuple(s["key"] for s in SERIES)


def _norm_date(frame: pd.DataFrame) -> pd.DataFrame:
    """统一日期为 YYYY-MM-DD 字符串；无法解析的行剔除（不臆造数据日）。"""
    if frame is None or frame.empty or "date" not in frame.columns:
        return pd.DataFrame()
    out = frame.copy()
    parsed = pd.to_datetime(out["date"], errors="coerce")
    out = out.loc[parsed.notna()].copy()
    out["date"] = parsed.loc[parsed.notna()].dt.strftime("%Y-%m-%d")
    return out.drop_duplicates(subset=["date"], keep="last")


def build_strength_df(days: int = 180) -> pd.DataFrame:
    """组装市场强弱宽表：date + 三大指数 + 融资余额 + 北向累计 + 大盘主力累计。

    四路取数彼此独立，走共享线程池并发；单路失败/超时 -> None，退化为该列缺失，
    不影响其余维度渲染。全部失败返回空 DataFrame。
    """
    from modules.fetch_parallel import fetch_many
    from modules.linear_trends import (
        get_index_series,
        get_market_cumulative_series,
        get_northbound_history_series,
    )
    from modules.margin_trading import get_margin_trading_data

    res = fetch_many(
        [
            ("idx", lambda: get_index_series(days=days)),
            ("mg", lambda: get_margin_trading_data(days=days)),
            ("nb", get_northbound_history_series),
            ("mc", lambda: get_market_cumulative_series(days=days)),
        ]
    )
    empty = pd.DataFrame()
    idx = res.get("idx") if res.get("idx") is not None else empty
    mg = res.get("mg") if res.get("mg") is not None else empty
    nb = res.get("nb") if res.get("nb") is not None else empty
    mc = res.get("mc") if res.get("mc") is not None else empty

    frames: list[pd.DataFrame] = []
    idx = _norm_date(idx)
    if not idx.empty:
        frames.append(idx[[c for c in ("date",) + INDEX_KEYS if c in idx.columns]])

    mg = _norm_date(mg.rename(columns={"日期": "date"}) if "日期" in mg.columns else mg)
    if not mg.empty and "total_rzye" in mg.columns:
        m = pd.DataFrame({
            "date": mg["date"],
            "margin_balance": pd.to_numeric(mg["total_rzye"], errors="coerce") / 1e8,
        })
        frames.append(m)

    nb = _norm_date(nb)
    if not nb.empty and "cumulative_yi" in nb.columns:
        frames.append(pd.DataFrame({
            "date": nb["date"],
            "north_cum": pd.to_numeric(nb["cumulative_yi"], errors="coerce"),
        }))

    mc = _norm_date(mc)
    if not mc.empty and "cumulative" in mc.columns:
        frames.append(pd.DataFrame({
            "date": mc["date"],
            "main_cum": pd.to_numeric(mc["cumulative"], errors="coerce"),
        }))

    if not frames:
        return pd.DataFrame()
    df = frames[0]
    for f in frames[1:]:
        df = df.merge(f, on="date", how="outer")
    return df.sort_values("date").reset_index(drop=True)


def _numeric(series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def normalize_deviation(series) -> pd.Series | None:
    """区间归一化偏离：首值=100 → dev = last/first*100 - 100。

    返回与输入等长的偏离序列（用于历史分位）；首值缺失/为 0 或样本不足返回 None。
    """
    s = _numeric(series)
    if len(s) < 2:
        return None
    first = s.iloc[0]
    if pd.isna(first) or first == 0:
        return None
    return s / first * 100.0 - 100.0


def strength_signal(df: pd.DataFrame, keys: list[str] | tuple[str, ...] | None = None) -> dict | None:
    """按所选序列计算综合强弱信号（与 v1 `_strength_signal` 同口径）。

    返回 ``{"level", "label", "avg_dev", "details": [...]}``；样本不足返回 None。
    """
    if df is None or df.empty:
        return None
    picked = list(keys) if keys else list(ALL_KEYS)
    details: list[dict] = []
    devs: list[float] = []
    for k in picked:
        if k not in df.columns:
            continue
        s = _numeric(df[k])
        if len(s) < 2:
            continue
        first, last = s.iloc[0], s.iloc[-1]
        if pd.isna(first) or first == 0 or pd.isna(last):
            continue
        norm = float(last) / float(first) * 100.0
        dev = norm - 100.0
        devs.append(dev)
        details.append({
            "key": k,
            "name": SERIES_META.get(k, {}).get("name", k),
            "norm": round(norm, 2),
            "dev": round(dev, 2),
        })
    if not devs:
        return None
    avg = sum(devs) / len(devs)
    if avg > 2:
        level, label = "strong", "强势"
    elif avg < -2:
        level, label = "weak", "弱势"
    else:
        level, label = "range", "震荡"
    return {
        "level": level,
        "label": label,
        "avg_dev": round(avg, 2),
        "details": details,
    }


def strength_percentile(df: pd.DataFrame, keys: list[str] | tuple[str, ...] | None = None) -> float | None:
    """当前综合偏离在所选区间内的历史百分位（0-100）。

    与 signal 同口径：各序列按区间首值归一化，逐日取均值得到综合偏离序列，
    再求最新值在历史中的相对位置。样本不足返回 None（不补 50）。
    """
    if df is None or df.empty:
        return None
    picked = list(keys) if keys else list(ALL_KEYS)
    comps: list[pd.Series] = []
    for k in picked:
        if k not in df.columns:
            continue
        dev = normalize_deviation(df[k])
        if dev is not None:
            # 保留原始索引，concat 按日期行对齐；提前 dropna 会错位不同序列的日期。
            comps.append(dev)
    if len(comps) < 2:
        return None
    aligned = pd.concat(comps, axis=1)
    comp = aligned.mean(axis=1).dropna()
    if comp.empty:
        return None
    cur = comp.iloc[-1]
    below = int((comp < cur).sum())
    return round(below / len(comp) * 100.0, 1)
