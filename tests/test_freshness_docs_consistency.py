"""数据时效口径的文档一致性守卫（T-1292）。

背景：README 与 `frontend-v2/DESIGN.md` 现在都写了四档阈值、封顶比例、停更天数与
等待上限。这些数字若与 `modules/decision.py` / `modules/data_health.py` 的常量漂移，
外部读者会按错的阈值判断数据能不能用——比没写更糟。

本守卫只做静态比对（不建 app、不读数据），断言三件事：
  1. 两个文档都写明了四档判据，且阈值与代码常量一致；
  2. 封顶比例、停更天数与代码常量一致；
  3. 诚实红线（三态不可合并、缺值显「—」、只展示不执行）没有被删掉。

改阈值时：先改代码常量，再按本守卫报错同步两份文档。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

README = ROOT / "README.md"
DESIGN = ROOT / "frontend-v2" / "DESIGN.md"


def _read(p: Path) -> str:
    assert p.is_file(), f"缺少文件：{p}"
    return p.read_text(encoding="utf-8")


def _constants() -> tuple[int, int, dict, int]:
    from modules.data_health import STALL_DAYS
    from modules.decision import FRESH_STALE_DAYS, FRESH_WARN_DAYS, FRESHNESS_CAPS

    return FRESH_WARN_DAYS, FRESH_STALE_DAYS, FRESHNESS_CAPS, STALL_DAYS


def test_readme_thresholds_match_code():
    warn, stale, caps, stall = _constants()
    text = _read(README)
    assert f"滞后 < {warn} 天" in text, f"README 未按代码写明正常阈值（<{warn} 天）"
    assert f"{warn} ≤ 滞后 < {stale} 天" in text, f"README 未按代码写明偏旧阈值（{warn}~{stale}）"
    assert f"滞后 ≥ {stale} 天" in text, f"README 未按代码写明陈旧阈值（≥{stale}）"
    assert f"最多 {int(caps['warn'])}%" in text, "README 偏旧封顶比例与 FRESHNESS_CAPS 不一致"
    assert f"最多 {int(caps['stale'])}%" in text, "README 陈旧封顶比例与 FRESHNESS_CAPS 不一致"
    assert f"连续 {stall} 个自然日" in text, "README 停更天数与 STALL_DAYS 不一致"


def test_readme_has_no_stale_threshold_numbers():
    """文档里出现的阈值数字只能是代码那三个，防止改一半留下旧口径。"""
    warn, stale, _, _ = _constants()
    text = _read(README)
    found = {int(m) for m in re.findall(r"滞后\s*[<≥]\s*(\d+)\s*天", text)}
    found |= {int(m) for m in re.findall(r"(\d+)\s*≤\s*滞后", text)}
    assert found == {warn, stale}, f"README 里的滞后阈值 {sorted(found)} 与代码 {[warn, stale]} 不一致"


def test_design_states_four_tiers_and_honesty_rules():
    text = _read(DESIGN)
    for word in ("正常", "偏旧", "陈旧", "未知"):
        assert word in text, f"DESIGN.md 缺少四档文案「{word}」"
    # 三态不可合并：null 必须显「不可得」，不能写成「无需刷新」
    assert "`null`" in text and "不可得" in text, "DESIGN.md 缺刷新计划三态说明"
    assert "违反诚实红线" in text, "DESIGN.md 缺「把 null 写成无需刷新」的红线说明"
    # 缺值口径
    assert "—" in text and "不补 0" in text, "DESIGN.md 缺缺失值显「—」不补 0 的口径"
    # 只展示不执行
    assert "不提供执行按钮" in text, "DESIGN.md 缺「不提供执行按钮」的只读约束"
    # 等待上限（与前端实现一致）
    assert "staleTime: 0" in text, "DESIGN.md 缺时效查询不缓存的口径"
    assert "60 秒" in text, "DESIGN.md 缺闭环横幅 60 秒轮询的口径"


def test_design_states_ops_vs_diagnostics_split():
    """/ops 与 /diagnostics 的分工写进设计规范，避免以后又把时效搬回诊断页。"""
    text = _read(DESIGN)
    assert "/ops" in text and "/diagnostics" in text
    assert "数据新不新" in text and "接口通不通" in text, "DESIGN.md 未写明两页职责边界"
