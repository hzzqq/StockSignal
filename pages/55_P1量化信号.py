"""
页面：P1 量化信号（EV / GRU / regime 融合）

把 P1-QuantFactor 训练好的「未来 N 日超额收益概率」信号接入 StockSignal：
- 看多 / 看空榜单（按模型切换，默认 v41 融合候选·主推；EV 仍可选）
- 三信号 A/B 对比（top_long 重叠度，验证 EV 是否真优于 GRU / 融合）
- 个股信号查询（近 40 日每日预测得分走势）

信号来源：P1 导出的 signal_*.json（见 modules/p1_signal 的自动发现逻辑）。

⚠️ 口径铁律（页面内已明示用户）：
- 这是「统计意义上的超额收益概率」，**不是**「明天必涨/必跌」。
- 2026 单年口径订正：此前「仍为负」系 rf=15 错配桶（信号 10 日窗口在 15 日持有中衰减）所致；
  阶段 18/19 改用 rf=10（=horizon，非重叠桶）后 2026 转正（历史 walk-forward pred 口径：
  GRU 净 +8.67%、EV 全量净 +10.68%）。
  ⚠️ T-275 跨仓重算：该历史 pred 已被 2026-09-25 重训覆盖、无法逐位复现；**现役 pred 的
  2026 三口径**（sj report_cost_recalc.json）——GRU 毛 8.33% / 旧净 2.65% / ks 新净 3.55%；
  EV(fusion) 毛 19.20% / 旧净 12.99% / ks 新净 13.97%。成本口径见 modules/trading_costs.py
  （全成本率 ≈0.30%）；「多年度复合正期望」结论基于历史 pred，现役 pred 需多年度复核后维持/修订。
- 信号为市场中性多空（看多/看空各 N 只）；A 股零售场景通常**仅取多头侧**或降权空头。
"""
import html  # noqa: I001
import logging
import pandas as pd
import streamlit as st

from modules.page_utils import render_standard_page
from modules.ui_kit import (
    xc_warn_box,
    xc_success_box,
    xc_info_banner,
    ss_fold_useful,
    ss_hover_preview,
    xc_kpi_grid,
)
from modules.p1_signal import P1SignalLoader, format_rank
from modules.p1_portfolio_diag import (render_alpha_decay_badge, render_portfolio_diag_fold)  # A 方向 L1/L2：组合构建诊断（只读快照）
from modules.risk_gate import scan_and_gate  # T-245 二道闸
from modules.session import trading_autorefresh

logger = logging.getLogger(__name__)

dark = render_standard_page(
    title="P1 量化信号",
    icon="🧠",
    caption="接入 P1-QuantFactor 的神经网络预测信号（EV 事件因子 / GRU / regime 融合），"
            "提供看多·看空榜单与三信号 A/B 对比。结果仅供参考，非投资建议。",
)

# 自动刷新：P1 重新导出信号（文件 mtime 变化）或超 5min ttl 即重载；未变化则不重读大文件。
# P0-2：整页刷新改原生 fragment 定时驱动。本页语义是「信号文件 mtime 变化即重载」，
# 与开收盘无关（原 st_autorefresh 亦无时段判断）→ only_trading=False。
trading_autorefresh(interval_ms=300000, key="p1_auto", limit=200, only_trading=False)

# A 方向 L1：alpha 衰减预警徽标（只读离线诊断快照，纯展示，零风险）
render_alpha_decay_badge()

# ───────────────────────── 加载器（会话级缓存 + 实时刷新） ─────────────────────────
if "p1_loader" not in st.session_state:
    st.session_state.p1_loader = P1SignalLoader(ttl=300)
loader: P1SignalLoader = st.session_state.p1_loader

models = loader.available_models()
if not models:
    xc_warn_box(
        "未找到 P1 信号文件",
        hint="请把 P1 导出的 signal_*.json 放到 StockSignal 的 data/p1_signals/ 目录，"
             "或设置环境变量 P1_SIGNAL_DIR 指向其所在目录。",
    )
    st.stop()

label_to_key = {loader.model_label(m): m for m in models}
blend_label = loader.model_label("v41blend_w30")
ev_label = loader.model_label("ev")
# 主推：默认选中 v41 融合候选；缺则回退 EV；再缺则取首个可用模型
_default_target = (blend_label if blend_label in label_to_key
                  else (ev_label if ev_label in label_to_key else None))
default_idx = list(label_to_key.keys()).index(_default_target) if _default_target in label_to_key else 0

# ───────────────────────── 侧边栏控制 ─────────────────────────
with st.sidebar:
    sel_label = st.selectbox("信号模型", list(label_to_key.keys()), index=default_idx)
    model = label_to_key[sel_label]
    n = st.slider("榜单只数", 5, 30, 20, 5)
    beginner_mode = st.toggle(
        "新手模式",
        value=True,
        help="只显示新手引导和看多/看空榜；关闭后显示三信号 A/B 对比、"
             "个股信号查询、组合构建诊断等进阶内容。",
    )
    if st.button("🔄", key="p1_refresh",
                 help="刷新信号：清除缓存并重新读取信号文件（P1 重新导出后点此立即生效）"):
        loader.invalidate()
        # streamlit button auto-reruns → 同一 loader 实例 _cache 已清空，下次页面执行会重载 JSON
    _age = loader.signal_age_days(model)
    _lag_note = f"　·　⚠️ 信号滞后 {_age} 自然日，建议仅供参考" \
        if (_age or 0) >= 15 else ""
    st.caption(f"数据日期：{loader.latest_date(model) or '未知'}{_lag_note}　·　每 5 分钟自动刷新")

# ───────────────────────── 头部说明（T-277：收进 ❓ 悬浮标注，占地收敛） ─────────────────────────
_info_html = (
    "<div style='line-height:1.85'>"
    "<b>接入说明</b>：信号由 P1-QuantFactor 用 1427 只 A 股训练的 GRU 神经网络产出，"
    "EV 模型在 38 维量价特征上额外并入「牧羊人市场广度情绪」9 维作为事件/regime 通道（共 47 维）。"
    "EV 为全量 1427 严格 hold-out 口径下的最优候选。"
    "<br><br><b>⚠️ 口径必读</b>：这是「统计意义上的超额收益概率」，<b>不是</b>「明天必涨/必跌」的预测。"
    "2026 单年口径订正：此前「仍为负」系 rf=15 错配桶（信号 10 日窗口在 15 日持有中衰减）所致；"
    "rf=10（=horizon，非重叠桶）下 2026 转正（历史 pred 净：GRU +8.67%、EV 全量 +10.68%；"
    "该 pred 已被 9/25 重训覆盖——现役 pred 重算见 sj report_cost_recalc.json：GRU 净 +3.55%、"
    "EV(fusion) 净 +13.97%，均含 ks 成本口径 ≈0.30%）。"
    "<br><br>信号为市场中性多空，A 股零售场景通常仅取多头侧。"
    "</div>"
)
ss_hover_preview("ℹ️ 口径与用法", _info_html)

# ───────────────────────── 状态区：先确认数据能不能用 ─────────────────────────
s = loader.summary().get(model, {})
_h = s.get("horizon", "?")
_h_disp = f"{_h} 个交易日" if str(_h).isdigit() else "—"
_age = loader.signal_age_days(model) or 0
_fresh_meta = f"⚠️ 滞后 {_age} 天，只当参考" if _age >= 15 else "新鲜"
xc_kpi_grid([
    {"label": "数据日期", "value": str(s.get("latest_date", "—")), "icon": "📅",
     "meta": _fresh_meta},
    {"label": "信号模型", "value": sel_label, "icon": "🧠"},
    {"label": "预测窗口", "value": _h_disp, "icon": "⏳",
     "meta": "约 1 个月" if str(_h) == "20" else ""},
    {"label": "看多/看空", "value": f"{s.get('n_top_long', 0)}/{s.get('n_top_short', 0)} 只",
     "icon": "📊"},
])


# ───────────────────────── 新手阅读顺序（先讲怎么用，再上数据） ─────────────────────────
_g1, _g2, _g3 = st.columns(3, gap="medium")
with _g1:
    with st.container(border=True):
        st.markdown("##### ① 先看数据日期")
        st.markdown("上方卡片和侧边栏会显示信号日期。**滞后 ≥15 天**时，"
                    "本页只当参考，别重仓。")
with _g2:
    with st.container(border=True):
        st.markdown("##### ② 再看双榜")
        st.markdown("**看多榜**=候选观察池，不是买入清单；**看空榜**=尽量避开，"
                    "别因为跌得多就抄底。得分是相对强弱，不是预期涨幅。")
with _g3:
    with st.container(border=True):
        st.markdown("##### ③ 最后去复核")
        st.markdown("挑 3–5 只你认识的 → 去「24 个股研究」看基本面、估值、风险 → "
                    "分散买入 + 设止损。")

with st.expander("📚 术语小抄（看不懂的词点这里）", expanded=False):
    st.markdown(
        "- **超额收益**：相对大盘多涨或少跌的那部分，模型预测的就是它。\n"
        "- **预测窗口 h20**：往后看 20 个交易日（约 1 个月）。\n"
        "- **市场中性多空**：同时做多最强、做空最弱，赚的是相对收益；"
        "散户一般只取多头。\n"
        "- **全市场分位**：在 1427 只股票里排在前/后百分之几。\n"
        "- **Jaccard 重叠度**：两个模型看多榜的重合比例，越高越像。\n"
        "- **rank-IC**：信号排名与真实收益排名的相关性，越高越有效。"
    )

# ───────────────────────── 信号质量体检披露（gru 一路 research_only） ─────────────────────────
# 数据层（P1 导出）已为 gru 一路固化 quality 块；此处如实告知用户「禁止用于投资决策」，
# 不静默混入看多/看空榜。其它模型无 quality 块 → 不渲染（避免无谓噪音）。
_q = loader.quality(model)
if _q is not None:
    _q_status = _q.get("status", "unknown")
    _q_usable = _q.get("usable_for_decision", True)
    _q_warn = _q.get("warning", "")
    _q_note = _q.get("note", "")
    _q_ev = _q.get("evidence") or {}
    if not _q_usable:
        xc_warn_box(
            f"⚠️ 信号质量体检：{loader.model_label(model)} 为 research_only，禁止用于投资决策",
            hint=(f"{_q_warn}\n\n"
                  f"证据窗口：{_q_ev.get('window', '—')}；近窗 rank-IC={_q_ev.get('rank_ic_recent', '—')}；"
                  f"LS_t={_q_ev.get('ls_t_recent', '—')}。\n"
                  f"{_q_note}"),
        )
    else:
        xc_success_box(
            f"信号质量体检：{loader.model_label(model)} 可用",
            hint=_q_note or "该信号已通过数据质量体检，可用于参考。",
        )


# ───────────────────────── 榜单渲染 ─────────────────────────
def _ranks_look_percentile(rows) -> bool:
    """判断榜单 rank 字段是否为百分位（0~1）而非序数（1,2,3…）。

    P1 不同导出模型口径不一致：baseline/baseline20 的看多榜 rank 也是
    1.000/0.998 这种百分位，而老模型是 1/2/3 序数。统一按「全部 ≤1 且
    至少有一个小数」识别为百分位；否则按序数展示，避免出现 100%/200% 荒谬值。
    """
    vals = []
    for r in rows or []:
        try:
            vals.append(float(r.get("rank")))
        except (TypeError, ValueError):
            continue  # ui_audit_exempt: 榜单 rank 非数值属脏数据，跳过该行；纯过滤逻辑不吞业务故障
    if not vals:
        return False
    return all(0.0 <= v <= 1.0 for v in vals) and any(v < 1.0 for v in vals)


def _board_html(rows, head_color, empty="无数据", rank_as_percent=None):
    if not rows:
        return f"<div style='color:#888;padding:8px'>{empty}</div>"
    if rank_as_percent is None:
        rank_as_percent = _ranks_look_percentile(rows)
    head_rank = "全市场分位" if rank_as_percent else "排名"
    # T-269：名称映射（同 54 页 T-259 范式——本地股票库零网络，P1 代码尾 6 位归一）
    name_map = {}
    try:
        from modules.fetcher import StockFetcher
        StockFetcher._warmup_stock_db()
        name_map = getattr(StockFetcher, "_code_to_name", {}) or {}
    except Exception:  # noqa: BLE001
        name_map = {}
    body = ""
    for i, r in enumerate(rows, 1):
        pred = float(r.get("pred", 0.0) or 0.0)
        sym = str(r.get("symbol", ""))
        sym_html = html.escape(sym)  # DB 名称映射流向 HTML：动态串统一转义
        nm = html.escape(name_map.get(str(sym)[-6:].zfill(6), "—"))
        rank = float(r.get("rank", 0.0) or 0.0)
        pcolor = "#ff5c5c" if pred >= 0 else "#19c37d"  # A股：涨红跌绿
        rank_disp = format_rank(rank, rank_as_percent)  # 锐评 R8：序数不乘100，百分位才显示%
        body += (
            f"<tr><td style='color:#888'>{i}</td>"
            f"<td style='font-family:monospace'>{sym_html}</td>"
            f"<td>{nm}</td>"
            f"<td style='color:{pcolor};font-weight:600'>{pred*100:+.2f}%</td>"
            f"<td style='color:#888'>{rank_disp}</td></tr>"
        )
    return (
        "<table style='width:100%;border-collapse:collapse;font-size:14px'>"
        f"<thead><tr style='color:{head_color};text-align:left'>"
        f"<th>#</th><th>代码</th><th>名称</th><th>预测得分</th><th>{head_rank}</th></tr></thead>"
        f"<tbody>{body}</tbody></table>"
    )


# T-245 二道闸：看多/看空榜渲染前统一排雷（高危标的拦截 + 明示原因）
def _p1_name_map_local():
    try:
        from modules.fetcher import StockFetcher
        StockFetcher._warmup_stock_db()
        return getattr(StockFetcher, "_code_to_name", {}) or {}
    except Exception:  # noqa: BLE001
        return {}


def _gate_p1_board(rows, name_map):
    if not rows:
        return rows
    try:
        cands = [{"code": r.get("symbol", ""),
                  "name": name_map.get(str(r.get("symbol", ""))[-6:].zfill(6), "—")}
                 for r in rows]
        gated, summary = scan_and_gate(cands, top_k=len(rows) or 1)
        kicked = {str(k.get("code")) for k in summary.get("kicked", [])}
        kept = [r for r in rows if str(r.get("symbol", "")) not in kicked]
        for k in summary.get("kicked", []):
            st.caption(f"🚫 {k.get('name')}（{k.get('code')}）："
                       f"{'；'.join(k.get('reasons', []) or ['六维红旗'])}——已拦截，不进入榜单")
        return kept
    except Exception as e:  # noqa: BLE001
        logger.warning("[55] 二道闸异常，降级放行: %s", e)
        return rows


_nm = _p1_name_map_local()
long_rows = _gate_p1_board(loader.top_long(model, n), _nm)
short_rows = _gate_p1_board(loader.top_short(model, n), _nm)


def _top1_summary(rows: list) -> str:
    """T-269：折叠标签摘要——Top1 代码与预测得分（折叠后仍有信息量）。"""
    if not rows:
        return "暂无数据"
    r0 = rows[0]
    pred = float(r0.get("pred", 0.0) or 0.0)
    return f"Top1 {r0.get('symbol', '—')}（{pred*100:+.2f}%）· 共 {len(rows)} 只"


def _top1_name(rows: list) -> str:
    if not rows:
        return "暂无"
    r0 = rows[0]
    nm = _nm.get(str(r0.get("symbol", ""))[-6:].zfill(6), "—")
    pred = float(r0.get("pred", 0.0) or 0.0)
    return f"{nm}（{r0.get('symbol', '—')}，{pred*100:+.2f}%）"


_fresh_sentence = (f"信号已滞后 {_age} 天，只当参考。" if _age >= 15
                   else "信号新鲜，可直接参考。")
xc_info_banner(
    f"模型今天最看好 {_top1_name(long_rows)}；最不看好 {_top1_name(short_rows)}。{_fresh_sentence}",
    kind="info", icon="🎯",
)

_bc1, _bc2 = st.columns(2, gap="medium")
with _bc1:
    with ss_fold_useful("📈 看多榜", _top1_summary(long_rows), expanded=True, icon="📈"):
        st.markdown(_board_html(long_rows, "#ff5c5c"), unsafe_allow_html=True)  # ui_audit_exempt: unsafe-allow_html
with _bc2:
    with ss_fold_useful("📉 看空榜", _top1_summary(short_rows), expanded=True, icon="📉"):
        st.markdown(_board_html(short_rows, "#19c37d"), unsafe_allow_html=True)  # ui_audit_exempt: unsafe-allow_html

st.caption("预测得分 = 模型给的相对强弱（×100 展示），不是预期涨跌幅；"
           "全市场分位 = 在 1427 只样本中的位置（看多越接近 100%、看空越接近 0% 越靠前）。")

if beginner_mode:
    st.caption("已开启新手模式：只显示新手引导和双榜。关闭左侧「新手模式」可查看 "
               "三信号 A/B 对比、个股信号查询和组合构建诊断。")

# ───────────────────────── 三信号 A/B 对比 ─────────────────────────
if not beginner_mode and len(models) >= 2:
    st.markdown("### 🔬 三信号 A/B 对比（看多榜重叠度）")
    st.caption("Jaccard = 两模型看多榜交集 / 并集；重叠越低说明信号越互补。"
               "EV 与 GRU/融合高重叠属正常（同源 GRU），差异主要体现在湍流期的 regime 收缩。")

    body = ""
    for i in range(len(models)):
        for j in range(i + 1, len(models)):
            a, b = models[i], models[j]
            try:
                jac, inter = loader.top_overlap(a, b, n)
            except Exception:
                jac, inter = 0.0, 0
            body += (
                f"<tr><td>{loader.model_label(a)}</td><td>{loader.model_label(b)}</td>"
                f"<td style='text-align:center'>{inter}/{n}</td>"
                f"<td style='text-align:center;color:#9ec5fe'>{jac:.2f}</td></tr>"
            )
    # ui_audit_exempt: unsafe-allow-html 内部模型标签（loader 注册表常量）+ 数值 Jaccard 表，无用户/DB 输入流向
    st.markdown(
        "<table style='width:100%;border-collapse:collapse;font-size:14px'>"
        "<thead><tr style='color:#9ec5fe;text-align:left'>"
        "<th>信号 A</th><th>信号 B</th><th style='text-align:center'>看多榜重叠(前{n})</th>"
        "<th style='text-align:center'>Jaccard</th></tr></thead>"
        f"<tbody>{body}</tbody></table>".format(n=n),
        unsafe_allow_html=True,  # ui_audit_exempt: unsafe-allow_html
    )
    xc_success_box(
        "如何解读",
        hint="EV 在 2026 全量严格 hold-out 下把亏损从纯 GRU 的 −4.11% 收窄到 −1.87%（+2.24pp），"
             "且 IC 最高（0.0842）——全量候选最优。重叠高说明三者同源，EV 是同一 GRU 的"
             "事件因子增强版，而非独立新信号。",
    )

# ───────────────────────── 个股信号查询（进阶，新手模式隐藏） ─────────────────────────
if not beginner_mode:
    st.markdown("### 🔍 个股信号查询")
    sym = st.text_input("输入 P1 代码（如 sh600000 / sz000001）", "")
    if sym:
        df = loader.daily_df(model)
        if df is not None and not df.empty:
            sub = df[df["symbol"] == sym].copy()
            if sub.empty:
                st.info(f"信号文件中无 `{sym}` 的逐日记录（可能不在 1427 只池内或近期无预测）。")
            else:
                sub["date"] = pd.to_datetime(sub["date"])
                sub = sub.sort_values("date").tail(40)
                st.line_chart(sub.set_index("date")[["score"]], height=220,
                              width="stretch")
                st.dataframe(sub[["date", "symbol", "score", "signal"]].rename(
                    columns={"score": "预测得分", "signal": "信号"}), width="stretch")
        else:
            st.info("无法加载 daily 明细（pandas 不可用或文件解析失败）。")

# A 方向 L2：组合构建诊断折叠区（只读离线快照，不改动生产信号）
if not beginner_mode:
    st.markdown("---")
    render_portfolio_diag_fold(dark=dark)

st.markdown("---")
st.caption("口径与来源：P1-QuantFactor 信号文件（data/p1_signals/ 的 signal_*.json 离线导出，"
           "1427 只 A 股严格 2026 hold-out；以信号文件数据日期为准，非实时行情，每 5 分钟检测文件更新）。"
           "本页仅做信号可视化与对比，不构成任何投资建议。")