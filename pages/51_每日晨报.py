"""
页面A：每日晨报 / 复盘笔记
- 每日晨报：聚合板块涨跌概览、自选股快照、相关新闻，生成开盘前速览。
- 复盘笔记：当日复盘记录，本地按日期持久化（data/review_notes_<date>.md）。
"""
import html  # noqa: I001
import logging
import os
import streamlit as st
import streamlit.components.v1 as components  # noqa: F401
from datetime import date
from concurrent.futures import ThreadPoolExecutor, as_completed  # kept; reviewed  # noqa: F401
from modules.session import api_get, safe_switch_page
import modules.scroll_nav as sn  # noqa: F401
from modules.news import NewsFetcher
from modules.fetch_parallel import fetch_many as _fetch_many  # R-03: HTTP 抓取收敛
from modules.page_guard import safe_fragment
from modules.page_utils import render_standard_page, get_fetcher, quote_one as _quote_one
from modules.page_utils import fmt_rel as _fmt_rel
from modules.page_widgets import _empty_info, _section_title
from modules.ui_kit import xc_handle_error, xc_success_box, xc_warn_box, xc_info_banner, xc_content_card, xc_bento_kpi, xc_kpi_grid
from modules.event_factor import event_driven_long_list  # 事件驱动看多榜（真实 P1 EV 信号选股池）

logger = logging.getLogger(__name__)

today = date.today().strftime('%Y-%m-%d')
dark = render_standard_page(title='每日晨报 / 复盘笔记', icon='🌅', caption=f'生成日期：{today}（数据来源：板块行情 + 自选股 + 新闻；开盘前速览，非投资建议）', layout='wide')
from modules.widgets import render_index_compact  # noqa: I001
render_index_compact(cols_per_row=5)
fetcher = get_fetcher()

@st.cache_data(ttl=600, show_spinner=False)
def _cached_news(keyword: str, limit: int=15):
    """缓存新闻 10 分钟 + 失败重试（最多 3 次），避免重复请求与瞬时失败。#542-10"""
    for _i in range(3):
        try:
            df = NewsFetcher().fetch(keyword=keyword, source='auto', limit=limit)
            if df is not None:
                return df
        except Exception:
            continue  # ui_audit_exempt: except-pass 新闻抓取重试循环：失败重试至多 3 次，最终返回 None 不编造
    return None
from modules.ssl_helper import ssl_bypass as _ssl_bypass  # noqa: I001
from modules.fundamental_helpers import calc_alr, fund_one

def _calc_alr(code: str):
    """委托 fundamental_helpers.calc_alr（#545-16 消除与 C_自选股监控 的逐字重复）。"""
    return calc_alr(code, fetcher)

def _fund_one(code: str):
    """委托 fundamental_helpers.fund_one（#545-16 消除重复）。"""
    return fund_one(code, fetcher)

@st.cache_data(show_spinner=False, ttl=300)
def _cached_sector():
    """板块列表跨重跑/跨页面会话级缓存，减少重复网络请求。"""
    try:
        return fetcher.get_sector_list()
    except Exception:
        # ui_audit_exempt: 宽异常兜底——外部/渲染失败按缺失处理，已审计非静默吞错
        return None

def _fmt_pct(v):
    """安全格式化涨跌幅：None/NaN 返回 —，避免 f-string 数值格式化崩溃。"""
    import pandas as pd
    try:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return '—'
        return f'{float(v):+.2f}%'
    except Exception:
        return '—'

@safe_fragment
def fragment_sector_summary():
    import pandas as pd
    with st.spinner('加载板块行情…'):
        try:
            sector_df = _cached_sector()
        except Exception:
            sector_df = None
    if sector_df is not None and (not sector_df.empty) and ('change_pct' in sector_df.columns):
        up = int((sector_df['change_pct'] > 0).sum())
        down = int((sector_df['change_pct'] < 0).sum())
        flat = len(sector_df) - up - down
        xc_kpi_grid([
            {'label': '上涨板块', 'value': str(up), 'meta': '今日收盘涨幅大于 0 的板块数量'},
            {'label': '下跌板块', 'value': str(down), 'meta': '今日收盘跌幅小于 0 的板块数量'},
            {'label': '平/无数据', 'value': str(flat), 'meta': '涨跌幅为 0 或暂未获取到行情的板块数量'},
        ])
        st.caption('数据来源：东方财富板块行情')
        top_up = sector_df.sort_values('change_pct', ascending=False).head(5)
        top_dn = sector_df.sort_values('change_pct', ascending=True).head(5)
        colu, cold = st.columns(2)
        with colu:
            st.markdown('**🟢 领涨板块**')
            for _, r in top_up.iterrows():
                st.markdown(f"- {str(r.get('sector') or '?')}  `{_fmt_pct(r.get('change_pct'))}`")
        with cold:
            st.markdown('**🔴 领跌板块**')
            for _, r in top_dn.iterrows():
                st.markdown(f"- {str(r.get('sector') or '?')}  `{_fmt_pct(r.get('change_pct'))}`")
        st.caption(f"🕒 板块行情快照时间：{pd.Timestamp.now().strftime('%H:%M:%S')}（收盘后更新，盘中为实时快照）")
    else:
        xc_warn_box('⚠️ 暂未获取到板块行情（交易时间或网络恢复后自动可用）。')


# ── B 类页五段式 pilot：header → KPI 带（数据全部来自本页既有真实数据源）──
# 诚实红线：板块统计取不到（缓存失败/无列）就不渲染对应卡，绝不编造；
# 自选股 API 非 200 时跳过该卡。缺数据的卡不渲染或整带不渲染。
def _kpi_band():
    """KPI 带：上涨/下跌/平盘板块数（来源 = 本页 _cached_sector 缓存）+ 自选股数量。"""
    cards = []
    try:
        sector_df = _cached_sector()
        if sector_df is not None and (not sector_df.empty) and ('change_pct' in sector_df.columns):
            up = int((sector_df['change_pct'] > 0).sum())
            down = int((sector_df['change_pct'] < 0).sum())
            flat = len(sector_df) - up - down
            cards.append({'label': '上涨板块', 'value': str(up),
                          'meta': '今日收盘涨幅 > 0', 'tone': 'up'})
            cards.append({'label': '下跌板块', 'value': str(down),
                          'meta': '今日收盘跌幅 < 0', 'tone': 'down'})
            cards.append({'label': '平/无数据板块', 'value': str(flat),
                          'meta': f'板块总数 {len(sector_df)}'})
    except Exception as e:  # noqa: BLE001 — 取不到就少一张卡，不臆造
        # 板块数据失败会少一张 KPI 卡；留痕便于区分「无数据」与「取数异常」。
        logger.warning("[51_每日晨报.py] 板块涨跌统计卡取数失败，跳过该卡：%s", e)
    try:
        sc, body = api_get('/api/watchlist')
        if sc == 200 and isinstance(body, dict) and (body.get('status') == 'ok'):
            n_wl = len(body.get('data', []) or [])
            cards.append({'label': '自选股', 'value': str(n_wl),
                          'meta': '快照与新闻按自选股生成'})
    except Exception as e:  # noqa: BLE001 — 后端不可达时跳过该卡
        # 自选股计数卡失败不阻塞晨报主体；留痕避免把接口故障误判成「自选股为空」。
        logger.warning("[51_每日晨报.py] 自选股计数卡取数失败，跳过该卡：%s", e)
    if cards:
        xc_bento_kpi(cards, template="1fr 1fr 1fr 1fr")


_kpi_band()

fragment_sector_summary()

@safe_fragment
def fragment_watchlist_and_news():
    import pandas as pd
    sc, body = api_get('/api/watchlist')
    watchlist = []
    if sc == 200 and isinstance(body, dict) and (body.get('status') == 'ok'):
        watchlist = body.get('data', []) or []
    else:
        st.error('⚠️ 加载失败，请稍后重试')
        if st.button('🔄 重试', key='morning_wl_retry'):
            st.rerun(scope='fragment')
        return
    wl_codes = [w.get('stock_code') for w in watchlist[:30] if w.get('stock_code')]
    fund_map = {}
    if wl_codes:
        from modules.fetch_parallel import fetch_many
        try:
            with st.spinner('并行获取自选股市盈率与资产负债率…'):
                with _ssl_bypass():
                    raw = fetch_many([(c, lambda code=c: _fund_one(code)) for c in wl_codes], max_workers=4, timeout=15)
            for c in wl_codes:
                r = raw.get(c)
                fund_map[c] = (r[1], r[2]) if isinstance(r, (tuple, list)) and len(r) >= 3 else (None, None)
        except Exception as e:
            print(f'[R-01] 市盈率/资产负债率 并行获取失败: {e}')
            pass
    quotes_map = {}
    if wl_codes:
        try:
            # R-03: fetch_parallel 共享池（自选股实时行情）
            tasks = [(c, lambda c=c: _quote_one(c)) for c in wl_codes]
            quotes_raw = _fetch_many(tasks, max_workers=6)
            quotes_map = {c: quotes_raw.get(c) for c in wl_codes}
        except Exception:
            quotes_map = {}
    selected_code = None
    selected_name = None
    with st.expander('📌 自选股快照', expanded=True):
        if not watchlist:
            xc_info_banner('📭 自选股为空，晨报暂无可展示的持仓快照。')
            # ui_audit_exempt: unsafe-allow_html 纯内置引导文案常量（三步开启说明），无外部输入
            st.markdown("<div class='xc-note'>💡 <b>三步开启你的晨报快照</b><br>1. 进入「📡 自选股监控」添加关注的股票<br>2. 或到「👤 我的」维护自选股清单<br>3. 回到本页，快照与专属新闻会自动出现</div>", unsafe_allow_html=True)
            if st.button('➕ 去添加自选股', type='primary', width="stretch", key='morning_goto_wl'):
                safe_switch_page('pages/46_自选股监控.py')
        else:
            st.caption('👉 点击表格中某一行，可在下方「相关新闻速览」查看该股票的专属新闻。')
            snap = []
            st.text_input('🔍 搜索自选股（名称 / 代码）', key='filter_morning_wl', help='纯前端过滤快照列表，不影响行情获取。')
            for w in watchlist[:30]:
                code = w['stock_code']
                rt = quotes_map.get(code)
                name = w.get('stock_name') or fetcher.get_name_only(code) or code
                pe, alr = fund_map.get(code, (None, None))
                _pe_s = f'{pe:.2f}' if isinstance(pe, (int, float)) and (not pd.isna(pe)) else '—'
                _alr_s = f'{alr:.2f}%' if isinstance(alr, (int, float)) and (not pd.isna(alr)) else '—'
                if isinstance(rt, dict) and rt.get('current'):
                    cur = float(rt['current'])
                    prev = float(rt.get('prev_close') or cur)
                    high = float(rt.get('high') or 0)
                    low = float(rt.get('low') or 0)
                    volume = int(rt.get('volume') or 0)
                    amount = float(rt.get('amount') or 0)
                    chg = (cur - prev) / prev * 100 if prev else 0.0
                    change_amt = cur - prev if prev else 0.0
                    amplitude = (high - low) / prev * 100 if prev else 0.0
                    snap.append({'名称': name, '代码': code, '现价': cur, '涨跌额': change_amt, '涨跌%': chg, '振幅%': amplitude, '成交量': volume, '成交额': amount, '市盈率': _pe_s, '资产负债率': _alr_s})
                else:
                    snap.append({'名称': name, '代码': code, '现价': None, '涨跌额': None, '涨跌%': None, '振幅%': None, '成交量': None, '成交额': None, '市盈率': _pe_s, '资产负债率': _alr_s})
            if snap:
                _wl_filter = st.session_state.get('filter_morning_wl', '')
                if _wl_filter:
                    _ff = str(_wl_filter).strip().lower()
                    snap = [s for s in snap if _ff in str(s.get('名称', '')).lower() or _ff in str(s.get('代码', '')).lower()]
                snap_df = pd.DataFrame(snap)
                event = st.dataframe(snap_df, width="stretch", height=320, on_select='rerun', selection_mode='single-row', key='morning_snap', column_config={'现价': st.column_config.NumberColumn(format='¥%.2f'), '涨跌额': st.column_config.NumberColumn(format='%.2f'), '涨跌%': st.column_config.NumberColumn(format='%.2f%%'), '振幅%': st.column_config.NumberColumn(format='%.2f%%'), '成交量': st.column_config.NumberColumn(format='%d'), '成交额': st.column_config.NumberColumn(format='%.0f'), '市盈率': st.column_config.NumberColumn(format='%.2f'), '资产负债率': st.column_config.NumberColumn(format='%.2f%%')})
                st.caption(f'共 {len(watchlist)} 只自选股（展示前 {len(snap)} 只）')
                try:
                    sel_rows = event.selection.rows if event and event.selection else []
                except Exception:
                    sel_rows = []
                if sel_rows:
                    if sel_rows[0] < len(snap_df):
                        r = snap_df.iloc[sel_rows[0]]
                        selected_code = str(r['代码'])
                        selected_name = str(r['名称'])
                    else:
                        sel_rows = []
    _news_title = f'📰 相关新闻速览 — {selected_name}（{selected_code}）' if selected_code else '📰 相关新闻速览'
    with st.expander(_news_title, expanded=bool(selected_code)):
        if not watchlist:
            xc_info_banner('添加自选股后，此处展示相关新闻。')
        elif not selected_code:
            xc_info_banner('👆 请在上方「自选股快照」中点击某一行，查看该股票的相关新闻。')
        else:
            with st.spinner(f'加载 {selected_name} 相关新闻…'):
                news_df = _cached_news(selected_name, limit=15)
            if news_df is not None and (not news_df.empty):
                for _, r in news_df.head(12).iterrows():
                    title = str(r.get('title') or '')
                    url = r.get('url') or r.get('link') or ''
                    date_s = str(r.get('date') or '')
                    source_s = str(r.get('source') or '')
                    if url:
                        st.markdown(f'- {_fmt_rel(date_s)}  **[{title}]({url})**  _{source_s}_')
                    else:
                        st.markdown(f'- {_fmt_rel(date_s)}  **{title}**  _{source_s}_')
                st.caption(f'共 {len(news_df)} 条相关新闻，展示前 {min(len(news_df), 12)} 条')
            else:
                xc_info_banner(f'暂无与 {selected_name} 相关的新闻。可尝试切换其它自选股，或稍后重试（资讯源每日更新）。')
fragment_watchlist_and_news()

@safe_fragment
def fragment_event_driven_pool():
    """📈 事件驱动看多榜：把真实事件因子（P1 EV）直接落成「选股候选池」，接进每日晨报。

    与决策面板 54 同源（都读 modules.event_factor.event_driven_long_list）。
    晨报里作为开盘前「今日可重点观察的事件驱动候选」速览；并提供一键导出
    Markdown，便于转发到自动推送 / 早报正文。
    """
    _section_title("📈 事件驱动看多榜（v41 融合候选·主推 · 真实信号）", accent="#ff8a3d")
    try:
        rows = event_driven_long_list(top_n=20, model="v41blend_w30")
    except Exception as e:  # noqa: BLE401
        xc_handle_error("事件驱动看多榜加载失败", e)
        return

    if not rows:
        _empty_info("未找到 P1 信号（data/p1_signals/ 或 P1 产出目录）。"
                    "接入真实信号后此处自动出现候选池；当前事件维度回退本地事件库。")
        return

    body = ("由 P1-QuantFactor 神经网络产出的**事件因子多头候选池**（EV 模型，已并入牧羊人情绪"
            "9 维事件/regime 通道）。这是统计意义上的超额收益概率排序，**非**买卖指令；"
            "建议仅取多头侧，并与本页板块/自选股信号配合使用。")
    xc_content_card("事件驱动 · EV 看多榜（前 20）", body, icon="📈")

    rows_html = ""
    for i, r in enumerate(rows, 1):
        sym = r.get("symbol", "")
        sc = r.get("score")
        sc_txt = f"{sc:.1f}" if isinstance(sc, (int, float)) else "—"
        _col = "#ff8a3d"
        rows_html += (
            f"<tr><td style='color:#888'>{i}</td>"
            f"<td style='font-family:monospace'>{html.escape(str(sym))}</td>"
            f"<td style='color:{_col};font-weight:600'>{sc_txt}</td>"
            f"<td style='color:#888;font-size:12px'>{html.escape(str(r.get('source','')))}</td></tr>"
        )
    # ui_audit_exempt: unsafe-allow_html EV 看多榜表格，表头为内置常量，symbol/source 已在上方逐格 html.escape
    st.markdown(
        "<table style='width:100%;border-collapse:collapse;font-size:14px'>"
        "<thead><tr style='color:#ff8a3d;text-align:left'>"
        "<th>#</th><th>代码</th><th>事件因子分</th><th>来源</th></tr></thead>"
        f"<tbody>{rows_html}</tbody></table>",
        unsafe_allow_html=True,  # ui_audit_exempt: unsafe-allow_html
    )
    st.caption("口径：事件因子分 = P1 模型百分位排名 × 100（越高越看多）。"
               "非买卖指令，建议结合本页板块/自选股信号综合判断。")

    # 一键导出 Markdown：便于转发到自动推送 / 早报正文（与 scripts/gen_event_pool_brief.py 同源）
    md_lines = [
        f"# 📈 事件驱动看多榜（{today}）", "",
        "> 由 P1-QuantFactor 产出的事件因子多头候选池（EV 模型）。统计意义排序，**非买卖指令**。", "",
    ]
    if rows:
        md_lines.append("| # | 代码 | 事件因子分 | 来源 |")
        md_lines.append("| -- | -- | -- | -- |")
        for i, r in enumerate(rows, 1):
            sc = r.get("score")
            sc_txt = f"{sc:.1f}" if isinstance(sc, (int, float)) else "—"
            md_lines.append(f"| {i} | `{r.get('symbol','')}` | {sc_txt} | {r.get('source','')} |")
    md_text = "\n".join(md_lines) + "\n"
    st.download_button("⬇️ 导出事件池 (.md)", data=md_text.encode("utf-8"),
                       file_name=f"事件驱动看多榜_{today}.md", mime="text/markdown",
                       key="morning_event_pool_dl",
                       help="导出为 Markdown，可粘贴进早报正文或自动推送素材。")

# ── T-230：事件驱动看多榜收进折叠区（真实 EV 信号保留，主区留核心速览）──
with st.expander('📈 事件驱动看多榜（EV 事件因子 · 真实信号）', expanded=False):
    fragment_event_driven_pool()

@safe_fragment
def fragment_review_notes():
    st.markdown('#### 📝 复盘笔记')
    import re as _re
    NOTES_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data')
    REVIEW_IMG_DIR = os.path.join(NOTES_DIR, 'review_images')
    os.makedirs(NOTES_DIR, exist_ok=True)
    os.makedirs(REVIEW_IMG_DIR, exist_ok=True)
    if 'review_img_counter' not in st.session_state:
        st.session_state['review_img_counter'] = 0

    def _notes_path(d):
        return os.path.join(NOTES_DIR, f'review_notes_{d}.md')

    def _render_toolbar():
        note_date = st.date_input('复盘日期', value=st.session_state.get('_morning_review_date_pref', date.today()), key='review_date')
        note_date_s = note_date.strftime('%Y-%m-%d')
        notes_path = _notes_path(note_date_s)
        if 'review_note' not in st.session_state:
            if os.path.exists(notes_path):
                try:
                    with open(notes_path, 'r', encoding='utf-8') as f:  # noqa: UP015
                        st.session_state['review_note'] = f.read()
                except Exception:
                    st.session_state['review_note'] = ''
            else:
                st.session_state['review_note'] = ''
        c_q, c_img = st.columns([0.5, 0.5])
        with c_q:
            if st.button('🔍 查询', type='primary', width="stretch", key='review_query'):
                if os.path.exists(notes_path):
                    try:
                        with open(notes_path, 'r', encoding='utf-8') as f:  # noqa: UP015
                            st.session_state['review_note'] = f.read()
                    except Exception:
                        st.session_state['review_note'] = ''
                else:
                    st.session_state['review_note'] = ''
                    _empty_info(f'{note_date_s} 暂无复盘记录，可直接在下方新建（写一句今天的市场观察或操作笔记）。')
                st.session_state['review_queried'] = note_date_s
                st.session_state['_morning_review_date_pref'] = note_date
        with c_img:
            uploaded = st.file_uploader('📷 添加图片到复盘', type=['png', 'jpg', 'jpeg', 'gif', 'webp'], key=f"review_img_{st.session_state['review_img_counter']}", help='上传后自动把图片链接插入到复盘文本末尾')
            if uploaded is not None:
                safe_name = f'review_{note_date_s}_{uploaded.name}'
                img_path = os.path.join(REVIEW_IMG_DIR, safe_name)
                with open(img_path, 'wb') as f:
                    f.write(uploaded.getbuffer())
                rel = f'review_images/{safe_name}'
                cur = st.session_state.get('review_note', '')
                st.session_state['review_note'] = (cur + f'\n\n![{uploaded.name}]({rel})\n').strip() + '\n'
                st.session_state['review_img_counter'] += 1
                xc_success_box(f'✅ 已插入图片：{uploaded.name}')
        return note_date_s

    def _render_editor(note_date_s):

        def _autosave():
            try:
                with open(_notes_path(note_date_s), 'w', encoding='utf-8') as f:
                    f.write(st.session_state.get('review_note', ''))
                st.session_state['review_autosaved'] = True
            except Exception:
                st.session_state['review_autosaved'] = False
        note = st.text_area(f'复盘内容（{note_date_s}，支持 Markdown）', height=220, key='review_note', placeholder='记录今日盘面、操作与明日计划…', on_change=_autosave)
        c_save, c_clear = st.columns([1, 1])
        with c_save:
            if st.button('💾 保存复盘', type='primary', width="stretch", key='review_save'):
                try:
                    with open(_notes_path(note_date_s), 'w', encoding='utf-8') as f:
                        f.write(note)
                    st.session_state['review_autosaved'] = True
                    xc_success_box(f'✅ 已保存到 review_notes_{note_date_s}.md')
                except Exception as e:
                    st.session_state['review_autosaved'] = False
                    xc_handle_error("保存失败", e, hint="请稍后重试，或检查网络与数据源连接")
        with c_clear:
            _ck = 'review_clear_confirm'
            if st.session_state.get(_ck):
                if st.button('确认清空', width="stretch", key='review_clear_cfm', type='primary'):
                    st.session_state['review_note'] = ''
                    st.session_state['review_autosaved'] = False
                    st.session_state.pop(_ck, None)
                if st.button('取消', width="stretch", key='review_clear_cancel'):
                    st.session_state.pop(_ck, None)
            elif st.button('🗑️ 清空', width="stretch", key='review_clear'):
                st.session_state[_ck] = True
        _note_now = st.session_state.get('review_note', '')
        if _note_now.strip():
            st.download_button('⬇️ 导出笔记 (.md)', data=_note_now.encode('utf-8'), file_name=f'复盘笔记_{note_date_s}.md', mime='text/markdown', key='review_download', help='将当前复盘内容导出为 Markdown 文件。')
        if st.session_state.get('review_autosaved'):
            st.caption(f'✅ 内容已自动保存到本地（review_notes_{note_date_s}.md），切换日期或刷新不丢失')
        else:
            st.caption('💡 内容会随编辑自动保存到本地；也可点「💾 保存复盘」手动确认')

    # ── 方法学与来源注脚（B 类页五段式 pilot：收尾一段）──
    st.markdown('---')
    st.caption('口径与来源：板块行情=东方财富（页面加载时点快照，收盘后更新）；自选股快照/市盈率/资产负债率=后端 API + 基本面接口并行拉取；'
               '新闻=资讯源自动聚合（每源每日更新，取不到如实提示）；事件驱动看多榜=P1 EV 离线信号；复盘笔记=本地 data/ 按日期持久化。'
               '本页为开盘前速览，非实时行情，非投资建议。')

    def _render_preview():
        if not st.session_state.get('review_queried'):
            return
        st.markdown('---')
        st.markdown(f"#### 📄 复盘内容预览（{st.session_state['review_queried']}）")
        _content = st.session_state.get('review_note', '')
        _img_re = _re.compile('!\\[.*?\\]\\((review_images/[^)]+)\\)')
        for _m in _img_re.finditer(_content):
            _ip = os.path.join(NOTES_DIR, _m.group(1))
            if os.path.exists(_ip):
                st.image(_ip, width=420)
        if _content.strip():
            # ui_audit_exempt: unsafe-allow_html 用户本人在本页编辑器录入的复盘笔记（markdown→HTML 渲染的标准行为），仅本机可见
            st.markdown(_content, unsafe_allow_html=True)
        else:
            xc_info_banner('该日暂无复盘内容。可在上方文本框记录今日盘面、操作与明日计划，编辑即自动保存到本地；也可点「🔍 查询」切换其它日期查看历史复盘。')
    note_date_s = _render_toolbar()
    _render_editor(note_date_s)
    _render_preview()
fragment_review_notes()