# -*- coding: utf-8 -*-
"""防覆盖护栏的「未知态」守卫（T-1283）。

真实事故场景：shepherd_cache_v2 被覆盖成每股 6 行残缓存，盲跑全量重建会把
4094 行真实历史写成 6 行；data/ 不入 git，只能靠 backups 镜像救。

旧实现 `_existing_row_count` 读异常返回 0，护栏判据 `existing > 0 and ...`
恒假 → 护栏静默放行。本守卫钉住三件事：
  1. 行数三态：不存在=0 / 可读=真实行数 / **读异常=None**（不得用 0 冒充）；
  2. 未知态下未 force → 抛错且**原文件一个字节都没动**；
  3. 未知态下 force=True → 先备份再写（绝不静默丢数据）。
"""
import os

import pandas as pd
import pytest

from modules import shepherd_reconstruct as sr


def _good_csv(path, rows: int = 12) -> str:
    pd.DataFrame({"date": [f"2026-01-{i + 1:02d}" for i in range(rows)],
                  "up_count": [100 + i for i in range(rows)]}).to_csv(
        path, index=False, encoding="utf-8-sig")
    return path


def _corrupt(path) -> str:
    """写一个非 CSV 的内容：read_csv 解析必然抛错，但文件确实存在。"""
    with open(path, "wb") as f:
        f.write(b"\x00\x01\x02 not,a,real csv \xff\xfe")
    return path


def test_existing_row_count_three_states(tmp_path):
    """三态语义：不存在=0、可读=真实行数、读异常=None。"""
    p = str(tmp_path / "b.csv")
    assert sr._existing_row_count(p) == 0, "文件不存在应为 0（确实没有历史）"

    _good_csv(p, rows=37)
    assert sr._existing_row_count(p) == 37

    _corrupt(p)
    assert sr._existing_row_count(p) is None, \
        "读异常必须返回 None（未知），用 0 冒充会让防覆盖护栏失效"


def test_corrupt_existing_file_blocks_overwrite(tmp_path, monkeypatch, caplog):
    """★ 未知态未 force：必须抛错，且已存在的历史文件不得被改动。"""
    target = str(tmp_path / "shepherd_history.csv")
    _corrupt(target)
    before = open(target, "rb").read()

    monkeypatch.setattr(sr, "_BREADTH_FILE", target)
    monkeypatch.setattr(sr, "atomic_to_csv",
                        lambda *a, **k: pytest.fail("未知态未 force 时不得写盘"))

    new_df = pd.DataFrame({"date": ["2026-12-11"], "up_count": [1]})
    with caplog.at_level("WARNING"):
        with pytest.raises(RuntimeError, match="防覆盖护栏无法判定"):
            sr.save_history(new_df, path=target)

    assert open(target, "rb").read() == before, "拒绝写入时原文件被改动了"
    msgs = " | ".join(r.getMessage() for r in caplog.records)
    assert "读取已有历史行数失败" in msgs, "读失败没留痕，故障不可观测"


def test_unknown_state_force_backs_up_then_writes(tmp_path, monkeypatch):
    """未知态 + force=True：先备份现有文件，再覆盖（不静默丢数据）。"""
    target = str(tmp_path / "shepherd_history.csv")
    _corrupt(target)
    before = open(target, "rb").read()

    monkeypatch.setattr(sr, "_BREADTH_FILE", target)
    new_df = pd.DataFrame({"date": ["2026-12-11"], "up_count": [1]})

    sr.save_history(new_df, path=target, force=True)

    bak = target + ".bak-before-rerun"
    assert os.path.exists(bak), "force 覆盖前没有备份现有好表"
    assert open(bak, "rb").read() == before, "备份内容与覆盖前不一致"
    assert sr._existing_row_count(target) == 1, "覆盖后行数不符"


def test_degraded_guard_still_works(tmp_path, monkeypatch):
    """既有行为不回归：可读且新表 < 现有 × 0.5 → 拒绝。"""
    target = str(tmp_path / "shepherd_history.csv")
    _good_csv(target, rows=100)
    monkeypatch.setattr(sr, "_BREADTH_FILE", target)

    with pytest.raises(RuntimeError, match="防覆盖护栏触发"):
        sr.save_history(pd.DataFrame({"date": ["2026-12-11"], "up_count": [1]}), path=target)

    assert sr._existing_row_count(target) == 100, "拒绝写入时历史行数被改动"
