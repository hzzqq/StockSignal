# -*- coding: utf-8 -*-  # noqa: UP009
"""
页面 54：今日决策面板（StockSignal 差异化核心 —— 事件驱动 + 市场情绪闭环）

把牧羊人三块能力串成一条可直接用的决策链：
  情绪信号（市场温度 + 情绪周期六阶段 + 连板梯队晋级率）
        → 仓位建议（透明推导的仓位区间 + 一句话理由）
        → 复盘归档（保存今日决策快照 + 历史情绪回测验证准不准）

区别于 50_市场情绪（看「冷/热到什么程度」），本页只回答一个问题：
  「今天我该几成仓、为什么、盘后怎么验。」
数据层全部复用 modules.shepherd / shepherd_ladder / shepherd_forecast / shepherd_note，单源失败优雅降级。
"""
import streamlit as st  # noqa: I001
from modules import colors
import html
import logging
from datetime import datetime  # noqa: F401

logger = logging.getLogger(__name__)

from modules.page_utils import (render_standard_page,  # noqa: I001
    last_data_date as _last_data_date,
    row_to_indicators as _row_to_indicators,
    temp_gauge as _temp_gauge)
from modules.shepherd import (get_shepherd_indicators, shepherd_temperature, THRESHOLDS)
from modules import shepherd_ladder as _sl
from modules import shepherd_forecast as _sf
from modules import shepherd_note as _sn
# 仓位推导收敛到 modules.decision 单一实现：决策面板 / 每日快照脚本 / 首页 banner 三处共用，
# 避免各写一份漂移成互相矛盾的建议。改规则只需改 decision.derive_position 一处。
from modules.decision import (derive_position, load_snapshot, is_stale,  # noqa: F401
                             event_position_adj, event_long_symbols,
                             event_edge, format_event_edge,
                             compute_dual_factor_inputs)
from modules.data_health import health_rows, assess_freshness
from modules.decision_view import render_signal_cards, render_position_card, render_ladder_table, render_freshness_badge, render_decision_loop_alarm
from modules import data_health as _dh
from modules import decision_track as _track
from modules import calibration as _cal
from modules.experiment_improvements import shap_style_attribution
from modules.page_guard import safe_fragment, render_data_degradation_banner
from modules.page_widgets import _section_title, _in_trading_hours, _empty_info
from modules.ui_kit import xc_handle_error, xc_info_banner, xc_success_box, xc_warn_box, ss_hover_preview, xc_kpi_grid, xc_bento_kpi, xc_content_card  # noqa: F401
from modules.p1_signal import P1SignalLoader  # P1 量化信号加载器（EV/GRU/融合）
from modules.p1_portfolio_diag import (render_alpha_decay_badge, render_portfolio_diag_fold)  # A 方向 L1/L2：组合构建诊断（只读快照）
from modules.event_factor import get_event_factor, fusion_source_note  # 事件因子适配器（真实信号，无合成）；B：融合来源旁注
from modules.next_day_edge_view import render_next_day_edge  # 次日情绪极值判断组件（复用 panic_reversal）


dark = render_standard_page(
    title="今日决策面板 · 情绪信号→仓位→复盘", icon="🎯",
    caption="把牧羊人三块能力串成一条可执行的决策链：市场温度 + 情绪周期六阶段 + 连板梯队晋级率 "
            "→ 透明推导的仓位建议 → 盘后保存快照、回测验证。事件驱动 + 市场情绪，是 StockSignal 的差异化主线。",
)
st.page_link("pages/50_市场情绪.py", label="🌡️ 看《市场情绪》广度与温度计（互补视角 / 指标明细）", icon="🔗")
# T-277：「怎么用」说明收进 ℹ️ 悬浮标注（占地收敛，内容全保留）
ss_hover_preview("ℹ️ 怎么用", (
    "<div style='line-height:1.85'>"
    "① 顶部「情绪信号总览」给你今天市场冷热的三个读数；② 「仓位建议」由温度/周期/评分/晋级率透明推导，"
    "可逐条核对理由；③ 盘后用「复盘归档」一键保存今日决策快照，并对历史情绪做回测，验证预判准不准。"
    "</div>"))

# ── 决策闭环主动告警：调度是否还活着，一眼可见（根治 09-10/09-15 静默停摆）──
render_decision_loop_alarm()
# T-239：数据源降级横幅（G1 缺口补齐）——取数源不稳/不可用时顶部红/橙提示，避免无感假新鲜
render_data_degradation_banner()
# A 方向 L1：alpha 衰减预警徽标（只读离线诊断快照，纯展示，零风险）
render_alpha_decay_badge()


# ───────────────────────── 本地辅助 ─────────────────────────
@st.cache_data(ttl=600, show_spinner=False)
def _load_shepherd(days: int = 60):
    return get_shepherd_indicators(days=days)


def _signal_light(key, value):
    """按 THRESHOLDS 给单一牧羊人指标打信号灯（高=热 / 高=冷 / dir=0 观察项）。"""
    th = THRESHOLDS.get(key)
    if value is None or th is None:
        return ("—", "#888", "暂无数据")
    if th["dir"] == 0:
        return ("观察", "#888", f"{th['name']} {value:.2f}{th['unit']}（不参与温度计）")
    if th["dir"] > 0:
        if value >= th["hot"]:
            return (th["hot_label"], "#ee2a2a", f"{th['name']} {value:.0f}{th['unit']}，情绪亢奋")
        if value >= th["warm"]:
            return ("常温", "#f59e0b", f"{th['name']} {value:.0f}{th['unit']}，中性")
        return (th["cold_label"], "#3b82f6", f"{th['name']} {value:.0f}{th['unit']}，偏冷")
    else:
        if value <= th["hot"]:
            return (th["hot_label"], "#10b981", f"{th['name']} {value:.0f}{th['unit']}，安全")
        if value <= th["warm"]:
            return ("常温", "#f59e0b", f"{th['name']} {value:.0f}{th['unit']}，中性")
        return (th["cold_label"], "#ee2a2a", f"{th['name']} {value:.0f}{th['unit']}，风险")


# ───────────────────────── 顶部：情绪信号总览 + 仓位建议 ─────────────────────────
def _render_hero(df, today, prev, meta=None):
    # 数据来自 SQLite 缓存降级时，显示提示横幅（与 50_市场情绪 同口径）
    import pandas as pd
    import plotly.graph_objects as go
    if meta and isinstance(meta, dict) and meta.get("_cache_fallback"):
        msg = meta.get("_cache_message", "当前展示为最近一次成功缓存的数据（网络暂时不可用）")
        # 缓存提示文案来自数据层 meta，按防御性规范 html.escape
        st.markdown(
            f'<div style="background:#fff3cd;border:1px solid #ffc107;'
            f'border-radius:var(--ss-radius-sm);padding:8px 14px;font-size:13px;color:#856404">'
            f'📦 <b>缓存模式</b>：{html.escape(str(msg))}</div>',
            unsafe_allow_html=True,  # ui_audit_exempt: unsafe-allow_html
        )
    try:
        temp = shepherd_temperature(today)
    except Exception as e:  # noqa: BLE001
        xc_handle_error("市场温度计算失败", e)
        temp = 50.0
    try:
        fc = _sf.forecast_next_day(today, prev) if today else None
    except Exception as e:  # noqa: BLE001
        xc_handle_error("次日预判计算失败", e)
        fc = None
    try:
        promo = _sl.ladder_promotion_rates()
    except Exception:  # noqa: BLE001
        promo = dict(overall=None)

    cyc = (fc or {}).get("cycle") or {}
    bias = (fc or {}).get("bias", "中性")
    score = (fc or {}).get("score", 0)
    # 晋级率小样本门控：对齐 current_promo_as_indicators 的 actionable 约定
    # （R-晋级率 修复只落地了一半，仓位推导路径此前仍吃小样本 overall）。
    # actionable=False → overall=None → derive_position 走「不加不减」铁律。
    overall = promo.get("overall") if promo.get("actionable", True) else None

    # 环比 delta（较昨日）：温度直接算；晋级率用历史倒数第二日做基准
    prev_temp = None
    try:
        if prev:
            prev_temp = shepherd_temperature(prev)
    except Exception:  # noqa: BLE001
        prev_temp = None
    temp_delta = (temp - prev_temp) if (prev_temp is not None) else None
    prev_ov = None
    try:
        prev_ov = _sl.prev_overall()
    except Exception:  # noqa: BLE001
        prev_ov = None
    overall_delta = (overall - prev_ov) if (overall is not None and prev_ov is not None) else None

    # ① 情绪信号总览：四张读数卡（共享组件，与 50_市场情绪 同源，避免渲染漂移）
    render_signal_cards(temp, cyc.get("name", ""), cyc.get("emoji", "⚪"),
                        score, bias, overall, promo.get("latest_date", "—"),
                        temp_delta=temp_delta, overall_delta=overall_delta)

    # 情绪仪表盘化（gauge）：把 0-100 市场温度用仪表盘呈现，风险语义配色（冷蓝→热红）
    try:
        _tg_level = "过热" if temp >= 70 else ("温和" if temp >= 45 else "偏冷")
        _tg_color = "#ee2a2a" if temp >= 70 else ("#2b8aef" if temp >= 45 else "#3b82f6")
        st.plotly_chart(_temp_gauge(temp, dark, "市场温度 · 牧羊人 17 项综合", _tg_level, _tg_color),
                        width="stretch")
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: except-pass 市场温度仪表盘为附加视图，失败不阻塞信号卡与仓位卡主体渲染
        pass

    # 数据新鲜度守卫 + 事件因子接入（S1/S2/S5 收敛为单一来源）
    # 实时与 build_snapshot 共用 assess_freshness：统一阈值（warn≥4 / stale≥8）、
    # 取最滞后源判定（避免「牧羊人新鲜但事件因子滞后 21 天」被掩盖）。
    # 事件因子走模块级 300s 缓存，失败降级为 None（不臆造）。只算一次，徽标与仓位卡复用。
    event_adj_val = None
    event_as_of = None
    try:
        _evd = event_position_adj()
        if isinstance(_evd, dict):
            event_adj_val = _evd.get("adj")
            event_as_of = _evd.get("as_of")
    except Exception:  # noqa: BLE001
        event_adj_val = None
        event_as_of = None
    # 暴露事件调节量到 session_state，供冒烟测试做「数据正确性」断言（不渲染、纯透传）
    try:
        st.session_state["decision_event_adj"] = event_adj_val
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: except-pass session_state 纯透传供冒烟测试断言，不渲染，写入失败可忽略
        pass

    # 新鲜度徽标：与「决策快照」快照片段同源（替代 S2 手算 _age，改用统一守卫）
    try:
        _dstr = _last_data_date(df)
    except Exception:  # noqa: BLE001
        _dstr = None
    _fresh = assess_freshness({"牧羊人情绪": _dstr, "事件因子": event_as_of})
    _stale_bits = [
        f"{name}截至 {s['as_of']}（滞后 {s['lag_days']} 天）"
        for name, s in _fresh["sources"].items()
        if s["status"] in ("warn", "stale") and s["as_of"]
    ]
    if _fresh["status"] in ("warn", "stale"):
        if _stale_bits:
            xc_warn_box("⏰ 数据滞后：" + "、".join(_stale_bits)
                       + "——决策依据可能偏旧，谨慎参考")
        else:
            xc_warn_box("⏰ 部分数据来源日期缺失，决策依据可能偏旧，谨慎参考")
    elif _fresh["status"] == "unknown":
        st.caption("数据来源日期缺失，新鲜度未知")
    else:
        _bits = [f"{name} {s['as_of']}" for name, s in _fresh["sources"].items()
                 if s.get("as_of")]
        if _bits:
            st.caption("数据截至：" + "、".join(_bits))

    # ③ 决策数据健康看板：把守卫扩到「全部」决策相关源（S9），不止牧羊人+事件因子。
    # 任一源陈旧即整体告警，避免连板晋级率/事件池/市场温度/快照陈旧时面板静默。
    try:
        _hr = health_rows()
        _any_stale = any(r["status"] == "stale" for r in _hr)
        _any_warn = any(r["status"] == "warn" for r in _hr)
        with st.expander("🩺 决策数据健康（全部源新鲜度）", expanded=_any_stale or _any_warn):
            for r in _hr:
                _d = r["as_of"] or "未知"
                _lag = f"滞后 {r['lag_days']} 天" if isinstance(r["lag_days"], int) else "无日期"
                _icon = {"ok": "🟢", "warn": "🟡", "stale": "🔴", "unknown": "⚪"}.get(r["status"], "⚪")
                st.caption(f"{_icon} {r['name']}：截至 {_d}（{_lag}）")
            if _any_stale:
                xc_warn_box("⚠️ 存在陈旧数据源，以上仓位/信号建议请谨慎参考；刷新陈旧源后再决策。")
                st.caption("刷新命令：`python scripts/check_data_health.py --refresh`（加 `--exec` 尝试自动刷新，有网才真成功）")
    except Exception as e:  # noqa: BLE001 - T-217：健康面板数据失败留痕（原静默 pass → 面板静默缩水）
        logger.warning("决策数据健康面板渲染失败: %s", e)

    # ② 仓位建议大卡（闭环的输出端）
    # 事件驱动催化：实时接通事件因子，消除「活/归档漂移」（S1 自找缺口）。
    # 与 build_snapshot 同源（都走 event_position_adj），保证实时卡与归档快照一致；
    # 底层读 11MB 信号文件，靠模块级 300s 缓存避免每次刷新重读。失败则降级为 None（不臆造）。

    # T-183 双因子接线：与 build_snapshot 同源（compute_dual_factor_inputs），
    # 保证实时卡与归档快照一致；数据缺失诚实降级 None（不臆造）。
    _dfi = compute_dual_factor_inputs()
    pos = derive_position(temp, score, bias, cyc.get("name", ""), overall,
                          event_adj=event_adj_val, explain=True,
                          herd_score=_dfi.get("herd_score"),
                          herd_side=_dfi.get("herd_side"),
                          regime_state=_dfi.get("regime_state"),
                          regime_confidence=_dfi.get("regime_confidence"))
    # 方向 #7：信号陈旧→决策显式降权（可读化徽标）。在仓位卡之前先把"诚实边界"摊开：
    # 不仅说"数据滞后"，还明确"仓位已因此降权到 X%"，并把"停更(stalled)源"标注出来。
    # F821 修复（2026-11-02）：原实现位于 pos 定义之前，position_pct=pos["pct"] 恒抛
    # NameError 被外层 except 吞掉 → 徽标永不渲染。移至 derive_position 之后。
    try:
        _all_fresh = assess_freshness({r["name"]: r["as_of"] for r in _dh.health_rows()})
        _stalled = _dh.detect_stall()
        render_freshness_badge(_all_fresh, stalled=_stalled, position_pct=pos["pct"])
    except Exception as e:  # noqa: BLE001 - T-217：新鲜度徽标是诚实语义载体，失败留痕不静默
        logger.warning("新鲜度徽标渲染失败: %s", e)

    # 暴露最终仓位到 session_state，供冒烟测试做「数据正确性」断言（不渲染、纯透传）
    try:
        st.session_state["decision_pos_pct"] = pos["pct"]
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: except-pass session_state 纯透传供冒烟测试断言，渲染走下方仓位卡，写入失败可忽略
        pass
    render_position_card(pos, bias=bias, confidence=(fc or {}).get("confidence", 0),
                         cyc_name=cyc.get("name", ""))

    # T-183 双因子透明展示：拥挤度与市场状态摊给用户（additive，仅视觉层）
    if _dfi.get("available"):
        _bits = []
        _hs, _sd = _dfi.get("herd_score"), _dfi.get("herd_side")
        _rs, _rc = _dfi.get("regime_state"), _dfi.get("regime_confidence")
        if _hs is not None:
            _side_txt = {"greed": "红挤", "fear": "绿挤"}.get(_sd, "无向")
            _bits.append(f"🐑 羊群拥挤度 {_hs:.0f}（{_side_txt}）")
        if _rs is not None:
            _rc_txt = f"{_rc:.0%}" if _rc is not None else "—"
            _bits.append(f"📊 市场状态 {_rs}（置信度 {_rc_txt}）")
        _as_of = (_dfi.get("detail") or {}).get("as_of")
        if _bits:
            st.caption(" · ".join(_bits) + (f" —— 数据截至 {_as_of}" if _as_of else ""))

    # F3 决策可解释归因：把上方仓位的每个因子贡献摊开，透明可解释（单一真理源 derive_position）。
    try:
        _contrib = pos.get("contributions") or []
        _sens = pos.get("sensitivity") or {}
        if _contrib:
            st.markdown("**🧩 仓位归因（可解释）** —— 每个因子对最终仓位的边际贡献（百分点）")
            _UP, _DOWN = colors.UP_COLOR, colors.DOWN_COLOR  # 红涨绿跌：加仓=红，减仓=绿
            _fac = [c["factor"] for c in _contrib]
            _d = [float(c["delta"]) for c in _contrib]
            _run = [float(c["running"]) for c in _contrib]
            _colors = [_UP if x >= 0 else _DOWN for x in _d]
            _fig = go.Figure(go.Bar(
                x=_d, y=_fac, orientation="h",
                marker_color=_colors,
                text=[f"{x:+.1f} → {r:.0f}" for x, r in zip(_d, _run)],  # noqa: B905
                textposition="auto",
            ))
            _fig.update_layout(
                template="plotly_dark" if dark else "plotly_white",
                height=max(180, 40 * len(_fac) + 60), margin=dict(l=140, r=20, t=10, b=20),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#e5e7eb" if dark else "#1f2937"),
                xaxis_title="仓位贡献 (pt)",
            )
            st.plotly_chart(_fig, width="stretch")
            _parts = []
            if "temp_+5" in _sens:
                _parts.append(f"温度±5 → 仓位∓{abs(_sens['temp_+5']):.0f}pt")
            if "promo_+5" in _sens:
                _parts.append(f"梯队晋级率±5 → 仓位∓{abs(_sens['promo_+5']):.0f}pt")
            if "event_+5" in _sens:
                _parts.append(f"事件催化+5 → 仓位+{_sens['event_+5']:.0f}pt")
            if _parts:
                st.caption("🔎 局部敏感度：" + "；".join(_parts) + "（展示值基于 ±5 的线性近似）")
            # 毕设改进 #4：SHAP 式因子归因表（标准化归因，直接用作论文"可解释融合"证据）
            try:
                _attr = shap_style_attribution(_contrib)
                if _attr:
                    _attr_df = pd.DataFrame(
                        [{"因子": k, "仓位贡献 (pt)": round(v, 1)} for k, v in _attr.items()])
                    st.markdown("**🧠 SHAP 式因子归因表**（按贡献绝对值排序 · 毕设可解释性改进 #4）")
                    st.dataframe(_attr_df, width="stretch", hide_index=True, key="shap_attr_tbl")
                    st.caption("归因基于决策闭环单一真理源 derive_position 的 contributions，"
                               "标准化为 SHAP 式因子贡献表——对应开题改进清单 #4 可解释 AI(XAI)。")
            except Exception as e:  # noqa: BLE401
                # SHAP 式归因表是可解释性附加视图，失败不阻塞仓位主卡；留痕便于定位推导异常。
                logger.warning("[54_今日决策面板.py] SHAP 式因子归因表生成失败，跳过该表：%s", e)
    except Exception as e:  # noqa: BLE001
        # 归因块整体 best-effort，失败仅不展示归因表；留痕避免归因静默消失。
        logger.warning("[54_今日决策面板.py] 仓位归因块渲染失败，仅跳过归因视图：%s", e)

    # S4 事件驱动多头池下钻：实时卡可见具体标的，透明可解释（与事件催化同源）。
    # 信号可用（多头池非空）才展示；读不到/异常则静默降级，不拖崩卡片。
    try:
        ev_syms = event_long_symbols(top_n=20)
    except Exception:  # noqa: BLE001
        ev_syms = None
    if ev_syms:
        _n = len(ev_syms)
        with st.expander(f"🔍 事件驱动多头池（前 {_n} 只，点开看标的）", expanded=False):
            _sym_df = pd.DataFrame(ev_syms).rename(
                columns={"symbol": "代码", "score": "模型百分位"})
            st.dataframe(_sym_df, width="stretch", hide_index=True, key="ev_long_expand")
            st.caption("事件驱动催化 +X% 即来源于此多头池广度（每满 10 只 +1pt）。"
                       "点开看具体标的，非买入建议；数据来自 P1 EV 事件因子。")

    # S16：把事件因子 efficacy 诚实摊到 UI——决策逻辑已用 edge 归零无优势催化，
    # 这里让用户看见"事件驱动到底有没有用"，而非只默默归零。
    try:
        _ee = format_event_edge(event_edge(), event_adj_val)
        if _ee:
            if _ee["level"] == "warn":
                xc_warn_box(_ee["text"])
            elif _ee["level"] == "ok":
                xc_success_box(_ee["text"])
            else:
                st.caption(_ee["text"])
    except Exception as e:  # noqa: BLE001 - T-217：事件提示含取数（event_edge），失败留痕不静默
        logger.warning("事件提示渲染失败: %s", e)


@safe_fragment("今日决策", run_every=180 if _in_trading_hours() else None)
def fragment_decision():
    """情绪信号总览 + 仓位建议（交易时段自动刷新，隔离渲染失败）。"""
    try:
        with st.spinner("加载牧羊人指标…"):
            df, meta = _load_shepherd(60)
    except Exception as e:  # noqa: BLE401
        xc_handle_error("牧羊人指标加载失败", e, hint="请稍后重试，或检查网络与数据源连接")
        return
    if df is None or df.empty:
        _empty_info("暂无牧羊人指标数据（网络/代理受限）。")
        return
    today = _row_to_indicators(df, -1)
    prev = _row_to_indicators(df, -2) if len(df) >= 2 else None
    try:
        today.update(_sl.current_promo_as_indicators())
    except Exception as e:  # noqa: BLE401 - T-217：晋级率指标合并失败留痕（原静默缺数据）
        logger.warning("晋级率指标合并失败（今日 hero 缺晋级率数据）: %s", e)
    _render_hero(df, today, prev, meta)


# ───────────────────────── 情绪信号明细（17 项温度计） ─────────────────────────
@safe_fragment("情绪信号明细")
def fragment_signals():
    _section_title("📡 情绪信号明细（牧羊人 17 项温度计）", accent="#7c5cff")
    try:
        df, _ = _load_shepherd(60)
    except Exception as e:  # noqa: BLE401
        xc_handle_error("牧羊人指标加载失败", e)
        return
    if df is None or df.empty:
        _empty_info("暂无数据。")
        return
    today = _row_to_indicators(df, -1)
    if not today:
        _empty_info("今日指标不足。")
        return

    cols = st.columns(3)
    idx = 0
    for key, th in THRESHOLDS.items():
        v = today.get(key)
        label, color, tip = _signal_light(key, v)
        with cols[idx % 3]:
            # ui_audit_exempt: unsafe-allow_html 信号灯卡，指标名来自 THRESHOLDS 内置常量，label/tip/色板来自内部 _signal_light 判定
            st.markdown(
                f"<div style='border-left:3px solid {color};padding:6px 10px;margin:5px 0;"
                f"background:rgba(255,255,255,.03);border-radius:0 8px 8px 0'>"
                f"<div style='display:flex;justify-content:space-between;font-size:13px'>"
                f"<span>{th.get('name', key)}</span>"
                f"<b style='color:{color}'>{label}</b></div>"
                f"<div style='font-size:12px;opacity:.7'>{tip}</div></div>",
                unsafe_allow_html=True,  # ui_audit_exempt: unsafe-allow_html
            )
        idx += 1
    st.caption(f"数据日期：{_last_data_date(df)}　·　信号灯按《牧羊人·情绪温度计》阈值口径，红=热/风险，蓝=冷/安全，黄=中性。")


# ───────────────────────── 次日情绪极值判断（恐慌反弹信号） ─────────────────────────
@safe_fragment("次日情绪极值判断")
def fragment_next_day_edge():
    """把「牧羊人情绪极值 → 次日行情」接进决策面板：只有极端恐慌→次日反弹这一条有统计依据，
    其余日子诚实弃权，不硬猜方向。复用 modules.sentiment_edge.panic_reversal。"""
    _section_title("🔮 次日情绪极值判断（恐慌反弹信号）", accent="#ff5c8a")
    try:
        render_next_day_edge(dark=dark)
    except Exception as e:  # noqa: BLE401 - 该组件失败不得拖垮整页
        xc_handle_error("次日情绪极值判断渲染失败", e)


# ───────────────────────── 连板梯队晋级率 ─────────────────────────
@safe_fragment("连板梯队晋级率")
def fragment_ladder():
    _section_title("🪜 连板梯队晋级率（接力意愿温度计）", accent="#f59e0b")
    try:
        promo = _sl.ladder_promotion_rates()
    except Exception as e:  # noqa: BLE401
        xc_handle_error("晋级率计算失败", e)
        return
    if not promo.get("ready"):
        _empty_info("连板梯队历史不足 2 日，暂无晋级率（每日收盘后本页会自动落盘快照，积累后即可算）。")
        return
    overall = promo.get("overall")  # noqa: F841
    render_ladder_table(promo)


# ───────────────────────── P1 量化信号 · 多头侧灰度（事件驱动参考） ─────────────────────────
@safe_fragment("P1量化信号参考")
def fragment_p1_ev():
    """把 P1-QuantFactor 的 EV 看多榜接入决策面板，作为**多头侧灰度参考层**。

    ⚠️ 灰度定位：这是神经网络给出的「未来 N 日超额收益概率」排序，不是 StockSignal 的
    买入指令。它与本页牧羊人情绪信号相互独立、互为补充——情绪定仓位（该几成仓），
    P1 定个股（仓里买什么）。两者一致时增强信心，分歧时提示人工复核。
    """
    _section_title("🧠 P1 量化信号 · 多头侧灰度参考", accent="#5b6cff")
    if "p1_loader_54" not in st.session_state:
        st.session_state.p1_loader_54 = P1SignalLoader(ttl=300)
    ld: P1SignalLoader = st.session_state.p1_loader_54

    models = ld.available_models()
    if not models:
        _empty_info("未找到 P1 信号文件（data/p1_signals/ 或 P1 产出目录）。"
                    "详见 data/p1_signals/README.md。")
        return
    # 主推：默认 v41 融合候选；缺则回退 EV；再缺则取首个可用模型
    model = ("v41blend_w30" if "v41blend_w30" in models
             else ("ev" if "ev" in models else models[0]))

    # 信号质量体检披露（gru 一路 research_only，禁止用于投资决策；EV/Baseline 无 quality 块则不渲染）
    _p1q = ld.quality(model)
    if _p1q is not None and not _p1q.get("usable_for_decision", True):
        xc_warn_box(
            f"⚠️ 信号质量体检：{ld.model_label(model)} 为 research_only，禁止用于投资决策",
            hint=f"{_p1q.get('warning', '')}\n\n{_p1q.get('note', '')}",
        )

    col_ref, col_btn = st.columns([4, 1])
    with col_ref:
        _p1_age = ld.signal_age_days(model)
        _p1_lag_note = f"　·　⚠️ 信号滞后 {_p1_age} 自然日，建议仅供参考" \
            if (_p1_age or 0) >= 15 else ""
        st.caption(f"信号模型：**{ld.model_label(model)}**　·　数据日期：{ld.latest_date(model) or '未知'}{_p1_lag_note}"
                   f"　·　与牧羊人情绪信号独立互补（情绪定仓位 / P1 定个股）")
    with col_btn:
        if st.button("🔄", key="p1_ev_refresh",
                     help="刷新：P1 重新导出信号后点此立即生效"):
            ld.invalidate()
            st.rerun(scope="fragment")

    try:
        long_rows = ld.top_long(model, 15)
    except Exception as e:  # noqa: BLE401
        xc_handle_error("EV 看多榜加载失败", e)
        return

    # 灰度参考卡：明确标注 ML 参考、非买入指令；红=A股涨色
    body = (
        "P1 神经网络给出的多头候选（按预测得分排序）。**仅作参考，非买入指令**；"
        "A 股零售建议仅取多头侧，并与本页牧羊人仓位建议配合使用。"
    )
    xc_content_card("多头侧灰度 · EV 看多榜（前 15）", body, icon="🧠")

    if not long_rows:
        _empty_info("该信号无看多条目。")
        return
    # T-259：名称映射（同「事件驱动看多榜」范式，本地股票库零网络）
    name_map = {}
    try:
        from modules.fetcher import StockFetcher
        StockFetcher._warmup_stock_db()
        name_map = getattr(StockFetcher, "_code_to_name", {}) or {}
    except Exception:  # noqa: BLE401
        name_map = {}
    rows_html = ""
    for i, r in enumerate(long_rows, 1):
        pred = float(r.get("pred", 0.0) or 0.0)
        sym = r.get("symbol", "")
        nm = name_map.get(str(sym)[-6:].zfill(6), "—")
        pcolor = "#ff5c5c" if pred >= 0 else "#19c37d"
        rows_html += (
            f"<tr><td style='color:#888'>{i}</td>"
            f"<td style='font-family:monospace'>{html.escape(str(sym))}</td>"
            f"<td>{html.escape(str(nm))}</td>"
            f"<td style='color:{pcolor};font-weight:600'>{pred*100:+.2f}%</td></tr>"
        )
    with st.expander("📋 看多榜明细（前 15 · 点击展开）", expanded=False):
        # ui_audit_exempt: unsafe-allow_html 看多榜明细表，表头内置常量，symbol/name 已在 rows_html 逐格 html.escape
        st.markdown(
            "<table style='width:100%;border-collapse:collapse;font-size:14px'>"
            "<thead><tr style='color:#ff5c5c;text-align:left'>"
            "<th>#</th><th>代码</th><th>名称</th><th>预测得分</th></tr></thead>"
            f"<tbody>{rows_html}</tbody></table>",
            unsafe_allow_html=True,  # ui_audit_exempt: unsafe-allow_html
        )

    # 稳定性附注：EV 与 GRU/融合看多榜重叠越低越互补；此处仅提示，不做重负载 A/B
    with st.expander("ℹ️ 这是什么 / 怎么用", expanded=False):
        st.markdown(
            "这是 P1-QuantFactor 用 1427 只 A 股训练的 GRU 神经网络、并入「牧羊人市场广度情绪」"
            "9 维事件因子后的**看多榜**。它是统计意义上的超额收益概率排序，**不是**涨跌预测；"
            "2026 单年口径订正：此前「仍为负」系 rf=15 错配桶所致；rf=10（=horizon，非重叠桶）下 2026 已转正（GRU +8.67%、EV +11.56%）。把它当「候选池」而非「指令」：\n"
            "- 与牧羊人仓位建议**一致**时（温度偏多 + P1 看多）→ 增强信心；\n"
            "- **分歧**时（温度退潮但 P1 仍看多某股）→ 提示人工复核，不盲目跟。\n"
            "完整三信号 A/B 对比见「🧠 P1 量化信号」专页。"
        )
    # A/B 重叠（轻量：仅与 gru 比，gru 已加载则快；未加载则跳过避免拉 55MB）
    if "gru" in models and model != "gru":
        try:
            jac, inter = ld.top_overlap(model, "gru", 15)
            st.caption(f"稳定性：与纯 GRU 看多榜重叠 {inter}/15（Jaccard={jac:.2f}）——"
                       f"同源 GRU 的高重叠属正常，差异主要在湍流期 regime 收缩。")
        except Exception as e:  # noqa: BLE401
            # 与 GRU 看多榜重叠为附加 caption；未加载模型时跳过是预期，留 debug 便于排查真实异常。
            logger.debug("[54_今日决策面板.py] GRU 重叠 caption 跳过（模型未加载或计算失败）：%s", e)

    # ── 个股事件因子查询（事件因子适配器端到端可用）──
    st.divider()
    _q = st.text_input("🔍 查个股事件因子（P1 EV）",
                       placeholder="如 sh600000 / sz000001", key="p1_ev_symbol_q")
    # 宏观上下文需联网取 akshare 指标：默认关闭，用户显式勾选才取数（不无声联网）。
    _show_macro = st.checkbox("🌐 显示全球宏观上下文（联网取数，不参与评分）",
                              value=False, key="p54_show_macro")
    if _q:
        try:
            # 第五源（语音转写事件）仅对当前登录用户启用：隐私闸门在 source 层强制，
            # 未登录 / 会话不可用时传 None，get_event_factor 行为与旧版完全一致。
            try:
                from modules.session import get_user
                _ve_user = (get_user() or {}).get("username") or None
            except Exception:  # noqa: BLE001 - 会话不可用时跳过第五源（诚实降级）
                _ve_user = None
            ef = get_event_factor(_q.strip(), model=model, loader=ld,
                                  voice_user=_ve_user,
                                  include_macro=_show_macro)
        except Exception as e:  # noqa: BLE401
            ef = {"available": False, "reason": str(e)}
        if ef.get("available"):
            _sc = ef.get("score")
            # 量纲：P1 源 score 是小数比率（+.2%），新闻/龙虎榜/主表/语音源是 0-100 分。
            # 旧版对所有源统一用百分比，会把 52 分显示成 +5200.00% —— 此处按源分流。
            _is_ratio = str(ef.get("source") or "").startswith("P1-")
            if isinstance(_sc, (int, float)):
                if _is_ratio:
                    _sc_txt = f"{_sc:+.2%}"
                    _col = "#ff5c5c" if _sc >= 0 else "#19c37d"  # A股：涨红跌绿
                else:
                    _sc_txt = f"{_sc:.1f} 分"
                    _sig = ef.get("signal")
                    _col = ("#ff5c5c" if _sig == "看多" else
                            "#19c37d" if _sig == "看空" else "#888")
            else:
                _sc_txt = "—"
                _col = "#888"
            st.markdown(
                f"**{html.escape(str(ef['symbol']))}**　事件因子得分："
                f"<span style='color:{_col};font-weight:600'>{_sc_txt}</span>"
                f"　信号：<b>{ef.get('signal')}</b>　来源：<code>{ef.get('source')}</code>",
                unsafe_allow_html=True)  # ui_audit_exempt: unsafe-allow_html
            st.caption(fusion_source_note(_q.strip()))  # B：事件融合来源旁注（纯展示，零逻辑分支）
            if _show_macro:
                _mc = ef.get("macro") or {}
                if _mc.get("available"):
                    st.caption(
                        f"🌐 全球宏观上下文：风险偏好 {_mc.get('regime_score')}/100"
                        f"（{_mc.get('liquidity')}）｜数据日 {_mc.get('date') or '未提供'}"
                        f"｜{_mc.get('source')} 确定性规则合成（非 AI 洞见），不参与事件因子评分"
                    )
                else:
                    st.caption(
                        f"🌐 全球宏观上下文暂不可用：{_mc.get('reason', '未知')}（不编造、不填充）"
                    )
        else:
            # fix（T-258）：查询无结果分支——原 else 挂在 if _q 上，既造成空输入
            # UnboundLocalError（ef 未绑定），又让「无信号」提示从未显示过。
            xc_info_banner(f"该标的无事件因子信号：{ef.get('reason', '未知')}")
    else:
        xc_info_banner("输入代码（如 sh600000 / sz000001）查询个股事件因子")


@safe_fragment("事件驱动看多榜")
def fragment_calibration_ready_banner():
    """校准闭环最后一英里（S8）：样本够时**主动**提醒，不必滚到校准区才看到补丁就绪。

    仅在 ``verdict.ready`` 时显示醒目 callout，带可复制的落地命令；人仍在回路
    （默认 dry-run 仅预览，``--apply`` 才写 CYCLE_ADJ）。verdict 结果缓存进
    session_state，``fragment_calibration`` 复用，避免双算。
    """
    try:
        v = _cal.verdict()
    except Exception:  # noqa: BLE001
        return
    try:
        st.session_state["_cal_verdict"] = v
    except Exception:  # noqa: BLE001
        # ui_audit_exempt: except-pass verdict 缓存进 session_state 仅供 fragment_calibration 复用，写入失败可忽略
        pass
    if not v.get("ready"):
        return
    _cmd = "python scripts/apply_calibration.py --apply"
    if v.get("stale"):
        # 样本够但打分陈旧 → 降级为告警，绝不照亮「就绪」（与决策新鲜度守卫同源）
        _sd = v.get("stale_days")
        _lsd = v.get("last_scored_date")
        xc_warn_box(
            f"⚠️ **刻度校准补丁「暂缓就绪」**：样本数已够，但最近一次打分停在 {_lsd}（{_sd} 天前），"
            "所谓「可采纳补丁」是基于**陈旧回测**算出的——与拿旧数据当当日结论同性质，落地会误导仓位刻度。\n\n"
            "请先刷新校准证据再校准：\n"
            f"```bash\npython scripts/daily_snapshot.py --score-only\n```\n"
            "（重新给历史预测打次日涨跌分，prediction_log 更新后本提示会自动消失。）"
        )
        return
    xc_success_box(
        "✅ **刻度校准补丁已就绪**：回测样本已积累到可采纳阈值，建议执行以下命令把建议刻度"
        f"写入 `modules/decision.py` 的 `CYCLE_ADJ`（写前自动备份 + 审计，需人触发）：\n\n"
        f"```bash\n{_cmd}\n```\n\n"
        "先 `python scripts/apply_calibration.py`（**不加** `--apply`）预览将改动的刻度，确认无误再加 `--apply`。"
    )


def fragment_event_driven_pool():
    """📈 事件驱动看多榜：把真实事件因子（P1 EV）直接落成「选股候选池」。

    与上方「🧠 P1 量化信号」的区别：那里是模型无关的「多头侧灰度参考」，
    这里是**事件因子维度的选股池**（ev 模型 = EV 事件因子，已并入牧羊人情绪
    9 维事件/regime 通道），明确标注真实信号来源，可直接喂给本页仓位决策。
    universe = P1 EV 池本身（模型已排序），免全市场 5000 股实时重排。
    """
    # 事件因子榜固定用 EV 模型（= 事件因子通道），与上方 P1 灰度参考的主推
    # v41blend_w30 相互独立。ld / model 是 fragment_p1_ev() 的局部变量，本 fragment
    # 必须自行取值，否则 NameError 会让整页崩掉（本轮修复的真 F821）。
    if "p1_loader_54" not in st.session_state:
        st.session_state.p1_loader_54 = P1SignalLoader(ttl=300)
    ld: P1SignalLoader = st.session_state.p1_loader_54
    model = "ev"
    _section_title(f"📈 事件驱动看多榜（{ld.model_label(model)} · 真实信号）", accent="#ff8a3d")
    try:
        from modules.event_factor import event_driven_long_list
        rows = event_driven_long_list(top_n=20, model=model, loader=ld)
    except Exception as e:  # noqa: BLE401
        xc_handle_error("事件驱动看多榜加载失败", e)
        return

    if not rows:
        _empty_info("未找到 P1 EV 事件因子信号（data/p1_signals/ 或 P1 产出目录）。"
                    "接入真实信号后此处自动出现候选池；当前事件维度回退本地事件库。")
        return

    body = ("由 P1-QuantFactor 神经网络产出的**事件因子多头候选池**（EV 模型，已并入牧羊人情绪"
            "9 维事件/regime 通道）。这是统计意义上的超额收益概率排序，**非**买卖指令；"
            "建议仅取多头侧，并与本页牧羊人仓位建议配合使用。")
    xc_content_card("事件驱动 · EV 看多榜（前 20）", body, icon="📈")

    # T-259：代码 → 名称映射（类级已预热股票库，本地查询零网络；取不到如实「—」）
    name_map = {}
    try:
        from modules.fetcher import StockFetcher
        StockFetcher._warmup_stock_db()
        name_map = getattr(StockFetcher, "_code_to_name", {}) or {}
    except Exception:  # noqa: BLE401 - 名称映射尽力而为，不影响榜单本体
        name_map = {}

    rows_html = ""
    for i, r in enumerate(rows, 1):
        sym = r.get("symbol", "")
        nm = name_map.get(str(sym)[-6:].zfill(6), "—")
        sc = r.get("score")
        sc_txt = f"{sc:.1f}" if isinstance(sc, (int, float)) else "—"
        # 百分位越高越红（A股涨色），但此处是「信号强度」而非涨跌，用橙红梯度更中性
        _col = "#ff8a3d"
        rows_html += (
            f"<tr><td style='color:#888'>{i}</td>"
            f"<td style='font-family:monospace'>{html.escape(str(sym))}</td>"
            f"<td>{html.escape(str(nm))}</td>"
            f"<td style='color:{_col};font-weight:600'>{sc_txt}</td>"
            f"<td style='color:#888;font-size:12px'>{html.escape(str(r.get('source','')))}</td></tr>"
        )
    # T-259：明细折叠（默认收起），页面主体只留结论卡
    with st.expander("📋 看多榜明细（前 20 · 点击展开）", expanded=False):
        # ui_audit_exempt: unsafe-allow_html EV 看多榜明细表，表头内置常量，symbol/name/source 已逐格 html.escape
        st.markdown(
            "<table style='width:100%;border-collapse:collapse;font-size:14px'>"
            "<thead><tr style='color:#ff8a3d;text-align:left'>"
            "<th>#</th><th>代码</th><th>名称</th><th>事件因子分</th><th>来源</th></tr></thead>"
            f"<tbody>{rows_html}</tbody></table>",
            unsafe_allow_html=True,  # ui_audit_exempt: unsafe-allow_html
        )
        st.caption("口径：事件因子分 = P1 模型百分位排名 × 100（越高越看多）。"
                   "与牧羊人仓位建议**一致**时增强信心，分歧时提示人工复核。")


# ───────────────────────── 复盘归档（保存快照 + 历史回测） ─────────────────────────
@safe_fragment("复盘归档")
def fragment_review():
    _section_title("📔 复盘归档（保存今日决策快照 + 历史情绪回测）", accent="#7c5cff")
    try:
        df, _ = _load_shepherd(60)
    except Exception as e:  # noqa: BLE401
        xc_handle_error("牧羊人指标加载失败", e)
        return
    if df is None or df.empty:
        _empty_info("暂无数据。")
        return
    today = _row_to_indicators(df, -1)
    prev = _row_to_indicators(df, -2) if len(df) >= 2 else None
    try:
        today.update(_sl.current_promo_as_indicators())
    except Exception as e:  # noqa: BLE401 - T-217：晋级率指标合并失败留痕（原静默缺数据）
        logger.warning("晋级率指标合并失败（决策快照缺晋级率数据）: %s", e)
    dstr = _last_data_date(df)
    try:
        fc = _sf.forecast_next_day(today, prev) if today else None
    except Exception:  # noqa: BLE401
        fc = None

    with st.container(border=True):
        cyc = (fc or {}).get("cycle") or {}
        st.markdown(f"**📅 {dstr} 决策快照**　{cyc.get('emoji','')} {cyc.get('name','—')} ｜ "
                    f"情绪热度 {(fc or {}).get('score',0):.0f}（不预测方向） ｜ "
                    f"次日 {(fc or {}).get('bias','—')}（规则）")
        # 极值信号层：有统计依据才表态，否则明确弃权
        _edge = (fc or {}).get("edge") or {}
        if _edge.get("triggered"):
            xc_warn_box(_edge.get("statement", ""))
        elif not _edge.get("available"):
            # 不可用时别默不作声（静默失效比低分更糟）
            st.caption("ℹ️ 情绪极值信号层不可用（校准件缺失/损坏），本次不做方向表态。")
        elif _edge.get("available") and _edge.get("evaluated") is False:
            # 指标缺失 → 无法判定，别混同于「未进入极值」
            xc_warn_box(_edge.get("statement", ""))
        elif _edge.get("abstain") and _edge.get("available"):
            st.caption(_edge.get("statement", ""))
        # 数据新鲜度徽标：避免用陈旧指标却展示得「像最新的」（I2）
        try:
            from datetime import date as _d
            _age = (_d.today() - _d.fromisoformat(dstr[:10])).days if dstr else None
        except Exception:
            _age = None
        if _age is None:
            pass
        elif _age > 1:
            xc_warn_box(f"⏰ 数据滞后 {_age} 日（最新指标截至 {dstr}）——决策依据可能偏旧，谨慎参考")
        elif _age >= 0:
            st.caption(f"数据截至 {dstr}（滞后 {_age} 日）")
        note_txt = st.text_area("今日决策手记（主线/计划/复盘感受，留空不改已存手记）", value="",
                                key="dec_note_text", height=80,
                                placeholder="例：温度 62 偏多，仓位 70%，盯连板晋级能否维持…")
        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("💾 保存今日决策快照", key="dec_save", width="stretch"):
                ok = _sn.save_note(dstr, today, fc, note_txt or "")
                if ok:
                    xc_success_box("✅ 今日决策快照已保存（含指标 + 次日预判 + 手记）。")
                else:
                    xc_warn_box("⚠️ 保存失败，检查 data/ 写权限。")
        with b2:
            if st.button("🔄 回填次日实际", key="dec_backfill", width="stretch"):
                n = _sn.backfill_actuals(df)
                xc_success_box(f"✅ 已回填 {n} 条笔记的次日实际走势。") if n else st.caption("无需回填。")
        with b3:
            if st.button("🗑️ 删除今日快照", key="dec_del", width="stretch"):
                if _sn.delete_note(dstr):
                    xc_success_box("已删除今日快照。")
                else:
                    st.caption("今日尚无快照。")

    st.markdown("**🔬 历史情绪回测**（对过去每个交易日重跑情绪定位，统计「当时处某阶段→次日实际怎么走」）")
    rng = st.selectbox("回测区间", ["近 60 交易日", "近 250 交易日", "近 1250 交易日"],
                      index=0, key="dec_range")
    days_map = {"近 60 交易日": 60, "近 250 交易日": 250, "近 1250 交易日": 1250}
    if st.button("📊 分析历史情绪（真机回测）", key="dec_analyze", width="stretch"):
        try:
            with st.spinner("拉取真实区间数据并逐日重跑情绪定位…"):
                analysis, _meta = _sn.backtest_real(days_map[rng])
            if not analysis:
                st.caption("无回测结果（数据不足）。")
            else:
                xc_info_banner(_sn.summary_of(analysis))
        except Exception as e:  # noqa: BLE401
            xc_handle_error("历史回测失败", e)
    st.caption("📚 口径：杨哥复盘方法论（V反/延续）+ 实盘圈「盯四个数」。预判为概率结论，不构成投资建议。")


# ───────────────────────── 预测 vs 实际（准确率回测） ─────────────────────────
# ───────────────────────── 分情绪周期命中率（战术细分） ─────────────────────────
_GROUP_TIP = {
    "进攻期": "主升高潮 / 修复确认 —— 顺势期，看对了是应该的",
    "分化期": "高潮分化 —— 最容易骗人的阶段",
    "修复期": "修复试探 / 冰点 —— 分歧转一致，看对含金量高",
    "防守期": "退潮 —— 这时候看对才真正值钱",
}


def _acc_color(acc):
    """命中率配色（注意：这里是「可不可信」而非涨跌，不套红涨绿跌）。"""
    if acc is None:
        return "#888"
    if acc >= 60:
        return colors.DOWN_COLOR   # 可信
    if acc < 40:
        return "#ee2a2a"   # 不可信
    return "#f59e0b"       # 中性


def _render_cycle_breakdown(dark: bool):
    """按情绪周期拆解命中率 —— 回答「这套决策在哪些周期可信、哪些周期该打折」。"""
    import pandas as pd
    import plotly.graph_objects as go
    st.markdown("#### 🎭 分情绪周期命中率（哪些周期该信、哪些该打折）")
    st.caption("总体命中率是个「平均数的谎言」—— 主升高潮期人人看对，退潮期看对才值钱。"
               "按周期拆开，才知道建议该打几折。")
    try:
        rows = _track.by_cycle()
        g_rows = _track.by_group(min_samples=2)
    except Exception as e:  # noqa: BLE001
        xc_handle_error("分周期统计失败", e)
        return
    if not rows:
        _empty_info("尚无分周期样本（需要已落盘且带情绪周期标注的预测记录）。")
        return

    # ① 四大战术分组（样本更集中，结论更稳）
    if g_rows:
        _cycle_cards = []
        for g in g_rows[:4]:
            acc = g["accuracy"]
            _cycle_cards.append({
                "label": f"{g['group']}命中率",
                "value": f"{acc:.0f}%" if acc is not None else "—",
                "meta": f"{g['hits']}/{g['n_call']} 次表态 · {_GROUP_TIP.get(g['group'], '')}",
            })
        xc_bento_kpi(_cycle_cards, template="1.2fr 1fr 1fr 1fr")
        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=[g["group"] for g in g_rows],
            y=[g["accuracy"] if g["accuracy"] is not None else 0 for g in g_rows],
            marker_color=[_acc_color(g["accuracy"]) for g in g_rows],
            text=[f"{g['accuracy']:.0f}%<br>({g['hits']}/{g['n_call']})"
                  if g["accuracy"] is not None else f"样本不足<br>({g['n_call']})"
                  for g in g_rows],
            textposition="outside",
            hovertemplate="%{x}<br>命中率 %{y:.1f}%<br>表态 %{text}<extra></extra>",
        ))
        fig.add_hline(y=50, line_dash="dash", line_color="#888",
                      annotation_text="抛硬币线 50%", annotation_position="bottom right")
        fig.update_layout(
            height=300, template="plotly_dark" if dark else "plotly_white",
            yaxis=dict(title="方向命中率(%)", range=[0, 100]),
            margin=dict(l=40, r=30, t=20, b=30), showlegend=False,
        )
        st.plotly_chart(fig, width="stretch", key="bt_cycle_bar")

    # ② 明细表：具体六阶段 + 平均建议仓位 vs 次日平均实际（看「敢不敢给」对不对）
    disp = pd.DataFrame([{
        "情绪周期": (r["cycle"] or "(未标注)"),
        "战术分组": r["group"],
        "记录": r["n"],
        "表态": r["n_call"],
        "命中": r["hits"],
        "命中率": "—" if r["accuracy"] is None else f"{r['accuracy']:.0f}%",
        "平均建议仓位": "—" if r["avg_pct"] is None else f"{r['avg_pct']:.0f}%",
        "次日平均实际": "—" if r["avg_realized"] is None else f"{r['avg_realized']:+.2f}%",
    } for r in rows])
    st.dataframe(disp, width="stretch", hide_index=True, key="bt_cycle_tbl")
    st.caption("📊 「平均建议仓位」= 该周期下系统平均给了几成仓；「次日平均实际」= 对应交易日上证平均涨跌。"
               "两者背离大说明该周期下的仓位刻度需要重新校准（如退潮期建议仓位偏高却持续下跌）。"
               "样本 <2 的分组不纳入上图统计。")


@safe_fragment("预测回测")
def fragment_backtest():
    import plotly.graph_objects as go
    _section_title("📈 预测 vs 实际 · 仓位预判准确率回测", accent="#7c5cff")
    st.caption("每天收盘后系统落盘一条「偏多/偏空 + 几成仓」预测；联网拉取次日上证指数真实涨跌，"
               "判定方向是否命中，积累出命中率与回测曲线。这是差异化主线「事件驱动 + 市场情绪」的能力验证。")
    try:
        s = _track.summary()
    except Exception as e:  # noqa: BLE401
        xc_handle_error("回测统计读取失败", e)
        return

    if s["n"] == 0:
        _empty_info("尚无预测记录。每日收盘后《daily_snapshot》脚本会自动落盘一条预测，积累几天后即可看回测曲线。")
        return

    xc_bento_kpi([
        {"label": "已记录预测", "value": f"{s['n']} 天"},
        {"label": "已打分", "value": f"{s['scored']} 天"},
        {"label": "方向命中率", "value": f"{s['accuracy']:.0f}%" if s["accuracy"] is not None else "—"},
        {"label": "覆盖区间", "value": f"{s['start']} ~ {s['end']}"},
    ], template="1.3fr 1fr 1fr 1fr")

    if st.button("🔗 联网计算次日实际走势（打分）", key="bt_score", width="stretch"):
        try:
            with st.spinner("拉取上证指数次日涨跌并打分…"):
                res = _track.score_predictions()
            if res.get("out_of_range", 0) > 0:
                # 早于基准数据窗口（主源只拉滚动 400 天）的老记录无法判定次日涨跌，
                # 必须显式告知：否则「有记录却永远不打分」会被误读成打分器故障（锐评 R9）
                xc_warn_box(
                    f"{res['out_of_range']} 条预测早于基准数据窗口，无法判定次日涨跌",
                    hint="这些记录不写入 realized/hit，也不进入命中率分母；如需纳入请补充更早的基准数据。",
                )
            if res["scored"] == 0:
                xc_info_banner("本轮无新样本需要打分（可能已全部分数，或暂无法联网获取基准走势）。")
            else:
                acc = res["accuracy"]
                xc_success_box(f"✅ 已对 {res['scored']} 条样本打分，累计方向命中率 "
                           f"{acc:.0f}%" if acc is not None else f"✅ 已对 {res['scored']} 条样本打分")
        except Exception as e:  # noqa: BLE401
            xc_handle_error("联网打分失败", e, hint="检查网络/代理；基准取不到时回测曲线仅显示预测侧")

    try:
        cd = _track.chart_data()
    except Exception as e:  # noqa: BLE401
        xc_handle_error("回测曲线生成失败", e)
        return
    if not cd or not cd["dates"]:
        return

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=cd["dates"], y=cd["predicted"], name="预测仓位(%)", mode="lines+markers",
        line=dict(color="#7c5cff", width=2), yaxis="y1",
    ))
    # 次日实际涨跌：有值才画（未打分样本为 None，plotly 自动跳过）
    if any(r is not None for r in cd["realized"]):
        fig.add_trace(go.Bar(
            x=cd["dates"], y=cd["realized"], name="次日上证涨跌(%)",
            marker_color=["#ee2a2a" if r and r > 0 else colors.DOWN_COLOR for r in cd["realized"]],
            yaxis="y2", opacity=0.45,
        ))
    fig.update_layout(
        height=360, template="plotly_dark" if dark else "plotly_white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        yaxis=dict(title="预测仓位(%)", range=[0, 100], side="left"),
        yaxis2=dict(title="次日涨跌(%)", overlaying="y", side="right", zeroline=True,
                    zerolinecolor="#888"),
        margin=dict(l=50, r=50, t=30, b=30),
    )
    st.plotly_chart(fig, width="stretch", key="bt_chart")
    st.caption("📈 紫线=当日预测仓位；红/绿柱=次日上证指数真实涨跌（红涨绿跌）。命中率=偏多/偏空预测中方向判断正确的比例。"
               "预判为概率结论，不构成投资建议。")

    # 分周期细分：总体命中率之上，再拆到「哪些周期可信」
    _render_cycle_breakdown(dark)


# ──────────────────────────────────────────────────────────────
# 刻度校准：用回测数据反推 CYCLE_ADJ 常数（只出建议，不自动改规则）
# ──────────────────────────────────────────────────────────────
@safe_fragment("刻度校准")
def fragment_calibration():
    import pandas as pd
    _section_title("⚖️ 仓位刻度校准（用回测数据反推周期调节常数）", accent="#7c5cff")
    st.caption("decision.py 里的「情绪周期 → 仓位调节」常数（如退潮 −10、主升高潮 +5）当初是拍出来的。"
               "这里按四大战术分组对照「平均建议仓位 vs 次日真实涨跌」，算出**应该**调多少点。")
    try:
        # 优先复用顶部 fragment_calibration_ready_banner 已算好的 verdict（避免双算 prediction_log）
        v = st.session_state.get("_cal_verdict") or _cal.verdict()
        sug = _cal.suggestions()
    except Exception as e:  # noqa: BLE401
        xc_handle_error("刻度校准计算失败", e)
        return

    if v["n_call"] == 0:
        _empty_info("尚无已打分的表态样本（中性预测不计入），无法校准刻度。"
                    "预测积累并打分后，本版块会自动给出各周期的建议调节量。")
        return

    if v["ready"]:
        xc_success_box(f"✅ {v['msg']}")
        # S3 闭环最后一英里：样本够后明确告诉老板如何落地（不自动改规则，人仍在回路）
        st.code("python scripts/apply_calibration.py --apply", language="bash")
        st.caption("⚠️ 默认 dry-run 仅预览将改哪些刻度；加 ``--apply`` 才写 "
                   "``decision.CYCLE_ADJ``（写前自动备份 + 审计日志）。人触发、人负责。")
    else:
        xc_warn_box(f"⏳ {v['msg']}。当前数值仅供观察趋势，**不要据此修改规则**——小样本算出的结论是噪音。")
    st.progress(min(v["n_call"] / float(v["strong_samples"]), 1.0),
                text=f"表态样本 {v['n_call']} / {v['strong_samples']} 条")
    # 样本新鲜度：评分自动化挂了，命中率会停在旧日期——必须如实暴露（I6）
    _lsd = v.get("last_scored_date")
    _stale = v.get("stale_days")
    if _lsd:
        if _stale is not None and _stale > 2:
            st.caption(f"🕓 最近一次打分：{_lsd}（{_stale} 天前）——若评分自动化未跑，命中率已过时")
        else:
            st.caption(f"🕓 最近一次打分：{_lsd}")

    if not sug:
        _empty_info("各分组表态样本均不足，暂不展示校准建议。")
        return

    rows = []
    for s in sug:
        rows.append({
            "战术分组": s["group"],
            "覆盖周期": "/".join(s["cycles"]) or "—",
            "表态数": s["n_call"],
            "平均建议仓位": f"{s['avg_pct']:.0f}%" if s["avg_pct"] is not None else "—",
            "次日平均实际": f"{s['avg_realized']:+.2f}%" if s["avg_realized"] is not None else "—",
            "暴露收益": f"{s['edge']:+.3f}%" if s["edge"] is not None else "—",
            "当前刻度": f"{s['cur_adj']:+.0f}" if s["cur_adj"] is not None else "—",
            "建议调节": f"{s['sug_delta']:+d} 点" if s["sug_delta"] else "0 点",
            "建议刻度": f"{s['sug_adj']:+.0f}" if s["sug_adj"] is not None else "—",
            "置信度": f"{s['confidence']:.0%}",
            "结论": s["verdict"],
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True, key="cal_table")

    patch = _cal.as_patch()
    if patch:
        with st.expander("🛠️ 可直接抄进 decision.py 的 CYCLE_ADJ 补丁", expanded=False):
            st.code("CYCLE_ADJ = " + repr(patch), language="python")
            st.caption("⚠️ 本模块**不会自动修改规则**：过拟合比拍脑袋更危险。请人工判断后自行落地，"
                       "并同步更新 tests/test_decision.py 的期望值。")
    else:
        st.caption("🔒 暂无「值得采纳」的校准建议（需表态样本 ≥20 条且调节量 ≥2 点）。"
                   "此时 CYCLE_ADJ 保持原值不动。")

    # 事件驱动催化有效性：按「事件信号当日是否可用」拆命中率（I9）
    try:
        be = _track.by_event()
    except Exception:  # noqa: BLE401
        be = []
    if be:
        _ev_rows = [{
            "事件信号": r["group"], "样本": r["n"], "表态数": r["n_call"],
            "命中": r["hits"],
            "方向命中率": f"{r['accuracy']:.0f}%" if r["accuracy"] is not None else "样本不足",
        } for r in be]
        st.markdown("**🎯 事件驱动催化有效性**（按当日事件信号是否可用拆分命中率）")
        st.dataframe(pd.DataFrame(_ev_rows), width="stretch", hide_index=True, key="ev_eff")
        st.caption("事件开=当日有真实 P1 EV 事件因子多头池；事件关=无。两者命中率差即事件催化的边际贡献。")

    st.caption("⚖️ 口径：调节量 = clamp(2 × 次日平均涨跌, ±5 点)，即次日平均涨跌 1% → 刻度调 2 点，"
               "单次上限 5 点以防过拟合；中性预测不表态、不计入分母。本页结论不构成投资建议。")


# ───────────────────────── A 方向 L2：组合构建诊断折叠区（只读快照） ─────────────────────────
@safe_fragment("组合构建诊断")
def fragment_portfolio_diag():
    """把 P1-QuantFactor 的组合构建止血诊断（alpha 衰减 / 止血路径）以只读离线快照接入决策面板：
    净值曲线 + 关键窗口收益表 + buffer=0.1 免费午餐说明。纯展示，不改动生产信号。"""
    try:
        render_portfolio_diag_fold(dark=dark)
    except Exception as e:  # noqa: BLE401 - 诊断折叠为附加视图，失败不拖垮决策面板主体
        logger.warning("组合构建诊断折叠区渲染失败: %s", e)


fragment_calibration_ready_banner()
fragment_decision()
fragment_signals()
fragment_next_day_edge()
fragment_ladder()
fragment_p1_ev()
fragment_event_driven_pool()
fragment_review()
fragment_backtest()
fragment_calibration()
fragment_portfolio_diag()

# ── 方法学与来源注脚（B 类页五段式收尾）──
st.markdown('---')
st.caption('口径与来源：情绪信号=牧羊人指标（modules.shepherd，日频收盘后更新，非实时行情）；仓位建议=决策环单一真理源 modules/decision.derive_position（温度/周期/晋级率/事件因子透明推导）；事件催化=P1 EV 离线信号（data/p1_signals/）；决策快照与预测回测=每日快照脚本落盘（本地 data/ + prediction_log）。预判为概率结论，非投资建议。')