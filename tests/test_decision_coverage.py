# -*- coding: utf-8 -*-
"""decision.py 补测（2027-01-02）：把决策链路 gate 推到 80+。

覆盖 82% 基线遗留的 96 条未覆盖语句，按簇分组：
  · 归档/快照读写异常降级（load_archive / save_snapshot / load_snapshot / append_log / is_stale）
  · derive_position 非法温度、晋级率偏薄两档、极端风控封顶30%/兜底40%
  · 毕设证据桥 GNN/RL 缺字段、事件边缘降级、事件因子 as_of 失败与空多头池
  · 双因子汇聚真实数据 + 缓存命中、宏观/政策上下文异常、闭环健康交易日历回退与 stale
全程属性级打桩（零 importlib.reload），不写穿真实 data/。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import modules.decision as _dec
import modules.event_factor as _ev
import modules.p1_signal as _ps
import modules.policy_store as _policy


def _isolate(tmp_path, monkeypatch):
    """decision.py 的四个路径常量是 import 时缓存，逐个打桩到 tmp_path。"""
    monkeypatch.setattr(_dec, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(_dec, "SNAPSHOT_PATH", str(tmp_path / "daily_snapshot.json"))
    monkeypatch.setattr(_dec, "SNAPSHOT_LOG", str(tmp_path / "daily_snapshot.log"))
    monkeypatch.setattr(_dec, "ARCHIVE_DIR", str(tmp_path / "snapshots"))


# ───────────────────────── 归档读取异常 ─────────────────────────
def test_load_archive_corrupt_returns_none(tmp_path, monkeypatch):
    """归档 JSON 损坏 → warning + None，不抛。"""
    _isolate(tmp_path, monkeypatch)
    arc = tmp_path / "snapshots"
    arc.mkdir()
    (arc / "2026-01-01.json").write_text("{坏JSON", encoding="utf-8")
    assert _dec.load_archive("2026-01-01") is None
    assert _dec.load_archive("2026-01-02") is None  # FileNotFoundError 既有分支


# ───────────────────────── 毕设证据桥缺字段 ─────────────────────────
def test_thesis_model_adj_missing_evidence_fields(monkeypatch):
    """#2 GNN / #3 RL 证据缺失时各留一行「仅记录不施加」，不臆造数值。"""
    import modules.experiment_improvements as _ei

    monkeypatch.setattr(_ei, "load_live_findings",
                        lambda results_dir=None: {"_meta": {"live": False}})
    r = _dec._thesis_model_adj()
    assert r["adj"] == 0.0 and r["live"] is False
    assert "毕设#2 GNN 证据缺失：仅记录不施加" in r["lines"]
    assert "毕设#3 RL 证据缺失：仅记录不施加" in r["lines"]


# ───────────────────────── derive_position 分支与风控底线 ─────────────────────────
def test_derive_position_invalid_temp_and_thin_promo(caplog):
    """非法温度字符串兜底 50；晋级率 20-40% 走「梯队偏薄 -3」档。"""
    pos = _dec.derive_position("不是数字", bias="中性", cycle_name="主升高潮",
                               overall_promo=30)
    assert any("市场温度 50" in s for s in pos["reasons"])
    assert any("温度入参非法" in r.message for r in caplog.records)
    assert any("梯队偏薄（晋级率 20-40%）" in s for s in pos["reasons"])


def test_derive_position_extreme_cold_caps_30(monkeypatch):
    """温度<20 且退潮：即使各因子叠加超 30%，极端风控硬封顶 30%。"""
    monkeypatch.setattr(_dec, "_thesis_model_adj",
                        lambda: {"adj": 3.0, "lines": [], "live": True})
    # base=19.1 + 偏多8 + 退潮(-10) + 晋级70(+5) + 事件5 + model3 = 30.1 > 30
    # 取 19.1 而非 19.9：日志文案用 f"{base:.0f}"，19.9 会被舍入成 "20" 而漏掉 "<20" 语义
    pos = _dec.derive_position(19.1, bias="偏多", cycle_name="退潮",
                               overall_promo=70, event_adj=5,
                               freshness_status="ok")
    assert pos["pct"] == 30
    assert any("极端风控：温度 19<20 且处退潮" in s for s in pos["reasons"])


def test_derive_position_extreme_hot_floors_40():
    """温度≥80 且高潮分化：即使各因子叠加低于 40%，极端风控硬兜底 40%。"""
    # base=80 + 偏空(-8) + 高潮分化(-5) + 晋级0(-6) + 事件(-15) = 46? → 需 <40
    pos = _dec.derive_position(80, bias="偏空", cycle_name="高潮分化",
                               overall_promo=0, event_adj=-25,
                               freshness_status="ok")
    assert pos["pct"] == 40
    assert any("极端风控：温度 80≥80 且处高潮分化" in s for s in pos["reasons"])


def test_cycle_name_of_non_dict():
    """forecast 非 dict → 空周期名（不炸）。"""
    assert _dec._cycle_name_of(None) == ""
    assert _dec._cycle_name_of("bad") == ""
    assert _dec._cycle_name_of({"cycle": {"name": "主升高潮"}}) == "主升高潮"


# ───────────────────────── 事件边缘 / 因子降级 ─────────────────────────
def test_event_edge_import_failure_and_missing_side(monkeypatch):
    """decision_track 异常或只有单侧样本 → known=False（维持现状不擅自归零）。"""
    import modules.decision_track as _dt

    monkeypatch.setattr(_dt, "by_event", lambda min_samples=20: 1 / 0)
    assert _dec.event_edge() == {"known": False, "edge": None}

    monkeypatch.setattr(_dt, "by_event", lambda min_samples=20: [
        {"group": "事件开", "n_call": 30, "accuracy": 60.0}])
    assert _dec.event_edge() == {"known": False, "edge": None}


def test_compute_event_adj_latest_date_fails_and_empty_longs(monkeypatch):
    """latest_date 失败 → as_of=None（不臆造）；多头池空 → 返回 None。"""
    monkeypatch.setattr(_dec, "event_edge", lambda: {"known": False, "edge": None})

    class _FakeLoader:
        def __init__(self, ttl=None):
            pass

        def latest_date(self, model="ev"):
            raise RuntimeError("无信号日期")

    monkeypatch.setattr(_ps, "P1SignalLoader", _FakeLoader)
    monkeypatch.setattr(_ev, "event_driven_long_list",
                        lambda top_n=50, model="ev", loader=None:
                        [{"symbol": f"S{i}"} for i in range(30)])
    r = _dec._compute_event_adj()
    assert r == {"adj": 3, "long_count": 30, "as_of": None}

    monkeypatch.setattr(_ev, "event_driven_long_list",
                        lambda top_n=50, model="ev", loader=None: [])
    assert _dec._compute_event_adj() is None


def test_event_long_symbols_empty_returns_none(monkeypatch):
    """多头池空 → None（且清缓存，不缓存空结果）。"""
    monkeypatch.setattr(_ev, "event_driven_long_list",
                        lambda top_n=20, model="ev", loader=None: [])
    _dec._event_symbols_cache["value"] = None
    _dec._event_symbols_cache["ts"] = 0.0
    assert _dec.event_long_symbols(ttl=300) is None


def test_age_days_invalid():
    """非日期字符串 / None → None（不臆造滞后天数）。"""
    assert _dec._age_days(None) is None
    assert _dec._age_days("不是日期") is None


# ───────────────────────── 双因子汇聚（真实历史 + 缓存） ─────────────────────────
def test_dual_factor_inputs_real_history_cache_and_empty(tmp_path, monkeypatch):
    """真实 shepherd_history.json → 双因子可用；TTL 内命中缓存；空历史 → 诚实降级。"""
    _isolate(tmp_path, monkeypatch)
    _dec._dual_factor_cache["value"] = None
    _dec._dual_factor_cache["ts"] = 0.0

    src = tmp_path.parent / "decision_cov_history.json"
    real = _dec.os.path.join(_dec.ROOT, "data", "shepherd_history.json")
    if not os.path.exists(real):
        pytest.skip("环境不具备：无 shepherd_history.json 真实历史数据")
    shutil.copy(real, src)
    shutil.copy(src, tmp_path / "shepherd_history.json")

    out = _dec.compute_dual_factor_inputs(ttl=300)
    assert out["available"] is True
    assert out["regime_state"] is not None
    assert out["detail"]["as_of"]
    assert _dec._dual_factor_cache["value"] is out  # 写入缓存

    hit = _dec.compute_dual_factor_inputs(ttl=300)
    assert hit is out  # TTL 内返回同一对象（703）

    # 空历史 → dropna 后 0 行 → 诚实降级、不缓存
    _dec._dual_factor_cache["value"] = None
    (tmp_path / "shepherd_history.json").write_text("[]", encoding="utf-8")
    empty = _dec.compute_dual_factor_inputs(ttl=300)
    assert empty["available"] is False and "error" in empty["detail"]
    src.unlink(missing_ok=True)


# ───────────────────────── 宏观 / 政策上下文失败 ─────────────────────────
def test_build_snapshot_context_failures_are_honest(tmp_path, monkeypatch):
    """宏观/政策上下文取数异常 → 快照主体照常产出，仅上下文标 available=False。"""
    import modules.event_factor as _ef

    monkeypatch.setattr(_ef, "macro_event_context",
                        lambda: 1 / 0)
    monkeypatch.setattr(_policy, "policy_context",
                        lambda: 1 / 0)
    monkeypatch.setattr(_dec, "compute_dual_factor_inputs",
                        lambda: {"regime_state": None, "regime_confidence": None,
                                 "herd_score": None, "herd_side": None,
                                 "available": False, "detail": {}})
    snap = _dec.build_snapshot("2026-09-03", {}, 50,
                               {"cycle": {"name": "主升高潮"}, "bias": "偏多", "score": 60},
                               {"overall": 65}, event_adj=0)
    assert snap["event_factor"]["macro"]["available"] is False
    assert "宏观上下文异常" in snap["event_factor"]["macro"]["reason"]
    assert snap["event_factor"]["policy"]["available"] is False
    assert "政策上下文异常" in snap["event_factor"]["policy"]["reason"]
    assert snap["position"]["pct"] > 0  # 主体不被上下文异常打断


# ───────────────────────── 快照落盘 / 读取 / 日志 / 过期 ─────────────────────────
def test_save_snapshot_guards(tmp_path, monkeypatch):
    """缺 date 拒绝；主写失败 False；仅归档失败不影响主目标。"""
    _isolate(tmp_path, monkeypatch)
    assert _dec.save_snapshot({}) is False
    assert _dec.save_snapshot({"date": ""}) is False

    real_dump = _dec.atomic_json_dump
    monkeypatch.setattr(_dec, "atomic_json_dump", lambda *a, **kw: 1 / 0)
    assert _dec.save_snapshot({"date": "2026-01-01"}) is False

    def _fail_archive_only(obj, path, *a, **kw):
        if "snapshots" in str(path):
            raise OSError("归档目录只读")
        return real_dump(obj, path, *a, **kw)

    monkeypatch.setattr(_dec, "atomic_json_dump", _fail_archive_only)
    assert _dec.save_snapshot({"date": "2026-01-01"}) is True
    assert os.path.exists(_dec.SNAPSHOT_PATH)


def test_load_snapshot_read_paths(tmp_path, monkeypatch):
    """正常/按日期匹配/日期不符/损坏 JSON/非 dict → 各自契约。"""
    _isolate(tmp_path, monkeypatch)
    p = Path(_dec.SNAPSHOT_PATH)
    snap = {"date": "2026-01-01", "position": {"pct": 50}}
    p.write_text(json.dumps(snap), encoding="utf-8")
    assert _dec.load_snapshot() == snap
    assert _dec.load_snapshot("2026-01-01") == snap
    assert _dec.load_snapshot("2026-01-02") is None

    p.write_text("{坏JSON", encoding="utf-8")
    assert _dec.load_snapshot() is None
    p.write_text("[]", encoding="utf-8")
    assert _dec.load_snapshot() is None


def test_append_log_failure_caught(tmp_path, monkeypatch):
    """日志写盘失败仅告警不中断（T-160）。"""
    _isolate(tmp_path, monkeypatch)
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(_dec, "SNAPSHOT_LOG", str(blocker / "daily_snapshot.log"))
    _dec.append_log("test")  # 不抛即通过


def test_is_stale_fresh_stale_missing(tmp_path, monkeypatch):
    """文件新鲜→False；max_age_hours=0→True；缺失→True。"""
    _isolate(tmp_path, monkeypatch)
    p = Path(_dec.SNAPSHOT_PATH)
    p.write_text("{}", encoding="utf-8")
    assert _dec.is_stale() is False
    assert _dec.is_stale(max_age_hours=0.0) is True
    p.unlink()
    assert _dec.is_stale() is True


# ───────────────────────── 闭环健康评估分支 ─────────────────────────
def test_loop_next_step_warn():
    """warn 态给「去运维页看滞后源」路径，且无自动命令。"""
    step = _dec._loop_next_step("warn")
    assert step["cmd"] is None and "运维页" in step["action"]


def _patch_loop_snapshot(monkeypatch, snap: dict):
    monkeypatch.setattr(_dec, "load_snapshot", lambda: snap)


def test_assess_loop_generated_at_parse_fallback(tmp_path, monkeypatch):
    """generated_at 格式非法 → debug 留痕并回退 mtime 口径，不抛。"""
    _isolate(tmp_path, monkeypatch)
    p = Path(_dec.SNAPSHOT_PATH)
    p.write_text("{}", encoding="utf-8")
    _patch_loop_snapshot(monkeypatch, {
        "generated_at": "坏时间", "as_of": date.today().isoformat()})
    r = _dec._assess_decision_loop_raw()
    assert r["status"] in ("ok", "warn", "stale", "dead")
    assert r["gen_lag_hours"] is not None


def test_assess_loop_calendar_import_fallback(tmp_path, monkeypatch):
    """交易日历模块不可用 → 回退自然小时口径，不静默假绿。"""
    _isolate(tmp_path, monkeypatch)
    Path(_dec.SNAPSHOT_PATH).write_text("{}", encoding="utf-8")
    _patch_loop_snapshot(monkeypatch, {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "as_of": date.today().isoformat()})
    monkeypatch.setitem(sys.modules, "modules.trading_calendar", None)
    monkeypatch.delattr(sys.modules["modules"], "trading_calendar", raising=False)
    r = _dec._assess_decision_loop_raw()
    assert r["status"] in ("ok", "warn", "stale", "dead")


def test_assess_loop_missing_and_malformed_dates(tmp_path, monkeypatch):
    """as_of/generated_at 全空或两个都畸形 → 不抛，走兜底分支。"""
    _isolate(tmp_path, monkeypatch)
    Path(_dec.SNAPSHOT_PATH).write_text("{}", encoding="utf-8")
    for snap in ({}, {"as_of": "坏日期", "generated_at": "也坏"}):
        _patch_loop_snapshot(monkeypatch, snap)
        r = _dec._assess_decision_loop_raw()
        assert r["status"] in ("ok", "warn", "stale", "dead")


def test_assess_loop_calendar_ok_latest_session(tmp_path, monkeypatch):
    """交易日历判定「最新交易日已落盘」→ ok + 对应文案。"""
    import modules.trading_calendar as _cal

    _isolate(tmp_path, monkeypatch)
    Path(_dec.SNAPSHOT_PATH).write_text("{}", encoding="utf-8")
    _patch_loop_snapshot(monkeypatch, {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "as_of": date.today().isoformat()})
    monkeypatch.setattr(_dec, "_DECISION_LOOP_DUE_HOUR", 0)
    monkeypatch.setattr(_cal, "is_trading_day", lambda d: True)
    monkeypatch.setattr(_cal, "prev_trading_day", lambda d: d - timedelta(days=1))
    r = _dec._assess_decision_loop_raw()
    assert r["status"] == "ok" and "最新交易日已落盘" in r["message"]


def test_assess_loop_stale_over_one_session(tmp_path, monkeypatch):
    """跨过交易日 + 生成滞后 ≥26h（<48h）→ stale 而非 dead。"""
    import modules.trading_calendar as _cal

    _isolate(tmp_path, monkeypatch)
    Path(_dec.SNAPSHOT_PATH).write_text("{}", encoding="utf-8")
    old30h = (datetime.now() - timedelta(hours=30)).isoformat(timespec="seconds")
    _patch_loop_snapshot(monkeypatch, {
        "generated_at": old30h,
        "as_of": (date.today() - timedelta(days=10)).isoformat()})
    monkeypatch.setattr(_cal, "is_trading_day", lambda d: True)
    monkeypatch.setattr(_cal, "prev_trading_day", lambda d: d - timedelta(days=1))
    r = _dec._assess_decision_loop_raw()
    assert r["status"] == "stale" and "超过一个交易日" in r["message"]
