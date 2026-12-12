# -*- coding: utf-8 -*-
"""日常增量刷新：把最近若干交易日的广度**合并**进 data/shepherd_history.csv。

为什么不能用 scripts/run_shepherd_reconstruct.py 直接补？
    那个入口是「从 shepherd_cache_v2 全量重建整张历史表」。而 v2 缓存已被 2026-09-04 的
    窄窗口运行截断（3849/5548 只只剩 6 行），拿它重建会把 P1 用完好 v1 缓存恢复出来的
    2007→2026-08-21 真值**再次覆盖成稀疏口径**。所以本脚本：

    1. 以恢复好的 data/shepherd_history.csv 为**基底**（历史以它为准，不重建）；
    2. 只让 v2 管线刷新「最近窗口」（refresh_days 增量合并进 per-stock 缓存）；
    3. 把刷新出来的**最近若干天**按日期合并进基底：**默认只补空、已定值不覆盖**，
       重叠日期的差异只记漂移告警（T-1282，见 merge_recent 文档）；确需回填用 --overwrite；
    4. 同时写入被 git 追踪的 backups/ 镜像（防 data/ 被 .gitignore 吃掉）。

用法：
    python -m scripts.refresh_shepherd_history_recent --dry-run
    python -m scripts.refresh_shepherd_history_recent --since 2026-08-22 --workers 12
"""
from __future__ import annotations

import argparse
import logging
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.atomic_io import atomic_to_csv  # noqa: E402
from modules.shepherd_reconstruct import build_shepherd_history  # noqa: E402

logger = logging.getLogger("refresh_shepherd_recent")

# 挂起兜底（T-324）：全量拉取路径偶发「工作完成后进程驻留不退出」（实测两批挂起，
# 缓存命中/offline 路径不可复现，最小复现排除 bpo-39812；疑与大规模 akshare 拉取 +
# zt 反推后的解释器退出阶段相关）。faulthandler 定时 dump 全线程栈并强退：
# 既给根因调查留现场，又防止每日调度累积僵尸进程。正常路径远短于该上限（实测 <300s）。
import faulthandler  # noqa: E402

_HANG_DUMP = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "logs", "refresh_hang_dump.txt")
os.makedirs(os.path.dirname(_HANG_DUMP), exist_ok=True)
faulthandler.dump_traceback_later(900, exit=True,
                                  file=open(_HANG_DUMP, "w", encoding="utf-8"))

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY_CSV = os.path.join(_ROOT, "data", "shepherd_history.csv")
MIRROR_CSV = os.path.join(_ROOT, "backups", "shepherd_history_restored.csv")

# 漂移落盘（T-1286）：detect_drift 的检出结果写这里，供 /diagnostics 面板展示。
# 不落盘的话漂移只活在日志里，等于没人看得见——T-1282 的核心诉求是「可观测」。
DRIFT_LOG = os.path.join(_ROOT, "data", "shepherd_drift_log.json")

# v1 缓存的覆盖末日（2026-08-21）之后的第一天：从这天起 v1 帮不上忙，必须联网刷新。
DEFAULT_SINCE = "2026-08-22"
# 多取 7 天作为「预热窗口」：_normalize_daily 用 shift(1) 算 prev_close，
# 若窗口正好从 since 开始，since 当天会因缺前收盘被丢掉。
WARMUP_DAYS = 7


BREADTH_COLS = ("up_count", "down_count", "flat_count")

# 漂移告警阈值（T-1282）：相对差 >1% **且**绝对差 >0.5 才算「实质漂移」。
# 双条件是为了让量纲差异大的列都不误报：up_count ±1 家（0.06%）、avg_price 复权微调
# （0.001%）不该刷屏；connect_2b 25→17（32%）、red_ratio 30→35（17%）必须报出来。
DRIFT_REL_THRESHOLD = 0.01
DRIFT_ABS_FLOOR = 0.5


def drop_breadthless_new_dates(recent: pd.DataFrame, base: pd.DataFrame) -> pd.DataFrame:
    """丢弃「基表里没有该日期、且广度家数全空」的空白行（纯函数，可离线测试）。

    场景：zt_pool 的覆盖窗口含**当天**，盘前跑时当天还没开盘 → 会多出一条
    up/down/flat 全 NaN 的未来行。它虽然会被回测脚本的 ``sample >= min_sample``
    过滤掉（NaN 比较为 False），但脏行留在基表里会污染「最新快照」类读取方，
    且让行数校验（新增 N 行）产生误导。所以**新日期必须有广度才收**。
    """
    if recent is None or recent.empty:
        return recent
    r = recent.copy()
    r["date"] = pd.to_datetime(r["date"], errors="coerce")
    known = set(pd.to_datetime(base["date"], errors="coerce").dropna())
    cols = [c for c in BREADTH_COLS if c in r.columns]
    if not cols:
        return recent
    has_breadth = r[cols].notna().any(axis=1)
    return r[has_breadth | r["date"].isin(known)].reset_index(drop=True)


def _indexed(df: pd.DataFrame) -> pd.DataFrame:
    """按 date 建索引的浅拷贝（merge / 漂移检测共用，纯函数不修改入参）。"""
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    return d.dropna(subset=["date"]).set_index("date")


def merge_recent(base: pd.DataFrame, recent: pd.DataFrame,
                 overwrite: bool = False) -> pd.DataFrame:
    """把 recent 的行合并进 base。

    合并语义（T-1282 修正，2026-12-11）：
      * ``overwrite=False``（默认）**只补空**：base 已有非空值一律保留，recent 只填
        base 的空缺，新日期整行追加。
      * ``overwrite=True`` 回退旧语义：recent 非空处覆盖 base（供 ``--overwrite`` /
        ``--zt-only`` 显式回填用）。

    为什么改：旧实现是「recent 非空即覆盖」，而调度器每次 ``since = CSV末行 -14 天``，
    于是每次刷新都会重写最近两周的历史。实测同一历史日在不同时刻拉东财涨停池，
    ``connect_2b`` 得到 17 / 30 / 24（表内旧值 25、新值 9），源本身随时刻变动 ——
    覆盖会让历史刻度每天变一遍，破坏可复现性，而 ``shepherd_forecast`` 里该列
    weight=13，跨 8 / 12 阈值会直接翻转信号。

    两种模式都保证：**不缩短历史**、**不用 NaN 抹掉已有值**。
    """
    b = _indexed(base)
    r = _indexed(recent)
    if r.empty:
        return b.reset_index()

    idx = b.index.union(r.index)
    b = b.reindex(idx)
    for col in r.columns:
        if col not in b.columns:
            b[col] = np.nan
        if overwrite:
            # 旧语义：recent 非空处覆盖旧值；r 为空处保留旧值
            b[col] = r[col].combine_first(b[col])
        else:
            # 新语义：base 非空处一律保留；只把 base 的空缺用 recent 补上
            b[col] = b[col].combine_first(r[col])
    return b.sort_index().reset_index()


def detect_drift(base: pd.DataFrame, recent: pd.DataFrame,
                 rel_threshold: float = DRIFT_REL_THRESHOLD,
                 abs_floor: float = DRIFT_ABS_FLOOR) -> list:
    """检出「重叠日期上 base 与 recent 都非空但数值不一致」的单元格（纯函数）。

    返回 ``[{date, column, old, new, rel}, ...]``，按日期升序。只报告实质漂移：
    相对差 > ``rel_threshold`` **且** 绝对差 > ``abs_floor``，避免复权微调刷屏。

    用途：``merge_recent`` 默认不覆盖，但「源变了」这件事必须可观测，否则数据质量
    问题会静默沉淀成历史刻度。
    """
    cols_exempt = {"date"}
    if base is None or base.empty or recent is None or recent.empty:
        return []
    b = _indexed(base)
    r = _indexed(recent)
    common = b.index.intersection(r.index)
    if common.empty:
        return []
    cols = [c for c in r.columns if c in b.columns and c not in cols_exempt]

    out = []
    for col in cols:
        ob = pd.to_numeric(b.loc[common, col], errors="coerce")
        nb = pd.to_numeric(r.loc[common, col], errors="coerce")
        delta = (nb - ob).abs()
        rel = delta / ob.abs().replace(0, np.nan)
        mask = ob.notna() & nb.notna() & (delta > abs_floor) & (rel > rel_threshold)
        for d in common[mask.to_numpy()]:
            out.append({
                "date": pd.Timestamp(d).strftime("%Y-%m-%d"),
                "column": col,
                "old": float(ob.loc[d]),
                "new": float(nb.loc[d]),
                "rel": float(rel.loc[d]),
            })
    out.sort(key=lambda x: (x["date"], x["column"]))
    return out



def _write_drift_log(drift: list, since, overwrite: bool) -> None:
    """把本次漂移检出结果落盘（T-1286），供 /diagnostics 面板展示。

    写在数据落盘之后：只有真正刷新过才更新「最近一次检出」，避免 dry-run 或
    中途放弃时污染面板读数。写盘失败只告警，不影响刷新主流程。
    """
    try:
        from modules.atomic_io import atomic_json_dump
        payload = {
            "checked_at": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
            "since": pd.Timestamp(since).strftime("%Y-%m-%d"),
            "overwrite": bool(overwrite),
            "count": len(drift),
            "items": drift[:50],  # 面板只展示近期，全量留在日志
        }
        os.makedirs(os.path.dirname(DRIFT_LOG), exist_ok=True)
        atomic_json_dump(payload, DRIFT_LOG)
        logger.info("[refresh] 漂移记录已落盘 %s（%d 条）", DRIFT_LOG, len(drift))
    except Exception as e:  # noqa: BLE001
        logger.warning("[refresh] 漂移记录落盘失败（不影响刷新结果）: %s", e)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="增量刷新牧羊人广度历史（合并，不重建）")
    ap.add_argument("--since", default=DEFAULT_SINCE,
                    help="最早接受的刷新日期（默认 v1 覆盖末日之后，即 %s）" % DEFAULT_SINCE)
    ap.add_argument("--end", default=None, help="结束日，默认今天")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--csv", default=HISTORY_CSV)
    ap.add_argument("--mirror", default=MIRROR_CSV)
    ap.add_argument("--no-mirror", action="store_true")
    ap.add_argument("--overwrite", action="store_true",
                    help="允许覆盖重叠日期的已有值（默认只补空，见 T-1282）。"
                         "仅在确认数据源修正后需要回填历史时使用。")
    ap.add_argument("--dry-run", action="store_true", help="联网但不落盘")
    ap.add_argument("--offline", action="store_true",
                    help="纯离线：不增量重拉、不联网补 zt_pool，只用本地 v2 缓存补算聚合。"
                         "用于「抓取阶段已完成、但聚合阶段被 OOM 打断」后的续跑。")
    ap.add_argument("--zt-only", action="store_true",
                    help="只做 zt_pool 联网补充（近约 15 个交易日的有界小请求，非全市场扫描）："
                         "把 limit_up/limit_down/connect_*/zt_fail_*/fc_ratio 换回**真实涨停池**口径，"
                         "覆盖离线反推的近似值；不碰广度家数。")
    args = ap.parse_args()

    base = pd.read_csv(args.csv, encoding="utf-8-sig")
    base["date"] = pd.to_datetime(base["date"], errors="coerce")
    base = base.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)
    logger.info("[refresh] 基底 %d 行，区间 %s ~ %s",
                len(base), base["date"].min().date(), base["date"].max().date())

    since = pd.Timestamp(args.since)
    fetch_from = (since - pd.Timedelta(days=WARMUP_DAYS)).strftime("%Y-%m-%d")
    end = args.end or pd.Timestamp.now().strftime("%Y-%m-%d")
    # refresh_days 需足够大，使 fetch_start 落在 fetch_from（而不是更晚）
    gap = (pd.Timestamp(end) - pd.Timestamp(fetch_from)).days + 1
    if args.offline:
        # 离线续跑：缓存里已有抓取结果，只补算聚合。refresh_days=0 → 命中缓存即复用（零重拉），
        # enrich_network=False → 跳过 zt_pool 联网。注意：若存在**未缓存**标的，
        # 仍会走一次有界的窄窗口拉取（已带 socket 超时 + 总墙钟上限 + shutdown(wait=False)）。
        gap = 0
        logger.info("[refresh] 离线模式：只补算聚合，不重拉、不联网补 zt_pool")
    logger.info("[refresh] v2 增量刷新区间 %s ~ %s（预热从 %s 起，refresh_days=%d）",
                since.date(), end, fetch_from, gap)

    if args.zt_only:
        # 既有表里 limit_up/connect_hl/zt_fail_ratio 等列对近端窗口应取**真实涨停池**，
        # 而不是离线反推的近似值。reconstruct=False → 不做全市场扫描，只打
        # 近约 15 个交易日的 zt_pool（有界小请求）；广度家数缺省为 NaN，merge 时保留基表原值。
        logger.info("[refresh] zt-only 模式：只拉近端真实涨停池，不重算广度、不做全市场扫描")
        zt = build_shepherd_history(start_date=fetch_from, end_date=end,
                                    reconstruct=False, enrich_network=True)
        if zt is None or zt.empty:
            logger.error("[refresh] zt_pool 未取到任何数据，放弃（不改动基表）")
            return 1
        zt = zt.copy()
        zt["date"] = pd.to_datetime(zt["date"], errors="coerce")
        zt = zt.dropna(subset=["date"])
        zt = zt[zt["date"] >= since]
        has_lu = zt["limit_up"].notna().sum() if "limit_up" in zt.columns else 0
        logger.info("[refresh] 真实涨停池覆盖 %d 天（limit_up 非空 %d 天）", len(zt), has_lu)
        recent = zt
    else:
        recent = build_shepherd_history(start_date=fetch_from, end_date=end,
                                        reconstruct=True, refresh_days=gap,
                                        enrich_network=not args.offline)
    if recent is None or recent.empty:
        logger.error("[refresh] 未取到任何数据，放弃（不改动基表）")
        return 1
    recent = recent.copy()
    recent["date"] = pd.to_datetime(recent["date"], errors="coerce")
    recent = recent[recent["date"] >= since]
    _before = len(recent)
    recent = drop_breadthless_new_dates(recent, base)
    if len(recent) != _before:
        logger.info("[refresh] 丢弃 %d 行无广度数据的空白日期（典型：盘前的当天）",
                    _before - len(recent))
    logger.info("[refresh] 刷新得到 %d 行：%s ~ %s",
                len(recent),
                recent["date"].min().date() if len(recent) else "-",
                recent["date"].max().date() if len(recent) else "-")
    if recent.empty:
        logger.error("[refresh] 刷新区间为空，放弃（不改动基表）")
        return 1
    covered = recent["up_count"].notna().sum()
    logger.info("[refresh] 其中 up_count 非空 %d/%d 天", covered, len(recent))

    # 漂移可观测（T-1282）：默认不覆盖，但「源变了」必须留痕，否则数据质量问题
    # 会静默沉淀成历史刻度。--zt-only / --overwrite 会真覆盖，这里同时提示影响。
    # offline 例外：它是「反推近似值 vs 基表真实涨停池」的预期差异（实测 174 处），
    # 逐条 warning 只会淹没真正的源漂移，降为一行 info。
    will_overwrite = bool(args.overwrite or args.zt_only)
    drift = detect_drift(base, recent)
    if drift and args.offline:
        logger.info("[refresh] 离线反推值与基表 %d 处不同（预期：近似 vs 真实涨停池，不覆盖）",
                    len(drift))
    elif drift:
        logger.warning("[refresh] 检出 %d 处历史值漂移（%s）:", len(drift),
                       "将覆盖" if will_overwrite else "默认不覆盖，仅告警")
        for d in drift[:20]:
            logger.warning("[refresh]   %s %-14s %s -> %s (%.1f%%)",
                           d["date"], d["column"], d["old"], d["new"], d["rel"] * 100)
        if len(drift) > 20:
            logger.warning("[refresh]   ... 另有 %d 处（详见日志）", len(drift) - 20)
    else:
        logger.info("[refresh] 与基表重叠日期无数值漂移")

    merged = merge_recent(base, recent[recent.columns.intersection(
        set(base.columns) | set(recent.columns))], overwrite=will_overwrite)
    added = len(merged) - len(base)
    logger.info("[refresh] 合并后 %d 行（新增 %d，%s %d 行）",
                len(merged), added,
                "覆盖" if will_overwrite else "沿用基表值（未改）",
                len(recent) - max(added, 0))

    if args.dry_run:
        logger.info("[refresh] dry-run，不落盘")
        print(merged.tail(12).to_string(index=False))
        return 0

    atomic_to_csv(merged, args.csv, encoding="utf-8-sig")
    logger.info("[refresh] 已写入 %s", args.csv)
    if not args.no_mirror and args.mirror:
        os.makedirs(os.path.dirname(args.mirror), exist_ok=True)
        atomic_to_csv(merged, args.mirror, encoding="utf-8-sig")
        logger.info("[refresh] 耐久镜像已更新 %s", args.mirror)
    _write_drift_log(drift, since, will_overwrite)
    print(merged.tail(12).to_string(index=False))
    # 挂起防护（T-324）：至此 CSV 与耐久镜像均已 atomic_to_csv 原子落盘且日志确认，
    # 业务产出完整；直接 os._exit 绕过解释器退出阶段（atexit / executor-manager join）
    # 实测偶发的驻留挂起。失败路径（return 1）不在此处，由头部 faulthandler 兜底。
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
