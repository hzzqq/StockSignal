# -*- coding: utf-8 -*-
"""技术栈红线守卫 · 退役态（2026-12 C1 守卫收口，改写自 parity C 批的三个硬锁测试）。

背景：v1 Streamlit 前端退役进行时（见 docs/frontend-v2/V1-RETIREMENT-EXECUTION-PLAN.md
§2.3 / §6 / §7）。D1 删除 Gate 将把 pages/ 整体删除，本守卫改为退役态：
  1. 技术栈红线不松：pages/ 若存在，不得出现退役冻结清单 V1_PAGES 之外的
     新 Streamlit 页（新增页仍红——新 UI 一律走 frontend-v2/React）；
  2. 退役进行时允许删页：不再做「冻结清单页不得从磁盘消失」断言；
     若 pages/ 目录整体消失，视为退役完成（D1 Gate 已执行），不红——
     该红线自此由退役冻结清单 v1Pages.ts 归档承载；
  3. 对账仍有意义：每个 V1_PAGES 页必须在 v2Mapping.ts 有登记（status 任意档），
     杜绝「加了页却不写映射」的静默漂移。

单一真理源：frontend-v2/src/features/catalog/v1Pages.ts（v1 退役冻结基线，
手维护，不再由生成器实扫磁盘生成）。

不联网、不依赖 Flask/DB，纯源文件真扫。
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES_DIR = ROOT / "pages"
# v1 退役冻结基线（C1 改名重构：v1Pages.generated.ts → v1Pages.ts，手维护）
GENERATED_TS = ROOT / "frontend-v2" / "src" / "features" / "catalog" / "v1Pages.ts"
MAPPING_TS = ROOT / "frontend-v2" / "src" / "features" / "catalog" / "v2Mapping.ts"

# 冻结清单里的文件名：`'20_个股研究.py',` 或 `"20_个股研究.py",`
_PAGE_IN_TS = re.compile(r"['\"](\d+_[^'\"]+\.py)['\"]")
# 映射表 key：`'20_个股研究.py': {` 或 `"20_个股研究.py": {`
_MAPPED_KEY = re.compile(r"['\"](\d+_[^'\"]+\.py)['\"]\s*:\s*\{")


def _disk_pages() -> set[str]:
    """退役态口径：pages/ 已删除（D1 Gate 执行后）视为退役完成，磁盘页集为空、不红。"""
    if not PAGES_DIR.is_dir():
        return set()
    return {p.name for p in PAGES_DIR.glob("*.py") if p.is_file() and not p.name.startswith("__")}


def _generated_pages() -> set[str]:
    assert GENERATED_TS.is_file(), f"V1_PAGES 退役冻结清单缺失：{GENERATED_TS}"
    return set(_PAGE_IN_TS.findall(GENERATED_TS.read_text(encoding="utf-8")))


def test_no_new_streamlit_page_beyond_frozen_v1_list():
    disk = _disk_pages()
    frozen = _generated_pages()
    assert len(frozen) >= 70, f"V1_PAGES 解析异常，仅 {len(frozen)} 页（源文件改格式？）"
    added = sorted(disk - frozen)
    assert not added, (
        f"技术栈红线：pages/ 发现 {len(added)} 个不在退役冻结清单 V1_PAGES 的新 Streamlit 页：{added}。"
        "禁止新增 v1 页；新 UI 一律走 frontend-v2/React。"
    )


def test_v1_pages_dir_absent_means_retirement_complete():
    """退役进行时允许删页（反转原 test_frozen_v1_pages_not_silently_deleted 语义）。

    若 pages/ 目录整体消失 → 视为 D1 删除 Gate 已执行、退役完成，本守卫不红；
    「清单页不得静默消失」的旧红线自此由退役冻结清单 v1Pages.ts 归档承载
    （依据执行方案 §7：D1 一次性删除、单提交可整体回滚）。
    退役进行中的逐页删除亦不再红——删页正是退役的预期动作。
    """
    if not PAGES_DIR.is_dir():
        return  # 退役完成，不红
    # pages/ 仍在：退役进行时，允许清单页被逐页删除（不做反向断言）。
    # 此处仅保留目录存在性观察，不再构成任何失败路径。
    return


def test_every_v1_page_has_v2_mapping_entry():
    assert MAPPING_TS.is_file(), f"v2Mapping.ts 缺失：{MAPPING_TS}"
    mapped = set(_MAPPED_KEY.findall(MAPPING_TS.read_text(encoding="utf-8")))
    frozen = _generated_pages()
    unlisted = sorted(frozen - mapped)
    assert not unlisted, (
        f"v2Mapping.ts 漏登记 {len(unlisted)} 个 V1_PAGES 页：{unlisted}；"
        "状态可为 native / v1-pinned / v1-only 任一档，但必须有显式条目。"
    )
