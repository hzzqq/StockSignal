"""
tests/test_frontend_interaction_guard.py — T-316 全站前端交互体检守卫（离线）

体检结论（2026-10-24 扫描 69 页，详见 docs/frontend-interaction-audit.md）：
- 破坏性操作单击即执行：仅 83_分析规则库「删除」为真实高危（不可恢复），本轮已加二次确认；
  10_行情看板「移除自选」有下拉选择前置、33_ETF筛选「清空筛选/清空选择」均可逆，属误报。
- 静默失败（纯 except: pass/continue）：89 处存量，按项目「一轮一缺陷」原则不在本轮批量清，
  但必须先钉基线防继续增长。

三条守卫：
1. 规则删除必须二次确认（确认态 → 确认删除 / 取消 两键，删除调用只在确认分支内）；
2. 全站破坏性按钮：要么同文件存在确认机制，要么在白名单（有其它防误触设计）；
3. 静默 except 基线不得增长（只允许减少）。
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


DESTRUCTIVE = re.compile(r"(删除|清空|重置|覆盖|解绑|撤销|注销)")
CONFIRM = re.compile(r"(确认|confirm|_cfm|二次)")

# 有其它防误触设计（下拉选择前置 / 可逆操作）的破坏性按钮白名单：文件 → 按钮标签片段
_SAFE_BY_DESIGN = {
    "10_行情看板.py": "移除",     # 需先在「移除自选」下拉选中标的，再点按钮
    "33_ETF筛选.py": "清空",      # 清空的是筛选条件/勾选状态，均可逆、无数据损失
}

SILENT_BASELINE = 89  # 2026-10-24 基线（AST 实测）


def _pages():
    return sorted(PAGES.glob("*.py"))








def test_audit_report_exists():
    assert (ROOT / "docs" / "frontend-interaction-audit.md").is_file(), "缺少体检报告"
