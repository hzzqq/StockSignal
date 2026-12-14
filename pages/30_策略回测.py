"""
页面4：策略回测
支持四种策略：趋势动量多因子（推荐）、双趋势共振 GMMA+一目（强势股）、均线交叉、事件驱动

模块独立化（@st.fragment）：
  - fragment_manual_backtest：手动回测（选股 + 参数 + 运行 + 结果）
  - fragment_daily_picker：每日选股回测（重计算，1~5 分钟）
  两个模块各自独立 rerun：点「开始选股回测」只重跑每日选股 fragment，
  不会重渲染/重算上方的手动回测；反之亦然。符合「一个模块运行不影响同页其他模块」。
"""

import streamlit as st  # noqa: I001
import logging
from datetime import datetime, timedelta

from modules.page_utils import render_standard_page
from modules.ui_kit import stat_tile, xc_error_box, xc_handle_error, xc_info_banner, xc_success_box, xc_warn_box, xc_content_card, xc_kpi_grid
render_standard_page(title="策略回测", icon="⚙️", layout="wide")

from modules.backtest import Backtester  # noqa: I001
from modules.trading_costs import COMMISSION_MIN, COMMISSION_RATE, SLIPPAGE_RATE, STAMP_TAX_RATE
# Visualizer + 其常量全部延迟导入（节省 ~0.95s plotly+matplotlib 链）
# SF_* / UP_COLOR / DOWN_COLOR / _is_dark 均在函数内按需导入
from modules.search_ui import stock_search_input
from modules.page_utils import get_fetcher
from modules.page_guard import safe_fragment
from modules.page_widgets import _empty_info
# P0 可插拔：策略列表从注册表动态读取（新增策略无需改页面）
from modules.strategies import list_strategies

logger = logging.getLogger(__name__)

bt = Backtester()

# ------------------------------------------------------------------
# 强势上涨股样本（用于快捷预设 & 批量回测对比）
# 选取 A 股中长期具备强趋势特征的知名标的作为示例样本；
# 真实强弱随行情变化，回测结果仅作策略覆盖度验证，不构成投资建议。
# ------------------------------------------------------------------
STRONG_BULL_PRESETS = [
    ("600519", "贵州茅台"),
    ("300750", "宁德时代"),
    ("002594", "比亚迪"),
    ("601012", "隆基绿能"),
    ("600036", "招商银行"),
    ("000858", "五粮液"),
    ("601318", "中国平安"),
    ("600900", "长江电力"),
]


# ------------------------------------------------------------------
# 策略说明
# ------------------------------------------------------------------
with st.expander("📖 策略方法论说明", expanded=False):
    st.markdown("""
#### 趋势动量多因子策略 V5（推荐）

综合了以下**市场成熟量化方法**：

| 方法来源 | 核心思想 | 在本策略中的应用 |
|---------|---------|-----------------|
| **Larry Connors RSI(2)** | 短期超跌后均值回归概率高 | RSI(2) 极低时给予动量加分 |
| **经典趋势跟踪** | 顺势而为，不逆势交易 | 以 MA20 为核心趋势基准，MA60 作为加分项，兼容短区间数据 |
| **布林带均值回归** | 价格偏离均值后会回归 | 从布林带下轨反弹时给予波动率加分 |
| **ATR 波动率过滤** | 过滤异常波动，避免假突破 | ATR/Close 越低得分越高，强势股波动大也保底给分 |

**因子池（共 100 分）**：
- 趋势因子（最高 50）：close > MA20 为基础，MA20 向上、MA20>MA60、close>MA60 额外加分
- 动量因子（最高 30）：RSI14 健康区间 40-70 得高分；RSI2 低位仅作加分
- 波动/风险因子（最高 15）：ATR 比率、布林带下轨反弹
- 量能因子（最高 15）：成交量/MA20 比值

**买入条件**：综合评分 ≥ 55，收盘价在 MA20 上方，且 RSI14 未进入极端超买（≤98，允许强势股主升浪续涨；V5 将上限由 85 放宽至 98，覆盖长电科技式强势上涨股）。

**离场条件**（满足其一）：
- close < MA20 且 MA20 拐头向下：趋势走坏，止损离场（V5 增加拐头判定，避免单日毛刺误杀）
- RSI14 从 92 以上回落至 90 以下：超买回落，获利了结（V5 阈值由 80/75 上移至 92/90，让利润奔跑）

**交易成本**：买入佣金 + 滑点；卖出佣金 + 印花税 + 滑点（默认按现行费率：佣金 0.025%（万 2.5）、滑点 0.1% 双边、印花税 0.05% 仅卖出，取自 `modules/trading_costs.py`；手续费率可在下方参数中调整，论文口径的千一保守值把滑杆调到 0.1% 即可复现）。

**风险管理**（可在下方参数中调整）：
- 止盈 3%：小利润目标，提高胜率
- 止损 5%：截断亏损
- 最大持仓 15 个交易日：避免资金被长期占用

> **适用场景**：本策略不再只买"超跌反弹"，而是**趋势确认后买入、趋势走坏时卖出**。
> 对深科技、长电科技这类强势趋势股也能产生信号。若希望单笔收益更大，可将止盈放大至 8-10%。

---

#### 双趋势共振策略（GMMA + 一目均衡 + ADX）

移植自「双趋势共振量化选股系统」：**两套独立趋势系统同时看多才入场，任一走坏即离场**。

| 系统 | 作用 | 判定 |
|-----|------|------|
| **GMMA 顾比均线** | 主趋势结构 | 短期组(EMA3-15)均值 > 长期组(EMA30-60)均值，且 EMA15 > EMA30 |
| **一目均衡表** | 第二重确认 + 防线 | 价格站上云层（短区间云未形成时退化为转换线>基准线） |
| **ADX 趋势过滤** | 拒绝震荡市 | ADX ≥ 20 才允许入场，过滤假突破 |

**入场**：GMMA 多头 + 一目看多 + ADX≥20 三者共振。
**离场**：GMMA 转空（EMA15 < EMA30）或收盘跌破基准线 kijun。

> **与多因子策略的互补**：本策略**完全不看 RSI**，纯趋势跟踪——长电科技这类
> 「长期 RSI>85 的强势上涨股」只要均线多头结构不破坏就一路持有，从机制上根治
> 强势股被超买指标排除的问题。**建议**：止盈放大到 10% 以上或改用移动止损（5-8%），
> 让趋势利润奔跑；小止盈会过早截断本策略的优势。
""")


# ==================================================================
# 模块一：手动回测（独立于每日选股回测）
# ==================================================================
@safe_fragment("手动回测")
def fragment_manual_backtest():
    """手动回测面板（延迟导入 Visualizer 及其常量）。"""
    import pandas as pd  # noqa: I001
    import plotly.graph_objects as go
    from modules.visualizer import Visualizer  # lazy
    from modules.colors import UP_COLOR, DOWN_COLOR  # lazy (lightweight)
    from modules.ui_theme import _theme_is_dark as _is_dark  # lazy (lightweight)
    xc_content_card("回测参数", "")

    # ── 强势上涨股快捷预设（T-229 收进折叠区，主区留给回测参数）──
    with st.expander("⚡ 强势上涨股快捷预设（一键填入标的）", expanded=False):
        st.caption("点击一键填入股票搜索，验证多因子策略对强趋势股的覆盖。")
        preset_cols = st.columns(len(STRONG_BULL_PRESETS))
        for i, (code, name) in enumerate(STRONG_BULL_PRESETS):
            if preset_cols[i].button(name, key=f"preset_{code}", help=f"代码 {code} · 一键填入"):
                st.session_state["bt_ticker_confirmed"] = code
                st.session_state["bt_ticker_query"] = code

    with st.form("backtest_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            bt_ticker = stock_search_input(
                label="股票搜索",
                key="bt_ticker",
                default="601088",
                placeholder="输入代码或名称搜索，如：601088 / 中国神华 / 煤炭",
            )
            bt_fetcher = get_fetcher()
            bt_label = bt_fetcher.get_name_only(bt_ticker) or bt_fetcher.get_stock_name(bt_ticker)
        with col2:
            _strategies = list_strategies()
            _strategy_options = [s["name"] for s in _strategies]
            _strategy_labels = {s["name"]: s["display_name"] for s in _strategies}
            strategy = st.selectbox(
                "策略",
                options=_strategy_options,
                format_func=lambda x: _strategy_labels.get(x, x),
                help="策略列表由后端策略注册表动态加载（modules/strategies/）。"
                     "多因子：趋势为核心、动量不惩罚高 RSI；双趋势共振：GMMA+一目均衡纯趋势跟踪，"
                     "不看 RSI，专攻长电科技类长期超买的强势上涨股，建议搭配移动止损、放大止盈"
            )
        with col3:
            initial_capital = st.number_input("初始资金", value=100000, step=10000,
                                              help="回测起始投入资金，用于计算收益率、仓位与回撤。")

        col_d1, col_d2 = st.columns(2)
        with col_d1:
            bt_start = st.date_input("起始日期", value=datetime.now() - timedelta(days=365),
                                    help="回测区间起点，默认近 1 年。")
        with col_d2:
            bt_end = st.date_input("截止日期", value=datetime.now(),
                                  help="回测区间终点，默认今天。")

        keywords_input = ""
        if strategy == "event_driven":
            keywords_input = st.text_input(
                "事件关键词（逗号分隔）",
                value="煤炭,保供,电厂库存",
                key="bt_keywords"
            )

        with st.expander("⚙️ 风险管理参数", expanded=strategy == "multi_factor"):
            st.caption("默认参数已针对 A 股趋势行情优化：小止盈（3%）提高胜率，小止损（5%）截断亏损。")
            col_r1, col_r2 = st.columns(2)
            with col_r1:
                stop_loss_pct = st.slider("止损比例(%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5,
                                           help="价格跌至买入价以下此比例时止损卖出") / 100
                take_profit_pct = st.slider("止盈比例(%)", min_value=0.0, max_value=30.0, value=3.0, step=0.5,
                                             help="价格涨至买入价以上此比例时止盈卖出。设小值提高胜率") / 100
            with col_r2:
                trailing_stop_pct = st.slider("移动止损回撤(%)", min_value=0.0, max_value=20.0, value=0.0, step=0.5,
                                               help="从持仓最高价回撤此比例时卖出。0=关闭") / 100
                max_holding = st.slider("最大持仓周期(交易日)", min_value=5, max_value=120, value=15, step=5)
            min_holding = st.slider("最小持仓周期(交易日)", min_value=0, max_value=20, value=2, step=1,
                                     help="买入后至少持有这么多天再考虑卖出，避免频繁进出")

        col_c1, col_c2 = st.columns(2)
        with col_c1:
            # 默认值跟单源（trading_costs 的万 2.5），不再写死 0.1%——写死会让页面口径
            # 与成本单源分叉（T-1322）。help 如实披露「未计最低佣金/过户费」的回测局限。
            commission = st.slider(
                "手续费率(%)", min_value=0.0, max_value=0.5,
                value=round(COMMISSION_RATE * 100, 3), step=0.005,
                help=(f"默认按现行费率万 2.5（{COMMISSION_RATE * 100:.3f}%）；"
                      f"券商另有单笔最低 {COMMISSION_MIN:.0f} 元佣金与过户费，"
                      "本页按成交比例近似，未计这两项"),
            ) / 100
        with col_c2:
            show_benchmark = st.checkbox("显示基准（买入持有）", value=True)

        submitted = st.form_submit_button("开始回测")

    if submitted:
        if not bt_ticker or not str(bt_ticker).strip():
            xc_warn_box("请先在「股票搜索」中选择一只股票，再点击「开始回测」。")
            return
        keywords = [k.strip() for k in keywords_input.split(",") if k.strip()] if keywords_input else []

        with st.spinner("正在回测，请稍候..."):
            try:
                result = bt.run(
                    ticker=bt_ticker,
                    start=bt_start.strftime("%Y-%m-%d"),
                    end=bt_end.strftime("%Y-%m-%d"),
                    strategy=strategy,
                    keywords=keywords,
                    initial_capital=initial_capital,
                    commission=commission,
                    # 三档成本全部显式传：默认值虽已单源，但这里显式写死本次实际生效值，
                    # 记录与行为才不会因为将来改默认值而漂移（T-1322）。
                    slippage_pct=SLIPPAGE_RATE,
                    stamp_tax_pct=STAMP_TAX_RATE,
                    stop_loss_pct=stop_loss_pct,
                    take_profit_pct=take_profit_pct,
                    trailing_stop_pct=trailing_stop_pct,
                    max_holding=max_holding,
                    min_holding=min_holding,
                )

                # 摘要
                xc_content_card("回测结果", "")

                s = result.summary()
                # G12：记录本次回测（run ID 持久化 → 刷新/切页/重启可回溯；失败静默不影响主流程）
                try:
                    from modules.backtest_runs import record_run
                    record_run(
                        params={"ticker": bt_ticker, "start": bt_start.strftime("%Y-%m-%d"),
                                "end": bt_end.strftime("%Y-%m-%d"), "strategy": strategy,
                                "initial_capital": initial_capital,
                                # 成本口径一并落盘：费率调整后，历史记录仍能解释
                                # 「同样的标的/区间/策略，为什么收益不一样」（T-1322）。
                                "commission": commission,
                                "slippage_pct": SLIPPAGE_RATE,
                                "stamp_tax_pct": STAMP_TAX_RATE},
                        status="success",
                        summary=s,
                    )
                except Exception as e:  # noqa: BLE001
                    # 回测记录写入是旁路遥测，失败不阻塞结果展示；留痕避免运行历史静默缺失。
                    logger.warning("[30_策略回测.py] 回测记录写入失败，结果仍正常展示：%s", e)
                # 加法式健壮性：summary() 字典字段若因上游 schema 漂移缺失（如 'win_rate_pct'），
                # 直接 s['win_rate_pct'] 会抛 KeyError 让整个回测结果 fragment 崩溃。
                # 统一用 .get 兜底为 0/None，保证指标卡始终可渲染。
                _wr = s.get('win_rate_pct') or 0
                _tr = s.get('total_return_pct') or 0
                _md = s.get('max_drawdown_pct') or 0
                _sh = s.get('sharpe_ratio')
                # 加法式健壮性：夏普比率可能因无波动/除零返回 inf 或 NaN，
                # 直接格式化会显示 "inf"/"nan"，统一降级为 "—"。
                _sh_disp = (f"{_sh:.2f}" if isinstance(_sh, (int, float)) and _sh == _sh
                            and _sh not in (float('inf'), float('-inf')) else "—")
                # A 股红涨绿跌：收益类主数值按正负着色（tone），胜率/夏普等无方向指标不着色
                win_color = "🟢" if _wr >= 60 else ("🟡" if _wr >= 40 else "🔴")
                _tr_dir = 'up' if _tr > 0 else ('down' if _tr < 0 else 'flat')
                xc_kpi_grid([
                    {'label': f"{win_color} 胜率", 'value': f"{_wr:.1f}%"},
                    {'label': '累计收益', 'value': f"{_tr:+.2f}%", 'tone': _tr_dir},
                    {'label': '最大回撤', 'value': f"{_md:.2f}%"},
                    {'label': '夏普比率', 'value': _sh_disp},
                ])

                _tc = s.get('trade_count') or 0
                _pf = s.get('profit_factor')
                # 加法式健壮性：无亏损交易时盈亏比为 inf，统一降级为 "—"。
                _pf_disp = (f"{_pf:.2f}" if isinstance(_pf, (int, float)) and _pf == _pf
                            and _pf not in (float('inf'), float('-inf')) else "—")
                _atr = s.get('avg_trade_return_pct') or 0
                _fv = s.get('final_value')
                _atr_dir = 'up' if _atr > 0 else ('down' if _atr < 0 else 'flat')
                xc_kpi_grid([
                    {'label': '交易次数', 'value': f"{_tc}"},
                    {'label': '盈亏比', 'value': _pf_disp},
                    {'label': '平均单笔', 'value': f"{_atr:+.2f}%", 'tone': _atr_dir},
                    {'label': '最终资产', 'value': f"¥{_fv:,.2f}" if _fv is not None else "¥—"},
                ])

                st.code(result.summary_text().replace(f"[{bt_ticker}]", f"[{bt_label}]"), language="text")

                # 收益曲线
                xc_content_card("收益曲线", "")

                benchmark = None
                if show_benchmark and not result.df.empty:
                    # 加法式健壮性：首根收盘价可能为 0（退市/异常数据）或 NaN，
                    # 直接相除会得到 inf/nan 污染整条基准曲线。先 coerce 再判非零。
                    try:
                        first_close = pd.to_numeric(result.df.iloc[0]["close"], errors="coerce")
                        if pd.notna(first_close) and first_close != 0:
                            benchmark = (result.df["close"] / first_close - 1) * 100
                    except Exception:
                        benchmark = None

                fig = Visualizer.backtest_curve(result.df, benchmark=benchmark,
                                                title=f"{bt_label} 策略收益曲线")
                st.plotly_chart(fig, width="stretch", config={"displaylogo": False, "responsive": True})

                # 回撤曲线
                xc_content_card("回撤曲线", "")
                fig_dd = Visualizer.drawdown_curve(result.df)
                st.plotly_chart(fig_dd, width="stretch", config={"displaylogo": False, "responsive": True})

                # 交易明细
                xc_content_card("交易明细", "")
                if result.trades:
                    trades_df = pd.DataFrame(result.trades)
                    trades_df["收益率"] = trades_df["profit_pct"].map(lambda x: f"{x:+.2f}%")
                    trades_df["持仓天数"] = trades_df["bars_held"]
                    display_df = trades_df[["entry_date", "exit_date", "entry_price", "exit_price", "收益率", "exit_reason", "持仓天数"]]
                    display_df.columns = ["买入日期", "卖出日期", "买入价", "卖出价", "收益率", "退出原因", "持仓天数"]
                    st.dataframe(display_df, width="stretch", height=400)

                    # 交易统计
                    wins = [t for t in result.trades if t["profit_pct"] > 0]
                    losses = [t for t in result.trades if t["profit_pct"] <= 0]
                    xc_content_card("交易统计", "")
                    avg_win = sum(t["profit_pct"] for t in wins) / len(wins) if wins else 0
                    avg_loss = sum(t["profit_pct"] for t in losses) / len(losses) if losses else 0
                    max_win = max(t["profit_pct"] for t in result.trades) if result.trades else 0
                    max_loss = min(t["profit_pct"] for t in result.trades) if result.trades else 0
                    # A 股红涨绿跌：盈利=红(up)、亏损=绿(down)；无盈亏时 0 不着色
                    xc_kpi_grid([
                        {'label': '平均盈利', 'value': f"+{avg_win:.2f}%",
                         'tone': 'up' if avg_win > 0 else 'flat'},
                        {'label': '平均亏损', 'value': f"{avg_loss:.2f}%",
                         'tone': 'down' if avg_loss < 0 else 'flat'},
                        {'label': '最大盈利', 'value': f"+{max_win:.2f}%",
                         'tone': 'up' if max_win > 0 else 'flat'},
                        {'label': '最大亏损', 'value': f"{max_loss:.2f}%",
                         'tone': 'down' if max_loss < 0 else 'flat'},
                    ])
                else:
                    xc_info_banner("本区间没有产生完整交易。可能原因：该股票在此期间不满足强上升趋势条件，未产生买入信号。")

                # ── 逐笔交易收益分布（T-229 收进折叠区）──
                with st.expander("📈 逐笔交易收益分布", expanded=False):
                    # ── 逐笔交易收益分布 ──
                    xc_content_card("逐笔交易收益分布", "")
                    if result.trades:
                        _profits = [t.get("profit_pct", 0) for t in result.trades]
                        fig_tr = go.Figure(go.Bar(
                            x=[f"#{i+1}" for i in range(len(_profits))],
                            y=_profits,
                            marker_color=[UP_COLOR if p > 0 else DOWN_COLOR for p in _profits],
                            hovertemplate="交易%{x}<br>收益率：%{y:.2f}%<extra></extra>",
                        ))
                        fig_tr.update_layout(
                            title="每笔交易收益率（红盈绿亏）",
                            xaxis_title="交易序号", yaxis_title="收益率%",
                            height=320,
                            template="plotly_white" if not _is_dark() else "plotly_dark",
                            margin=dict(l=50, r=20, t=40, b=30),
                        )
                        st.plotly_chart(fig_tr, width="stretch", config={"displaylogo": False, "responsive": True})
                    else:
                        xc_info_banner("本区间没有产生完整交易。可能原因：该股票在此期间不满足强上升趋势条件，未产生买入信号。")

                # ── 参数敏感性分析 ──
                xc_content_card("🎯 参数敏感性分析", "")
                st.caption("固定其余参数，扫描单一参数的不同取值，观察累计收益 / 胜率 / 最大回撤的变化，寻找参数拐点。")
                sens_choice = st.selectbox(
                    "选择扫描参数",
                    options=["stop_loss_pct", "take_profit_pct", "max_holding"],
                    format_func=lambda x: {
                        "stop_loss_pct": "止损比例(%)",
                        "take_profit_pct": "止盈比例(%)",
                        "max_holding": "最大持仓周期(交易日)",
                    }.get(x, x),
                    key="sens_param",
                )
                if st.button("🚀 运行敏感性扫描", key="sens_run"):
                    base = dict(
                        ticker=bt_ticker,
                        start=bt_start.strftime("%Y-%m-%d"),
                        end=bt_end.strftime("%Y-%m-%d"),
                        strategy=strategy,
                        keywords=keywords,
                        initial_capital=initial_capital,
                        commission=commission,
                        stop_loss_pct=stop_loss_pct,
                        take_profit_pct=take_profit_pct,
                        trailing_stop_pct=trailing_stop_pct,
                        max_holding=max_holding,
                        min_holding=min_holding,
                    )
                    if sens_choice == "stop_loss_pct":
                        grid = [0.03, 0.05, 0.07, 0.10, 0.15]
                        labels = [f"{g*100:.0f}%" for g in grid]
                    elif sens_choice == "take_profit_pct":
                        grid = [0.03, 0.05, 0.08, 0.12, 0.20]
                        labels = [f"{g*100:.0f}%" for g in grid]
                    else:
                        grid = [5, 10, 15, 20, 30]
                        labels = [str(g) for g in grid]
                    xs, ys_ret, ys_win, ys_dd = [], [], [], []
                    with st.spinner("正在扫描参数组合，请稍候…"):
                        # 加法式性能优化：原实现 5 次完整回测串行（每次约拉 180 天日线 + 计算），
                        # 单参数扫描要数十秒。改用线程池并行；子线程内仅调用 bt.run（只读 config，
                        # 无共享可变状态、无任何 st 调用），按 grid 下标回填结果以严格保持标签顺序。
                        from concurrent.futures import ThreadPoolExecutor, as_completed

                        def _run_grid(g):
                            try:
                                params = dict(base)
                                params[sens_choice] = g
                                r2 = bt.run(**params)
                                s2 = r2.summary()
                                return (s2["total_return_pct"], s2["win_rate_pct"], s2["max_drawdown_pct"])
                            except Exception:
                                return (None, None, None)

                        _res = {}
                        with ThreadPoolExecutor(max_workers=min(4, len(grid))) as _ex:
                            _futs = {_ex.submit(_run_grid, g): g for g in grid}
                            for _fut in as_completed(_futs):
                                _res[_futs[_fut]] = _fut.result()
                        for _i, g in enumerate(grid):
                            xs.append(labels[_i])
                            _r, _w, _d = _res.get(g, (None, None, None))
                            ys_ret.append(_r)
                            ys_win.append(_w)
                            ys_dd.append(_d)
                    fig_sens = go.Figure()
                    fig_sens.add_trace(go.Scatter(x=xs, y=ys_ret, mode="lines+markers",
                                                  name="累计收益%", line=dict(color=UP_COLOR, width=2)))
                    fig_sens.add_trace(go.Scatter(x=xs, y=ys_win, mode="lines+markers",
                                                  name="胜率%", line=dict(color="#2b8aef", width=2)))
                    fig_sens.add_trace(go.Scatter(x=xs, y=ys_dd, mode="lines+markers",
                                                  name="最大回撤%", line=dict(color=DOWN_COLOR, width=2)))
                    fig_sens.update_layout(
                        title=f"参数敏感性：{sens_choice}",
                        xaxis_title="参数取值", yaxis_title="指标%",
                        height=360,
                        template="plotly_white" if not _is_dark() else "plotly_dark",
                        margin=dict(l=50, r=20, t=50, b=70),
                        legend=dict(orientation="h", yanchor="top", y=-0.25, x=0.5, xanchor="center"),
                    )
                    st.plotly_chart(fig_sens, width="stretch", config={"displaylogo": False, "responsive": True})
                    st.caption("提示：曲线走平或反转处通常表示参数拐点，可据此微调风险管理参数。")

            except Exception as e:
                xc_handle_error("回测失败", e, hint="请稍后重试，或检查网络与数据源连接")
                st.exception(e)


# ==================================================================
# 模块二：每日选股回测（重计算，独立 fragment）
# ==================================================================
@safe_fragment("每日选股回测")
def fragment_daily_picker():
    # SF_* 暗色主题常量（原定义在 visualizer.py，在此本地定义避免拖入 plotly）
    import plotly.graph_objects as go  # noqa: I001
    from modules.colors import UP_COLOR  # lazy
    from modules.ui_theme import _theme_is_dark as _is_dark  # lazy
    global SF_TXT, SF_TXT2, SF_GRID, SF_BORDER  # noqa: F821
    SF_TXT = "#e2e8f0"; SF_TXT2 = "#94a3b8"; SF_GRID = "#23233c"; SF_BORDER = "#2d2d44"  # noqa: E702
    xc_content_card("📊 每日选股回测", "")
    st.caption("从 A 股股票池中每日筛选评分最高的股票，模拟短线持有收益。"
               "「今日推荐」= 基于昨日收盘数据选股、今日买入；"
               "「明日推荐」= 基于今日收盘数据选股、明日买入。")

    with st.expander("👶 第一次用？点这里看「每日选股回测」怎么玩（小白必读）", expanded=False):
        st.markdown(r"""
        **一句话理解**：回测 = 拿「过去的行情」模拟「如果你当时按规则买入，能赚多少」，
        用来检验选股策略管不管用。**它只看历史，不代表未来一定赚钱。**

        **三步上手**：
        1. 先填好下面几个参数（股票池大小、每日选股数、持有天数、并行线程数）和日期区间（默认最近 30 天）。
        2. 点 **🚀 开始选股回测**，程序会从 A 股随机抽一批股票打分、模拟买入卖出，通常需要 **1~5 分钟**，请耐心等待。
        3. 跑完后看上方指标卡 + 「今日推荐 / 明日推荐」清单。

        **参数怎么填？**
        - **股票池大小**：从全市场随机抽多少只来打分。默认 100 只足够看趋势；想更稳可设 300~500（但更慢）。
        - **每日选股数**：每天精选前 N 只。数字小更聚焦，大则更分散。
        - **持有天数**：买入后拿几天再算收益。1 天 = 隔日卖（超短线）；3~5 天 = 小波段。
        - **并行线程数**：电脑同时拉数据的「手」的数量，默认 4；如果卡顿就把调小。

        **结果怎么看？**
        - 🟢 **个股胜率 / 上涨日占比** ≥ 55~60% 算不错；🔴 低于 45% 说明这段行情里策略偏弱。
        - **累计收益** 为正（🟢）代表模拟盈利，为负（🔴）代表模拟亏损。
        - **今日推荐** = 用昨天数据选的，今天可买；**明日推荐** = 用今天数据选的，明天可买。

        ⚠️ **风险提示**：回测收益是历史模拟，存在未来函数偏差、参数过拟合等局限；模拟已计入交易成本（买入佣金+滑点，卖出佣金+印花税+滑点；默认佣金 0.025%、滑点 0.1% 双边、印花税 0.05% 仅卖出，未计单笔最低佣金与过户费），但无法还原真实盘口的流动性冲击，**仅供参考，不构成任何投资建议**。实盘请务必结合自身风险承受能力。
        """)

    with st.expander("📖 选股评分说明", expanded=False):
        st.markdown("""
#### 评分维度（满分 100）

| 维度 | 满分 | 条件 |
|------|------|------|
| **趋势分** | 40 | close > MA20 > MA60 且均线向上（强趋势）；否则 close > MA20 得 20 分 |
| **超跌分** | 35 | RSI(2) < 5 得 35；< 10 得 30；< 15 得 20；< 25 得 10 |
| **健康分** | 15 | RSI(14) 在 35-55 健康区间得 15；30-35 回踩得 10 |
| **量能分** | 10 | 成交量 > 20日均量×1.2 得 10；> 均量 得 5 |

**过滤条件**：价格须在 MA20 上方，RSI(14) 不超过 65（避免超买）。
""")

    col_p1, col_p2, col_p3, col_p4 = st.columns(4)
    with col_p1:
        pool_size = st.number_input("股票池大小", min_value=50, max_value=1000, value=100, step=50,
                                    help="从 A 股随机抽取的股票池规模，越大越准确但越慢")
    with col_p2:
        top_k = st.number_input("每日选股数", min_value=1, max_value=20, value=5, step=1,
                                help="每个交易日入选并持有的股票数量。")
    with col_p3:
        hold_days = st.number_input("持有天数", min_value=1, max_value=10, value=1, step=1,
                                   help="入选股票持有的交易日天数，到期次日换仓。")
    with col_p4:
        picker_workers = st.number_input("并行线程数", min_value=2, max_value=16, value=4, step=1,
                                         help="同时获取股票数据的线程数")

    # P1：选股策略（多因子 / 双趋势共振）
    picker_strategy = st.selectbox(
        "选股策略",
        options=["multi_factor", "dual_trend"],
        format_func=lambda x: {
            "multi_factor": "趋势动量多因子（超跌反弹，推荐）",
            "dual_trend": "双趋势共振（纯趋势，专攻强势上涨股）",
        }.get(x, x),
        help="双趋势共振不看 RSI 低位，只判趋势结构强度（MA 多头排列+ADX 强趋势+突破），"
             "适合长电科技这类长期强势上涨、RSI 长期偏高的股票",
    )

    col_pd1, col_pd2 = st.columns(2)
    with col_pd1:
        picker_start = st.date_input("选股起始日期", value=datetime.now() - timedelta(days=30), key="picker_start")
    with col_pd2:
        picker_end = st.date_input("选股截止日期", value=datetime.now(), key="picker_end")

    picker_btn = st.button("🚀 开始选股回测", type="primary")

    if picker_btn:
        with st.spinner(f"正在从 A 股股票池中获取 {pool_size} 只股票数据并评分，预计需要 1-5 分钟…"):
            try:
                picker_result = bt.daily_picker_backtest(
                    start=picker_start.strftime("%Y-%m-%d"),
                    end=picker_end.strftime("%Y-%m-%d"),
                    stock_pool_size=pool_size,
                    top_k=top_k,
                    hold_days=hold_days,
                    max_workers=picker_workers,
                    strategy=picker_strategy,
                )
                st.session_state["picker_result"] = picker_result
                st.session_state["picker_error"] = None
            except Exception as e:
                st.session_state["picker_result"] = None
                st.session_state["picker_error"] = str(e)

    # 从 session_state 恢复结果
    picker_result = st.session_state.get("picker_result")
    picker_error = st.session_state.get("picker_error")

    if picker_error:
        xc_error_box(f"选股回测失败: {picker_error}")
    elif picker_result is not None:
        s = picker_result.summary()

        if s["total_days"] == 0:
            xc_warn_box("选股回测未产生有效数据，请尝试扩大日期范围或增加股票池大小。")
        else:
            # ---- 汇总指标 ----
            st.markdown("---")
            # A 股红涨绿跌：正收益=红、负收益=绿（原注释约定，与下方个股卡片一致）
            win_color = "🟢" if s["win_pick_pct"] >= 60 else ("🟡" if s["win_pick_pct"] >= 40 else "🔴")
            day_color = "🟢" if s["win_day_pct"] >= 55 else ("🟡" if s["win_day_pct"] >= 45 else "🔴")
            ret_color = "🔴" if s["total_return_pct"] >= 0 else "🟢"
            xc_kpi_grid([
                {'label': f"{win_color} 个股胜率", 'value': f"{s['win_pick_pct']:.1f}%"},
                {'label': f"{day_color} 上涨日占比", 'value': f"{s['win_day_pct']:.1f}%"},
                {'label': f"{ret_color} 累计收益", 'value': f"{s['total_return_pct']:+.2f}%",
                 'tone': 'up' if s["total_return_pct"] > 0 else ('down' if s["total_return_pct"] < 0 else 'flat')},
                {'label': '日均收益', 'value': f"{s['avg_daily_return_pct']:+.2f}%",
                 'tone': 'up' if s["avg_daily_return_pct"] > 0 else ('down' if s["avg_daily_return_pct"] < 0 else 'flat')},
            ])
            xc_kpi_grid([
                {'label': '回测天数', 'value': f"{s['total_days']:,}"},
                {'label': '总选股数', 'value': f"{s['total_picks']:,}"},
            ])

            # ---- 今日推荐（prev_picks：昨日选股 → 今日买入）----
            xc_content_card("📌 今日推荐买入", "")
            today_picks = picker_result.prev_picks(n=top_k)
            if today_picks.empty:
                _empty_info("暂无今日推荐数据（可能昨日为非交易日或无股票满足选股条件）。")
            else:
                # 加法式健壮性：prev_picks 上游 schema 漂移可能缺列，直接下标选列会抛 KeyError
                # 导致整个 fragment 崩溃。缺列时降级提示，其余视图仍可展示。
                try:
                    display_today = today_picks[["code", "name", "score", "buy_price", "rsi2", "rsi14", "reasons"]].copy()
                    display_today.columns = ["代码", "名称", "评分", "买入价", "RSI(2)", "RSI(14)", "选股理由"]
                    st.dataframe(display_today, width="stretch", hide_index=True, height=400)
                except KeyError as _ke:
                    xc_warn_box(f"今日推荐数据列结构异常，已跳过表格展示：{_ke}")
                st.caption("💡 以上为基于上一交易日收盘数据选出的股票，可在今日开盘/盘中择机买入。")

            # ---- 明日推荐（latest_picks：今日选股 → 明日买入）----
            xc_content_card("📌 明日推荐买入", "")
            tomorrow_picks = picker_result.latest_picks(n=top_k)
            if tomorrow_picks.empty:
                _empty_info("暂无明日推荐数据。可尝试调大「每日选股数」或延长选股区间后重新运行选股。")
            else:
                try:
                    display_tmr = tomorrow_picks[["code", "name", "score", "buy_price", "rsi2", "rsi14", "reasons"]].copy()
                    display_tmr.columns = ["代码", "名称", "评分", "参考价", "RSI(2)", "RSI(14)", "选股理由"]
                    st.dataframe(display_tmr, width="stretch", hide_index=True, height=400)
                except KeyError as _ke:
                    xc_warn_box(f"明日推荐数据列结构异常，已跳过表格展示：{_ke}")
                st.caption("💡 以上为基于今日收盘数据选出的股票，可在明日开盘/盘中择机买入。")

            # ---- 累计收益曲线 ----
            if not picker_result.returns_df.empty:
                xc_content_card("累计收益曲线", "")
                import plotly.graph_objects as go
                _dark = _is_dark()
                fig = go.Figure()
                rdf = picker_result.returns_df
                fig.add_trace(go.Scatter(
                    x=rdf["date"], y=rdf["cumulative_return_pct"],
                    mode="lines+markers", name="累计收益(%)",
                    line=dict(color=UP_COLOR, width=2),
                    fill="tozeroy", fillcolor="rgba(255,77,79,0.1)",
                ))
                if _dark:
                    fig.update_layout(
                        title={"text": "每日选股组合累计收益", "font": {"color": SF_TXT, "size": 14}},
                        template="starfield_dark",
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(0,0,0,0)",
                        font={"color": SF_TXT2},
                        xaxis_title="日期", yaxis_title="累计收益(%)",
                        height=400, margin=dict(l=40, r=20, t=50, b=40),
                        xaxis=dict(showgrid=True, gridcolor=SF_GRID, linecolor=SF_BORDER,
                                   tickfont={"color": SF_TXT2}),
                        yaxis=dict(showgrid=True, gridcolor=SF_GRID, linecolor=SF_BORDER,
                                   tickfont={"color": SF_TXT2}),
                    )
                else:
                    fig.update_layout(
                        title="每日选股组合累计收益",
                        xaxis_title="日期", yaxis_title="累计收益(%)",
                        height=400, template="plotly_white",
                        margin=dict(l=40, r=20, t=50, b=40),
                    )
                st.plotly_chart(fig, width="stretch", config={"displaylogo": False, "responsive": True})

            # ---- 全部选股记录 ----
            if not picker_result.picks_df.empty:
                xc_content_card("全部选股记录", "")
                all_picks = picker_result.picks_df.copy()
                # 加法式健壮性：picks_df 上游 schema 漂移可能缺列，缺列时降级提示。
                try:
                    all_picks_display = all_picks[["date", "code", "name", "score", "buy_price", "sell_price",
                                                   "hold_return_pct", "rsi2", "rsi14", "reasons"]].copy()
                    all_picks_display.columns = ["选股日期", "代码", "名称", "评分", "买入价", "卖出价",
                                                 "持有收益(%)", "RSI(2)", "RSI(14)", "选股理由"]
                    # 加法式 UX：全部选股记录默认按选股日期倒序，最新一期排在最前
                    all_picks_display = all_picks_display.sort_values("选股日期", ascending=False)
                    st.dataframe(all_picks_display, width="stretch", hide_index=True, height=400)
                except KeyError as _ke:
                    xc_warn_box(f"全部选股记录列结构异常，已跳过表格展示：{_ke}")


# ==================================================================
# 模块三：强势上涨股批量回测 vs 全市场（独立 fragment）
# ==================================================================
@safe_fragment("强势上涨股批量回测")
def fragment_strong_bull():
    """强势上涨股批量回测（延迟导入 Visualizer 常量）。"""
    import pandas as pd  # noqa: I001
    import plotly.graph_objects as go
    from modules.colors import UP_COLOR, DOWN_COLOR  # lazy
    from modules.ui_theme import _theme_is_dark as _is_dark  # lazy
    # SF_* 暗色主题常量（原定义在 visualizer.py，在此本地定义避免拖入 plotly）
    global SF_TXT, SF_TXT2, SF_GRID, SF_BORDER  # noqa: F821
    SF_TXT = "#e2e8f0"; SF_TXT2 = "#94a3b8"; SF_GRID = "#23233c"; SF_BORDER = "#2d2d44"  # noqa: E702
    xc_content_card("🚀 强势上涨股批量回测 vs 全市场", "")
    st.caption("一键对「强势上涨股样本」跑多因子策略，聚合胜率/收益，并对比全市场基准，"
               "验证策略对强趋势股的覆盖度。**历史模拟，不构成投资建议。**")

    s_col1, s_col2 = st.columns(2)
    with s_col1:
        sb_start = st.date_input("样本起始日期", value=datetime.now() - timedelta(days=180), key="sb_start")
    with s_col2:
        sb_end = st.date_input("样本截止日期", value=datetime.now(), key="sb_end")
    sb_capital = st.number_input("初始资金（每只）", value=100000, step=10000, key="sb_capital")

    sb_with_market = st.checkbox(
        "同时计算全市场基准（每日选股回测，约 1–3 分钟）",
        value=False, key="sb_with_market",
        help="勾选后将额外运行一次全市场随机抽样回测作为对照；不勾选则复用本页『每日选股回测』结果（若有）。",
    )

    if st.button("🚀 运行强势上涨股批量回测", type="primary", key="sb_run"):
        from concurrent.futures import ThreadPoolExecutor, as_completed

        def _run_one(code, name):
            try:
                r = bt.run(
                    ticker=code,
                    start=sb_start.strftime("%Y-%m-%d"),
                    end=sb_end.strftime("%Y-%m-%d"),
                    strategy="multi_factor",
                    initial_capital=sb_capital,
                    commission=0.001,
                    stop_loss_pct=0.05,
                    take_profit_pct=0.03,
                    max_holding=15,
                    min_holding=2,
                )
                s = r.summary()
                return {
                    "code": code, "name": name,
                    "win_rate": s["win_rate_pct"],
                    "total_return": s["total_return_pct"],
                    "max_dd": s["max_drawdown_pct"],
                    "trades": s["trade_count"],
                    "sharpe": s["sharpe_ratio"],
                }
            except Exception as e:
                return {"code": code, "name": name, "error": str(e)}

        # 加法式性能优化：原实现为 8 只样本串行回测（每次都拉取 ~180 天日线 + 计算），
        # 串行耗时可达数十秒。改用线程池并行，每个任务自包含 try/except 互不影响，
        # 子线程内无任何 st 调用、无共享可变状态（Backtester 仅读 config），线程安全。
        res_map = {}
        with st.spinner(f"正在对 {len(STRONG_BULL_PRESETS)} 只强势上涨股样本并行回测…"):
            with ThreadPoolExecutor(max_workers=min(8, len(STRONG_BULL_PRESETS))) as _ex:
                _futs = {_ex.submit(_run_one, code, name): code for code, name in STRONG_BULL_PRESETS}
                for _fut in as_completed(_futs):
                    _r = _fut.result()
                    res_map[_r["code"]] = _r
        results = [res_map[code] for code, _ in STRONG_BULL_PRESETS]
        st.session_state["sb_results"] = results
        # 注意：复选框 key="sb_with_market" 已自动把勾选值写入 session_state，
        # 切勿在此处再 st.session_state["sb_with_market"]=sb_with_market 重写同一 key，
        # 否则会触发 StreamlitAPIException（widget key 实例化后不可改）。下方读取走 get()。
        if sb_with_market:
            with st.spinner("正在计算全市场基准（每日选股回测）…"):
                try:
                    mkt = bt.daily_picker_backtest(
                        start=sb_start.strftime("%Y-%m-%d"),
                        end=sb_end.strftime("%Y-%m-%d"),
                        stock_pool_size=120, top_k=5, hold_days=1, max_workers=4,
                    )
                    st.session_state["sb_market_result"] = mkt
                    st.session_state.pop("sb_market_error", None)
                except Exception as e:
                    st.session_state["sb_market_error"] = str(e)

    results = st.session_state.get("sb_results")
    if not results:
        _empty_info("尚未运行批量回测。点击上方「🚀 运行强势上涨股批量回测」开始。")
        return

    ok = [r for r in results if "error" not in r]
    failed = [r for r in results if "error" in r]

    avg_win = sum(r["win_rate"] for r in ok) / len(ok) if ok else 0
    avg_ret = sum(r["total_return"] for r in ok) / len(ok) if ok else 0
    avg_dd = sum(r["max_dd"] for r in ok) / len(ok) if ok else 0
    total_trades = sum(r["trades"] for r in ok) if ok else 0

    # 全市场基准：优先用本次勾选计算的结果，否则复用本页每日选股结果
    market = st.session_state.get("sb_market_result")
    if market is None and not st.session_state.get("sb_with_market", False):
        market = st.session_state.get("picker_result")
    # 防御：market 可能为 None 或意外类型（如旧会话残留的 bool），避免 AttributeError 致整页崩溃
    market_summary = None
    if market is not None and hasattr(market, "summary"):
        try:
            market_summary = market.summary()
        except Exception:
            market_summary = None

    # ---- 对比表 ----
    xc_content_card("📊 强势上涨股 vs 全市场 对比", "")
    cmp_rows = [{
        "样本": "强势上涨股样本(均值)",
        "胜率%": f"{avg_win:.1f}",
        "累计收益%": f"{avg_ret:+.2f}",
        "最大回撤%": f"{avg_dd:.2f}",
        "交易数": f"{total_trades}",
    }]
    if market_summary:
        cmp_rows.append({
            "样本": "全市场基准",
            "胜率%": f"{market_summary['win_pick_pct']:.1f}",
            "累计收益%": f"{market_summary['total_return_pct']:+.2f}",
            "最大回撤%": "—",
            "交易数": f"{market_summary['total_picks']}",
        })
    st.dataframe(pd.DataFrame(cmp_rows), width="stretch", hide_index=True, height=400)
    if market is None and st.session_state.get("sb_with_market", False) and "sb_market_error" in st.session_state:
        xc_error_box(f"全市场基准计算失败: {st.session_state['sb_market_error']}")
    elif market is None:
        st.caption("💡 暂无全市场基准。可勾选上方复选框运行，或先在下方『每日选股回测』运行一次后回来查看。")

    # ---- 个股累计收益对比柱状图 ----
    if ok:
        xc_content_card("📈 个股累计收益对比", "")
        fig = go.Figure()
        names = [r["name"] for r in ok]
        rets = [r["total_return"] for r in ok]
        fig.add_trace(go.Bar(
            x=names, y=rets,
            marker_color=[UP_COLOR if v > 0 else DOWN_COLOR for v in rets],
            hovertemplate="%{x}<br>累计收益：%{y:+.2f}%<extra></extra>",
        ))
        if market_summary:
            fig.add_hline(y=market_summary["total_return_pct"],
                          line_dash="dash", line_color="#2b8aef",
                          annotation_text=f"全市场基准 {market_summary['total_return_pct']:+.2f}%",
                          annotation_position="top right")
        fig.update_layout(
            title="强势上涨股样本累计收益（红涨绿跌）",
            xaxis_title="股票", yaxis_title="累计收益%",
            height=380,
            template="plotly_white" if not _is_dark() else "plotly_dark",
            margin=dict(l=50, r=20, t=50, b=80),
        )
        st.plotly_chart(fig, width="stretch", config={"displaylogo": False, "responsive": True})

        # ---- 个股卡片 ----
        xc_content_card("🧾 个股回测明细", "")
        cards = st.columns(min(4, len(ok)))
        for i, r in enumerate(ok):
            with cards[i % len(cards)]:
                ret_color = "🔴" if r["total_return"] >= 0 else "🟢"
                st.markdown(f"**{r['name']}** `{r['code']}`")
                stat_tile(f"{ret_color} 累计收益", f"{r['total_return']:+.2f}%")
                st.caption(f"胜率 {r['win_rate']:.1f}% · 回撤 {r['max_dd']:.2f}% · 交易 {r['trades']}")

    if failed:
        st.markdown("---")
        xc_warn_box("以下样本回测失败（已跳过）：" + "、".join(f"{r['name']}({r['code']})" for r in failed))
        for r in failed:
            st.caption(f"{r['name']} {r['code']}：{r['error']}")


# ==================================================================
# P0 可插拔增强模块：参数扫描 + 多标的批量回测（绩效归因）
# ==================================================================
@safe_fragment("参数扫描")
def fragment_param_scan():
    """对单一标的做参数网格扫描，挑最优止盈/止损/持仓组合。"""
    import pandas as pd
    xc_content_card("🎛️ 参数扫描（最优参数搜索）", "")
    st.caption("在固定标的上网格遍历止盈/止损/最大持仓，按累计收益排序，"
               "帮你跳出「凭感觉设 3% 止盈」的坑。历史模拟，不构成投资建议。")

    with st.form("param_scan_form"):
        ps_ticker = st.text_input("股票代码", value="600519", key="ps_ticker",
                                  help="如 600519 贵州茅台 / 600900 长江电力")
        ps_start = st.date_input("起始日期", value=datetime.now() - timedelta(days=365), key="ps_start")
        ps_end = st.date_input("截止日期", value=datetime.now(), key="ps_end")
        # 策略从注册表动态读
        _ps_strategies = list_strategies()
        ps_strategy = st.selectbox("策略", options=[s["name"] for s in _ps_strategies],
                                   format_func=lambda x: {s["name"]: s["display_name"] for s in _ps_strategies}.get(x, x),
                                   key="ps_strategy")
        st.caption("候选参数（可在代码 param_grid 扩展）：止盈 3/5/8%、止损 5/7%、最大持仓 15/30 日")
        ps_submit = st.form_submit_button("🚀 运行参数扫描")

    if ps_submit:
        if not ps_ticker.strip():
            xc_warn_box("请输入股票代码")
            return
        with st.spinner("正在网格扫描参数，请稍候…"):
            try:
                rows = bt.run_param_scan(
                    ps_ticker.strip(), ps_start.strftime("%Y-%m-%d"), ps_end.strftime("%Y-%m-%d"),
                    strategy=ps_strategy, initial_capital=100000,
                )
                ok = [r for r in rows if "error" not in r]
                if not ok:
                    xc_warn_box("所有参数组合均回测失败，请检查区间或标的。")
                    return
                df_rows = [{
                    "止盈%": f"{r['params'].get('take_profit_pct', 0)*100:.1f}",
                    "止损%": f"{r['params'].get('stop_loss_pct', 0)*100:.1f}",
                    "最大持仓": r['params'].get('max_holding', '-'),
                    "累计收益%": f"{r['total_return']:+.2f}",
                    "年化%": f"{r['annualized_return']:+.2f}" if r.get('annualized_return') is not None else "-",
                    "夏普": f"{r['sharpe']:.2f}" if r.get('sharpe') is not None else "-",
                    "回撤%": f"{r['max_drawdown']:.2f}" if r.get('max_drawdown') is not None else "-",
                    "胜率%": f"{r['win_rate']:.1f}" if r.get('win_rate') is not None else "-",
                    "交易数": r['trade_count'],
                } for r in ok]
                df_ps = pd.DataFrame(df_rows)
                st.dataframe(df_ps, width="stretch", hide_index=True, height=400)
                best = ok[0]
                xc_success_box(f"🏆 最优组合：止盈 {best['params'].get('take_profit_pct',0)*100:.1f}% / "
                           f"止损 {best['params'].get('stop_loss_pct',0)*100:.1f}% / "
                           f"持仓 {best['params'].get('max_holding','-')}日 → "
                           f"累计 {best['total_return']:+.2f}%，夏普 {best.get('sharpe')}")
            except Exception as e:
                xc_handle_error("参数扫描失败", e, hint="请稍后重试，或检查网络与数据源连接")


@safe_fragment("多标的批量回测")
def fragment_batch_backtest():
    """任意多标的批量回测，聚合绩效归因（夏普/回撤/胜率/盈亏比）。"""
    import pandas as pd
    xc_content_card("📊 多标的批量回测（绩效归因）", "")
    st.caption("一次跑多只股票，自动聚合平均收益/夏普/回撤/胜率/盈亏比，并标出最佳/最差标的。"
               "可直接粘贴代码清单（逗号或换行分隔）。历史模拟，不构成投资建议。")

    with st.form("batch_form"):
        bt_codes = st.text_area("股票代码清单", value="600900,600519,000858,300750,601012",
                                key="batch_codes", height=90,
                                help="逗号或换行分隔，如 600900,600519")
        bt_start = st.date_input("起始日期", value=datetime.now() - timedelta(days=365), key="batch_start")
        bt_end = st.date_input("截止日期", value=datetime.now(), key="batch_end")
        _bt_strategies = list_strategies()
        bt_strategy = st.selectbox("策略", options=[s["name"] for s in _bt_strategies],
                                   format_func=lambda x: {s["name"]: s["display_name"] for s in _bt_strategies}.get(x, x),
                                   key="batch_strategy")
        bt_submit = st.form_submit_button("🚀 运行批量回测")

    if bt_submit:
        codes = [c.strip() for c in bt_codes.replace("\n", ",").split(",") if c.strip()]
        if len(codes) < 2:
            xc_warn_box("请至少输入 2 只股票代码")
            return
        with st.spinner(f"正在对 {len(codes)} 只股票并发回测…"):
            try:
                out = bt.run_batch(codes, bt_start.strftime("%Y-%m-%d"), bt_end.strftime("%Y-%m-%d"),
                                   strategy=bt_strategy, initial_capital=100000, max_workers=4)
                summary = out["summary"]
                if not summary:
                    xc_warn_box("批量回测无有效结果，请检查代码或区间。")
                    return
                # 聚合摘要
                _avg_ret = summary['avg_total_return']
                xc_kpi_grid([
                    {'label': '标的数', 'value': str(summary["stock_count"])},
                    {'label': '平均累计收益', 'value': f"{_avg_ret:+.2f}%",
                     'tone': 'up' if _avg_ret > 0 else ('down' if _avg_ret < 0 else 'flat')},
                    {'label': '平均夏普', 'value': f"{summary['avg_sharpe']:.2f}" if summary.get('avg_sharpe') else "-"},
                    {'label': '平均回撤', 'value': f"{summary['avg_max_drawdown']:.2f}%" if summary.get('avg_max_drawdown') is not None else "-"},
                ])
                st.caption(f"平均胜率 {summary.get('avg_win_rate')} · 平均盈亏比 {summary.get('avg_profit_factor')} · "
                           f"🏆最佳 {summary['best_stock']} · 🔻最差 {summary['worst_stock']}")

                # 逐股明细表
                detail = []
                for code, res in out["per_stock"].items():
                    detail.append({
                        "代码": code,
                        "累计收益%": f"{res.total_return:+.2f}",
                        "年化%": f"{res.annualized_return_pct:+.2f}" if res.annualized_return_pct is not None else "-",
                        "夏普": f"{res.sharpe_ratio:.2f}" if res.sharpe_ratio is not None else "-",
                        "回撤%": f"{res.max_drawdown:.2f}" if res.max_drawdown is not None else "-",
                        "胜率%": f"{res.win_rate:.1f}" if res.win_rate is not None else "-",
                        "盈亏比": f"{res.profit_factor:.2f}" if res.profit_factor is not None else "-",
                        "交易数": res.trade_count,
                    })
                df_detail = pd.DataFrame(detail).sort_values("累计收益%", ascending=False)
                st.dataframe(df_detail, width="stretch", hide_index=True, height=400)
            except Exception as e:
                xc_handle_error("批量回测失败", e, hint="请稍后重试，或检查网络与数据源连接")


# ==================================================================
# H5 回测稳健性：walk-forward 样本外验证 + 过拟合检测
# ==================================================================
@safe_fragment("回测稳健性")
def fragment_walk_forward():
    """样本内选参数 → 样本外验证，回答「这套参数是真规律还是记住了历史」。"""
    import pandas as pd  # noqa: I001
    import plotly.graph_objects as go
    from modules.colors import UP_COLOR  # lazy  # noqa: F401
    from modules.ui_theme import _theme_is_dark as _is_dark  # lazy
    xc_content_card("🧪 回测稳健性（walk-forward 样本外验证）", "")
    st.caption("把区间切成多段：每段先用「训练段」网格选最优参数，再拿这套参数到「测试段」独立验证。"
               "训练段好看、测试段崩掉 = 过拟合。**历史模拟，不构成投资建议。**")

    with st.form("wf_form"):
        col1, col2 = st.columns(2)
        with col1:
            wf_ticker = st.text_input("股票代码", value="600519", key="wf_ticker")
            wf_splits = st.slider("切分段数", min_value=2, max_value=5, value=3, step=1, key="wf_splits",
                                  help="把区间切成几段做样本外验证；段数越多越严格，但每段越短。")
        with col2:
            _wf_strategies = list_strategies()
            wf_strategy = st.selectbox("策略", options=[s["name"] for s in _wf_strategies],
                                       format_func=lambda x: {s["name"]: s["display_name"] for s in _wf_strategies}.get(x, x),
                                       key="wf_strategy")
            wf_capital = st.number_input("初始资金", value=100000, step=10000, key="wf_capital")
        wf_start = st.date_input("起始日期", value=datetime.now() - timedelta(days=730), key="wf_start")
        wf_end = st.date_input("截止日期", value=datetime.now(), key="wf_end")
        wf_submit = st.form_submit_button("🚀 运行稳健性检验")

    if wf_submit:
        if not wf_ticker.strip():
            xc_warn_box("请输入股票代码")
            return
        from modules.backtest_robustness import walk_forward_windows, summarize_walk_forward  # noqa: I001
        windows = walk_forward_windows(wf_start.strftime("%Y-%m-%d"), wf_end.strftime("%Y-%m-%d"),
                                       n_splits=wf_splits)
        if not windows:
            xc_warn_box("区间过短，切不出合法的样本内/外窗口（建议区间 ≥1.5 年、且每段有足够交易日）。")
            return
        folds = []
        prog = st.progress(0.0, text="正在逐段验证…")
        for _i, w in enumerate(windows, start=1):
            try:
                rows = bt.run_param_scan(wf_ticker.strip(), w["train_start"], w["train_end"],
                                         strategy=wf_strategy, initial_capital=wf_capital)
                valid = [r for r in rows if "error" not in r and r.get("total_return") is not None]
                if not valid:
                    folds.append({**w, "is_return_pct": None, "oos_return_pct": None,
                                  "params": None, "error": "训练段无有效参数组合"})
                else:
                    best = max(valid, key=lambda r: r["total_return"])
                    is_ret = float(best["total_return"])
                    r2 = bt.run(wf_ticker.strip(), w["test_start"], w["test_end"], strategy=wf_strategy,
                                initial_capital=wf_capital, **best["params"])
                    folds.append({**w, "is_return_pct": is_ret, "oos_return_pct": float(r2.total_return),
                                  "params": best["params"], "error": None})
            except Exception as e:  # noqa: BLE001  单段失败不影响其余段
                folds.append({**w, "is_return_pct": None, "oos_return_pct": None,
                              "params": None, "error": str(e)})
            prog.progress(_i / len(windows), text=f"已完成第 {_i}/{len(windows)} 段")
        prog.empty()

        s = summarize_walk_forward(folds)
        if s["status"] != "ok":
            xc_warn_box(s.get("note", "无有效样本外结果"))
        else:
            a = s["assessment"]
            _vmap = {"robust": ("🟢", "稳健"), "acceptable": ("🟡", "可接受"),
                     "overfit_risk": ("🔴", "过拟合风险"), "no_edge": ("⚪", "无优势")}
            _icon, _label = _vmap.get(a.get("verdict"), ("⚪", "—"))
            # A 股红涨绿跌：样本内/外均值为带符号收益，按正负着色
            xc_kpi_grid([
                {'label': '样本内均值', 'value': f"{s['mean_is']:+.2f}%",
                 'tone': 'up' if s['mean_is'] > 0 else ('down' if s['mean_is'] < 0 else 'flat')},
                {'label': '样本外均值', 'value': f"{s['mean_oos']:+.2f}%",
                 'tone': 'up' if s['mean_oos'] > 0 else ('down' if s['mean_oos'] < 0 else 'flat')},
                {'label': '样本外胜段率', 'value': f"{s['oos_win_rate']:.0f}%"},
                {'label': f"{_icon} 判定", 'value': _label},
            ])
            if a.get("verdict") in ("robust", "acceptable"):
                xc_success_box(a.get("note", ""))
            else:
                xc_warn_box(a.get("note", ""))

        _wf_rows = []
        for f in folds:
            _p = f.get("params")
            _is, _oos = f["is_return_pct"], f["oos_return_pct"]
            _decay = "—"
            if _is not in (None, 0) and _oos is not None:
                _decay = f"{(1 - _oos / _is) * 100:.0f}"
            _wf_rows.append({
                "Fold": f["fold"],
                "训练段": f"{f['train_start']}~{f['train_end']}",
                "测试段": f"{f['test_start']}~{f['test_end']}",
                "选出参数": (f"止盈{_p.get('take_profit_pct', 0) * 100:.0f}%·"
                           f"止损{_p.get('stop_loss_pct', 0) * 100:.0f}%·"
                           f"持仓{_p.get('max_holding', '-')}日" if _p else "—"),
                "样本内%": f"{_is:+.2f}" if _is is not None else "—",
                "样本外%": f"{_oos:+.2f}" if _oos is not None else "—",
                "衰减%": _decay,
                "备注": f.get("error") or "",
            })
        st.dataframe(pd.DataFrame(_wf_rows), width="stretch", hide_index=True, height=300)

        _ok = [f for f in folds if f["is_return_pct"] is not None and f["oos_return_pct"] is not None]
        if _ok:
            fig_wf = go.Figure()
            fig_wf.add_trace(go.Bar(x=[f"F{f['fold']}" for f in _ok], y=[f["is_return_pct"] for f in _ok],
                                    name="样本内%", marker_color="#2b8aef"))
            fig_wf.add_trace(go.Bar(x=[f"F{f['fold']}" for f in _ok], y=[f["oos_return_pct"] for f in _ok],
                                    name="样本外%", marker_color="#e0a33a"))
            fig_wf.update_layout(
                title="样本内 vs 样本外收益（样本外显著低于样本内 = 过拟合信号）",
                xaxis_title="Fold", yaxis_title="收益%", height=360, barmode="group",
                template="plotly_white" if not _is_dark() else "plotly_dark",
                margin=dict(l=50, r=20, t=50, b=40),
            )
            st.plotly_chart(fig_wf, width="stretch", config={"displaylogo": False, "responsive": True})
        st.caption("口径：训练段用默认参数网格（止盈 3/5/8% · 止损 5/7% · 持仓 15/30 日）选最优，"
                   "再原样套用到测试段。样本外衰减越小越稳健。")


def fragment_run_history():
    """G12：历史回测运行记录（run ID 持久化，跨刷新/切页/重启可回溯）。"""
    import pandas as pd
    try:
        from modules.backtest_runs import format_cost_cell, list_runs
        runs = list_runs(limit=30)
    except Exception:  # noqa: BLE001
        runs = []
    st.markdown("---")
    st.markdown("#### 🗂️ 历史回测记录（run ID 持久化）")
    if not runs:
        xc_info_banner("暂无历史回测记录。运行一次「手动回测」后，这里会留下 run ID 与参数，刷新/切页不丢。")
        return
    rows = []
    for r in runs:
        p = r.get("params", {}) or {}
        sm = r.get("summary", {}) or {}
        rows.append({
            "run_id": r.get("run_id", ""),
            "记录时间": r.get("created_at", ""),
            "标的": p.get("ticker", ""),
            "策略": p.get("strategy", ""),
            "区间": f"{p.get('start', '')}~{p.get('end', '')}",
            "成本口径": format_cost_cell(p),
            "状态": r.get("status", ""),
            "收益率%": sm.get("total_return_pct"),
            "胜率%": sm.get("win_rate_pct"),
        })
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True, height=260)
    st.caption("成本口径 = 本次回测实际扣减的三档费率（佣金/滑点/印花税仅卖出）。"
               "标「未记录（旧版本）」的是费率落盘之前的老记录，不能与现行口径直接横向比较——"
               "同样参数下收益差异很可能来自费率不同，不是策略变好或变坏。")


# ==================================================================
# 调用所有独立模块
# ==================================================================
fragment_manual_backtest()
fragment_daily_picker()
# ── T-229：次要回测工具统一收进「更多回测工具」折叠区（功能不减，主区清爽）──
with st.expander("🧰 更多回测工具（批量回测 · 参数扫描 · 稳健性检验 · 历史记录）", expanded=False):
    fragment_strong_bull()
    fragment_param_scan()
    fragment_batch_backtest()
    fragment_walk_forward()
    fragment_run_history()

# ── 方法学与来源注脚（B 类页五段式收尾）──
st.markdown('---')
st.caption('口径与来源：回测引擎=modules.backtest 本地计算（策略注册表：趋势动量多因子 V5 / 双趋势共振 / 均线交叉 / '
           '事件驱动等），行情数据=平台日线接口；历史回测记录=本地 run ID 持久化（跨刷新可回溯）。'
           '回测为历史模拟（含样本内外检验），不代表未来收益，非投资建议。')