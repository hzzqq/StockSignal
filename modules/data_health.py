# -*- coding: utf-8 -*-  # noqa: UP009
"""决策依赖的「全数据源健康」注册表与统一新鲜度判定。

背景（承接「数据新鲜度守卫」capstone，自找缺口 S9）：
    此前的守卫只覆盖「牧羊人情绪 + P1 事件因子」两个源。但决策闭环实际还依赖
    连板晋级率、事件池、市场温度缓存、今日快照等源——它们一旦陈旧，面板同样是
    「拿旧数据当当日结论」却零提示。本模块把**所有**决策相关源登记成一张表，
    各自抽取真实数据截止日（内容优先、文件 mtime 兜底），统一交给 ``assess_freshness``
    判定，做到「任一源陈旧 → 整体告警」。

设计要点：
- 抽取器全部惰性 + 容错：任一源读不到/解析失败都返回 ``None``（status=unknown），
  绝不因单源异常让整个健康看板崩掉。
- 内容优先：能直接从数据里拿到真实截止日（如 CSV 末行日期、信号 latest_date、
  快照 date 字段）就用它；拿不到才退到文件 mtime（mtime 只代表「文件更新过」，
  不代表「数据日期」，故标 unknown 风险更低时仍按 mtime 提示而非静默）。
- P1 事件因子复用 ``P1SignalLoader`` 的内容 latest_date（与 event_position_adj 同源）。
  ⚠️ 口径纠偏（T-1294）：loader 的 ttl 缓存是**实例级**的，每次 new 一个实例等于缓存
  从未生效——必须复用进程内单例，详见 ``_p1_event_latest_date``。
- 本模块不触网、只读本地文件，离线可跑；CI / 用户均可 `python scripts/check_data_health.py`。
"""
from __future__ import annotations

import csv
import json
import logging
import os
from datetime import datetime

from modules.cache_utils import TTL_TIERS  # R-14
from modules.decision import assess_freshness

logger = logging.getLogger(__name__)

# 项目根 / data 目录（data_health.py 在 modules/ 下，根在上两级）
_PROJECT_ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
_DATA_DIR = os.path.join(_PROJECT_ROOT, "data")


# ───────────────────────── 各类抽取器（惰性 + 容错） ─────────────────────────
def _csv_last_date_col(path: str, col: int = 0) -> str | None:
    """CSV 末行第 ``col`` 列的日期（兼容 ``YYYY-MM-DD`` 与 ``YYYY-MM-DD HH:MM:SS``）。"""
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:  # noqa: UP015
            rows = list(csv.reader(f))
        if len(rows) < 2:
            return None
        val = (rows[-1][col] or "").strip()
        return val[:10] if val else None
    except Exception as e:  # noqa: BLE001
        logger.warning("[data_health] CSV 末行日期读取失败，回退 mtime: %s", e)
        return None


def _json_date_field(path: str, field: str) -> str | None:
    """JSON 文件的某个日期字段（取前 10 位）。"""
    try:
        with open(path, "r", encoding="utf-8") as f:  # noqa: UP015
            d = json.load(f)
        v = d.get(field)
        return str(v)[:10] if v else None
    except Exception as e:  # noqa: BLE001
        logger.warning("[data_health] JSON 字段 %s 日期读取失败，回退 mtime: %s", field, e)
        return None


def _mtime_date(path: str) -> str | None:
    """文件 mtime 作为「最后更新日」兜底（仅代表文件被改写过）。"""
    try:
        if not os.path.exists(path):
            return None
        return datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d")
    except Exception as e:  # noqa: BLE001
        logger.warning("[data_health] 文件 mtime 读取失败: %s: %s", path, e)
        return None


# ───────────────────────── 缓存库体积体检（T-272⑤） ─────────────────────────
# clean_cache.py 有过 shepherd_cache 317M/5547 文件的膨胀前科；cache.db /
# market_cache.db 均可再生（删除后首次取数自动重建），体积超限只软告警不判
# fail——体积大≠数据错，属卫生问题。评估结论：market_cache **不并入** cache.db
# （分档 TTL 语义独立、随 SS_DATA_DIR 隔离口径一致，合并增加主库耦合无实益）。
CACHE_DB_LIMIT_MB = 200.0


def cache_db_footprint(limit_mb: float = CACHE_DB_LIMIT_MB) -> list[dict]:
    """两个可再生缓存 SQLite 的文件体积体检（T-272⑤，纯只读、离线可跑）。

    :returns: [{name, path, size_mb, status, note}]；status ∈ ok|over|missing|unknown。
    路径按 SS_DATA_DIR（测试隔离）或项目 data/ 推导；config 自定义库路径时按
    默认位置估算（如实按估算口径理解，非精确审计）。

    PG 部署下旁路缓存库建在同一 PG 实例，本地文件体积口径不适用：本地文件不存在
    时如实标 unknown（不谎报 missing / 0）；SQLite 路径行为完全不变。
    """
    from backend.db_dialect import Dialect, current_dialect
    pg_deploy = current_dialect() is Dialect.POSTGRESQL
    base = os.environ.get("SS_DATA_DIR") or _DATA_DIR
    out = []
    for name in ("cache.db", "market_cache.db"):
        p = os.path.join(base, name)
        entry = {"name": name, "path": p, "size_mb": None, "status": "missing",
                 "note": "尚未生成（首次取数后自动创建，属正常）"}
        try:
            if os.path.exists(p):
                size_mb = round(os.path.getsize(p) / 1048576, 1)
                entry["size_mb"] = size_mb
                if size_mb > limit_mb:
                    entry["status"] = "over"
                    entry["note"] = (f"超过 {limit_mb}MB 软阈值，可用 "
                                     f"`python scripts/clean_cache.py --dry-run` 评估清理")
                else:
                    entry["status"] = "ok"
                    entry["note"] = "体积正常（可再生，误删后自动重建）"
            elif pg_deploy:
                entry["status"] = "unknown"
                entry["note"] = "PG 部署下缓存库位于同一 PG 实例，本地文件体积口径不适用"
        except OSError as e:
            entry["status"] = "unknown"
            entry["note"] = f"体积读取失败: {e}"
        out.append(entry)
    return out


def _json_max_date(path: str) -> str | None:
    """JSON 内容最大日期（内容优先，取不到退回文件 mtime）。

    兼容两种落盘形态：``{日期: {...}}`` 字典键（如连板历史）或
    ``[{"date": ...}, ...]`` 记录数组。取内容日期而非 mtime，是因为 mtime 只代表
    「文件被改写」——同目录/同文件被无关写入触碰时会虚报「新鲜」。
    """
    try:
        with open(path, "r", encoding="utf-8") as f:  # noqa: UP015
            data = json.load(f)
        dates: list[str] = []
        if isinstance(data, dict):
            for k, v in data.items():
                if isinstance(k, str) and len(k) >= 10:
                    dates.append(k)
                if isinstance(v, dict) and v.get("date"):
                    dates.append(str(v["date"]))
        elif isinstance(data, list):
            for it in data:
                if isinstance(it, dict) and it.get("date"):
                    dates.append(str(it["date"]))
        norm = [str(d)[:10] for d in dates if d]
        if norm:
            return max(norm)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[data_health] %s 内容日期读取失败，回退文件 mtime（可能误报新鲜）: %s", path, exc)
    return _mtime_date(path)


def _sqlite_col_max_date(path: str, table: str, col: str = "date",
                         bypass_env: str | None = None) -> str | None:
    """SQLite 表某日期列的**内容**最大值（取不到退回文件 mtime）。

    针对「同一 DB 被多写者共享」的源（如 ``market_cache.db`` 既存指标缓存、又被
    健康观测表写入）：mtime 会被无关写入不断刷新 → **假新鲜**，必须读内容日期。
    标识符白名单校验，非法表/列直接返回 mtime（不拼进 SQL）。

    ``bypass_env`` 给定时，连接目标由方言层解析（模块级 env 或 DATABASE_URL=PG），
    并跳过 ``os.path.exists(path)`` 前置——PG 部署下本地文件不存在是正常现象。
    未给定时保留原 sqlite3 行为，一字不改（默认零回归）。
    """
    import re as _re
    if not (_re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table or "")
            and _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", col or "")):
        return _mtime_date(path)
    try:
        if bypass_env:
            from backend.db_dialect import open_connection, resolve_bypass_url
            with open_connection(resolve_bypass_url(bypass_env, path)) as conn:
                row = conn.execute(f"SELECT MAX({col}) FROM {table}").fetchone()
        else:
            import sqlite3
            if not os.path.exists(path):
                return None
            with sqlite3.connect(path) as conn:
                row = conn.execute(f"SELECT MAX({col}) FROM {table}").fetchone()
        if row and row[0]:
            return str(row[0])[:10]
    except Exception as exc:  # noqa: BLE001
        logger.warning("[data_health] %s 表 %s 内容日期读取失败，回退文件 mtime（可能误报新鲜）: %s", path, table, exc)
    return _mtime_date(path)


# ── P1 loader 单例（T-1294）──
# 缺陷实证：此前 _p1_event_latest_date 每次都 new P1SignalLoader()，而 loader 的 ttl 缓存
# 是**实例级**的（self._cache / self._files）；新实例等于缓存从未生效，每次都要
# discover_source_dirs + 扫描目录 + 解析 11MB 的 signal_ev*.json，实测单次 1.8s。
# 而 /diagnostics 一次请求会调用两次 health_rows（freshness + refresh_plan），
# 于是 2.8~3.2s 的端点耗时几乎全由它贡献。
# 修法：进程内复用同一个 loader；到期（TTL_TIERS["sentiment"]=300s）重建一次，
# 既能重新扫描目录（P1 换文件名也能发现），又保留 loader 内部的 mtime 实时刷新。
_P1_LOADER: dict[str, object] = {"loader": None, "ts": 0.0}


def _p1_event_latest_date() -> str | None:
    """P1 事件信号真实数据截止日（内容 latest_date，与决策同源）。"""
    try:
        import time as _t

        from modules.p1_signal import P1SignalLoader

        ttl = TTL_TIERS["sentiment"]
        now = _t.time()
        loader = _P1_LOADER.get("loader")
        if loader is None or (now - float(_P1_LOADER.get("ts") or 0.0)) > ttl:
            loader = P1SignalLoader(ttl=ttl)
            _P1_LOADER["loader"] = loader
            _P1_LOADER["ts"] = now
        return loader.latest_date("ev")
    except Exception:  # noqa: BLE001
        return None  # ui_audit_exempt(T-239R2): except 内优雅降级哨兵-已审


def _track_last_scored_date() -> str | None:
    """校准回测样本（prediction_log）最近一次成功打分的日期——校准证据的「数据截止日」。

    这是决策闭环的「第二层」数据依赖：决策输入源（牧羊人/P1/…）陈旧会让仓位失真，
    而**校准证据源**陈旧会让 CYCLE_ADJ 补丁基于过期回测被误采纳。两者都必须入守卫。
    """
    try:
        from modules.decision_track import last_scored_date
        return last_scored_date()
    except Exception:  # noqa: BLE001
        return None  # ui_audit_exempt(T-239R2): except 内优雅降级哨兵-已审


# ───────────────────────── 决策数据源注册表 ─────────────────────────
# kind 决定抽取方式；path 用于 csv/json/mtime；col/field 用于字段定位。
DATA_SOURCES: list[dict] = [
    {"key": "shepherd_sentiment", "name": "牧羊人情绪", "kind": "csv_last_date",
     "path": os.path.join(_DATA_DIR, "shepherd_history.csv"), "col": 0},
    {"key": "p1_event", "name": "P1 事件因子", "kind": "p1_latest_date", "path": None},
    {"key": "ladder", "name": "连板晋级率", "kind": "json_max_date",
     "path": os.path.join(_DATA_DIR, "shepherd_ladder_history.json")},
    {"key": "event_pool", "name": "事件池", "kind": "csv_last_date",
     "path": os.path.join(_DATA_DIR, "events.csv"), "col": 0},
    # 市场温度：内容日期取自 market_indicator_cache.date。**不可用 mtime**——
    # 同一 market_cache.db 还被 data_source_health 观测表高频写入，mtime 恒为「今天」＝假新鲜。
    {"key": "market_temp", "name": "市场温度缓存", "kind": "sqlite_col_max_date",
     "path": os.path.join(_DATA_DIR, "market_cache.db"),
     "table": "market_indicator_cache", "col": "date",
     "bypass_env": "SS_MARKET_CACHE_URL"},
    {"key": "daily_snapshot", "name": "今日快照", "kind": "json_date_field",
     "path": os.path.join(_DATA_DIR, "daily_snapshot.json"), "field": "date"},
    # 校准证据源：prediction_log 最近一次打分日（与决策输入源同等重要，须入守卫）
    {"key": "calibration_evidence", "name": "校准回测样本", "kind": "track_last_scored",
     "path": None},
]


def source_as_of(entry: dict) -> str | None:
    """按注册表条目抽取单一源的真实数据截止日。"""
    k = entry.get("kind")
    if k == "csv_last_date":
        return _csv_last_date_col(entry["path"], entry.get("col", 0))
    if k == "json_date_field":
        return _json_date_field(entry["path"], entry.get("field"))
    if k == "p1_latest_date":
        return _p1_event_latest_date()
    if k == "track_last_scored":
        return _track_last_scored_date()
    if k == "json_max_date":
        return _json_max_date(entry["path"])
    if k == "sqlite_col_max_date":
        return _sqlite_col_max_date(entry["path"], entry.get("table", ""),
                                    entry.get("col", "date"),
                                    entry.get("bypass_env"))
    if k == "mtime":
        return _mtime_date(entry["path"])
    return None


def assess_all_sources() -> dict:
    """汇总全部决策数据源的新鲜度，返回 ``assess_freshness`` 同构结果。

    ``sources`` 字段为 ``{源名: {as_of, lag_days, status}}``，可直接渲染成健康看板。
    任一源抽取失败 → 该源 status=unknown，但不影响其它源的判定。
    """
    sources = {e["name"]: source_as_of(e) for e in DATA_SOURCES}
    return assess_freshness(sources)


def health_rows() -> list[dict]:
    """看板友好的逐源行：``[{key, name, as_of, lag_days, status}]``。"""
    fr = assess_all_sources()
    rows: list[dict] = []
    for e in DATA_SOURCES:
        s = fr["sources"].get(e["name"], {})
        rows.append({
            "key": e["key"],
            "name": e["name"],
            "as_of": s.get("as_of"),
            "lag_days": s.get("lag_days"),
            "status": s.get("status", "unknown"),
        })
    return rows


# ───────────────────────── 刷新注册表（陈旧→可一键刷新，绝不伪造成功） ─────────────────────────
# 守卫的最后一环：只「暴露滞后」不「自动刷新」＝闭环没真正活起来。
# 这里登记每个源「怎么刷新」，CLI 据此生成去重命令清单 / 尝试执行。
# mode:
#   live     —— 需联网，在本仓可直接跑（沙箱无网会失败，如实报 failed，不伪造成功）
#   external —— 数据来自独立仓库（P1-QuantFactor），本仓无入口，需跨仓流水线
# 注意：当前本仓所有刷新路径都依赖联网/跨仓（market_temp 的 refresh_all_indicators
#       底层走 akshare；shepherd/ladder/snapshot 走 daily_snapshot 联网抓取；
#       event_pool 走 refresh_event_db 抓东财）。沙箱内均会失败——这是诚实现实，
#       不是 bug。CLI --exec 在真机/CI（有网）才会真正刷新成功。
REFRESH_COMMANDS: dict[str, dict] = {
    "daily_snapshot": {
        "cmd": "python scripts/daily_snapshot.py",
        "mode": "live",
        "covers": ["shepherd_sentiment", "ladder", "daily_snapshot"],
        "desc": "抓今日牧羊人指标+连板梯队+推导仓位并落盘（一条命令覆盖 3 源）",
    },
    "event_pool": {
        "cmd": "python scripts/refresh_event_db.py",
        "mode": "live",
        "covers": ["event_pool"],
        "desc": "重抓东方财富新闻→情感分析→追加入库 events.csv",
    },
    "market_temp": {
        # ⚠️ 必须走 `-m modules._refresh_runner`（自带 __main__ 守卫）。
        # 原写法用 `python -c` 内联调用 refresh_all_indicators：Windows spawn 下
        # -c 代码会成为子进程的 __main__ 且无守卫 → 递归重跑 → 进程炸弹。
        "cmd": "python -m modules._refresh_runner --force",
        "mode": "live",
        "covers": ["market_temp"],
        "desc": "重算市场温度/驱动指标缓存（底层走 akshare，需联网）",
    },
    "p1_event": {
        "cmd": ("# 生成仍在独立仓库 P1-QuantFactor（sj 空间）；本仓负责拉取并体检自托管副本：\n"
                "python scripts/p1_sync_daily.py --once      # 同步 + 体检 + 状态快照 data/p1_sync_status.json\n"
                "python scripts/p1_sync_daily.py --status    # 只看健康，不跑同步\n"
                "# 守护线程默认随后端启动；STOCKSIGNAL_ENABLE_P1_SYNC_SCHEDULER=0 可关"),
        "mode": "external",
        "covers": ["p1_event"],
        "desc": "事件因子信号由独立仓库 P1-QuantFactor 生成；本仓经 p1_sync 日常同步拉取副本，并做结构与新鲜度体检",
    },
    "calibration_evidence": {
        "cmd": "python scripts/daily_snapshot.py --score-only",
        "mode": "live",
        "covers": ["calibration_evidence"],
        "desc": "重新给历史预测打次日涨跌分，刷新校准回测样本 prediction_log（不抓数据）",
    },
}
# 源 key -> 刷新命令 id（与 REFRESH_COMMANDS 对齐）
_SOURCE_REFRESH: dict[str, str] = {
    e["key"]: cid for cid, c in REFRESH_COMMANDS.items()
    for e in DATA_SOURCES if e["key"] in c["covers"]
}


def build_refresh_plan(stale_only: bool = True) -> list[dict]:
    """生成刷新计划（去重）。

    返回 ``[{cmd_id, cmd, mode, desc, covers:[源名], stale_sources:[源名]}]``，
    每个刷新命令只出现一次；``stale_sources`` 为该命令覆盖范围内**当前陈旧或停更**的源。
    ``stale_only=False`` 时连「新鲜」的覆盖源也列入 covers 但 stale_sources 仍只含陈旧的。

    注意：判定"是否需要刷新"同时纳入 **stalled**（停更，见 detect_stall）——一个源可能
    lag 还没到 stale 阈值（今天只有 5 天），但 as_of 已连续多日冻结，属"正在坏掉"，
    也应进入刷新计划并提前告警（不等它彻底 stale 才处理）。
    """
    rows = health_rows_enriched()
    by_key = {r["key"]: r for r in rows}
    plan: list[dict] = []
    seen: set[str] = set()
    for cid, c in REFRESH_COMMANDS.items():
        covers_names = [_name_of_key(k) for k in c["covers"]]

        def _is_actionable(k: str) -> bool:
            b = by_key.get(k, {})
            return bool(b.get("status") == "stale" or b.get("stalled"))

        stale_names = [n for k, n in zip(c["covers"], covers_names) if _is_actionable(k)]  # noqa: B905
        if stale_only and not stale_names:
            continue
        if cid in seen:
            continue
        seen.add(cid)
        plan.append({
            "cmd_id": cid,
            "cmd": c["cmd"],
            "mode": c["mode"],
            "desc": c["desc"],
            "covers": covers_names,
            "stale_sources": stale_names,
        })
    return plan


def _name_of_key(key: str) -> str:
    for e in DATA_SOURCES:
        if e["key"] == key:
            return e["name"]
    return key


# ───────────────────────── 源停更检测（Direction #2，区别于 lag-based stale） ─────────────────────────
# 痛点：assess_freshness 只按「as_of 距今天数」判 stale；但一个源"今天 lag=5(还 warn)、
# 却已连续 5 天没推进过 as_of"这种"正在冻结"的状态，靠 lag 看不出来——要等 lag 滚到 8 才报警。
# 停更检测 = 拿"该源历史上最后推进到哪天"和"今天"比：冻结超过 STALL_DAYS 天即 stalled，
# 不等它变成 stale 就提前告警（对应掘金/米筐的"数据质量/Point-in-Time"严谨性）。
STALL_DAYS = 5  # 同一 as_of 冻结超过该自然日数 → 判定停更(stalled)，提前于 stale 报警

_HEALTH_TABLE = "data_source_health"


def _health_db_path() -> str:
    return os.path.join(_DATA_DIR, "market_cache.db")


def _open_market_cache():
    """打开市场缓存库连接（方言单一真源）。

    模块级 env ``SS_MARKET_CACHE_URL`` 显式指定（PG 连接串或 sqlite:// URL）优先；
    否则跟随 ``DATABASE_URL``（PG 时旁路表建在同一 PG 库内）；否则回落默认 SQLite
    文件路径（生产默认行为，零变化）。PG 分支由 db_dialect 处理：连接失败显式抛错，
    绝不静默回退 SQLite。
    """
    from backend.db_dialect import open_connection, resolve_bypass_url
    return open_connection(resolve_bypass_url("SS_MARKET_CACHE_URL", _health_db_path()))


def _ensure_health_table() -> None:
    try:
        from backend.db_dialect import autoincrement_pk, bypass_dialect
        # SQLite 下产出与改前逐字节一致："id INTEGER PRIMARY KEY AUTOINCREMENT"
        pk_def = autoincrement_pk(
            bypass_dialect("SS_MARKET_CACHE_URL", _health_db_path()), "id")
        with _open_market_cache() as conn:
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS {_HEALTH_TABLE} ("
                f" {pk_def},"
                " source_key TEXT NOT NULL,"      # 源 key（与 DATA_SOURCES 对齐）
                " observed_at TEXT NOT NULL,"      # 观测写入时间（真实时刻）
                " as_of TEXT,"                     # 该源当时的真实数据截止日
                " status TEXT,"
                " lag_days INTEGER)"
            )
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{_HEALTH_TABLE}_key_obs"
                f" ON {_HEALTH_TABLE}(source_key, observed_at)"
            )
    except Exception as e:  # noqa: BLE001
        logger.warning("[data_health] 观测表初始化失败（健康观测历史将缺失）: %s", e)


def record_health_observation(rows: list[dict] | None = None) -> int:
    """把当前逐源健康快照落盘（供停更检测/趋势）。返回写入行数。

    失败（无写权限/锁）静默返回 0，绝不因「记录失败」影响看板/决策渲染。
    """
    rows = rows if rows is not None else health_rows()
    _ensure_health_table()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    n = 0
    try:
        with _open_market_cache() as conn:
            for r in rows:
                conn.execute(
                    f"INSERT INTO {_HEALTH_TABLE}"
                    "(source_key, observed_at, as_of, status, lag_days) VALUES (?,?,?,?,?)",
                    (r["key"], now, r.get("as_of"), r.get("status"), r.get("lag_days")),
                )
                n += 1
    except Exception as e:  # noqa: BLE001 — 不影响看板渲染（仍返 0），但必须留痕：
        # 观测写失败连续发生会让 detect_stall 因无观测历史而失明（T-239 第一轮 R-H1）
        logger.warning("[data_health] 健康观测落盘失败（本次 %d 行未记录）: %s: %s",
                       len(rows), type(e).__name__, e)
        return 0
    return n


def detect_stall(key: str | None = None) -> dict:
    """返回各源停更状态：``{key: {stalled, frozen_days, last_as_of, last_advanced_at}}``。

    ``stalled=True`` 当且仅当：该源有观测历史、其 ``as_of`` **最后一次变大（推进）**的那次
    观测距今 ≥``STALL_DAYS``，且历史最大 ``as_of`` 仍早于今天（确实没推进到今日）。

    与 lag-based ``stale`` 的区别：``stale`` 只看「as_of 距今天数」，一个日更源冻结 5 天
    时 lag 也才 5（还没到 stale 阈值）就已经是「正在坏掉」；本函数按「停更」提前告警。
    观测窗口内 as_of 从未推进时，退化为从**首次观测**算起（否则永远不报警）。
    无历史/异常 → 该源 ``stalled=False``（不误报）；单源查询可用 ``key`` 缩小范围。
    """
    _ensure_health_table()
    keys = [key] if key else [e["key"] for e in DATA_SOURCES]
    out: dict = {}
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        with _open_market_cache() as conn:
            for k in keys:
                # 必须按时间**升序**回溯：要找的是「as_of 最后一次变大」发生在哪一次观测。
                # 若按 DESC 走，第一次命中 max_as_of 的就是最新一次观测，frozen 会退化成
                # 「距上次观测天数」——那就不是"停更"而是"多久没看"，会漏判正在冻结的源。
                cur = conn.execute(
                    f"SELECT observed_at, as_of FROM {_HEALTH_TABLE}"
                    " WHERE source_key=? ORDER BY observed_at ASC",
                    (k,),
                )
                rows = cur.fetchall()
                if not rows:
                    out[k] = {"stalled": False, "frozen_days": None,
                              "last_as_of": None, "last_advanced_at": None}
                    continue
                last_advance_date: str | None = None
                first_obs_date: str | None = None
                prev_asof: str | None = None
                max_as_of: str | None = None
                for obs, ao in rows:
                    obs_date = (obs or "")[:10]
                    if first_obs_date is None and obs_date:
                        first_obs_date = obs_date
                    if ao and (max_as_of is None or ao > max_as_of):
                        max_as_of = ao
                    # 只有 as_of 严格变大才算「推进」，冻结/回退都不更新 last_advance
                    if prev_asof is None or (ao or "") > (prev_asof or ""):
                        last_advance_date = obs_date
                    prev_asof = ao
                # 全程 as_of 从未推进（观测窗口内一直是同一个日期）→ 从首次观测算起，
                # 否则一个"一开始就冻结"的源会因为 last_advance 永远等于最新观测而永不报警。
                ref_date = last_advance_date or first_obs_date
                frozen = None
                if ref_date:
                    try:
                        frozen = (datetime.now() - datetime.strptime(
                            ref_date, "%Y-%m-%d")).days
                    except Exception:  # noqa: BLE001
                        frozen = None
                stalled = bool(
                    ref_date and frozen is not None
                    and frozen >= STALL_DAYS
                    and (max_as_of or "") < today
                )
                out[k] = {"stalled": stalled, "frozen_days": frozen,
                          "last_as_of": max_as_of, "last_advanced_at": last_advance_date}
    except Exception:  # noqa: BLE001
        for k in keys:
            out.setdefault(k, {"stalled": False, "frozen_days": None,
                               "last_as_of": None, "last_advanced_at": None})
    return out


def health_rows_enriched() -> list[dict]:
    """``health_rows`` + 每源 ``stalled``/``frozen_days`` 标记（供 SLA 看板/报警）。"""
    rows = health_rows()
    stalls = detect_stall()
    for r in rows:
        s = stalls.get(r["key"], {})
        r["stalled"] = s.get("stalled", False)
        r["frozen_days"] = s.get("frozen_days")
        r["last_as_of"] = s.get("last_as_of")
    return rows


# ───────────────── 牧羊人历史主档完整性（T-1286）─────────────────
# 背景：T-1282 让「历史值漂移」可告警，但结果只写日志，没人会去翻。
# 这里把「漂移记录 + 主档/镜像是否一致」整理成面板可读结构。
# 诚实语义：读不到的字段一律 None（未知），绝不用 0 或空串冒充。
_SHEPHERD_DRIFT_LOG = "shepherd_drift_log.json"


def _file_stats(path: str) -> dict:
    """文件行数与末行日期；不存在/读失败如实返回 exists/rows=None。"""
    out = {"exists": False, "rows": None, "last_date": None, "size_bytes": None}
    if not os.path.exists(path):
        return out
    out["exists"] = True
    try:
        out["size_bytes"] = os.path.getsize(path)
    except OSError as e:
        logger.warning("[data_health] 读取文件大小失败: %s", e)
    out["last_date"] = _csv_last_date_col(path)
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:  # noqa: UP015
            n = sum(1 for _ in csv.reader(f))
        out["rows"] = max(n - 1, 0)  # 去掉表头
    except Exception as e:  # noqa: BLE001
        logger.warning("[data_health] CSV 行数读取失败（保持 None 不补 0）: %s", e)
    return out


def shepherd_history_health(csv_path: str | None = None,
                            mirror_path: str | None = None,
                            drift_log_path: str | None = None) -> dict:
    """牧羊人历史主档与 git 镜像的完整性快照（纯只读、离线可跑）。

    覆盖三件事：
      1. 主档 ``data/shepherd_history.csv`` 的行数 / 末行日期 / 体积；
      2. 耐久镜像 ``backups/shepherd_history_restored.csv`` 是否与主档一致——
         ``data/`` 被 gitignore，镜像坏了就没有异地副本；
      3. 最近一次刷新检出的漂移（由 refresh 脚本落盘），让「源在变」这件事可见。

    :returns: ``{available, csv, mirror, synced, drift, reason}``；
        ``synced`` 为 ``None`` 表示无法判定（任一侧不可读），**不谎报 True**。
    """
    base = os.environ.get("SS_DATA_DIR") or _DATA_DIR
    csv_p = csv_path or os.path.join(base, "shepherd_history.csv")
    mirror_p = mirror_path or os.path.join(_PROJECT_ROOT, "backups",
                                           "shepherd_history_restored.csv")
    drift_p = drift_log_path or os.path.join(base, _SHEPHERD_DRIFT_LOG)

    csv_stats = _file_stats(csv_p)
    mirror_stats = _file_stats(mirror_p)

    if not (csv_stats["exists"] or mirror_stats["exists"]):
        return {
            "available": False, "csv": csv_stats, "mirror": mirror_stats,
            "synced": None, "drift": None,
            "reason": "主档与镜像均不存在（数据尚未生成或路径不可达）",
        }

    # 三要素全等才算一致；任一为 None → 无法判定（返 None 而不是 False）
    if (csv_stats["rows"] is None or mirror_stats["rows"] is None):
        synced = None
    else:
        synced = (
            csv_stats["rows"] == mirror_stats["rows"]
            and csv_stats["last_date"] == mirror_stats["last_date"]
            and csv_stats["size_bytes"] == mirror_stats["size_bytes"]
        )

    drift = None
    if os.path.exists(drift_p):
        try:
            with open(drift_p, "r", encoding="utf-8") as f:  # noqa: UP015
                d = json.load(f)
            if isinstance(d, dict):
                drift = {
                    "checked_at": d.get("checked_at"),
                    "since": d.get("since"),
                    "overwrite": d.get("overwrite"),
                    "count": d.get("count"),
                    "items": d.get("items") or [],
                }
        except Exception as e:  # noqa: BLE001
            logger.warning("[data_health] 漂移记录解析失败: %s", e)

    return {
        "available": True,
        "csv": csv_stats,
        "mirror": mirror_stats,
        "synced": synced,
        "drift": drift,
        "reason": None,
    }


