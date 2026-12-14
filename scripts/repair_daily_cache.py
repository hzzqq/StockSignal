# -*- coding: utf-8 -*-
"""本地日线缓存修复（剔除价格硬错误的行）：默认 dry-run，--apply 才写。

背景（T-1317）：``data/cache.db`` 的 ``daily_688143_*`` 里有一行
``2024-11-06 O=0 H=0 L=0 C=27.58``——0 价行会被 ATR / 支撑阻力 / 回测成交价直接使用。
落盘前的防线已在 ``modules.fetcher_core._safe_kline_df`` 补上，本脚本负责**存量**：
把已落盘的脏行剔掉（保留同一序列的其余真实数据，不删整条键）。

安全红线：
- 默认只打印计划，不改库；``--apply`` 才写；
- 写前把受影响的原始 JSON 备份到 ``E:/tmp/cache_backup_<时间戳>/``；
- 只剔除「价格硬错误」行，不动日期顺序、不动停牌日（volume=0）、不动除权跳空；
- 剔除后若序列变空，保持空数组不改结构（让上层按空数据降级，不伪造）。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from healthcheck_daily_cache import bad_row_indices  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_DB = _ROOT / "data" / "cache.db"
_BACKUP_ROOT = Path("E:/tmp")


def build_plan(conn) -> list[tuple[str, list, set[int]]]:
    """列出需要修复的键（只读，不改）。"""
    plan = []
    for key, data_json in conn.execute("SELECT cache_key, data_json FROM daily_cache"):
        if key.startswith("daily_fullcov_"):
            continue  # 元数据键，不是 K 线序列
        try:
            records = json.loads(data_json)
        except Exception:  # noqa: BLE001 - 坏 JSON 不在本脚本职责内（体检脚本会报）
            continue
        bad = bad_row_indices(records)
        if bad:
            plan.append((key, records, bad))
    return plan


def apply_plan(conn, plan, backup_dir: Path) -> int:
    backup_dir.mkdir(parents=True, exist_ok=True)
    removed = 0
    for key, records, bad in plan:
        (backup_dir / f"{key}.json").write_text(
            json.dumps(records, ensure_ascii=False), encoding="utf-8")
        kept = [r for i, r in enumerate(records) if i not in bad]
        conn.execute("UPDATE daily_cache SET data_json=? WHERE cache_key=?",
                     (json.dumps(kept, ensure_ascii=False), key))
        removed += len(bad)
    conn.commit()
    return removed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="本地日线缓存脏行剔除（默认 dry-run）")
    ap.add_argument("--db", default=str(_DEFAULT_DB))
    ap.add_argument("--apply", action="store_true", help="真正写库（默认只打印计划）")
    ap.add_argument("--backup-dir", default=str(_BACKUP_ROOT),
                    help="备份根目录（默认 E:/tmp；测试用临时目录避免污染）")
    args = ap.parse_args(argv)

    db = Path(args.db)
    if not db.exists():
        print(f"缓存库不存在：{db}")
        return 0

    conn = sqlite3.connect(str(db))
    try:
        plan = build_plan(conn)
        if not plan:
            print("[修复] 未发现价格硬错误行，无需修复")
            return 0

        print(f"[修复] 命中 {len(plan)} 个缓存键：")
        for key, _records, bad in plan:
            print(f"  - {key}: 剔除 {len(bad)} 行（索引 {sorted(bad)[:10]}）")

        if not args.apply:
            print("[修复] dry-run：未修改任何数据（加 --apply 才写库）")
            return 0

        backup_dir = Path(args.backup_dir) / f"cache_backup_{time.strftime('%Y%m%d_%H%M%S')}"
        removed = apply_plan(conn, plan, backup_dir)
        print(f"[修复] 已剔除 {removed} 行，原数据备份在 {backup_dir}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
