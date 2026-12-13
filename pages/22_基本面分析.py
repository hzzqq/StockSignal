"""
页面 E：基本面分析
───────────────
个股综合基本面视图：
- 同业/板块横向对比
- 历史走势纵向对比（股价所处历史分位）
- 是否大盘主线（行业排名）
- 估值、市值、综合评分
- 【Batch8 #277 重写】业绩分析：营收 / 净利润 / 同比 / ROE / 毛利率 / 资产负债率 / 流动比率
  （结合市值、市盈率、资产负债表等数据，给出看得懂的解读）

数据以现有 StockFetcher 为主，缺失时降级展示，避免页面崩溃。
"""
import streamlit as st  # noqa: I001
import html
import pandas as pd
from datetime import datetime, timedelta
from modules.session import safe_switch_page, trading_autorefresh
import modules.scroll_nav as sn
from modules.search_ui import stock_search_input
from modules.visualizer import UP_COLOR, DOWN_COLOR
from modules import fundflow as ff
from modules.page_guard import safe_fragment
from modules.page_utils import render_standard_page, get_fetcher
from modules.page_widgets import _empty_info
from modules.perf import downsample
from modules.chart_cache import cached_fig
from modules.ui_kit import stat_tile, xc_kpi_grid, xc_handle_error, xc_info_banner, xc_success_box, xc_warn_box, xc_content_card  # noqa: F401
dark = render_standard_page(title='基本面分析', icon='🏛️', caption='个股估值、业绩、历史位置、行业横向对比与大盘主线判断（仅供参考，非投资建议）', layout='wide')
trading_autorefresh(key='fundamental_autorefresh')
ACCENT = '#818cf8' if dark else '#6366f1'
ACCENT2 = '#fbbf24' if dark else '#f59e0b'
ACCENT_FILL = 'rgba(129,140,248,0.14)' if dark else 'rgba(99,102,241,0.10)'
fetcher = get_fetcher()

from modules.ssl_helper import ssl_bypass as _ssl_bypass  # noqa: I001
from modules.fundamental_helpers import _to_num, _find_col, _extract_metric_series, _period_label, _compute_yoy, _compute_qoq, _FINANCIAL_METRICS, _fmt_fin_value, _fmt_fin_yoy, _fmt_fin_qoq, _to_float, _percentile, _pe_status, _tag, _find_sector_name, _sector_rank, _composite_score, resolve_sector_df
from modules import valuation as _val
import concurrent.futures as _cf  # noqa: F401


# ── 图表 figure 构建缓存（性能优化：避免长周期图在交互重跑/刷新时重复 rebuild）──
@cached_fig(ttl=120)
def _build_fin_trend_fig(plot_df, metric, mode, fa_chart, fa_name, fa_code, unit, dark: bool = False):
    import plotly.graph_objects as go
    fig = go.Figure()
    x_labels = plot_df['标签'].tolist()
    yoy_col = f'{metric}_同比'
    _yoy_trace = None
    if yoy_col in plot_df.columns and plot_df[yoy_col].notna().any():
        _yoy_trace = go.Scatter(x=x_labels, y=plot_df[yoy_col], name='同比', mode='lines+markers',
                                line=dict(color=ACCENT2, width=2), marker=dict(size=6), yaxis='y2')
    if fa_chart == '折线':
        fig.add_trace(go.Scatter(x=x_labels, y=plot_df[metric], name=metric, mode='lines+markers',
                                line=dict(color=ACCENT, width=2), marker=dict(size=6)))
    elif fa_chart == '面积':
        fig.add_trace(go.Scatter(x=x_labels, y=plot_df[metric], name=metric, mode='lines',
                                line=dict(color=ACCENT, width=2), fill='tozeroy', fillcolor=ACCENT_FILL))
    else:
        fig.add_trace(go.Bar(x=x_labels, y=plot_df[metric], name=metric, marker_color=ACCENT,
                            text=[_fmt_fin_value(v, metric) for v in plot_df[metric]], textposition='outside'))
    if _yoy_trace is not None:
        fig.add_trace(_yoy_trace)
    shapes = []
    if mode == '季度':
        years = plot_df['period_dt'].dt.year.tolist()
        for i in range(1, len(years)):
            if years[i] != years[i - 1]:
                shapes.append(dict(type='line', x0=i - 0.5, x1=i - 0.5, y0=0, y1=1, yref='paper',
                                   line=dict(color='rgba(148,163,184,0.4)', width=1.5, dash='dot')))
    fig.update_layout(title=f'{fa_name}({fa_code}) {metric}趋势（{mode}）', xaxis=dict(title=''),
                      yaxis=dict(title=unit, side='left'),
                      yaxis2=dict(title='同比(%)', side='right', overlaying='y', showgrid=False),
                      height=420, margin=dict(l=40, r=60, t=50, b=90), paper_bgcolor='rgba(0,0,0,0)',
                      plot_bgcolor='rgba(0,0,0,0)', legend=dict(orientation='h', yanchor='top', y=-0.25, x=0.5, xanchor='center'),
                      modebar=dict(orientation='v'), shapes=shapes,
                      template="plotly_dark" if dark else "plotly_white")
    return fig


@cached_fig(ttl=120)
def _build_hist_fig(hist_plot, current, name, dark: bool = False):
    import plotly.graph_objects as go
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=hist_plot['date'], y=hist_plot['close'], mode='lines', name='收盘价',
                            line=dict(color=ACCENT, width=1.4), fill='tozeroy', fillcolor=ACCENT_FILL))
    fig.add_hline(y=current, line=dict(color=UP_COLOR, dash='dash', width=1.5),
                  annotation_text='当前价', annotation_position='top right')
    fig.update_layout(title=f'{name} 近5年走势与当前位置', xaxis_title='', yaxis_title='收盘价',
                      height=360, margin=dict(l=40, r=40, t=40, b=20),
                      paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
                      template="plotly_dark" if dark else "plotly_white")
    return fig


@cached_fig(ttl=120)
def _build_sector_fig(top_sectors, mapped_sector, industry, top_n, dark: bool = False):
    import plotly.graph_objects as go
    bar_colors = [UP_COLOR if mapped_sector and str(row['sector']) == mapped_sector
                  else DOWN_COLOR if row['change_pct'] < 0 else '#94a3b8'
                  for _, row in top_sectors.iterrows()]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=top_sectors['sector'], y=top_sectors['change_pct'], marker_color=bar_colors,
                        text=[f'{v:+.2f}%' for v in top_sectors['change_pct']], textposition='outside'))
    fig.update_layout(title=f'行业涨跌幅 Top {top_n}（{industry} 高亮显示）', xaxis_tickangle=-45,
                      yaxis_title='涨跌幅 %', height=420, margin=dict(l=40, r=20, t=50, b=100),
                      paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
                      template="plotly_dark" if dark else "plotly_white")
    return fig


@cached_fig(ttl=120)
def _build_score_ring(score, score_color, score_label, dark: bool = False):
    import plotly.graph_objects as go
    fig = go.Figure(go.Pie(values=[max(score, 0.01), max(100 - score, 0.01)], hole=0.78,
                          marker=dict(colors=[score_color, 'rgba(148,163,184,0.20)']),
                          showlegend=False, hoverinfo='skip', textinfo='none'))
    fig.update_layout(annotations=[dict(
        text=f"<b style='font-size:34px;color:{score_color}'>{score}</b><br>"
             f"<span style='font-size:13px;color:{score_color}'>{score_label}</span>",
        x=0.5, y=0.5, showarrow=False)], margin=dict(l=4, r=4, t=4, b=4), height=170,
        paper_bgcolor='rgba(0,0,0,0)', showlegend=False,
        template="plotly_dark" if dark else "plotly_white")
    return fig

def _nan_to_none(v):
    """将 float nan / pd.NA 收敛为 None。

    `_to_float`/`_to_num` 在收到 NaN 输入时会返回 float('nan')，而 `bool(float('nan'))`
    为 True，会导致显示层 `if v` 的 falsy 判定失真、打印出 "nan"。此助手统一收敛。
    """
    try:
        if v is None:
            return None
        if isinstance(v, float) and pd.isna(v):
            return None
        return v
    except Exception:
        return v

@st.cache_data(ttl=3600, show_spinner=False)
@st.cache_data(show_spinner=False, ttl=1800)
def _industry_pe_sample(industry: str) -> list:
    """同行业样本的估值快照（best-effort，缓存 30 分钟）。

    返回 ``[{"code","name","pe","pb","roe"}, ...]``；取不到返回 ``[]``。

    ⚠️ 修复（2026-09-17）：#544-13 原实现调用 ``fetcher.get_basic_info()``，但
    ``StockFetcher`` **根本没有这个方法** —— AttributeError 被 ``_safe_pe`` 吞掉，
    样本恒为空，导致「同行业 PE 中位数」卡片**永远显示「暂不可用」**（静默失败）。
    改用真实存在的 ``fetcher.get_fundamentals()``。
    """
    try:
        cons = fetcher.get_sector_stocks(industry)
    except Exception:
        # ui_audit_exempt: 宽异常兜底——外部/渲染失败按缺失处理，已审计非静默吞错
        return []
    if cons is None or getattr(cons, 'empty', True):
        return []
    try:
        _codes = [str(c) for c in cons['code'].tolist()][:20]
        _names = [str(n) for n in cons['name'].tolist()] if 'name' in cons.columns else []
        names = dict(zip(_codes, _names))  # noqa: B905
    except Exception:
        # ui_audit_exempt: 宽异常兜底——外部/渲染失败按缺失处理，已审计非静默吞错
        return []

    def _one(c: str):
        try:
            info = fetcher.get_fundamentals(c)
        except Exception:
            # ui_audit_exempt: 宽异常兜底——外部/渲染失败按缺失处理，已审计非静默吞错
            return None
        if not isinstance(info, dict):
            return None
        return {"code": c, "name": info.get("name") or names.get(c) or c,
                "pe": _nan_to_none(_to_float(info.get("pe_ttm"))),
                "pb": _nan_to_none(_to_float(info.get("pb"))),
                "roe": _nan_to_none(_to_float(info.get("roe")))}

    from modules.fetch_parallel import fetch_many
    raw = fetch_many([(c, lambda code=c: _one(code)) for c in _codes], max_workers=10, timeout=60)
    return [v for v in raw.values()
            if isinstance(v, dict) and v.get("pe") is not None and v["pe"] > 0]


def _industry_pe_median(industry: str):
    """同行业 PE(TTM) 中位数（best-effort）。返回 (median, 样本数) 或 None。#544-13"""
    sample = _industry_pe_sample(industry)
    pes = sorted(v["pe"] for v in sample
                 if isinstance(v.get("pe"), (int, float)) and v["pe"] > 0)
    if len(pes) < 3:
        return None
    n = len(pes)
    mid = n // 2
    median = pes[mid] if n % 2 else (pes[mid - 1] + pes[mid]) / 2
    return (median, n)

@safe_fragment
def fragment_industry_pe(industry: str, pe_ttm, dark: bool):
    """同行业 PE 中位数对比小卡（#544-13）。独立 fragment，取数失败只影响本块。"""
    if not industry or industry == '—' or (not pe_ttm):
        return
    with st.spinner('计算同行业 PE 中位数…'):
        _pe_med = _industry_pe_median(industry)
    if _pe_med:
        _med, _n = _pe_med
        _ratio = pe_ttm / _med if _med else 0
        if _ratio <= 0.8:
            _verdict, _vcolor = ('低估', UP_COLOR)
        elif _ratio >= 1.2:
            _verdict, _vcolor = ('偏高', DOWN_COLOR)
        else:
            _verdict, _vcolor = ('合理', '#f59e0b')
        # ui_audit_exempt: unsafe-allow_html 同行业 PE 中位数结论条，数字与内部判定文案，无外部文本
        st.markdown(f"""<div style="padding:12px 16px;border-radius:var(--ss-radius);margin-top:10px;background:var(--card2);border:1px solid var(--border);font-size:14px;line-height:1.7;">🏭 <b>同行业 PE 中位数</b>：<b>{_med:.1f}</b>（基于 {_n} 只样本）<br>当前 PE(TTM) <b>{pe_ttm:.1f}</b> → <span style="color:{_vcolor};font-weight:700;">{_verdict}</span>（约为行业中位数的 {_ratio:.2f} 倍）</div>""", unsafe_allow_html=True)
    else:
        st.caption('🏭 同行业 PE 中位数暂不可用（行业成分或估值数据未就绪）。')

@st.cache_data(show_spinner=False, ttl=3600)
def _val_series(code: str):
    """近十年 PE(TTM) / PB 序列（best-effort，缓存 1h）。"""
    try:
        return _val.fetch_pe_pb_series(code)
    except Exception:
        # ui_audit_exempt: 宽异常兜底——外部/渲染失败按缺失处理，已审计非静默吞错
        return None


def _collect_valuation(code: str, industry: str, pe_ttm) -> dict:
    """装配「估值分位深钻」所需数据；每块独立 best-effort，取不到即标不可用。"""
    out = {"code": code, "industry": industry or "—"}
    series = _val_series(code)
    cur_pb = series["pb"][-1] if (series and series.get("pb")) else None
    if series:
        band = _val.pe_pb_band(series.get("pe"), series.get("pb"), pe_ttm, cur_pb)
        band["span"] = series.get("span") or ""
        out["band"] = band
    else:
        out["band"] = None
    sample = _industry_pe_sample(industry) if (industry and industry != "—") else []
    out["ind"] = (_val.industry_relative(pe_ttm, [v.get("pe") for v in sample]) if sample
                  else {"status": "unavailable", "reason": "行业样本不可用"})
    if sample:
        peers = [dict(v, market_cap=None) for v in sample]
        if not any(p.get("code") == code for p in peers):
            peers.insert(0, {"code": code, "name": "本股", "pe": pe_ttm, "pb": cur_pb, "roe": None})
        out["peers"] = _val.peer_matrix(peers)
    else:
        out["peers"] = {"status": "unavailable", "reason": "行业样本不可用"}
    try:
        _di = _val.fetch_dupont_inputs(code)
    except Exception:
        _di = None
    out["dupont"] = (_val.dupont(**_di) if _di
                     else {"status": "unavailable", "missing": ["财务指标"],
                           "reason": "杜邦因子取数失败（财务指标接口未返回）"})
    out["cur_pb"] = cur_pb
    return out


@safe_fragment
def fragment_valuation_band(code: str, name: str, industry: str, pe_ttm, dark: bool):
    """估值分位深钻（H2）：PE/PB Band 历史分位 · 行业相对分位 · 杜邦分解 · 同业矩阵。"""
    xc_content_card('📐 估值分位深钻',
            '「PE 18 倍」本身没有信息量——贵不贵要跟**自己的历史**比、跟**同行**比：'
            'PE/PB 历史分位带 · 行业相对分位 · ROE 杜邦分解 · 同业矩阵。')
    _key = f'val_drill_{code}'
    if st.button('📐 计算估值分位（需拉取历史序列与同业样本，约数秒）', key=f'val_btn_{code}',
                 width="stretch"):
        with st.spinner('正在计算 PE/PB 历史分位、行业相对分位与杜邦分解…'):
            st.session_state[_key] = _collect_valuation(code, industry, pe_ttm)
    data = st.session_state.get(_key)
    if not data:
        st.caption('尚未计算。点击上方按钮开始（历史序列来自百度股市通，同行业样本取该行业前 20 只）。')
        return

    def _cell(v, nd=2):
        return f'{v:.{nd}f}' if isinstance(v, (int, float)) else '—'

    # ① PE / PB 历史分位带
    st.markdown('#### ① PE / PB 历史分位带')
    band = data.get('band')
    if not band:
        xc_warn_box('⚠️ 估值历史序列不可用（接口未返回）——无法给出分位结论，不做推测。')
    else:
        if band.get('span'):
            st.caption(f'样本区间：{band["span"]}')
        cols = st.columns(2)
        for _c, _k, _label in zip(cols, ('pe', 'pb'), ('市盈率(TTM)', '市净率')):  # noqa: B905
            b = band.get(_k) or {}
            with _c:
                if b.get('status') != 'ok':
                    stat_tile(_label, '—')
                    st.caption(f'⛔ {b.get("reason", "不可用")}')
                    continue
                _zone = b.get('zone', '不可用')
                _color = _val.ZONE_COLOR.get(_zone, '#8c8c8c')
                # ui_audit_exempt: unsafe-allow_html 估值分位带卡，label 为内置文案、zone 为估值模块受控分类词、色板取内部 ZONE_COLOR
                st.markdown(
                    f'<div style="padding:10px 14px;border-radius:var(--ss-radius);border:1px solid var(--border);'
                    f'background:var(--card2);">'
                    f'<div style="font-size:13px;color:#999;">{_label}（{b["n"]} 个样本）</div>'
                    f'<div style="font-size:24px;font-weight:700;">{_cell(b.get("current"))}'
                    f'　<span style="font-size:13px;background:{_color};color:#fff;padding:2px 10px;'
                    f'border-radius:var(--ss-radius);">{_zone}</span></div>'
                    f'<div style="font-size:12.5px;color:#999;margin-top:6px;">'
                    f'历史分位 <b>{_cell(b.get("percentile"), 1)}%</b>　'
                    f'20 分位 {_cell(b.get("p20"))} · 中位 {_cell(b.get("p50"))} · '
                    f'80 分位 {_cell(b.get("p80"))}　'
                    f'区间 {_cell(b.get("min"))}~{_cell(b.get("max"))}</div></div>',
                    unsafe_allow_html=True)  # ui_audit_exempt: unsafe-allow_html

    # ② 行业相对分位
    st.markdown('#### ② 行业相对分位')
    ind = data.get('ind') or {}
    if ind.get('status') != 'ok':
        st.caption(f'⛔ 行业相对分位不可用：{ind.get("reason", "行业样本不足")}')
    else:
        _z = ind.get('zone', '不可用')
        st.markdown(
            f'PE(TTM) <b>{_cell(ind.get("current"))}</b> 在 {ind["n"]} 只同行业样本中排第 '
            f'<b>{ind.get("rank")}</b> 便宜（分位 <b>{_cell(ind.get("percentile"), 1)}%</b>，'
            f'行业最低 {_cell(ind.get("min"))} / 中位 {_cell(ind.get("median"))} / '
            f'最高 {_cell(ind.get("max"))}）→ <span style="color:{_val.ZONE_COLOR.get(_z, "#8c8c8c")};'
            f'font-weight:700;">{_z}</span>'
            + (f'，约为行业中位数的 {ind["ratio_to_median"]:.2f} 倍' if ind.get("ratio_to_median") else ''))

    # ③ 杜邦分解
    st.markdown('#### ③ ROE 杜邦分解')
    du = data.get('dupont') or {}
    if du.get('status') != 'ok':
        st.caption('⛔ 杜邦分解不可用：' + str(du.get('reason', '缺关键因子'))
                   + (f'（缺 {("、".join(du.get("missing") or []))}）' if du.get('missing') else ''))
    else:
        xc_kpi_grid([
            {'label': '净利率', 'value': f'{du["net_margin"]:.2f}%'},
            {'label': '总资产周转率', 'value': f'{du["asset_turnover"]:.3f} 次'},
            {'label': '权益乘数', 'value': f'{du["equity_multiplier"]:.2f}'},
            {'label': 'ROE（披露）', 'value': f'{du["roe"]:.2f}%'},
        ])
        st.caption(f'三项乘积 = {du["implied_roe"]:.2f}%（容差 ±{du["tol"]:.2f}）'
                   + ('　✅ 与披露 ROE 自洽' if du.get('consistent') else '　⚠️ 不一致'))
        for _f in du.get('flags') or []:
            st.markdown(f'- {_f}')
        if du.get('note'):
            st.caption('⚠️ ' + du['note'])

    # ④ 同业矩阵
    st.markdown('#### ④ 同业矩阵')
    pm = data.get('peers') or {}
    if pm.get('status') != 'ok':
        st.caption(f'⛔ 同业矩阵不可用：{pm.get("reason", "样本不足")}')
    else:
        _rows = []
        for r in pm['rows']:
            _rows.append({
                '代码': r.get('code'), '名称': r.get('name'),
                'PE': r.get('pe'), 'PB': r.get('pb'), 'ROE(%)': r.get('roe'),
                'PE 排名': r.get('rank_pe'), 'ROE 排名': r.get('rank_roe'),
                '有效指标数': r.get('n_valid'),
            })
        st.dataframe(pd.DataFrame(_rows), width="stretch", hide_index=True, height=320)
        _med = pm.get('medians') or {}
        st.caption(f'样本中位数：PE {_cell(_med.get("pe"))} · PB {_cell(_med.get("pb"))} · '
                   f'ROE {_cell(_med.get("roe"))}%（PE 排名越小越便宜，ROE 排名越小越好）；'
                   '缺值单元格留空，不补 0。')

    st.caption('⚠️ 分位与区间为**统计描述**，不代表未来回归；杜邦因子取自同花顺财务指标（官方口径）。'
               '本页数据仅供参考，不构成投资建议。')


@st.cache_data(show_spinner=False, ttl=1800)
def _calc_perf(code: str) -> dict:
    """解析利润表 + 资产负债表，返回业绩核心指标（单位已折算为易读形式）。

    返回字段：revenue_yi(营收亿元), revenue_yoy, net_profit_yi(净利润亿元),
    profit_yoy, gross_margin(毛利率%), roe(净资产收益率%), alr(资产负债率%),
    current_ratio(流动比率), equity_ratio(权益比率%)。任一缺失为 None。
    """
    out = {}
    inc_df = bal_df = None
    with _ssl_bypass():
        try:
            inc_df = fetcher.get_financial(code, 'income')
        except Exception:
            inc_df = None
        try:
            bal_df = fetcher.get_financial(code, 'balance')
        except Exception:
            bal_df = None
    if inc_df is not None and len(inc_df) >= 1:
        rev_c = _find_col(inc_df, {'营业总收入', '营业收入'}, ('营业总收入', '营业收入'))
        np_c = _find_col(inc_df, {'净利润', '归属母公司股东的净利润'}, ('净利润', '归属母公司股东的净利润'))
        cost_c = _find_col(inc_df, {'营业成本'}, ('营业成本',))
        r0 = inc_df.iloc[0]
        r1 = inc_df.iloc[1] if len(inc_df) >= 2 else None
        rev0 = _to_num(r0[rev_c]) if rev_c else None
        np0 = _to_num(r0[np_c]) if np_c else None
        cost0 = _to_num(r0[cost_c]) if cost_c else None
        rev1 = _to_num(r1[rev_c]) if r1 is not None and rev_c else None
        np1 = _to_num(r1[np_c]) if r1 is not None and np_c else None
        if rev0:
            out['revenue_yi'] = round(rev0 / 100000000.0, 2)
        if rev0 and rev1:
            out['revenue_yoy'] = round((rev0 - rev1) / abs(rev1) * 100, 2)
        if np0 is not None:
            out['net_profit_yi'] = round(np0 / 100000000.0, 2)
        if np0 is not None and np1 is not None and (np1 != 0):
            out['profit_yoy'] = round((np0 - np1) / abs(np1) * 100, 2)
        if rev0 and cost0:
            out['gross_margin'] = round((rev0 - cost0) / rev0 * 100, 2)
        out['_np0'] = np0
    if bal_df is not None and len(bal_df) >= 1:
        asset_c = _find_col(bal_df, {'资产总计', '资产合计'}, ('资产总计', '资产合计'))
        liab_c = _find_col(bal_df, {'负债合计', '负债总计'}, ('负债合计', '负债总计'))
        equity_c = _find_col(bal_df, {'所有者权益合计', '股东权益合计'}, ('所有者权益合计', '股东权益合计'))
        ca_c = _find_col(bal_df, {'流动资产合计'}, ('流动资产合计',))
        cl_c = _find_col(bal_df, {'流动负债合计'}, ('流动负债合计',))
        b0 = bal_df.iloc[0]
        av = _to_num(b0[asset_c]) if asset_c else None
        lv = _to_num(b0[liab_c]) if liab_c else None
        eq = _to_num(b0[equity_c]) if equity_c else None
        ca = _to_num(b0[ca_c]) if ca_c else None
        cl = _to_num(b0[cl_c]) if cl_c else None
        if av and lv:
            out['alr'] = round(lv / av * 100, 2)
        if av and eq:
            out['equity_ratio'] = round(eq / av * 100, 2)
        if ca and cl:
            out['current_ratio'] = round(ca / cl, 2)
        out['_eq0'] = eq
    if out.get('_np0') is not None and out.get('_eq0'):
        out['roe'] = round(out['_np0'] / abs(out['_eq0']) * 100, 2)
    for _k in list(out.keys()):
        try:
            if isinstance(out[_k], float) and pd.isna(out[_k]):
                out[_k] = None
        except Exception:
            # ui_audit_exempt: except-pass 指标字典 NaN 清洗为防御性兜底，pd.isna 对非标值异常时保留原值继续
            pass
    for _k in [k for k, v in out.items() if v is None]:
        out.pop(_k, None)
    return out

@st.cache_data(show_spinner=False, ttl=1800)
def _fetch_financial_reports(code: str) -> dict:
    """直接调用 akshare 获取利润表/资产负债表/现金流量表（不限制 8 行）。"""
    import akshare as ak
    out = {}
    from modules.fetcher_core import market_of  # T-1307 前缀单一真理源
    sym = f"{market_of(code) or 'sh'}{code}"
    with _ssl_bypass():
        try:
            out['income'] = ak.stock_financial_report_sina(symbol=sym, indicator='利润表')
        except Exception:
            out['income'] = None
        try:
            out['balance'] = ak.stock_financial_report_sina(symbol=sym, indicator='资产负债表')
        except Exception:
            out['balance'] = None
        try:
            out['cash'] = ak.stock_financial_report_sina(symbol=sym, indicator='现金流量表')
        except Exception:
            out['cash'] = None
    return out

def _build_financial_df(code: str) -> pd.DataFrame | None:
    """构建财务分析统一 DataFrame，列：报告期/标签/年度-or-季度/各指标值/各指标同比。"""
    reps = _fetch_financial_reports(code)
    inc = reps.get('income')
    bal = reps.get('balance')
    cash = reps.get('cash')
    rev = _extract_metric_series(inc, ['营业总收入', '营业收入'])
    np_ = _extract_metric_series(inc, ['净利润', '归属母公司股东的净利润', '归属于上市公司股东的净利润'])
    np_ded = _extract_metric_series(inc, ['扣除非经常性损益后的净利润', '扣非净利润'])
    eps = _extract_metric_series(inc, ['基本每股收益', '每股收益', '稀释每股收益'])
    cost = _extract_metric_series(inc, ['营业成本', '营业总成本'])
    equity = _extract_metric_series(bal, ['所有者权益合计', '股东权益合计', '归属于母公司所有者权益合计'])
    asset = _extract_metric_series(bal, ['资产总计', '资产合计'])
    liab = _extract_metric_series(bal, ['负债合计', '负债总计'])
    ops_cf = _extract_metric_series(cash, ['经营活动产生的现金流量净额', '经营活动现金流入小计', '经营活动现金流量净额'])
    share_cap = _extract_metric_series(bal, ['实收资本(或股本)', '股本', '实收资本'])
    ops_cf_ps = _extract_metric_series(cash, ['每股经营活动产生的现金流量净额', '每股经营现金流量'])
    all_idx = set()
    for s in (rev, np_, np_ded, eps, cost, equity, asset, liab, ops_cf, share_cap):
        if s is not None:
            all_idx.update(s.index)
    if not all_idx:
        return None
    all_idx = sorted(all_idx)
    rows = []
    for idx in all_idx:
        row = {'报告期': idx, '标签': _period_label(idx, '年度' if idx.month == 12 else '季度')}
        r = rev.get(idx) if rev is not None else None
        n = np_.get(idx) if np_ is not None else None
        nd = np_ded.get(idx) if np_ded is not None else None
        e = eps.get(idx) if eps is not None else None
        c = cost.get(idx) if cost is not None else None
        eq = equity.get(idx) if equity is not None else None
        ast = asset.get(idx) if asset is not None else None
        lb = liab.get(idx) if liab is not None else None
        oc = ops_cf.get(idx) if ops_cf is not None else None
        sc = share_cap.get(idx) if share_cap is not None else None
        row['营业总收入'] = round(r / 100000000.0, 2) if r is not None else None
        row['归母净利润'] = round(n / 100000000.0, 2) if n is not None else None
        row['扣非净利润'] = round(nd / 100000000.0, 2) if nd is not None else None
        row['每股收益'] = round(e, 3) if e is not None else None
        row['净资产收益率'] = round(n / eq * 100, 2) if n is not None and eq and (eq != 0) else None
        row['销售净利率'] = round(n / r * 100, 2) if n is not None and r and (r != 0) else None
        row['销售毛利率'] = round((r - c) / r * 100, 2) if r is not None and c is not None and (r != 0) else None
        row['资产负债率'] = round(lb / ast * 100, 2) if lb is not None and ast and (ast != 0) else None
        if oc is not None and sc is not None and (sc != 0):
            row['每股经营现金流'] = round(oc / sc, 3)
        elif ops_cf_ps is not None:
            row['每股经营现金流'] = ops_cf_ps.get(idx)
        else:
            row['每股经营现金流'] = None
        rows.append(row)
    df = pd.DataFrame(rows)
    if df.empty:
        return None
    df = df.sort_values('报告期', ascending=False).reset_index(drop=True)
    numeric_cols = ['营业总收入', '归母净利润', '扣非净利润', '每股收益', '净资产收益率', '销售净利率', '销售毛利率', '每股经营现金流']
    for col in numeric_cols:
        s = df.set_index('报告期')[col]
        yoy = _compute_yoy(s)
        qoq = _compute_qoq(s)
        df[f'{col}_同比'] = df['报告期'].map(yoy.to_dict())
        df[f'{col}_环比'] = df['报告期'].map(qoq.to_dict())
    return df

@st.cache_data(show_spinner=False, ttl=1800)
def _cached_daily(code: str, start: str, end: str):
    try:
        return fetcher.get_daily(code, start=start, end=end)
    except Exception:
        # ui_audit_exempt: 宽异常兜底——外部/渲染失败按缺失处理，已审计非静默吞错
        return None
picked = stock_search_input(label='选择股票', key='fa_stock', default='600519', help_text='输入代码或名称（如 600519 / 贵州茅台）搜索个股，开始基本面分析')
code = str(picked or '600519').zfill(6)

def _fa_goto(c):
    st.session_state['fa_stock'] = c
    # streamlit button auto-reruns → 下一次页面执行时 code 会读到新 session_state 值
_fa_hist_key = '_fa_recent_viewed'
if _fa_hist_key not in st.session_state:
    st.session_state[_fa_hist_key] = []
if code not in st.session_state[_fa_hist_key]:
    st.session_state[_fa_hist_key].insert(0, code)
    st.session_state[_fa_hist_key] = st.session_state[_fa_hist_key][:8]
if st.session_state[_fa_hist_key]:
    st.markdown('**🕘 最近浏览**')
    _fa_hc = st.columns(min(len(st.session_state[_fa_hist_key]), 8))
    for i, _hc in enumerate(st.session_state[_fa_hist_key]):
        with _fa_hc[i]:
            if st.button(_hc, key=f'fa_hist_{_hc}', width="stretch"):
                _fa_goto(_hc)
if code:
    with st.spinner('正在加载基本面数据…'):
        try:
            fund = fetcher.get_fundamentals(code) or {}
        except Exception:
            fund = {}
            xc_warn_box('⚠️ 实时行情接口暂时不可用，已降级为有限展示（估值/市值字段将为空）。')
        name = fund.get('name') or code
        industry = (fund.get('industry') or '').strip() or '—'
        price = _nan_to_none(_to_float(fund.get('price')))
        pe_ttm = _nan_to_none(_to_float(fund.get('pe_ttm')))
        market_cap = _nan_to_none(_to_float(fund.get('market_cap')))
        try:
            perf = _calc_perf(code)
        except Exception:
            perf = {}
        end = datetime.now().date()
        start_5y = (end - timedelta(days=365 * 5 + 30)).strftime('%Y-%m-%d')
        try:
            hist_df = _cached_daily(code, start=start_5y, end=end.strftime('%Y-%m-%d'))
            if hist_df is not None and (not hist_df.empty):
                hist_df = hist_df.copy()
                hist_df['close'] = pd.to_numeric(hist_df['close'], errors='coerce')
                hist_df = hist_df.dropna(subset=['close']).reset_index(drop=True)
            else:
                hist_df = None
        except Exception:
            hist_df = None
        try:
            sector_df = resolve_sector_df(fetcher.get_sector_list, ff.get_industry_fund_flow)
        except Exception:
            sector_df = pd.DataFrame()
    if not fund:
        xc_info_banner('🔍 未找到该代码对应的标的（可能是代码拼写有误、该市场无此股票，或行情接口暂时不可用）。请核对代码 / 名称后重试，或前往「📡 股票选取」页重新搜索选取一只个股。')
    st.markdown('---')
    xc_kpi_grid([
        {'label': '股票', 'value': f'{name}'},
        {'label': '代码', 'value': code},
        {'label': '所属行业', 'value': industry},
        {'label': '最新价', 'value': f'¥{price:.2f}' if price else '—',
         'meta': '个股最新市场成交价（单位：元）；实时行情不可用时显示 —'},
        {'label': '总市值', 'value': f'¥{market_cap:.1f}亿' if market_cap else '—',
         'meta': '公司总资产规模（单位：亿元人民币）；越大通常越稳健'},
    ])
    with st.expander('📋 复制股票代码', expanded=False):
        st.code(code, language='text')
        st.caption('点击代码块右上角复制按钮即可复制当前分析的股票代码。')
    _fa_fav_key = '_fa_favorites'
    if _fa_fav_key not in st.session_state:
        st.session_state[_fa_fav_key] = []
    _fa_is_fav = code in st.session_state[_fa_fav_key]
    if st.button('⭐ 已收藏 ' + code if _fa_is_fav else '☆ 收藏 ' + code, key='fa_fav_btn'):
        if _fa_is_fav:
            st.session_state[_fa_fav_key].remove(code)
        else:
            st.session_state[_fa_fav_key].append(code)
    xc_content_card('💹 业绩分析（结合市值 / 市盈率 / 资产负债表）', "")
    st.caption('读懂指标：营收/净利润看公司「赚多少、增长快不快」；ROE 看「股东每投 1 元赚回多少」；毛利率看「产品赚钱能力」；资产负债率/流动比率看「会不会还不起钱」。')
    st.caption('📌 颜色遵循 A股 惯例：红涨绿跌；所有指标仅供参考，不构成投资建议。')
    rev_yoy = perf.get('revenue_yoy')
    pr_yoy = perf.get('profit_yoy')
    roe = perf.get('roe')
    gm = perf.get('gross_margin')
    alr = perf.get('alr')
    cr = perf.get('current_ratio')
    # A 股语义：营收/净利润同比正=扩张=红(up)。科普 tooltip 由上方「读懂指标」caption 统一承载。
    _rev_delta, _pr_delta = '', ''
    _rev_dir, _pr_dir = 'flat', 'flat'
    if rev_yoy is not None:
        _rev_delta = f'{rev_yoy:+.1f}%'
        _rev_dir = 'up' if rev_yoy > 0 else ('down' if rev_yoy < 0 else 'flat')
    if pr_yoy is not None:
        _pr_delta = f'{pr_yoy:+.1f}%'
        _pr_dir = 'up' if pr_yoy > 0 else ('down' if pr_yoy < 0 else 'flat')
    pc1, pc2, pc3, pc4 = st.columns(4)
    with pc1:
        rev_yi = perf.get('revenue_yi')
        stat_tile('营业收入', f'{rev_yi} 亿' if rev_yi is not None else '—', delta=_rev_delta, delta_dir=_rev_dir)
        if rev_yoy is not None:
            # ui_audit_exempt: unsafe-allow_html _tag 为内部标签组件，文案为内置字符串+格式化数值
            st.markdown(_tag('营收同比 ' + (f'+{rev_yoy:.1f}%' if rev_yoy >= 0 else f'{rev_yoy:.1f}%'), 'good' if rev_yoy >= 0 else 'bad'), unsafe_allow_html=True)
    with pc2:
        np_yi = perf.get('net_profit_yi')
        stat_tile('净利润', f'{np_yi} 亿' if np_yi is not None else '—', delta=_pr_delta, delta_dir=_pr_dir)
        if pr_yoy is not None:
            # ui_audit_exempt: unsafe-allow_html _tag 为内部标签组件，文案为内置字符串+格式化数值
            st.markdown(_tag('净利同比 ' + (f'+{pr_yoy:.1f}%' if pr_yoy >= 0 else f'{pr_yoy:.1f}%'), 'good' if pr_yoy >= 0 else 'bad'), unsafe_allow_html=True)
    with pc3:
        stat_tile('ROE（净资产收益率）', f'{roe:.2f}%' if roe is not None else '—')
        if roe is not None:
            # ui_audit_exempt: unsafe-allow_html _tag 为内部标签组件，文案为内置判定词
            st.markdown(_tag('盈利能力 ' + ('强' if roe >= 15 else '中' if roe >= 8 else '弱'), 'good' if roe >= 15 else 'warn' if roe >= 8 else 'bad'), unsafe_allow_html=True)
    with pc4:
        stat_tile('毛利率', f'{gm:.2f}%' if gm is not None else '—')
    pc5, pc6 = st.columns(2)
    with pc5:
        stat_tile('资产负债率', f'{alr:.2f}%' if alr is not None else '—')
        if alr is not None:
            # ui_audit_exempt: unsafe-allow_html _tag 为内部标签组件，文案为内置判定词
            st.markdown(_tag('偿债压力 ' + ('低' if alr < 40 else '中' if alr < 60 else '高'), 'good' if alr < 40 else 'warn' if alr < 60 else 'bad'), unsafe_allow_html=True)
    with pc6:
        stat_tile('流动比率', f'{cr:.2f}' if cr is not None else '—')
    _perf_lines = []
    if rev_yoy is not None and pr_yoy is not None:
        if rev_yoy > 0 and pr_yoy > 0:
            _perf_lines.append(f'公司处于**扩张期**：营收同比 +{rev_yoy:.1f}%、净利润同比 +{pr_yoy:.1f}%，挣钱速度在加快。')
        elif rev_yoy > 0 and pr_yoy <= 0:
            _perf_lines.append(f'营收在涨（+{rev_yoy:.1f}%）但净利润下滑（{pr_yoy:.1f}%），可能存在「增收不增利」（成本上升或降价）。')
        elif rev_yoy <= 0 and pr_yoy > 0:
            _perf_lines.append(f'营收承压（{rev_yoy:.1f}%）但净利润反而增长（+{pr_yoy:.1f}%），降本增效或产品结构优化。')
        else:
            _perf_lines.append(f'营收（{rev_yoy:.1f}%）与净利润（{pr_yoy:.1f}%）双双下滑，业绩面临压力。')
    if roe is not None:
        _perf_lines.append(f"ROE {roe:.2f}%，股东回报率{('优秀' if roe >= 15 else '一般' if roe >= 8 else '偏弱')}。")
    if alr is not None:
        _perf_lines.append(f"资产负债率 {alr:.2f}%，财务杠杆{('稳健' if alr < 40 else '适中' if alr < 60 else '偏高')}。")
    if _perf_lines:
        xc_info_banner('📌 **一句话业绩解读**：' + ' '.join(_perf_lines))
    else:
        xc_info_banner('ℹ️ 暂未获取到财报数据，业绩解读不可用（可检查网络或切换数据源）。')

    @safe_fragment
    def fragment_financial_analysis(fa_code: str, fa_name: str):
        xc_content_card('📊 财务分析', "")
        st.caption('多期财务指标趋势：柱状图看绝对值，折线看同比；数据来自利润表/资产负债表/现金流量表。')
        with st.spinner('正在解析财务报表…'):
            try:
                fa_df = _build_financial_df(fa_code)
            except Exception as e:
                xc_handle_error("财务报表解析失败", e, hint="请稍后重试")
                if st.button('🔄 重试', key='fa_retry_btn'):
                    st.rerun(scope='fragment')
                return
        if fa_df is None or fa_df.empty:
            _empty_info('暂无可用的多期财报数据，财务分析无法展示（可检查网络或切换数据源）。')
            return
        if 'fa_metric' not in st.session_state:
            st.session_state['fa_metric'] = '归母净利润'
        if 'fa_mode' not in st.session_state:
            st.session_state['fa_mode'] = '年度'
        metric = st.session_state['fa_metric']
        mode = st.session_state['fa_mode']
        if 'fa_chart_type' not in st.session_state:
            st.session_state['fa_chart_type'] = '柱状'
        _chart_opts = ['柱状', '折线', '面积']
        fa_chart = st.radio('图表类型', options=_chart_opts, index=_chart_opts.index(st.session_state['fa_chart_type']), horizontal=True, key='fa_chart_radio', help='切换业绩指标的呈现方式（线 / 柱 / 面积），不改变底层数据')
        st.session_state['fa_chart_type'] = fa_chart
        metric_cols = list(_FINANCIAL_METRICS.keys())
        st.markdown('**我的指标**')
        r1, r2 = (st.columns(4), st.columns(4))
        for i, m in enumerate(metric_cols):
            col = r1[i] if i < 4 else r2[i - 4]
            with col:
                is_sel = metric == m
                btn_type = 'primary' if is_sel else 'secondary'
                if st.button(m, key=f'fa_btn_{m}', width="stretch", type=btn_type):
                    st.session_state['fa_metric'] = m
        c_mode, c_sort = st.columns([0.5, 0.5])
        with c_mode:
            m1, m2 = st.columns(2)
            with m1:
                if st.button('年度', key='fa_mode_year', width="stretch", type='primary' if mode == '年度' else 'secondary'):
                    st.session_state['fa_mode'] = '年度'
            with m2:
                if st.button('季度', key='fa_mode_quarter', width="stretch", type='primary' if mode == '季度' else 'secondary'):
                    st.session_state['fa_mode'] = '季度'
        with c_sort:
            st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)  # ui_audit_exempt: unsafe-allow_html 纯布局占位 div，无内容输入
            st.caption('最新数据优先显示')
        plot_df = fa_df.copy()
        plot_df['period_dt'] = pd.to_datetime(plot_df['报告期'], errors='coerce')
        if mode == '年度':
            plot_df = plot_df[plot_df['period_dt'].dt.month == 12]
        else:
            plot_df = plot_df[plot_df['period_dt'].dt.month != 12]
        plot_df = plot_df.dropna(subset=['period_dt']).sort_values('报告期', ascending=True)
        if len(plot_df) > 12:
            plot_df = plot_df.tail(12)
        if plot_df.empty:
            xc_info_banner(f'ℹ️ 暂无「{mode}」数据可供展示。')
            return
        val_col = metric
        yoy_col = f'{metric}_同比'
        cfg = _FINANCIAL_METRICS.get(metric, {})
        fig = _build_fin_trend_fig(plot_df, metric, mode, fa_chart, fa_name, fa_code, cfg.get('unit', ''), dark)
        st.plotly_chart(fig, width="stretch", config={"displaylogo": False, "responsive": True})
        qoq_col = f'{metric}_环比'
        table_df = plot_df.copy().sort_values('报告期', ascending=False)
        table_df['指标值'] = table_df[val_col].apply(lambda v: _fmt_fin_value(v, metric))
        table_df['同比'] = table_df[yoy_col].apply(lambda v: _fmt_fin_yoy(v, metric))
        table_df['环比'] = table_df[qoq_col].apply(lambda v: _fmt_fin_qoq(v, metric))
        table_df['报告期显示'] = table_df['标签']
        if mode == '年度':
            display_table = table_df[['报告期显示', '指标值', '同比']].rename(columns={'报告期显示': '报告期'})
        else:
            display_table = table_df[['报告期显示', '指标值', '同比', '环比']].rename(columns={'报告期显示': '报告期'})
        with st.expander('📋 查看明细数据', expanded=False):
            st.caption(f'📋 共 {len(display_table)} 条「{metric}」明细（{mode}）')
            st.dataframe(display_table, width="stretch", hide_index=True, height=400)
            st.caption('数据来源：新浪财经 利润表 / 资产负债表 / 现金流量表')
    fragment_financial_analysis(code, name)
    xc_content_card('📍 历史位置 · 纵向对比', "")
    st.caption('价格分位：当前价在对应周期内所有交易日收盘价中的相对高低。')
    with st.expander('📖 分位解读（数值越高代表当前价越贵）', expanded=False):
        xc_info_banner('📌 **分位解读**（数值越高代表当前价越贵）：\n\n- **0%**：历史最低（最便宜）\n- **0–20%**：历史低位（相对便宜，可能超跌）\n- **20–40%**：偏低区间\n- **40–75%**：合理中枢（不贵也不便宜）\n- **75–90%**：偏高区间\n- **90–100%**：历史高位（相对较贵，注意风险）\n- **100%**：历史最高（最贵）\n\n💡 **例子**：若 5 年分位为 7.9%，表示当前价只比过去 5 年里约 8% 的交易日收盘价高，处于历史较低位置。')
    if hist_df is not None and (not hist_df.empty):
        current = float(hist_df['close'].iloc[-1])
        p_1y = _percentile(hist_df.tail(252)['close'], current) if len(hist_df) >= 60 else None
        p_3y = _percentile(hist_df.tail(756)['close'], current) if len(hist_df) >= 400 else None
        p_5y = _percentile(hist_df['close'], current) if len(hist_df) >= 60 else None
        xc_kpi_grid([
            {'label': '当前价', 'value': f'¥{current:.2f}'},
            {'label': '1年价格分位', 'value': f'{p_1y:.1f}%' if p_1y is not None else '—'},
            {'label': '3年价格分位', 'value': f'{p_3y:.1f}%' if p_3y is not None else '—'},
            {'label': '5年价格分位', 'value': f'{p_5y:.1f}%' if p_5y is not None else '—'},
        ])
        hist_plot = downsample(hist_df, max_points=600)
        fig_hist = _build_hist_fig(hist_plot, current, name, dark)
        st.plotly_chart(fig_hist, width="stretch", config={"displaylogo": False, "responsive": True})
    else:
        _empty_info('暂无历史行情数据，无法计算历史分位。')
    st.caption('数据来源：东方财富 / 新浪财经 历史日线行情')
    st.markdown('---')
    mapped_sector = _find_sector_name(sector_df, industry) if industry and industry != '—' and (not sector_df.empty) else None
    rank = _sector_rank(sector_df, industry) if industry and industry != '—' and (not sector_df.empty) else None
    sector_total = len(sector_df) if not sector_df.empty else 0
    has_horizontal = mapped_sector is not None
    has_theme = rank is not None and sector_total > 0
    if sector_df.empty or industry == '—' or (not has_horizontal and (not has_theme)):
        xc_info_banner('🏭 行业数据暂未就绪或未能匹配当前股票行业，「行业横向对比」与「大盘主线判断」暂时无法展示。可稍后刷新，或尝试切换一只行业分类更完整的个股。')
    else:
        if has_horizontal:
            xc_content_card('🏭 行业横向对比', "")
            top_n = 15
            top_sectors = sector_df.sort_values('change_pct', ascending=False).head(top_n).copy()
            fig_sector = _build_sector_fig(top_sectors, mapped_sector, industry, top_n, dark)
            st.plotly_chart(fig_sector, width="stretch", config={"displaylogo": False, "responsive": True})
            sector_row = sector_df[sector_df['sector'].astype(str) == mapped_sector]
            if not sector_row.empty:
                sector_chg = float(sector_row.iloc[0]['change_pct'])
                avg_chg = float(sector_df['change_pct'].mean())
                delta = sector_chg - avg_chg
                # A 股语义：涨红跌绿——今日涨跌/相对超额为正=红(up)
                _sec_dir = 'up' if sector_chg > 0 else ('down' if sector_chg < 0 else 'flat')
                _rel_dir = 'up' if delta > 0 else ('down' if delta < 0 else 'flat')
                xc_kpi_grid([
                    {'label': f'{industry} 今日涨跌', 'value': f'{sector_chg:+.2f}%', 'tone': _sec_dir},
                    {'label': '相对全市场平均', 'value': f'{delta:+.2f}%',
                     'delta': f'{delta:+.2f}%', 'delta_dir': _rel_dir,
                     'meta': '当前行业涨跌幅减去全市场行业均值；>0 表示强于大盘'},
                ])
        if has_theme:
            if has_horizontal:
                st.markdown('---')
            xc_content_card('🚩 大盘主线判断', "")
            is_main = rank <= 5
            # 行业名来自数据源板块分类，按防御性规范 html.escape 后渲染
            _ind_html = html.escape(str(industry))
            main_html = f"""<div style="padding:14px 18px;border-radius:var(--ss-radius);background:rgba(16,185,129,0.12);border-left:4px solid {UP_COLOR};color:var(--txt);font-size:15px;">✅ <b>{_ind_html}</b> 今日行业排名 <b>#{rank} / {sector_total}</b>，处于市场主线前列，资金关注度较高。</div>""" if is_main else f"""<div style="padding:14px 18px;border-radius:var(--ss-radius);background:rgba(245,158,11,0.12);border-left:4px solid #f59e0b;color={('#e2e8f0' if dark else '#78350f')};font-size:15px;">⚠️ <b>{_ind_html}</b> 今日行业排名 <b>#{rank} / {sector_total}</b>，暂未进入主线 Top5，建议结合题材与资金面综合判断。</div>"""
            # ui_audit_exempt: unsafe-allow_html 大盘主线判断条，行业名已 html.escape，其余为内置文案+排名数字
            st.markdown(main_html, unsafe_allow_html=True)
            with st.expander('查看行业排名 Top10', expanded=False):
                top10 = sector_df.sort_values('change_pct', ascending=False).head(10).reset_index(drop=True)
                top10['排名'] = top10.index + 1
                display = top10[['排名', 'sector', 'change_pct']].rename(columns={'sector': '行业', 'change_pct': '涨跌幅'})
                st.caption(f'🏭 全市场共 {len(sector_df)} 个行业，以下展示涨幅前 {len(top10)} 名')
                st.dataframe(display, width="stretch", column_config={'涨跌幅': st.column_config.NumberColumn(format='%.2f%%')}, hide_index=True, height=400)
    st.caption('数据来源：东方财富 行业板块行情（涨跌幅 / 排名）')
    xc_content_card('🎯 综合评估', "")
    try:
        score, reasons_html = _composite_score(price, pe_ttm, p_5y if hist_df is not None else None, rank, sector_total, market_cap, perf)
    except Exception as e:
        xc_handle_error("综合评估计算失败，已跳过", e, hint="请稍后重试，或检查网络与数据源连接")
        score, reasons_html = (0, '综合评估暂不可用（计算异常）。')
    if score >= 75:
        score_color = UP_COLOR
        score_label = '较强'
    elif score >= 50:
        score_color = '#f59e0b'
        score_label = '中等'
    else:
        score_color = DOWN_COLOR
        score_label = '偏弱'
    sc1, sc2 = st.columns([0.25, 0.75])
    with sc1:
        _ring = _build_score_ring(score, score_color, score_label, dark)
        st.plotly_chart(_ring, width="stretch", config={"displaylogo": False, "responsive": True})
    with sc2:
        # ui_audit_exempt: unsafe-allow_html reasons_html 为 _composite_score 内部构造的结论 HTML（受控渲染产物）
        st.markdown(f"""<div style="padding:14px 18px;border-radius:var(--ss-radius);background:var(--card2);border:1px solid var(--border);font-size:14px;line-height:1.8;">{reasons_html}</div>""", unsafe_allow_html=True)
    xc_content_card('📊 估值摘要', "")
    xc_kpi_grid([
        {'label': 'PE(TTM)', 'value': f'{pe_ttm:.2f}' if pe_ttm else '—',
         'meta': '市盈率 = 股价 / 每股收益；越低通常代表估值越低（但需结合成长性）'},
        {'label': 'PE 状态', 'value': _pe_status(pe_ttm),
         'meta': '根据 PE 粗略划分低估/合理/偏高区间，仅供参考'},
        {'label': '总市值', 'value': f'¥{market_cap:.1f}亿' if market_cap else '—', 'meta': '单位：亿元人民币'},
    ])
    if pe_ttm is None and market_cap is None:
        xc_info_banner('📊 估值摘要暂无可展示数据（实时行情 / 估值接口未返回 PE 与总市值）。可稍后刷新重试，或检查数据源连接。')
    st.caption('数据来源：东方财富 估值数据（PE / 总市值）')
    with st.expander('📖 估值 / 盈利指标说明', expanded=False):
        # ui_audit_exempt: unsafe-allow_html 纯内置说明文案常量（加粗/换行排版），无外部输入
        st.markdown('• <b>PE(TTM)</b>：市盈率 = 股价 ÷ 每股收益；越低通常估值越低，但需结合成长性。<br>• <b>PE 状态</b>：按 PE 粗略划分低估/合理/偏高，仅供参考。<br>• <b>总市值</b>：总股本 × 股价（亿元）；越大通常越稳健。<br>• <b>ROE</b>：净资产收益率 = 净利润 ÷ 净资产，反映股东回报率（>15% 较优）。<br>• <b>毛利率</b>：(营收−营业成本) ÷ 营收，越高说明产品溢价/成本控制越好。', unsafe_allow_html=True)
    fragment_industry_pe(industry, pe_ttm, dark)
    fragment_valuation_band(code, name, industry, pe_ttm, dark)
    st.markdown('---')
    if st.button('🔍 查看该股票详细 K 线与技术面 →', type='primary', width="stretch"):
        st.query_params['pick_stock'] = code
        safe_switch_page('pages/24_个股研究.py')
    st.markdown('---')
    col_jump1, col_jump2 = st.columns(2)
    with col_jump1:
        if st.button('→ 去 个股深度分析（决策仪表盘）', key='jump_20_analysis', width="stretch"):
            st.query_params['pick_stock'] = code
            safe_switch_page('pages/20_个股分析.py')
    with col_jump2:
        if st.button('→ 去 个股研究（K线与技术面）', key='jump_24_research', width="stretch"):
            # 深链契约：预选「🔬 深度分析」并回填 code（消费端见 pages/24_个股研究.py）
            st.query_params['hub_gyj_view'] = '🔬 深度分析'
            st.query_params['pick_stock'] = code
            safe_switch_page('pages/24_个股研究.py')
    st.caption('⚠️ 风险提示：本页所有数据及分析均由程序基于公开数据自动计算，仅供参考，不构成任何投资建议。市场有风险，投资需谨慎。')
    if st.button('↑ 回到顶部', key='fa_back_to_top', width="stretch"):
        sn.back_to_top_button()
else:
    xc_info_banner('请在上方输入代码或名称选择一只股票开始分析（也可从「🎯 个股研究 / 📡 股票选取」跳转过来）。数据仅供参考，非投资建议。')

# ── 方法学与来源注脚（B 类页五段式收尾）──
st.markdown('---')
st.caption('口径与来源：行情/估值（PE TTM、总市值）=东方财富（StockFetcher 接口）；业绩与财务指标（营收/净利润/ROE/'
           '毛利率/资产负债率）=财务接口多期数据；行业对比=板块列表与行业 PE 接口；综合评分与历史分位=本地计算。'
           '数据为查询时点快照，部分指标缺失时降级展示，非投资建议。')