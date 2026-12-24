"""tests/test_thesis_docx_consistency.py

上应大格式 docx 论文口径守卫（2026-12-24）。

背景：既有论文守卫（test_thesis_numbers_consistency / test_thesis_three_algorithms /
test_thesis_numbers_ch6_v2 等）只扫 Markdown 完整稿，对已入库的
``thesis/正文/StockSignal_毕业论文_上应大格式完整版.docx`` 零覆盖。
docx 曾被旧稿覆盖、漏改章节、体积回涨到 16MB，CI 均不会红。本文件补齐这道闸门。

实现约束：仅用 Python 标准库 zipfile + xml.etree 读取 docx 文本与媒体清单，
不引入 python-docx / tencent-docx / 编辑器 SDK 依赖，CI 洁净环境可直接运行。
真理源：三算法数字与 modules/experiment_improvements.KNOWN_FINDINGS 同源，不自抄一套。
"""
import json
import pathlib
import re
import zipfile
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCX = ROOT / "thesis" / "正文" / "StockSignal_毕业论文_上应大格式完整版.docx"
SNAPSHOT = ROOT / "docs" / "quality_metrics_snapshot.json"
W_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
MAX_BYTES = 10 * 1024 * 1024  # 仓库大文件红线（含压缩后的 docx）


def _zip():
    assert DOCX.exists(), f"缺少上应大格式 docx：{DOCX}"
    z = zipfile.ZipFile(DOCX)
    assert z.testzip() is None, "docx 压缩包存在损坏条目"
    return z


def _text() -> str:
    with _zip() as z:
        root = ET.fromstring(z.read("word/document.xml"))
        return "".join(t.text or "" for t in root.findall(".//w:t", W_NS))


def test_docx_exists_zip_valid_and_under_10mb():
    """docx 必须是完整可解压的压缩包，且体积不突破 10MB 大文件红线。"""
    size = DOCX.stat().st_size
    assert 0 < size < MAX_BYTES, f"docx 体积 {size} bytes 超出 {MAX_BYTES} 红线（需压缩图片）"
    with _zip() as z:
        assert "word/document.xml" in z.namelist(), "缺少正文 XML"


def test_docx_snapshot_numbers_present():
    """docx 必须同步快照口径（从 quality_metrics_snapshot.json 动态读取，杜绝守卫自身过期）。"""
    text = _text()
    s = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["stats"]
    for token in (
        f"{s['test_defs_static']:,}", f"{s['test_files']} 个测试文件",
        f"{s['rest_routes_total']} 个端点", f"{s['modules']} 个",
        f"{s['guard_files']} 个 AST 静态守卫文件",
        "24 个业务蓝图", "12 项安全断言",
    ):
        assert token in text, f"docx 缺少快照口径 {token!r}（可能仍是旧稿）"


def test_docx_no_stale_numbers_or_retired_modules():
    """反向守卫：v1 退役前的旧数字与已删模块引用不得残留。"""
    text = _text()
    stale = (
        "5086", "487 个测试文件", "93 个 AST 守卫文件", "44 个端点",
        "13 个蓝图", "13 项安全断言", "74 个页面", "74 个功能页面",
        "ui_kit.py", "ui_theme.py", "page_utils.py",
        "test_pages_smoke.py", "test_streamlit_api_hygiene",
    )
    left = [s for s in stale if s in text]
    assert not left, f"docx 残留旧口径/退役模块引用：{left}"


def test_docx_new_sections_present():
    """4.11 / 4.12 与 6.9 / 6.10 章节链必须完整落地。"""
    text = _text()
    for title in (
        "4.11 智能信号内核接入与同步", "4.12 本章小结",
        "6.9 算法改进方向的对照实验证据", "6.9.1", "6.9.2", "6.9.3", "6.9.4",
        "6.10 本章小结", "表 6-5", "表 6-6", "表 6-7",
    ):
        assert title in text, f"docx 缺少章节/表题 {title!r}"


def test_docx_three_algorithms_match_truth_source():
    """三算法关键数字逐字来自 KNOWN_FINDINGS，诚实负向口径不得包装。"""
    from modules.experiment_improvements import get_known_findings

    text = _text()
    k = get_known_findings()
    t, g, r = k["transformer_signal"], k["gnn_factor"], k["rl_position"]
    for val in (
        f"{t['direction_hit']:.4f}", f"{t['direction_hit_baseline']:.4f}",
        f"{t['ic']:.4f}", f"{t['icir']:.4f}",
        f"{g['direction_hit']:.4f}", f"{g['ic']:.4f}", f"{g['icir']:.4f}",
        str(r["sharpe"]), str(r["sharpe_baseline_sign"]),
        str(r["sharpe_baseline_tanh"]), str(r["turnover"]),
    ):
        assert val in text, f"docx 缺少真理源数字 {val}"
    assert "P1-QuantFactor" in text and "物理隔离" in text, "须声明跨项目来源"
    assert "modest" in text.lower() or "边缘" in text or "小幅" in text, "Transformer 须标注 modest/边缘"
    assert text.count("负向") >= 2, "GNN / RL 两处负向结果须如实标注"
    for hype in ("碾压", "大幅领先", "突破性进展", "显著超越基线"):
        assert hype not in text, f"docx 出现夸大措辞：{hype}"


def test_docx_images_preserved():
    """压缩后图片引用与媒体资源必须保持完整，不得出现空图或丢失。"""
    with _zip() as z:
        xml = z.read("word/document.xml").decode("utf-8")
        blips = len(re.findall(r"<a:blip", xml))
        media = [n for n in z.namelist() if n.startswith("word/media/") and not n.endswith("/")]
        assert blips >= 20, f"docx 图片引用仅 {blips} 处，疑似丢失"
        assert len(media) >= 20, f"docx 媒体文件仅 {len(media)} 个，疑似丢失"
        assert all(z.getinfo(n).file_size > 0 for n in media), "存在 0 字节媒体文件"
