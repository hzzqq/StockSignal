# -*- coding: utf-8 -*-
"""本地日线缓存体检（只读）：把「缓存里到底有没有脏数据」变成可复现的一份清单。

为什么需要它：``data/cache.db`` 的 ``daily_cache`` 存的是历史抓取结果，下游所有
技术指标 / 回测 / 决策都从它派生。此前只有针对**测试夹具**的正确性断言
（OHLC 自洽、日期单调），真实缓存从未被整体扫过——脏数据一旦落盘，会一路
污染分析结果且没人发现。

口径（保守，只报确定错误，不猜业务）：
  - 不报「价格跳变」：除权日前后跳空是正常现象，不是脏数据；
  - 不报「volume=0」：停牌日确有 0 成交；
  - 只报 7 类硬错误：JSON 损坏 / 空序列 / 日期不可解析 / 日期重复 /
    日期非升序 / 非正价格 / OHLC 关系违反。

用法：
  python scripts/healthcheck_daily_cache.py            # 人读报告
  python scripts/healthcheck_daily_cache.py --json     # 机器可读
  python scripts/healthcheck_daily_cache.py --limit 200 --fail-on-issue
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_DB = _ROOT / "data" / "cache.db"

# 浮点比较容差：价格是 float32/float64 混算出来的，1e-6 足够区分真错误与精度噪声
_EPS = 1e-6

_ISSUE_LABELS = {
    "json_broken": "JSON 解析失败",
    "empty_series": "空序列",
    "date_unparsable": "日期不可解析",
    "duplicate_date": "日期重复",
    "date_not_ascending": "日期非升序",
    "non_positive_price": "价格非正",
    "ohlc_inconsistent": "OHLC 关系违反（high < max(open,close) 或 low > min(open,close)）",
}


def _as_float(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        # ui_audit_exempt: 非数值按「未知」处理（不计入价格校验），调用方会跳过该字段
        return None
    if f != f:  # NaN
        return None
    return f


def _price_issues(rec: dict, date_key: str) -> list[tuple[str, str]]:
    """单行的价格硬错误（0 价 / 高低越界）。

    口径与 ``modules.fetcher_core._safe_kline_df`` 的落盘前剔除一致：
    只报确定错误，不碰停牌日（volume=0）与除权跳空（价格跳变）。
    """
    out: list[tuple[str, str]] = []
    o, c = _as_float(rec.get("open")), _as_float(rec.get("close"))
    h, l = _as_float(rec.get("high")), _as_float(rec.get("low"))
    for name, val in (("open", o), ("close", c), ("high", h), ("low", l)):
        if val is not None and val <= 0:
            out.append(("non_positive_price", f"{date_key} {name}={val}"))
    if None not in (o, c, h, l):
        if h < max(o, c) - _EPS or l > min(o, c) + _EPS:
            out.append(("ohlc_inconsistent", f"{date_key} O={o} H={h} L={l} C={c}"))
    return out


def bad_row_indices(records) -> set[int]:
    """价格硬错误的行索引集合（供 repair 脚本剔除，与 check_records 同一判定）。"""
    bad: set[int] = set()
    if not isinstance(records, list):
        return bad
    for i, rec in enumerate(records):
        if isinstance(rec, dict) and _price_issues(rec, str(rec.get("date"))[:10]):
            bad.add(i)
    return bad


def check_records(records) -> dict[str, list[str]]:
    """检查单个缓存键的 records（[{date, open, close, high, low, volume}, ...]）。

    返回 ``{issue_type: [细节, ...]}``，只包含命中的类型（全干净返回空 dict）。
    纯函数：不读文件、不联网，供守卫测试直接喂合成数据。
    """
    issues: dict[str, list[str]] = {}

    def add(kind: str, detail: str) -> None:
        issues.setdefault(kind, []).append(detail)

    if not isinstance(records, list):
        add("json_broken", f"顶层不是数组：{type(records).__name__}")
        return issues
    if not records:
        add("empty_series", "空数组")
        return issues

    seen: set[str] = set()
    prev = None
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            add("json_broken", f"第 {i} 行不是对象")
            continue
        raw_date = rec.get("date")
        try:
            cur = datetime.fromisoformat(str(raw_date)[:19])
        except (TypeError, ValueError):
            add("date_unparsable", f"第 {i} 行 date={raw_date!r}")
            continue
        key = cur.strftime("%Y-%m-%d")
        if key in seen:
            add("duplicate_date", key)
        seen.add(key)
        if prev is not None and cur < prev:
            add("date_not_ascending", f"{key} 出现在 {prev.strftime('%Y-%m-%d')} 之后")
        prev = cur

        for kind, detail in _price_issues(rec, key):
            add(kind, detail)
    return issues


def check_cov_meta(obj) -> dict[str, list[str]]:
    """检查 ``daily_fullcov_*`` 覆盖区间元数据（dict，不是 K 线数组）。

    首轮实测踩坑：1746 个键里有 366 个 fullcov_* 元数据，被当成 K 线数组扫，
    报出 366 条「顶层不是数组」假阳性——诊断器自己必须先分清键的语义。
    """
    issues: dict[str, list[str]] = {}
    if not isinstance(obj, dict):
        issues["json_broken"] = [f"fullcov 元数据应为对象，实为 {type(obj).__name__}"]
        return issues
    if not obj:
        issues["empty_series"] = ["fullcov 元数据为空对象"]
        return issues
    for field in ("start", "end"):
        if field in obj and obj[field] is not None:
            try:
                datetime.fromisoformat(str(obj[field])[:19])
            except (TypeError, ValueError):
                issues.setdefault("date_unparsable", []).append(
                    f"fullcov.{field}={obj[field]!r}")
    return issues


def iter_cache(db_path: Path, limit: int | None = None):
    """逐条产出 (cache_key, records_or_None, error)。只读打开，不写库。"""
    conn = sqlite3.connect("file:" + str(db_path) + "?mode=ro", uri=True)
    try:
        sql = "SELECT cache_key, data_json FROM daily_cache ORDER BY cache_key"
        if limit:
            sql += f" LIMIT {int(limit)}"
        for cache_key, data_json in conn.execute(sql):
            try:
                yield cache_key, json.loads(data_json), None
            except Exception as exc:  # noqa: BLE001 - 损坏体如实归类，不中断整轮
                yield cache_key, None, f"{type(exc).__name__}: {exc}"
    finally:
        conn.close()


def scan(db_path: Path, limit: int | None = None) -> dict:
    """扫全库，返回汇总报告。"""
    report = {
        "db": str(db_path),
        "keys_scanned": 0,
        "keys_with_issues": 0,
        "issue_counts": {k: 0 for k in _ISSUE_LABELS},
        "samples": {k: [] for k in _ISSUE_LABELS},
        "missing_db": False,
    }
    if not db_path.exists():
        report["missing_db"] = True
        return report

    for cache_key, records, err in iter_cache(db_path, limit):
        report["keys_scanned"] += 1
        if err is not None:
            found = {"json_broken": [err]}
        elif cache_key.startswith("daily_fullcov_"):
            found = check_cov_meta(records)  # 元数据键，不是 K 线数组
        else:
            found = check_records(records)
        if not found:
            continue
        report["keys_with_issues"] += 1
        for kind, details in found.items():
            report["issue_counts"][kind] = report["issue_counts"].get(kind, 0) + len(details)
            bucket = report["samples"].setdefault(kind, [])
            for d in details[:3]:
                if len(bucket) < 5:
                    bucket.append(f"{cache_key} → {d}")
    return report


def _print_human(report: dict) -> None:
    print(f"[日线缓存体检] {report['db']}")
    if report["missing_db"]:
        print("  缓存库不存在：无数据可查（不是错误）")
        return
    print(f"  扫描缓存键：{report['keys_scanned']}（有问题的键 {report['keys_with_issues']}）")
    total = 0
    for kind, label in _ISSUE_LABELS.items():
        n = report["issue_counts"].get(kind, 0)
        total += n
        print(f"  - {label}：{n}")
        for s in report["samples"].get(kind, [])[:3]:
            print(f"      {s}")
    print(f"  合计问题条目：{total}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="本地日线缓存体检（只读）")
    ap.add_argument("--db", default=str(_DEFAULT_DB), help="缓存库路径")
    ap.add_argument("--limit", type=int, default=None, help="只扫前 N 个键（快速自查用）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--fail-on-issue", action="store_true",
                    help="发现问题时以退出码 1 结束（供 CI/定时任务用）")
    args = ap.parse_args(argv)

    report = scan(Path(args.db), args.limit)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_human(report)

    if args.fail_on_issue and sum(report["issue_counts"].values()) > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
