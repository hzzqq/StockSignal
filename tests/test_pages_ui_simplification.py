"""T-229 P1 页面精简守卫（AST 离线检查，无需起 Streamlit）。

钉住四页「次要模块收进折叠区 / 重复模块删除」的契约，防止后续改动把
主功能区重新撑爆或误删折叠结构：

- 91_我的：唯一设置入口（分区版），「设置一览」重复控件版不得回归；
  「账号绑定 / 系统通知」占位不得回归；我的收藏/快速查看收进「更多功能」折叠区；
- 30_策略回测：回撤带（与回撤曲线同源重复）不得回归；五个次要工具在
  「更多回测工具」折叠区内调用；
- 35_资金流向：三个走势对比 fragment 在「走势扩展对比」折叠区内调用，
  红涨绿跌语义（红=净流入）保留在页头 caption；
- 16_财报日历：个股财报查询在折叠区内调用（财务三表能力保留）。
"""
from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _src(page: str) -> str:
    return (REPO / "pages" / page).read_text(encoding="utf-8")


def _tree(page: str) -> ast.AST:
    return ast.parse(_src(page), filename=page)


def _host_fn_src(module: str, fnname: str) -> str:
    """P0-1c 定位修正：40/41 页实现体=modules/portfolio_views.py 对应渲染函数。

    函数体级扫描（防同模块跨子页内容互相污染，如 46 页的「回到顶部」会误伤
    test_40 的重复回顶断言）；断言本体不变，同 P0-1b test_11 先例。
    """
    _sr = (REPO / "modules" / module).read_text(encoding="utf-8")
    _ast = ast.parse(_sr)
    _fn = next(n for n in _ast.body if isinstance(n, ast.FunctionDef) and n.name == fnname)
    return "\n".join(_sr.splitlines()[_fn.lineno - 1:_fn.end_lineno])


def _expander_label(call: ast.Call) -> str | None:
    """安全提取 st.expander 第一个位置参数的静态文本（f-string 返回拼接的常量部分）。"""
    if not call.args:
        return None
    arg = call.args[0]
    if isinstance(arg, ast.Constant):
        return str(arg.value)
    if isinstance(arg, ast.JoinedStr):  # f-string：取其中的常量片段拼接
        return "".join(str(v.value) for v in arg.values if isinstance(v, ast.Constant))
    return None


def _top_level_expanders(page: str) -> list[str]:
    """收集模块顶层（缩进级）with st.expander 的标签。"""
    labels = []
    for node in ast.walk(_tree(page)):
        if isinstance(node, ast.With):
            for item in node.items:
                call = item.context_expr
                if isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "expander":
                    label = _expander_label(call)
                    if label is not None:
                        labels.append(label)
    return labels


# ───────────────────────── 91_我的 ─────────────────────────






# ───────────────────────── 30_策略回测 ─────────────────────────




# ───────────────────────── 35_资金流向 ─────────────────────────


# ───────────────────────── 16_财报日历 ─────────────────────────


# ═══════════════════════ T-230 P2 批次 ═══════════════════════




def test_40_removed_and_wrapped():
    """仓位管理：导读卡/重复回顶删除，辅助操作折叠，归因与卖出逻辑保留。"""
    # P0-1c 定位修正：40 页实现体=render_position_manager（断言本体不变）
    src = _host_fn_src("portfolio_views.py", "render_position_manager")
    assert "仓位管理导读" not in src
    assert "回到顶部" not in src, "与全局悬浮重复的回顶按钮不得回归"
    assert "scroll_nav" not in src, "回顶删除后不应残留 scroll_nav 死 import"
    assert 'st.expander("⚙️ 更多操作（加入自选 · 本地收藏 · 最近浏览）"' in src
    assert "pnl_attribution" in src and "pm_add_watch" in src and "pm_fav_add" in src




def test_11_removed_and_merged():
    """股票选取：导读卡删除，图表/指标教学合并进折叠区。"""
    # P0-1b 定位修正：11 页实现体=modules/stock_research.py::render_stock_picker
    # 函数体（只扫 picker 部分，不混入同模块 analysis 部分；断言本体不变，spec §1.6 预授权）
    _sr = (REPO / "modules" / "stock_research.py").read_text(encoding="utf-8")
    _tree = ast.parse(_sr)
    _fn = next(n for n in _tree.body if isinstance(n, ast.FunctionDef) and n.name == "render_stock_picker")
    src = "\n".join(_sr.splitlines()[_fn.lineno - 1:_fn.end_lineno])
    assert "股票选取导读" not in src
    assert 'st.expander("📘 图表与指标说明", expanded=False)' in src
    assert "双击K线柱" not in src, "K线教学 caption 应已合并进折叠区"






# ═══════════════════════ T-231 P3 批次 ═══════════════════════
def test_41_pnl_snapshot_wrapped():
    """组合收益：导读卡删除，盈亏快照（与仓位管理同源）在折叠区内。"""
    # P0-1c 定位修正：41 页实现体=render_portfolio_returns（断言本体不变）
    src = _host_fn_src("portfolio_views.py", "render_portfolio_returns")
    assert 'sf_card("📊 自选股组合收益跟踪"' not in src
    assert 'st.expander("💰 当前盈亏快照（与仓位管理页同源）"' in src
    assert "_show_attribution()" in src, "个股收益贡献保留主区"
    assert "pnl_attribution" in src








# ═══════════════════════ 重复页头卡守卫（本次修复） ═══════════════════════
# 系统性缺陷：render_standard_page 已渲染页头（标题 + 简介 caption），其下方又紧跟
# 一张 sf_card，标题/正文与页头高度重复 → 视觉上「两个组件内容一样」。
# 已删除下列页面顶部多余的 sf_card，此处锁死不得回归。
_HEADER_DUP_CARDS = {
    "52_股吧.py": 'sf_card("💬 股吧 · 社区讨论"',
    "33_ETF筛选.py": 'sf_card("🧰 ETF / 基金筛选器"',
    "34_体检扫描.py": 'sf_card("🩺 一键体检扫描台"',
    "44_智能条件单.py": 'sf_card("🤖 智能条件单"',
    "43_实盘交易.py": 'sf_card("💰 实盘交易 · 下单入口"',
    "32_智能选股.py": 'sf_card("智能选股导读"',
    "31_形态选股.py": 'sf_card("技术形态选股器导读"',
    "15_市场驱动力.py": 'sf_card("五维驱动力导读"',
    "50_市场情绪.py": 'sf_card("市场温度计导读"',
    "23_事件追踪.py": 'sf_card("事件追踪导读"',
    "12_板块轮动.py": 'sf_card("板块轮动导读"',
    "22_基本面分析.py": 'sf_card("基本面分析导读"',
}



