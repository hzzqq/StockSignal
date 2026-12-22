"""modules/lhb.py — 龙虎榜取数与摘要（补空白）。

为什么补：龙虎榜是 A 股最经典的「席位级资金博弈 + 事件驱动」信号源，
但 StockSignal 此前只有板块/个股层面的资金流向，没有席位级别的龙虎榜。
对「事件驱动 + 情绪决策」的定位来说，游资/机构席位动向是直接的证据。

红线：
- 取不到返回 ``None``，**不臆造明细**；所有结果必须带真实交易日。
- 列名按**子串匹配**（akshare 各版本列名会变），匹配不到就返回 None，
  不做"猜一个列出来"的事 —— 猜错列等于给出错误的资金方向，比缺失更危险。
- **请求日 ≠ 数据日**：``fetch_lhb(date)`` 的 date 是"向数据源要哪一天"的
  技术参数（缺省才用今天）；真实**数据日**只能从明细自带的日期列解析
  （见 :func:`data_date`）。对外暴露的日期必须是数据日，绝不用 now() 冒充。
- 双源兜底（v1 ``pages/10_行情看板.py`` :202 ``_load_lhb``）：东财主源 7 日回看
  失败自动切新浪备源逐日回看；每条记录标真实 ``source``，全失败诚实空/None，
  绝不把备源谎称主源、绝不伪造榜单条目。
- 热股榜热度（v1 ``pages/10_行情看板.py`` :248 ``fragment_lhb`` :312-335）：
  ``heat = _anorm + 0.3 * abs(涨跌幅)``，其中 ``_anorm`` 为
  ``abs(买入额) + abs(卖出额)`` 在当批明细内的归一化值（最大值<=0 时全 0），
  保留 2 位小数。
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta

import pandas as pd

from modules.time_utils import now_cst, now_cst_str

logger = logging.getLogger(__name__)

# 真实来源标识（不混用、不谎称）
SOURCE_EASTMONEY = "eastmoney"
SOURCE_SINA = "sina"
SOURCE_LABELS = {SOURCE_EASTMONEY: "东方财富", SOURCE_SINA: "新浪"}
DEFAULT_LOOKBACK_DAYS = 7
SINA_LOOKBACK_DAYS = 4
EM_TIMEOUT = 12.0

CODE_CANDS = ("代码",)
NAME_CANDS = ("名称", "股票名称")
REASON_CANDS = ("上榜原因", "上榜")
PCT_CANDS = ("涨跌幅",)
NET_BUY_CANDS = ("净买额", "净买入", "龙虎榜净买")
AMOUNT_CANDS = ("龙虎榜成交额", "成交额")
# 明细自带的数据日列（东财 TRADE_DATE → 上榜日）
DATE_CANDS = ("上榜日", "交易日期", "上榜日期", "日期")
# 热股榜热度公式所需列（对齐 v1 的 买方金额/卖方金额/涨跌幅）
BUY_CANDS = ("龙虎榜买入额", "买方金额", "买入额", "买入")
SELL_CANDS = ("龙虎榜卖出额", "卖方金额", "卖出额", "卖出")
CLOSE_CANDS = ("收盘价",)
# lhb_records / get_lhb_payload 返回记录的全部键名
RECORD_COLUMNS = (
    "股票代码", "股票名称", "上榜原因",
    "龙虎榜买入额", "龙虎榜卖出额", "龙虎榜净买额", "龙虎榜成交额",
    "涨跌幅", "收盘价", "上榜日",
    "source", "heat",
)


def find_col(df: pd.DataFrame, cands: tuple) -> str | None:
    """按子串找列；找不到返回 None（不猜）。"""
    for c in df.columns:
        for cand in cands:
            if cand in str(c):
                return c
    return None


def _find_col_priority(df: pd.DataFrame, cands: tuple) -> str | None:
    """按候选优先级找列：先认专有列名，再退到泛化子串。"""
    for cand in cands:
        for c in df.columns:
            if cand in str(c):
                return c
    return None


def _to_float(v) -> float | None:
    """数值清洗：NaN/Inf/非法值 → None（不补 0）。"""
    try:
        if v is None:
            return None
        f = float(v)
    except (TypeError, ValueError):  # ui_audit_exempt: 非法数值按缺失，不伪造
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _clean_str(v) -> str | None:
    """字符串清洗：NaN/None/空串 → None。"""
    if v is None:
        return None
    try:
        if isinstance(v, float) and math.isnan(v):
            return None
    except TypeError:  # ui_audit_exempt: 不可比较值按非 NaN 继续清洗
        pass
    s = str(v).strip()
    return s or None


def _norm_date(v: str | None) -> str | None:
    """把 YYYYMMDD / YYYY-MM-DD / YYYY/MM/DD 归一为 YYYYMMDD；非法 → None。"""
    if v is None:
        return None
    s = str(v).strip().replace("-", "").replace("/", "")
    if len(s) >= 8 and s[:8].isdigit():
        return s[:8]
    return None


def data_date(df: pd.DataFrame | None) -> str | None:
    """从明细行里解析**真实数据日**（YYYYMMDD）；解析不出返回 None。

    红线：数据日只能来自明细自带的日期列（东财 TRADE_DATE → 上榜日）。
    明细里没有日期列 / 日期无法解析 → None（调用方据此声明"数据日不可得"），
    **绝不**用 now()/today() 兜底冒充数据日。
    """
    if df is None or getattr(df, "empty", True):
        return None
    # 候选优先级匹配（比 find_col 的列序优先更稳：先认"上榜日"这类专有列名）
    col = None
    for cand in DATE_CANDS:
        for c in df.columns:
            if cand in str(c):
                col = c
                break
        if col is not None:
            break
    if col is None:
        return None
    try:
        parsed = pd.to_datetime(df[col], errors="coerce").dropna()
    except Exception as e:  # noqa: BLE001
        logger.info(f"[lhb] 数据日解析失败: {e}")
        return None
    if parsed.empty:
        return None
    # 单日查询下所有行同一天；若有多个，取最新的一天（明细里真实存在的日期）
    return parsed.max().strftime("%Y%m%d")


def compute_heat(df: pd.DataFrame) -> pd.Series:
    """逐行计算热股榜热度，公式逐字对齐 v1 ``fragment_lhb``（:312-335）。

    ``_amounts = abs(_buy) + abs(_sell)``，``_anorm = _amounts / _amax``
    （``_amax <= 0`` 时全 0），``_heat = _anorm + 0.3 * abs(涨跌幅)``，
    最终 ``round(float(x), 2)``。缺列/非法值按 0 处理（与 v1 一致），
    返回与 ``df.index`` 对齐的 float Series；空 DataFrame 返回空 Series。
    """
    n = len(df)
    if n == 0:
        return pd.Series([], index=df.index, dtype=float)
    buy_col = _find_col_priority(df, BUY_CANDS)
    sell_col = _find_col_priority(df, SELL_CANDS)
    chg_col = _find_col_priority(df, PCT_CANDS)
    amounts: list[float] = []
    chgs: list[float] = []
    for _, r in df.iterrows():
        buy = _to_float(r[buy_col]) if buy_col else None
        sell = _to_float(r[sell_col]) if sell_col else None
        chg = _to_float(r[chg_col]) if chg_col else None
        amounts.append(abs(buy or 0.0) + abs(sell or 0.0))
        chgs.append(abs(chg or 0.0))
    s_amounts = pd.Series(amounts, dtype=float)
    s_chgs = pd.Series(chgs, dtype=float)
    amax = s_amounts.max() if n else 0.0
    anorm = s_amounts / amax if amax > 0 else pd.Series([0.0] * n, dtype=float)
    heat = anorm + 0.3 * s_chgs
    return pd.Series([round(float(x), 2) for x in heat], index=df.index, dtype=float)


def _attach_source_and_heat(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """给规范化后的明细打真实来源标签并计算 heat 字段。"""
    out = df.copy()
    out["source"] = source
    out["heat"] = compute_heat(out).values
    return out


def _canonicalize(
    df: pd.DataFrame,
    *,
    source: str,
    data_date: str | None = None,
) -> pd.DataFrame | None:
    """把东财/新浪原始明细收敛到统一列口径，并清洗 6 位代码。"""
    if df is None or getattr(df, "empty", True):
        return None
    raw = df.copy()
    raw.columns = [str(c).strip() for c in raw.columns]
    out = pd.DataFrame(index=raw.index)
    col_specs = (
        ("股票代码", ("股票代码", "证券代码", "代码")),
        ("股票名称", ("股票名称", "名称", "简称")),
        ("上榜原因", ("上榜原因", "上榜")),
        ("龙虎榜买入额", BUY_CANDS),
        ("龙虎榜卖出额", SELL_CANDS),
        ("龙虎榜净买额", NET_BUY_CANDS),
        ("龙虎榜成交额", ("龙虎榜成交额",)),
        ("涨跌幅", PCT_CANDS),
        ("收盘价", CLOSE_CANDS),
        ("上榜日", DATE_CANDS),
    )
    for canonical, cands in col_specs:
        col = _find_col_priority(raw, cands)
        if col is not None:
            out[canonical] = raw[col].values
    if "股票代码" in out.columns:
        out["股票代码"] = (
            out["股票代码"].astype(str).str.replace("[^0-9]", "", regex=True).str[-6:]
        )
        out = out[out["股票代码"].str.len() == 6].copy()
    if out.empty:
        return None
    if "上榜日" in out.columns:
        out["上榜日"] = (
            out["上榜日"].astype(str).str.replace("-", "", regex=False)
            .str.replace("/", "", regex=False).str[:8]
        )
    elif data_date is not None:
        # 新浪 daily 端点按 date 返回当日榜单：该入参即该响应的真实数据日
        out["上榜日"] = data_date
    return _attach_source_and_heat(out.reset_index(drop=True), source)


def _fetch_em_raw(start: str, end: str, timeout: float | None) -> pd.DataFrame | None:
    """东财主源取数（局部 ssl_bypass + 共享超时执行器，不污染全局 requests）。"""
    try:
        import akshare as ak
    except Exception as e:  # noqa: BLE001
        logger.info(f"[lhb] akshare 不可用: {e}")
        return None
    from modules.ssl_helper import ssl_bypass
    from modules.timeout_exec import run_with_timeout

    def _call():
        with ssl_bypass():
            return ak.stock_lhb_detail_em(start_date=start, end_date=end)

    try:
        return run_with_timeout(_call, timeout=timeout or EM_TIMEOUT)
    except Exception as e:  # noqa: BLE001
        logger.info(f"[lhb] 东财龙虎榜取数失败({start}~{end}): {e}")
        return None


def _fetch_sina_raw(day: str, timeout: float | None) -> pd.DataFrame | None:
    """新浪备源逐日取数（局部 ssl_bypass + 共享超时执行器）。"""
    try:
        import akshare as ak
    except Exception as e:  # noqa: BLE001
        logger.info(f"[lhb] akshare 不可用: {e}")
        return None
    from modules.ssl_helper import ssl_bypass
    from modules.timeout_exec import run_with_timeout

    def _call():
        with ssl_bypass():
            return ak.stock_lhb_detail_daily_sina(date=day)

    try:
        return run_with_timeout(_call, timeout=timeout or EM_TIMEOUT)
    except Exception as e:  # noqa: BLE001
        logger.info(f"[lhb] 新浪龙虎榜取数失败({day}): {e}")
        return None


def fetch_lhb(
    date: str | None = None,
    *,
    fallback: bool = False,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    with_heat: bool = False,
    today: str | None = None,
) -> pd.DataFrame | None:
    """取某交易日龙虎榜明细。``date`` 形如 ``20260915``；``None`` 用今天。

    默认行为与既有调用方完全兼容：仅调用东财单日接口
    ``ak.stock_lhb_detail_em(start_date=d, end_date=d)``，失败/空返回 None。
    可选参数：
    - ``fallback=True``：改走 :func:`fetch_lhb_dual_source` 双源兜底（含
      7 日回看、新浪备源、``source`` / ``heat`` 字段）；
    - ``with_heat=True``：在东财单日结果上附加 ``source`` 与 ``heat`` 字段。

    注意区分两个日期：
    - **请求日**（本函数的 date 入参）：只是"向数据源要哪一天"的技术参数，
      缺省取今天（用 CST，避免非中国时区部署取错一天）；
    - **数据日**：明细里每行自带的真实交易日，由 :func:`data_date` 解析。
    对外暴露的日期必须是数据日，绝不能用请求日/今天冒充。
    """
    if fallback:
        return fetch_lhb_dual_source(date, lookback_days=lookback_days, today=today)
    d = _norm_date(date) or now_cst_str("%Y%m%d")  # 请求日（技术参数），不是数据日
    try:
        import akshare as ak
    except Exception as e:  # noqa: BLE001
        logger.info(f"[lhb] akshare 不可用: {e}")
        return None
    try:
        df = ak.stock_lhb_detail_em(start_date=d, end_date=d)
    except Exception as e:  # noqa: BLE001
        logger.info(f"[lhb] 龙虎榜取数失败({d}): {e}")
        return None
    if df is None or getattr(df, "empty", True):
        return None
    if with_heat:
        return _attach_source_and_heat(df, SOURCE_EASTMONEY)
    return df


def fetch_lhb_dual_source(
    date: str | None = None,
    *,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    sina_lookback_days: int = SINA_LOOKBACK_DAYS,
    today: str | None = None,
    timeout: float | None = EM_TIMEOUT,
) -> pd.DataFrame | None:
    """东财主源 + 新浪备源双源兜底，返回带 ``source``/``heat`` 的规范明细。

    对齐 v1 ``pages/10_行情看板.py:202 _load_lhb``：
    - 主源东财：``[end - lookback_days, end]``（默认 7 日回看）一次拉区间，
      只保留 ``<= date`` 的最近一个真实上榜日；
    - 备源新浪：主源失败后按 ``end`` 往前逐日（默认 4 日）尝试
      ``ak.stock_lhb_detail_daily_sina(date=d)``，首个非空即返回；
    - 全失败返回 ``None``（诚实空，不伪造任何榜单条目）；
    - 每条记录标 ``source``（``"eastmoney"`` / ``"sina"``），并把 v1 热股榜
      公式的 ``heat`` 作为每条记录的计算字段。

    ``date`` 为请求日上限（YYYYMMDD，缺省取 CST 今天）；``today`` 仅供测试
    注入"今天"，不参与伪造数据日。
    """
    today_dt = (
        datetime.strptime(_norm_date(today), "%Y%m%d").date()
        if _norm_date(today) else now_cst().date()
    )
    date_str = _norm_date(date) or today_dt.strftime("%Y%m%d")
    try:
        date_dt = datetime.strptime(date_str, "%Y%m%d").date()
    except ValueError:
        logger.info("[lhb] 非法请求日: %s", date)
        return None
    end_dt = min(today_dt, date_dt)
    end = end_dt.strftime("%Y%m%d")
    start = (end_dt - timedelta(days=max(0, lookback_days))).strftime("%Y%m%d")

    em_raw = _fetch_em_raw(start, end, timeout)
    em_df = _canonicalize(em_raw, source=SOURCE_EASTMONEY)
    if em_df is not None and not em_df.empty:
        date_col = _find_col_priority(em_df, DATE_CANDS)
        if date_col is not None:
            valid = em_df[em_df[date_col] <= date_str]
            if valid.empty:
                em_df = None
            else:
                latest = valid[date_col].max()
                em_df = valid[valid[date_col] == latest].reset_index(drop=True)
        if em_df is not None and not em_df.empty:
            return em_df

    for offset in range(max(0, sina_lookback_days)):
        d = (end_dt - timedelta(days=offset)).strftime("%Y%m%d")
        if d > date_str:
            continue
        sina_raw = _fetch_sina_raw(d, timeout)
        sina_df = _canonicalize(sina_raw, source=SOURCE_SINA, data_date=d)
        if sina_df is not None and not sina_df.empty:
            return sina_df

    logger.info("[lhb] 东财/新浪双源均未取到龙虎榜明细(%s)，返回 None", date_str)
    return None


def lhb_records(df: pd.DataFrame | None, *, cap: int | None = None) -> list[dict]:
    """规范明细 → list[dict]；每条记录固定包含 :data:`RECORD_COLUMNS` 全部键。

    缺列/非法数值统一为 ``None``（不补 0、不编造）；``heat`` 为 v1 公式热度。
    空输入返回 ``[]``。
    """
    if df is None or getattr(df, "empty", True):
        return []
    part = df.head(cap) if cap is not None else df
    heat_values = compute_heat(part) if "heat" not in part.columns else None
    text_keys = {"股票代码", "股票名称", "上榜原因", "上榜日", "source"}
    out: list[dict] = []
    for pos, (_, row) in enumerate(part.iterrows()):
        rec: dict = {k: None for k in RECORD_COLUMNS}
        for k in RECORD_COLUMNS:
            if k in part.columns:
                rec[k] = _clean_str(row[k]) if k in text_keys else _to_float(row[k])
        if heat_values is not None:
            rec["heat"] = float(heat_values.iloc[pos])
        out.append(rec)
    return out


def get_lhb_payload(
    date: str | None = None,
    *,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    sina_lookback_days: int = SINA_LOOKBACK_DAYS,
    today: str | None = None,
    timeout: float | None = EM_TIMEOUT,
    cap: int | None = None,
) -> dict:
    """供只读端点直接消费的龙虎榜载荷（真实 source + heat + 诚实空态）。

    返回键：``request_date`` / ``data_date`` / ``data_date_available`` /
    ``source`` / ``source_label`` / ``records`` / ``available`` / ``note``。
    取数全失败时 ``records=[]``、``source=None``、``available=False``，
    并给出诚实说明，绝不伪造榜单条目。
    """
    request_date = _norm_date(date)
    df = fetch_lhb_dual_source(
        date,
        lookback_days=lookback_days,
        sina_lookback_days=sina_lookback_days,
        today=today,
        timeout=timeout,
    )
    records = lhb_records(df, cap=cap)
    if df is None or not records:
        return {
            "request_date": request_date,
            "data_date": None,
            "data_date_available": False,
            "source": None,
            "source_label": None,
            "records": [],
            "available": False,
            "note": "龙虎榜东财/新浪双源均未取到真实明细，按无数据返回（不伪造条目）",
        }
    sources = {r["source"] for r in records if r["source"]}
    source = next(iter(sources)) if len(sources) == 1 else None
    real_date = data_date(df)
    return {
        "request_date": request_date,
        "data_date": real_date,
        "data_date_available": real_date is not None,
        "source": source,
        "source_label": SOURCE_LABELS.get(source),
        "records": records,
        "available": True,
        "note": None,
    }


def summarize(df: pd.DataFrame, top_n: int = 15) -> dict | None:
    """从明细里抽出净买入 Top / 净卖出 Top 与家数。

    净买额列匹配不到时返回 ``None`` —— 宁可什么都不显示，也不用错列编出方向。
    """
    if df is None or getattr(df, "empty", True):
        return None
    net_col = find_col(df, NET_BUY_CANDS)
    code_col = find_col(df, CODE_CANDS)
    name_col = find_col(df, NAME_CANDS)
    if net_col is None:
        return None

    work = df.copy()
    work["_net"] = pd.to_numeric(work[net_col], errors="coerce")
    work = work.dropna(subset=["_net"])
    if work.empty:
        return None

    cols = [c for c in (code_col, name_col) if c]
    buy = work.sort_values("_net", ascending=False).head(top_n)
    sell = work.sort_values("_net", ascending=True).head(top_n)

    def _pick(part):
        out = part[cols + ["_net"]].copy() if cols else part[["_net"]].copy()
        out = out.rename(columns={"_net": "净买额"})
        return out

    return {
        "count": int(len(work)),
        "net_col": net_col,
        "net_sum": float(work["_net"].sum()),
        "buy_top": _pick(buy),
        "sell_top": _pick(sell),
    }
