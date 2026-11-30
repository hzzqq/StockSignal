"""tests/test_thesis_three_algorithms.py

三算法对照实验证据「入正文」守卫（2026-11-30）。

背景：三算法数字此前只存在于 thesis/素材/毕设素材/*对照章节.md 草稿，
正文完整稿 0 命中；v2 证据页虽展示但论文正文缺位。本守卫把三算法关键数字
与诚实口径钉死在正文，防止只留在素材里或后续被回退/包装。

诚实红线（守卫核心）：
- #1 Transformer 0.5130 vs GRU 0.5097 是 modest（边缘优势），禁夸大；
- #2 GNN 0.4948、#3 RL Sharpe -0.741 是负向，必须如实标注「负向/未优于」；
- 数据来自物理隔离的关联项目 P1-QuantFactor，非 StockSignal 本仓运行；
- 三算法不进 derive_position 生产链；49.1% 锚是跨项目外部参考非同口径。

真理源：modules/experiment_improvements.py::KNOWN_FINDINGS（本测试从素材草稿
与真理源读取期望值，不硬编码重复一套数字）。
Mutation 目标：删除正文新增的 6.9 节 → 全部测试必红。
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
MD = ROOT / "thesis" / "正文" / "StockSignal_毕业论文_完整稿.md"


def _md() -> str:
    return MD.read_text(encoding="utf-8")


def _known_findings() -> dict:
    """从真理源读取，避免测试自抄一套数字造成漂移。"""
    from modules.experiment_improvements import get_known_findings
    return get_known_findings()


def test_three_algorithms_section_exists():
    """正文必须有独立的三算法对照实验小节（不再只躺在素材草稿里）。"""
    md = _md()
    assert re.search(r"^##\s+6\.9\s+.*对照实验", md, re.M), \
        "正文缺少 6.9 三算法对照实验小节"
    for kw in ("Transformer", "GNN", "强化学习", "P1-QuantFactor"):
        assert kw in md, f"正文缺少关键词: {kw}"


def test_algorithm_numbers_match_truth_source():
    """三算法关键数字逐字来自真理源 KNOWN_FINDINGS，不得漂移/篡改。"""
    md = _md()
    k = _known_findings()
    t = k["transformer_signal"]
    g = k["gnn_factor"]
    r = k["rl_position"]
    for val in (
        f"{t['direction_hit']:.4f}", f"{t['direction_hit_baseline']:.4f}",
        f"{t['ic']:.4f}", f"{t['icir']:.4f}",
        f"{g['direction_hit']:.4f}", f"{g['ic']:.4f}", f"{g['icir']:.4f}",
        str(r["sharpe"]), str(r["sharpe_baseline_sign"]),
        str(r["sharpe_baseline_tanh"]), str(r["turnover"]),
    ):
        assert val in md, f"正文缺少真理源数字 {val}"


def _section_69(md: str) -> str:
    """取 6.9 节正文；缺节时给清晰断言而非 ValueError。"""
    assert "## 6.9" in md, "正文缺少 6.9 节，无法检查诚实口径"
    return md[md.index("## 6.9"):md.index("# 第 7 章")]


def test_negative_results_honestly_labeled():
    """负向结果必须如实标注，禁止包装成突破/领先。"""
    section = _section_69(_md())
    assert "modest" in section.lower() or "边缘" in section or "小幅" in section, \
        "#1 必须标注 modest/边缘优势"
    assert section.count("负向") >= 2, "#2/#3 两处负向结果须如实标注"
    # 禁止夸张措辞（诚实红线）
    for hype in ("碾压", "大幅领先", "突破性进展", "显著超越基线"):
        assert hype not in section, f"正文出现夸大措辞: {hype}"


def test_cross_project_and_no_production_claim():
    """必须声明跨项目来源、49.1% 外部参考、不进生产链三条诚实边界。"""
    section = _section_69(_md())
    assert "P1-QuantFactor" in section and "物理隔离" in section, \
        "须声明数据来自物理隔离的关联项目"
    assert "derive_position" in section and "不进" in section, \
        "须声明三算法不进生产决策链"
    assert "外部参考" in section or "非同口径" in section, \
        "须声明 49.1% 锚是跨项目外部参考、非同口径"
