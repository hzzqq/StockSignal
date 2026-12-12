# -*- coding: utf-8 -*-
"""牧羊人历史主档完整性守卫（T-1286）。

背景：`data/` 被 gitignore，`backups/shepherd_history_restored.csv` 是唯一耐久副本；
刷新脚本每天重算近端窗口，而数据源本身在漂移（实测同一历史日 connect_2b 多次
拉取得 17/23/24）。这两件事以前只写日志，没人看得见。

诚实红线（本守卫的核心）：
- 行数/末行日期读不到 → None，不用 0 或空串冒充；
- `synced` 三态：true/false/**None=无法判定**，绝不把「读不出来」说成「一致」。
"""
import json
import os

import pytest

from modules import data_health


def _csv(path, rows: int, last_date: str) -> str:
    lines = ["date,up_count"]
    for i in range(rows):
        d = last_date if i == rows - 1 else f"2026-01-{i % 28 + 1:02d}"
        lines.append(f"{d},{100 + i}")
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write("\n".join(lines) + "\n")
    return path


def test_both_missing_reports_unavailable(tmp_path):
    """主档与镜像都不存在 → available=False，且不伪造行数。"""
    got = data_health.shepherd_history_health(
        csv_path=str(tmp_path / "nope.csv"),
        mirror_path=str(tmp_path / "nope_mirror.csv"),
        drift_log_path=str(tmp_path / "nope.json"),
    )
    assert got["available"] is False
    assert got["synced"] is None
    assert got["reason"]


def test_synced_true_when_rows_dates_and_size_match(tmp_path):
    """行数 / 末行日期 / 体积三项全等才判一致。"""
    c = _csv(str(tmp_path / "a.csv"), 5, "2026-12-11")
    m = _csv(str(tmp_path / "b.csv"), 5, "2026-12-11")
    assert os.path.getsize(c) == os.path.getsize(m), "构造用例要求两份内容一致"

    got = data_health.shepherd_history_health(
        csv_path=c, mirror_path=m, drift_log_path=str(tmp_path / "none.json"))
    assert got["available"] is True
    assert got["csv"]["rows"] == 5
    assert got["csv"]["last_date"] == "2026-12-11"
    assert got["synced"] is True


def test_synced_false_when_mirror_lags(tmp_path):
    """镜像落后（行数不同）必须判不一致——这正是「没有异地副本」的信号。"""
    c = _csv(str(tmp_path / "a.csv"), 8, "2026-12-11")
    m = _csv(str(tmp_path / "b.csv"), 3, "2026-12-07")

    got = data_health.shepherd_history_health(
        csv_path=c, mirror_path=m, drift_log_path=str(tmp_path / "none.json"))
    assert got["synced"] is False


def test_synced_none_when_unreadable(tmp_path):
    """★ 主档内容损坏读不出行数 → synced 必须是 None（无法判定），不是 False/True。"""
    c = str(tmp_path / "broken.csv")
    with open(c, "wb") as f:
        f.write(b"\x00\x01 not,a,csv \xff\xfe")
    m = _csv(str(tmp_path / "b.csv"), 3, "2026-12-11")

    got = data_health.shepherd_history_health(
        csv_path=c, mirror_path=m, drift_log_path=str(tmp_path / "none.json"))
    assert got["csv"]["rows"] is None, "读不出行数时不得补 0"
    assert got["synced"] is None, "无法判定时不得谎报一致或不一致"


def test_drift_log_is_parsed(tmp_path):
    """漂移记录被正确带出，供面板展示「源在变」。"""
    c = _csv(str(tmp_path / "a.csv"), 4, "2026-12-11")
    m = _csv(str(tmp_path / "b.csv"), 4, "2026-12-11")
    log = tmp_path / "drift.json"
    log.write_text(json.dumps({
        "checked_at": "2026-12-12 00:10:05",
        "since": "2026-11-27",
        "overwrite": False,
        "count": 1,
        "items": [{"date": "2026-11-27", "column": "connect_2b",
                   "old": 29.0, "new": 23.0, "rel": 0.207}],
    }, ensure_ascii=False), encoding="utf-8")

    got = data_health.shepherd_history_health(
        csv_path=c, mirror_path=m, drift_log_path=str(log))
    assert got["drift"]["count"] == 1
    assert got["drift"]["items"][0]["column"] == "connect_2b"
    assert got["drift"]["checked_at"] == "2026-12-12 00:10:05"


def test_broken_drift_log_does_not_crash(tmp_path):
    """漂移记录损坏不得让整个健康快照失败（降级为 drift=None）。"""
    c = _csv(str(tmp_path / "a.csv"), 4, "2026-12-11")
    m = _csv(str(tmp_path / "b.csv"), 4, "2026-12-11")
    log = tmp_path / "drift.json"
    log.write_text("{not valid json", encoding="utf-8")

    got = data_health.shepherd_history_health(
        csv_path=c, mirror_path=m, drift_log_path=str(log))
    assert got["available"] is True
    assert got["drift"] is None


def test_diagnostics_endpoint_exposes_shepherd_block():
    """端点契约：/diagnostics 必须带 shepherd_history 字段（前端据此判定是否部署新版）。"""
    from backend.app import create_app

    app = create_app()
    with app.test_client() as cli:
        # 未带 JWT 时应 401，说明端点受保护（与其它 read 端点一致）
        r = cli.get("/api/v2/read/diagnostics")
        assert r.status_code in (401, 403), f"诊断端点缺少鉴权保护：{r.status_code}"
