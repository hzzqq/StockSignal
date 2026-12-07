"""analysis 后台任务 payload 契约：include_df 开关不破坏 v1 默认行为。

v2 DeepView 复用 type=analysis 任务，但用不到 365 行日线 df；
payload.include_df=False 时应剔除 df，默认（不传/True）保持 v1 全量结果。
"""
from __future__ import annotations

import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import backend.tasks.worker as worker  # noqa: E402


def _fake_result() -> dict:
    return {
        "ticker": "600519",
        "composite": 60,
        "df": [{"date": "2026-01-01", "close": 1500.0}],
    }


def _patch_analysis(monkeypatch) -> None:
    import modules.analysis_engine as ae
    import modules.fetcher as fetcher_mod

    monkeypatch.setattr(ae, "run_analysis", lambda ticker, fetcher=None: _fake_result())
    monkeypatch.setattr(fetcher_mod, "StockFetcher", lambda: object())


def test_handle_analysis_default_keeps_df(monkeypatch):
    """默认不传 include_df：保持 v1 全量结果（含 df）。"""
    _patch_analysis(monkeypatch)
    out = worker._handle_analysis({"ticker": "600519"})
    assert out["composite"] == 60
    assert "df" in out


def test_handle_analysis_include_df_false_strips_df(monkeypatch):
    """include_df=False：剔除 df 大对象，其余字段原样保留。"""
    _patch_analysis(monkeypatch)
    out = worker._handle_analysis({"ticker": "600519", "include_df": False})
    assert out["composite"] == 60
    assert "df" not in out


def test_handle_analysis_include_df_false_does_not_mutate_cached_source(monkeypatch):
    """include_df=False 不得原地 pop 污染 run_analysis 的 TTL 缓存对象。

    真实故障链：run_analysis 把 result 同一 dict 放进 _ANALYSIS_CACHE；
    若 handler 直接 pop('df')，90 秒内 v1 默认请求会拿到无 df 结果并 KeyError。
    """
    import modules.analysis_engine as ae
    import modules.fetcher as fetcher_mod

    shared = {"ticker": "600519", "composite": 60, "df": [{"date": "2026-01-01"}]}
    monkeypatch.setattr(ae, "run_analysis", lambda ticker, fetcher=None: shared)
    monkeypatch.setattr(fetcher_mod, "StockFetcher", lambda: object())

    stripped = worker._handle_analysis({"ticker": "600519", "include_df": False})
    assert "df" not in stripped
    # 源对象（模拟 TTL 缓存里的那份）必须保持完整
    assert "df" in shared
    # 随后 v1 默认请求仍能拿到 df
    full = worker._handle_analysis({"ticker": "600519"})
    assert "df" in full


def test_load_from_disk_restores_stage_and_logs(tmp_path, monkeypatch):
    """服务重启后，任务详情不能只剩 result；stage 与 timeline 日志必须恢复。"""
    import json
    import time

    store = tmp_path / "tasks.json"
    now = time.time()
    task_id = "t-reload"
    store.write_text(json.dumps([{
        "task_id": task_id,
        "task_type": "analysis",
        "payload": {"ticker": "600519"},
        "created_at": now,
        "updated_at": now,
        "status": "success",
        "progress": 100,
        "stage": "done",
        "logs": [{"stage": "analyze", "message": "步骤1", "ts": now}],
        "result": {"composite": 60},
        "error": None,
    }], ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(worker, "_TASK_STORE_FILE", store)

    w = worker.TaskWorker()
    try:
        state = w.status(task_id)
        assert state is not None
        assert state["stage"] == "done"
        assert state["logs"] and state["logs"][0]["message"] == "步骤1"
    finally:
        w._executor.shutdown(wait=False)
