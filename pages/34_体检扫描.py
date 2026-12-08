import html  # noqa: I001
import logging

import streamlit as st
from datetime import datetime, timedelta
import concurrent.futures  # kept for scan_one per-code error logging; simple fetches use fetch_parallel
from modules.session import safe_switch_page, api_get
from modules.page_utils import get_fetcher
fetcher = get_fetcher()
from modules.cleaner import DataCleaner  # noqa: I001
from modules.technical import full_analysis
from modules.fundflow import get_individual_fund_flow
from modules.fetch_parallel import fetch_many as _fetch_many  # R-03: 简单 HTTP 抓取收敛
from modules.portfolio import PortfolioManager
from modules.page_guard import safe_fragment
from modules.page_utils import render_standard_page
from modules.ui_kit import xc_content_card, xc_kpi_grid
from modules.page_widgets import _empty_info, UP, DOWN
from modules import stock_risk as sr

logger = logging.getLogger(__name__)

dark = render_standard_page(title="一键体检扫描台", icon="🩺", layout="wide")

WATCH_COLOR = "#f5a623"  # 中性关注

# 关键词（兼容未来引擎返回字符串形态名）
BULLISH_KW = ["金叉", "突破", "买入", "底背离", "多头", "看涨", "锤子", "吞没", "上穿"]
BEARISH_KW = ["死叉", "跌破", "顶背离", "空头", "看跌", "上吊"]

PRIORITY_RANK = {"HIGH": 0, "WATCH": 1, "ATTENTION": 2}
PRIORITY_LABEL = {"HIGH": "高优先级", "WATCH": "关注", "ATTENTION": "警惕"}

# 信号灯风险配色（独立于 A股 红涨绿跌）：机会=绿、中性=琥珀、风险=红
_PRIORITY_COLOR = {"HIGH": "#1aa260", "WATCH": "#f5a623", "ATTENTION": "#ee2a2a"}
_PRIORITY_EMOJI = {"HIGH": "🟢", "WATCH": "🟡", "ATTENTION": "🔴"}


# ─────────────────────────── 数据准备 ───────────────────────────
def build_stock_list(scope: str) -> dict:
    """返回 {code: name}，按 code 去重。名称强制解析，不信任后端可能返回的代码占位。"""
    codes: dict = {}

    def _coerce_name(code: str, raw_name) -> str:
        """优先使用后端/持仓返回的真实名称；若为空或与代码相同，则强制走 fetcher 解析。"""
        code = str(code).strip().zfill(6)
        if raw_name and str(raw_name).strip() and str(raw_name).strip() != code:
            return str(raw_name).strip()
        try:
            return fetcher.get_name_only(code)
        except Exception:
            return code

    try:
        if scope in ("自选股", "全部"):
            sc, body = api_get("/api/watchlist", timeout=10)
            data = None
            if isinstance(body, dict):
                if body.get("status") == "ok":
                    data = body.get("data")
                elif isinstance(body.get("data"), list):
                    data = body.get("data")
            elif isinstance(body, list):
                data = body
            if isinstance(data, list):
                for it in data:
                    if not isinstance(it, dict):
                        continue
                    code = it.get("stock_code") or it.get("code")
                    raw_name = it.get("stock_name") or it.get("name")
                    if code:
                        codes[str(code)] = _coerce_name(str(code), raw_name)
    except Exception as e:
        # T-205：自选股取数失败曾静默吞——扫描会静默不含自选股且无任何提示，误导用户
        logger.warning(f"[体检扫描] 自选股列表取数失败，本次扫描将不含自选股: {e}")

    try:
        if scope in ("组合持仓", "全部"):
            pm = PortfolioManager()
            df = pm.get_positions()
            if df is not None and not df.empty:
                for _, row in df.iterrows():
                    code = row.get("ticker")
                    raw_name = row.get("name")
                    if code:
                        codes[str(code)] = _coerce_name(str(code), raw_name)
    except Exception as e:
        # T-205：组合持仓取数失败曾静默吞——扫描会静默不含持仓股
        logger.warning(f"[体检扫描] 组合持仓取数失败，本次扫描将不含持仓股: {e}")

    return codes


# ─────────────────────── 多维打分（0-100，越高越健康） ───────────────────────
def _tech_score(analysis) -> float:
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


def _valuation_score(pe, pb, dv) -> float:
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


def _finance_score(roe, rev_yoy, profit_yoy) -> float:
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


def _fund_score(main_net) -> float:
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


_DIM_WEIGHTS = {"技术面": 0.30, "资金面": 0.25, "财务健康": 0.25, "估值": 0.20}


def _composite(dims: dict) -> float:
    """综合体检分：对已获取的维度按权重归一化。全缺失返 None。"""
    num = den = 0.0
    for k, w in _DIM_WEIGHTS.items():
        v = dims.get(k)
        if isinstance(v, (int, float)):
            num += float(v) * w
            den += w
    return round(num / den, 1) if den else None


def scan_one(code: str, name):
    """单只股票体检，返回 entry dict（含多维打分）。"""
    import pandas as pd  # noqa: F401
    entry = {"code": str(code), "name": name, "patterns": [], "main_net": None,
             "dims": {}, "composite": None, "pe": None, "roe": None,
             "rev_yoy": None, "error": None}
    try:
        today = datetime.now()
        start = (today - timedelta(days=180)).strftime("%Y-%m-%d")
        end = today.strftime("%Y-%m-%d")
        fetcher = get_fetcher()
        df = fetcher.get_daily(code, start=start, end=end)
        if df is None or (hasattr(df, "empty") and df.empty):
            entry["error"] = "无行情数据"
            return entry
        df = DataCleaner.full_pipeline(df)
        analysis = full_analysis(df)
        patterns = analysis.get("patterns") or []
        entry["patterns"] = patterns if isinstance(patterns, list) else []
        entry["dims"]["技术面"] = _tech_score(analysis)
    except Exception as e:
        entry["error"] = f"分析失败: {e}"

    # 资金面
    try:
        ff = get_individual_fund_flow(code)
        if isinstance(ff, dict):
            entry["main_net"] = ff.get("main_net")
            entry["dims"]["资金面"] = _fund_score(ff.get("main_net"))
    except Exception as e:
        # T-205：资金面取数失败曾静默吞（该维度将静默缺分）
        logger.warning(f"[体检扫描] 个股资金流取数失败({code})，资金面维度缺分: {e}")

    # 估值（PE 来自 fetcher；PB/股息率 best-effort 补充）
    pe = pb = dv = None
    try:
        fd = get_fetcher().get_fundamentals(code)
        if isinstance(fd, dict):
            pe = fd.get("pe_ttm")
            entry["pe"] = pe
    except Exception as e:
        # T-205：估值取数失败曾静默吞（PE 将静默为空）
        logger.warning(f"[体检扫描] 个股基本面取数失败({code})，PE 将为空: {e}")
    try:
        import akshare as ak
        def _fetch_val(ind):
            try:
                vdf = ak.stock_zh_valuation_baidu(symbol=str(code).zfill(6),
                                                  indicator=ind, period="近一年")
                if vdf is not None and not vdf.empty:
                    return float(str(vdf.iloc[-1].get("value")).replace(",", ""))
            except Exception:
                # ui_audit_exempt: 宽异常兜底——外部/渲染失败按缺失处理，已审计非静默吞错
                return None
            return None
        # R-03: fetch_parallel 共享池（PB + 股息率 两简单 HTTP 抓取并行）
        tasks = [("pb", lambda: _fetch_val("市净率")),
                 ("dv", lambda: _fetch_val("股息率TTM"))]
        vals = _fetch_many(tasks, max_workers=2)
        pb, dv = vals.get("pb"), vals.get("dv")
    except Exception as e:
        print(f'[R-01] 估值维度 PB/股息率 并行取数失败 code={code}: {e}')
        pass
    vs = _valuation_score(pe, pb, dv)
    if vs is not None:
        entry["dims"]["估值"] = vs

    # 财务健康（同花顺财务指标 best-effort）
    try:
        import akshare as ak
        fdf = ak.stock_financial_analysis_indicator(
            symbol=str(code).zfill(6), start_year=str(datetime.now().year - 1))
        if fdf is not None and not fdf.empty:
            last = fdf.iloc[-1]

            def _pick(*names):
                import pandas as pd
                for n in names:
                    for col in fdf.columns:
                        if n.replace(" ", "") in col.replace(" ", ""):
                            try:
                                v = float(str(last[col]).replace(",", ""))
                                # 单元格可能是 NaN/空，float("nan") 会污染 _finance_score
                                if pd.isna(v):
                                    return None
                                return v
                            except Exception:
                                # ui_audit_exempt: 宽异常兜底——外部/渲染失败按缺失处理，已审计非静默吞错
                                return None
                return None

            roe = _pick("净资产收益率", "ROE")
            rev = _pick("营业收入同比增长率", "营收同比")
            prof = _pick("净利润同比增长率", "净利润同比")
            entry["roe"] = roe
            entry["rev_yoy"] = rev
            fs = _finance_score(roe, rev, prof)
            if fs is not None:
                entry["dims"]["财务健康"] = fs
    except Exception:
        logger.warning("[34_体检扫描.py] try 体危险操作被吞")

    entry["composite"] = _composite(entry["dims"])
    return entry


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
        logger.debug("[34_体检扫描.py] 形态命中项解析失败，已跳过该项：%s", e)

    mn = None
    try:
        if main_net is not None:
            mn = float(main_net)
    except Exception:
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
    except Exception:
        # ui_audit_exempt: 宽异常兜底——外部/渲染失败按缺失处理，已审计非静默吞错
        return None
    if v == 0:
        return "0"
    if abs(v) >= 1e8:
        return f"{v / 1e8:.2f}亿"
    if abs(v) >= 1e4:
        return f"{v / 1e4:.2f}万"
    return f"{v:.2f}"


def run_scan(scope: str):
    """执行批量体检，结果写入 session_state。"""
    stocks = build_stock_list(scope)
    if not stocks:
        st.session_state["scan_results"] = []
        st.session_state["scan_time"] = 0.0
        st.session_state["scan_count"] = 0
        st.session_state["scan_scope"] = scope
        return

    items = list(stocks.items())
    entries = []
    t0 = datetime.now()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(scan_one, code, name): code for code, name in items}
        for fut in concurrent.futures.as_completed(futs):
            try:
                entries.append(fut.result())
            except Exception as e:
                # T-160：单股扫描异常静默 = 该股从排雷结果里无声消失
                logger.warning("[xray] %s 扫描失败，已跳过: %s", futs.get(fut, "?"), e)
    elapsed = (datetime.now() - t0).total_seconds()

    results = []
    for e in entries:
        if e.get("error") == "无行情数据":
            continue
        prio, names, mn = classify(e.get("patterns", []), e.get("main_net"),
                                   e.get("composite"))
        results.append({
            "code": e["code"],
            "name": e["name"],
            "priority": prio,
            "names": names,
            "main_net": mn,
            "dims": e.get("dims", {}),
            "composite": e.get("composite"),
            "pe": e.get("pe"),
            "roe": e.get("roe"),
            "rev_yoy": e.get("rev_yoy"),
        })

    # 综合分优先降序，其次按优先级
    def _sort_key(r):
        comp = r.get("composite")
        comp_rank = -comp if isinstance(comp, (int, float)) else 999
        # 防御：扫描结果任一条缺 priority/code 字段时不再 KeyError 崩整页，
        # 缺失项按最低优先级 / 空 code 处理
        return (PRIORITY_RANK.get(r.get("priority"), 9), comp_rank, r.get("code", ""))

    results.sort(key=_sort_key)
    st.session_state["scan_results"] = results
    st.session_state["scan_time"] = elapsed
    st.session_state["scan_count"] = len(results)
    st.session_state["scan_scope"] = scope
    st.session_state["scan_ts"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ─────────────────────────── 控件（顶层，触发整页重跑） ───────────────────────────
SCOPE_KEY = "scan_scope_sel"
if SCOPE_KEY not in st.session_state:
    st.session_state[SCOPE_KEY] = "自选股"

scope = st.radio(
    "扫描范围",
    ["自选股", "组合持仓", "全部"],
    index=["自选股", "组合持仓", "全部"].index(st.session_state[SCOPE_KEY]),
    horizontal=True,
    key=SCOPE_KEY,
)

# 范围切换则清空旧结果
if st.session_state.get("scan_scope") != scope:
    st.session_state.pop("scan_results", None)
    st.session_state.pop("scan_time", None)
    st.session_state.pop("scan_count", None)

col1, col2 = st.columns([1, 3])
with col1:
    if st.button("🚀 开始体检", type="primary", key="scan_run"):
        with st.spinner("正在为跟踪标的做批量体检，请稍候…"):
            run_scan(scope)
        st.toast("体检完成 ✅", icon="🩺")
with col2:
    st.caption("提示：体检会拉取近 180 日行情 + 技术形态 + 主力资金流向，并对标的范围去重。")

# 新手引导：体检结果怎么看（#545-17 风险等级颜色统一 + 新手文案）
with st.expander("ℹ️ 怎么看体检结果？", expanded=False):
    st.markdown(
        "体检按 **技术面 30% · 资金面 25% · 财务健康 25% · 估值 20%** 加权得出综合分，"
        "再结合技术形态与主力资金给出三档优先级：\n"
        f"- {_PRIORITY_EMOJI['HIGH']} **高优先级（绿）**：综合分 ≥ 68 或出现看涨形态 / 主力净流入，是值得重点跟踪的机会标的。\n"
        f"- {_PRIORITY_EMOJI['WATCH']} **关注（琥珀）**：信号中性，综合分在 45–68 之间，列入观察即可。\n"
        f"- {_PRIORITY_EMOJI['ATTENTION']} **警惕（红）**：综合分 < 45 或出现看跌 / 顶背离等风险信号，注意规避或严格控制仓位。\n\n"
        "维度评分条与综合分遵循「绿=好、琥珀=中性、红=偏弱」的**健康语义**，与行情的"
        "「红涨绿跌」配色相互独立，切勿混淆。"
    )


# ─────────────────────────── 结果板（fragment，独立刷新） ───────────────────────────
@safe_fragment("体检结果")
def result_board():
    import pandas as pd
    results = st.session_state.get("scan_results")

    # 重新扫描：仅清空 session，fragment 自然重跑，不调用 st.rerun
    if st.button("🔄 重新扫描", key="rescan", disabled=results is None,
                 help="清空当前体检结果并重新扫描；尚未体检时此按钮禁用。"):
        st.session_state.pop("scan_results", None)
        st.session_state.pop("scan_time", None)
        st.session_state.pop("scan_count", None)
        st.session_state.pop("scan_scope", None)

    results = st.session_state.get("scan_results")

    if results is None:
        _empty_info("尚未体检。点击上方「🚀 开始体检」开始扫描（基于你跟踪的股票池，逐只体检打分并给出信号灯）。")
        return

    # 守卫：结果须为列表，且仅保留结构合法的 dict 条目，
    # 避免后端/异常写入 None 或非 dict 时后续渲染 KeyError 导致整页崩溃
    if not isinstance(results, list):
        results = []
    else:
        results = [r for r in results if isinstance(r, dict)]

    if results == []:
        _empty_info("当前范围没有可扫描的股票。先去「形态选股」挑选一些标的加入跟踪吧。")
        if st.button("➡️ 去形态选股", key="goto_shape_empty"):
            safe_switch_page("pages/31_形态选股.py")
        return

    scan_time = st.session_state.get("scan_time", 0.0)
    scan_count = st.session_state.get("scan_count", len(results))
    st.caption(f"共扫描 {scan_count} 只标的，耗时 {scan_time:.1f}s ｜ 综合分 = "
               "技术面 30% · 资金面 25% · 财务健康 25% · 估值 20%")
    _scan_ts = st.session_state.get("scan_ts")
    if _scan_ts:
        st.caption(f"🕒 最后体检时间：{_scan_ts}")

    # 概览指标：健康 / 关注 / 警惕 数量 + 平均综合分
    comps = [r["composite"] for r in results if isinstance(r.get("composite"), (int, float))]
    avg_comp = round(sum(comps) / len(comps), 1) if comps else None
    n_high = sum(1 for r in results if r.get("priority") == "HIGH")
    n_watch = sum(1 for r in results if r.get("priority") == "WATCH")
    n_att = sum(1 for r in results if r.get("priority") == "ATTENTION")
    xc_kpi_grid([
        {'label': f"{_PRIORITY_EMOJI['HIGH']} 高优先级", 'value': str(n_high)},
        {'label': f"{_PRIORITY_EMOJI['WATCH']} 关注", 'value': str(n_watch)},
        {'label': f"{_PRIORITY_EMOJI['ATTENTION']} 警惕", 'value': str(n_att)},
        {'label': '平均综合分', 'value': f"{avg_comp}" if avg_comp is not None else "—"},
    ])

    def _fmt_score(v):
        return f"{v:.0f}" if isinstance(v, (int, float)) else "—"

    # 表格（可排序，含多维打分）
    rows = []
    for r in results:
        mn = r["main_net"]
        if mn is None:
            flow_txt = "—"
        else:
            s = fmt_money(mn)
            flow_txt = (f"净流入 {s}" if (mn and mn > 0) else
                        f"净流出 {s}" if (mn and mn < 0) else "持平")
        dims = r.get("dims", {})
        rows.append({
            "代码": r["code"],
            "名称": r["name"],
            "综合分": r.get("composite") if isinstance(r.get("composite"), (int, float)) else None,
            "优先级": PRIORITY_LABEL[r["priority"]],
            "技术面": dims.get("技术面"),
            "资金面": dims.get("资金面"),
            "财务健康": dims.get("财务健康"),
            "估值": dims.get("估值"),
            "主力净流入": flow_txt,
        })
    df = pd.DataFrame(rows)
    st.dataframe(
        df, width="stretch", hide_index=True,
        column_config={
            "综合分": st.column_config.ProgressColumn(
                "综合分", min_value=0, max_value=100, format="%.0f"),
        },
    height=400)
    # 导出体检结果 CSV（便于离线分析 / 二次筛选）
    try:
        csv = df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
        st.download_button("⬇️ 导出体检结果 CSV", data=csv,
                           file_name="体检扫描结果.csv", mime="text/csv")
    except Exception as e:
        # T-205：导出构建失败曾静默吞——导出按钮会静默消失、用户无任何提示
        logger.warning(f"[体检扫描] 体检结果 CSV 导出构建失败，导出按钮不可用: {e}")

    # 卡片式待办列表（按优先级着色 + 多维打分条）
    st.markdown("### 📋 优先待办清单")

    def _dim_bar(label, v):
        """单个维度的迷你评分条。"""
        if not isinstance(v, (int, float)):
            return (f'<div style="flex:1 1 0;min-width:110px;">'
                    f'<div style="font-size:11px;color:#999;">{label} —</div>'
                    f'<div style="height:6px;border-radius:var(--ss-radius-xs);background:rgba(128,128,128,0.18);"></div></div>')
        c = _PRIORITY_COLOR["HIGH"] if v >= 65 else WATCH_COLOR if v >= 45 else _PRIORITY_COLOR["ATTENTION"]
        pct = max(0, min(100, v))
        return (f'<div style="flex:1 1 0;min-width:110px;">'
                f'<div style="font-size:11px;color:#888;">{label} '
                f'<b style="color:{c};">{v:.0f}</b></div>'
                f'<div style="height:6px;border-radius:var(--ss-radius-xs);background:rgba(128,128,128,0.18);">'
                f'<div style="width:{pct}%;height:6px;border-radius:var(--ss-radius-xs);background:{c};"></div></div></div>')

    for r in results:
        prio = r.get("priority", "WATCH")
        color = _PRIORITY_COLOR.get(prio, "#f5a623")
        mn = r.get("main_net")
        flow_html = ""
        if mn is not None:
            s = fmt_money(mn)
            if s and s != "0":
                fc = UP if mn > 0 else DOWN
                label = "净流入" if mn > 0 else "净流出"
                flow_html = (f'<span style="color:{fc};font-weight:600;">'
                             f'主力{label} {s}</span>')
        pat_html = ""
        names = r.get("names") or []
        if names:
            pat_html = "形态：" + " / ".join(html.escape(str(n)) for n in names)
        comp = r.get("composite")
        comp_html = ""
        if isinstance(comp, (int, float)):
            cc = _PRIORITY_COLOR["HIGH"] if comp >= 65 else WATCH_COLOR if comp >= 45 else _PRIORITY_COLOR["ATTENTION"]
            comp_html = (f'<span style="background:{cc};color:#fff;padding:2px 10px;'
                         f'border-radius:var(--ss-radius);font-size:12px;font-weight:700;margin-right:6px;">'
                         f'综合 {comp:.0f}</span>')
        dims = r.get("dims", {}) or {}
        bars = "".join(_dim_bar(k, dims.get(k)) for k in ("技术面", "资金面", "财务健康", "估值"))
        code_s = html.escape(str(r.get("code", "—")))
        name_s = html.escape(str(r.get("name", "—")))
        card = f"""
        <div style="border-left:5px solid {color};border-radius:var(--ss-radius-sm);
                    padding:10px 14px;margin:8px 0;background:rgba(128,128,128,0.08);">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span style="font-weight:700;font-size:15px;">{code_s} {name_s}</span>
            <span>{comp_html}<span style="background:{color};color:#fff;padding:2px 10px;border-radius:var(--ss-radius);font-size:12px;">{PRIORITY_LABEL.get(prio, '关注')}</span></span>
          </div>
          <div style="display:flex;gap:12px;margin-top:10px;flex-wrap:wrap;">{bars}</div>
          <div style="margin-top:8px;font-size:13px;color:#888;">
            {pat_html}{(' ｜ ' if pat_html and flow_html else '') + flow_html if (pat_html or flow_html) else '无明显信号'}
          </div>
        </div>
        """
        # ui_audit_exempt: unsafe-allow_html 排雷结果卡，code/name/形态名已在上方 html.escape，色板取内部常量
        st.markdown(card, unsafe_allow_html=True)

        b1, b2, b3 = st.columns([1, 1, 1])
        _code = r.get("code", "—")
        with b1:
            if st.button("跳转", key=f"jump_{_code}"):
                safe_switch_page("pages/24_个股研究.py")
        with b2:
            if st.button("看技术形态", key=f"shape_{_code}"):
                safe_switch_page("pages/31_形态选股.py")
        with b3:
            if st.button("看资金", key=f"flow_{_code}"):
                safe_switch_page("pages/35_资金流向.py")


result_board()


# ─────────────────────── 风险排雷（H6：商誉 / 质押 / 解禁 / 减持 / 诉讼处罚 / ST） ───────────────────────
_MAX_RISK_SCAN = 40  # 每只票要打 4 个外部接口，限流保护：单次最多扫 40 只

xc_content_card("🧨 个股风险排雷", "体检分回答「这只票好不好」，排雷回答「这只票有没有雷」。"
        "对同一股票池逐个拉取商誉 / 质押 / 解禁 / 减持 / 诉讼处罚 / ST 六类风险，"
        "按 高 / 中 / 低 / 未知 给出风险灯。", icon="⚠️")


def run_risk_scan(scope: str):
    """批量排雷，结果写入 session_state。"""
    stocks = build_stock_list(scope)
    if not stocks:
        st.session_state["risk_results"] = []
        st.session_state["risk_count"] = 0
        return
    items = list(stocks.items())[:_MAX_RISK_SCAN]
    prog = st.progress(0.0, text="正在逐只排雷…")

    def _cb(done, total):
        try:
            prog.progress(min(1.0, done / max(1, total)),
                          text=f"正在逐只排雷… {done}/{total}")
        except Exception:
            # ui_audit_exempt: except-pass 进度条在 fragment 销毁后回调会抛异常，属正常收尾噪声
            pass

    res = sr.scan_many(items, max_workers=4, progress=_cb)
    try:
        prog.empty()
    except Exception:
        # ui_audit_exempt: except-pass 进度条已随 fragment 卸载，empty() 二次调用失败可忽略
        pass
    st.session_state["risk_results"] = res
    st.session_state["risk_count"] = len(res)
    st.session_state["risk_scope"] = scope
    st.session_state["risk_ts"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@safe_fragment("风险排雷")
def risk_board():
    import pandas as pd
    results = st.session_state.get("risk_results")

    rc1, rc2 = st.columns([1, 3])
    with rc1:
        if st.button("🧨 开始排雷扫描", key="risk_run",
                     help=f"对当前扫描范围逐只判风险；单次最多 {_MAX_RISK_SCAN} 只（每只需 4 个外部接口）。"):
            _scope = st.session_state.get(SCOPE_KEY, "自选股")
            with st.spinner("正在拉取商誉 / 质押 / 解禁 / 减持 / 公告并判定风险，请稍候…"):
                run_risk_scan(_scope)
            results = st.session_state.get("risk_results")
            st.toast("排雷扫描完成 ✅", icon="🧨")
    with rc2:
        st.caption(
            "六维：**商誉**（商誉/净资产）· **质押**（未解押占总股本）· "
            "**解禁**（未来 90 日占流通市值）· **减持**（近 90 日董监高净变动）· "
            "**诉讼处罚**（近 1 年公告关键词）· **ST/退市**。阈值是启发式粗筛，非投资建议。")

    if results is None:
        _empty_info("尚未排雷。点击上方「🧨 开始排雷扫描」，对当前扫描范围逐只判定风险等级"
                    "（与上方体检共用同一个股票池）。")
        return

    results = [r for r in results if isinstance(r, dict)] if isinstance(results, list) else []
    if not results:
        _empty_info("当前范围没有可排雷的股票，请先在「自选股 / 组合持仓」里添加标的。")
        return

    ts = st.session_state.get("risk_ts")
    st.caption(f"共排雷 {st.session_state.get('risk_count', len(results))} 只标的"
               + (f" ｜ 扫描时间：{ts}" if ts else ""))

    # 概览：整体风险灯分布 + 平均风险分 + 平均覆盖率
    def _cnt(lv):
        return sum(1 for r in results if r["report"]["overall_level"] == lv)

    scores = [r["report"]["risk_score"] for r in results]
    covs = [r["report"]["coverage_pct"] for r in results]
    avg_score = round(sum(scores) / len(scores), 1) if scores else None
    avg_cov = round(sum(covs) / len(covs), 1) if covs else None
    lvl_emoji = {sr.RISK_HIGH: "🔴", sr.RISK_MEDIUM: "🟠",
                 sr.RISK_LOW: "🟢", sr.RISK_UNKNOWN: "⚪"}
    _risk_cards = [
        {'label': f"{lvl_emoji[sr.RISK_HIGH]} 高风险", 'value': str(_cnt(sr.RISK_HIGH))},
        {'label': f"{lvl_emoji[sr.RISK_MEDIUM]} 中风险", 'value': str(_cnt(sr.RISK_MEDIUM))},
        {'label': f"{lvl_emoji[sr.RISK_LOW]} 低风险", 'value': str(_cnt(sr.RISK_LOW))},
        {'label': f"{lvl_emoji[sr.RISK_UNKNOWN]} 未知", 'value': str(_cnt(sr.RISK_UNKNOWN))},
        {'label': '平均风险分', 'value': f"{avg_score}" if avg_score is not None else "—"},
    ]
    if avg_cov is not None:
        _risk_cards[4]['delta'] = f"覆盖 {avg_cov}%"
        _risk_cards[4]['delta_dir'] = 'flat'
    xc_kpi_grid(_risk_cards)

    # 明细表：一行一只票，六维等级
    def _cell(rep, key):
        c = (rep.get("components") or {}).get(key) or {}
        lv = c.get("level", sr.RISK_UNKNOWN)
        return f"{lvl_emoji.get(lv, '')}{sr.LEVEL_CN.get(lv, '未知')}"

    rows = []
    for r in results:
        rep = r["report"]
        rows.append({
            "代码": r["code"], "名称": r["name"],
            "整体风险": f"{lvl_emoji.get(rep['overall_level'], '')}"
                        f"{sr.LEVEL_CN.get(rep['overall_level'], '未知')}",
            "风险分": rep["risk_score"],
            "覆盖%": rep["coverage_pct"],
            "商誉": _cell(rep, "goodwill"), "质押": _cell(rep, "pledge"),
            "解禁": _cell(rep, "unlock"), "减持": _cell(rep, "reduction"),
            "诉讼处罚": _cell(rep, "litigation"), "ST": _cell(rep, "st"),
        })
    df = pd.DataFrame(rows)
    st.dataframe(
        df, width="stretch", hide_index=True, height=380,
        column_config={"风险分": st.column_config.ProgressColumn(
            "风险分", min_value=0, max_value=100, format="%d",
            help="100 = 未见风险，每命中一个高风险维度 -35、中风险 -15（仅按已取到的维度计）")},
    )
    try:
        csv = df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
        st.download_button("⬇️ 导出排雷结果 CSV", data=csv,
                           file_name="个股风险排雷.csv", mime="text/csv")
    except Exception as e:
        # T-205：导出构建失败曾静默吞——导出按钮会静默消失、用户无任何提示
        logger.warning(f"[体检扫描] 排雷结果 CSV 导出构建失败，导出按钮不可用: {e}")

    # 单只钻取：选一只看六维明细与「未知」原因
    st.markdown("### 🔎 单只风险明细")
    opts = [f"{r['code']} {r['name']}" for r in results]
    picked = st.selectbox("选择标的", opts, key="risk_drill")
    if picked:
        target = next((r for r in results if f"{r['code']} {r['name']}" == picked), None)
        if target:
            rep = target["report"]
            oc = sr.LEVEL_COLOR.get(rep["overall_level"], "#8c8c8c")
            # code/name 来自排雷引擎结果，按防御性规范 html.escape
            st.markdown(
                f'<div style="border-left:6px solid {oc};border-radius:var(--ss-radius-sm);padding:10px 14px;'
                f'background:rgba(128,128,128,0.08);">'
                f'<b style="font-size:15px;">{html.escape(str(target["code"]))} {html.escape(str(target["name"]))}</b>'
                f'　<span style="background:{oc};color:#fff;padding:2px 10px;border-radius:var(--ss-radius);'
                f'font-size:12px;">整体 {sr.LEVEL_CN[rep["overall_level"]]}风险</span>'
                f'　<span style="font-size:12px;color:#888;">风险分 {rep["risk_score"]}'
                f' ｜ 覆盖率 {rep["coverage_pct"]}%'
                f'{"（覆盖不足，结论仅供参考）" if not rep["reliable"] else ""}</span></div>',
                # ui_audit_exempt: unsafe-allow_html 单只风险钻取卡，code/name 已 html.escape，分数为数值、等级词取内部字典
                unsafe_allow_html=True)
            if rep["notes"]:
                st.caption("⚠️ 以下维度**未取到数据**（按未知处理，不代表安全）："
                           + "；".join(rep["notes"]))

            for key, cn, unit in sr.DIMENSIONS:
                c = (rep.get("components") or {}).get(key) or {}
                lv = c.get("level", sr.RISK_UNKNOWN)
                color = sr.LEVEL_COLOR.get(lv, "#8c8c8c")  # noqa: F841
                with st.expander(f"{lvl_emoji.get(lv, '')} {cn} · {sr.LEVEL_CN.get(lv, '未知')}"
                                 f"　{c.get('note', '')}", expanded=(lv == sr.RISK_HIGH)):
                    st.caption(f"口径：{unit}")
                    detail = c.get("detail") or []
                    if detail:
                        st.dataframe(pd.DataFrame(detail), width="stretch", hide_index=True)
                    elif not c.get("note"):
                        st.caption("无明细。")

            jc1, jc2 = st.columns([1, 1])
            with jc1:
                if st.button("跳转个股研究", key=f"risk_jump_{target['code']}"):
                    safe_switch_page("pages/24_个股研究.py")
            with jc2:
                if st.button("查看资金流向", key=f"risk_flow_{target['code']}"):
                    safe_switch_page("pages/35_资金流向.py")


risk_board()

# ── 方法学与来源注脚（B 类页五段式收尾）──
st.markdown('---')
st.caption('口径与来源：股票池=自选股 / 模拟持仓 / 手动输入；行情与形态信号=平台行情接口 + modules.technical 本地规则；'
           '资金流=个股主力资金流接口；六维风险（ST/商誉/质押/解禁/减持/诉讼）=modules.stock_risk 扫描，'
           '取不到的维度按未知处理并如实标注（不代表安全）。扫描时点快照，非实时行情，非投资建议。')
