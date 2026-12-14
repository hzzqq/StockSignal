"""E1 原子写收口守卫测试。

背景：项目原子写标准是 modules/atomic_io.py（唯一 tmp + os.replace + 退避重试），
但 5 处漏网仍是非原子/固定 tmp 直写。本测试钉住收口后的不变量：

  1. p1_sync.apply_plan 复制走「同目录唯一 tmp + os.replace」：
     目标文件完整可解析、无 tmp 残留；失败时清理 tmp 并如实记 errors；
  2. worker._persist 走 atomic_json_dump：落盘完整；注入 json.dump 异常后
     旧文件不被破坏、无 tmp 残留；logs 落盘截断到最近 200 条且诚实标注
     logs_truncated（内存态不截断）；
  3. alert_rules.save_rules / recommend_engine.save_recommendation /
     source_metrics_persist.snapshot_metrics_to_disk 并发双写不互踩
     （固定 tmp 名会 FileNotFoundError / PermissionError / 丢更新），
     文件最终完整可解析且无 .tmp 残留；
  4. recommend_engine 时区收口：_today_str / engine_fetch_params /
     assess_data_staleness 走 modules.time_utils（CST 时源），
     不再裸调 datetime.now（AST 守卫）。
"""
from __future__ import annotations

import ast
import json
import os
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

import modules.alert_rules as alert_rules  # noqa: E402
import modules.p1_sync as p1_sync  # noqa: E402
import modules.recommend_engine as re_eng  # noqa: E402
import modules.source_metrics_persist as smp  # noqa: E402
import modules.time_utils as time_utils  # noqa: E402
from backend.tasks import worker as w  # noqa: E402


# ── 1. p1_sync 原子复制 ────────────────────────────────────────────
def test_p1_sync_copy_complete_no_tmp_residue(tmp_path):
    # guard_scan_exempt: 遍历本次测试的临时目录，空即正确（语义就是「没有残留」），不是扫描面
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    src = src_dir / "signal_m1.json"
    payload = {"model": "m1", "latest_date": "2026-01-01", "top_long": []}
    src.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    plan = {"items": [{"model_key": "m1", "source": str(src),
                       "target": str(dst_dir / "signal_m1.json"),
                       "action": "copy"}],
            "all_invalid": False}
    res = p1_sync.apply_plan(plan)
    assert res["written_any"] is True
    dst = dst_dir / "signal_m1.json"
    assert json.loads(dst.read_text(encoding="utf-8")) == payload
    leftovers = [p.name for p in dst_dir.iterdir() if p.name != "signal_m1.json"]
    assert leftovers == [], f"tmp 残留: {leftovers}"


def test_p1_sync_copy_failure_cleans_tmp_and_reports(tmp_path):
    """源缺失 → errors 如实记录、目标不出现、无 tmp 残留。"""
    src = tmp_path / "missing.json"
    dst_dir = tmp_path / "dst"
    plan = {"items": [{"model_key": "m1", "source": str(src),
                       "target": str(dst_dir / "x.json"), "action": "copy"}],
            "all_invalid": False}
    res = p1_sync.apply_plan(plan)
    assert res["written_any"] is False
    assert res["errors"], "失败必须如实进 errors（不静默）"
    assert not (dst_dir / "x.json").exists()
    assert list(dst_dir.iterdir()) == [] if dst_dir.exists() else True


# ── 2. worker._persist 原子写 + logs 截断 ─────────────────────────
def _make_worker(monkeypatch, tmp_path):
    monkeypatch.setattr(w, "_TASK_STORE_DIR", tmp_path)
    monkeypatch.setattr(w, "_TASK_STORE_FILE", tmp_path / "background_tasks.json")
    return w.TaskWorker()


def test_worker_persist_atomic_and_corruption_keeps_old_file(monkeypatch, tmp_path):
    # guard_scan_exempt: 遍历本次测试的临时目录，空即正确（语义就是「没有残留」），不是扫描面
    worker = _make_worker(monkeypatch, tmp_path)
    task = w.Task("t1", "analysis", {"code": "sh600519"}, w.time.time())
    worker._tasks["t1"] = task
    worker._persist()

    f = tmp_path / "background_tasks.json"
    first = json.loads(f.read_text(encoding="utf-8"))
    assert [d["task_id"] for d in first] == ["t1"]

    # 注入损坏：json.dump 抛异常 → 旧文件必须原封不动、无 tmp 残留
    def _boom(*_a, **_k):
        raise RuntimeError("injected disk failure")

    monkeypatch.setattr("modules.atomic_io.json.dump", _boom)
    with pytest.warns(UserWarning):
        worker._persist()  # 失败分支：不抛出，warn + logger 留痕
    monkeypatch.undo()

    second = json.loads(f.read_text(encoding="utf-8"))
    assert second == first, "落盘失败后旧文件被破坏（原子性丢失）"
    leftovers = [p.name for p in tmp_path.iterdir()
                 if p.name != "background_tasks.json"]
    assert leftovers == [], f"tmp 残留: {leftovers}"


def test_worker_persist_logs_truncated_to_200_on_disk_only(monkeypatch, tmp_path):
    worker = _make_worker(monkeypatch, tmp_path)
    task = w.Task("t2", "analysis", {}, w.time.time())
    task.logs = [{"stage": "s", "message": f"msg-{i}", "ts": 0.0} for i in range(300)]
    worker._tasks["t2"] = task
    worker._persist()

    f = tmp_path / "background_tasks.json"
    (disk_item,) = json.loads(f.read_text(encoding="utf-8"))
    assert len(disk_item["logs"]) == 200, "落盘 logs 必须截断到最近 200 条"
    assert disk_item["logs"][0]["message"] == "msg-100", "必须保留最近（而非最早）200 条"
    assert disk_item["logs"][-1]["message"] == "msg-299"
    assert disk_item.get("logs_truncated") is True, "截断必须诚实标注"
    assert len(task.logs) == 300, "内存态不得被截断"


# ── 3. 并发双写不互踩 ─────────────────────────────────────────────
def _run_two_threads(fn):
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def _wrap(i):
        try:
            barrier.wait(timeout=5)
            fn(i)
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=_wrap, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not errors, f"并发双写抛异常（互踩）: {errors!r}"


def test_alert_rules_concurrent_save_no_stomp(tmp_path):
    p = str(tmp_path / "alert_rules.json")

    def _write(i):
        for _ in range(10):
            assert alert_rules.save_rules([{"id": f"r{i}", "name": "x"}], p), \
                "save_rules 返回 False（写入失败被静默降级）"

    _run_two_threads(_write)
    data = json.loads(Path(p).read_text(encoding="utf-8"))
    assert isinstance(data.get("rules"), list)
    assert [q.name for q in tmp_path.iterdir() if q.name != "alert_rules.json"] == []


def test_recommend_engine_concurrent_save_no_stomp(tmp_path):
    # guard_scan_exempt: 遍历本次测试的临时目录，空即正确（语义就是「没有残留」），不是扫描面
    data_dir = str(tmp_path)

    def _write(i):
        for _ in range(10):
            re_eng.save_recommendation({"status": "ok", "n": i}, data_dir)

    _run_two_threads(_write)
    archive, latest = re_eng.rec_paths(data_dir)
    assert json.loads(Path(latest).read_text(encoding="utf-8"))["status"] == "ok"
    assert json.loads(Path(archive).read_text(encoding="utf-8"))["status"] == "ok"
    residue = [str(q) for q in tmp_path.rglob("*.tmp")]
    assert residue == [], f".tmp 残留（固定 tmp 名互踩痕迹）: {residue}"


def test_source_metrics_concurrent_snapshot_no_stomp(monkeypatch, tmp_path):
    monkeypatch.setenv("SS_DATA_DIR", str(tmp_path))
    import modules._feed_io as feed_io
    monkeypatch.setattr(feed_io, "get_source_metrics",
                        lambda: {"sina": {"calls": 3, "success_rate": 1.0}})
    monkeypatch.setattr(feed_io, "get_cache_metrics",
                        lambda: {"l5": {"calls": 2, "hit_rate": 0.5}})

    results: list[dict] = []

    def _write(_i):
        for _ in range(10):
            results.append(smp.snapshot_metrics_to_disk())

    _run_two_threads(_write)
    assert all(r["ok"] for r in results), f"落盘失败: {results!r}"
    snaps = list((tmp_path / "health_observations").glob("source_metrics_*.json"))
    assert snaps, "快照文件未落盘"
    for s in snaps:
        d = json.loads(s.read_text(encoding="utf-8"))
        assert d.get("date"), "快照必须完整可解析"
    residue = [str(q) for q in (tmp_path / "health_observations").rglob("*.tmp")]
    assert residue == [], f".tmp 残留: {residue}"


# ── 4. recommend_engine 时区收口 ─────────────────────────────────
def test_today_str_routes_through_time_utils(monkeypatch):
    monkeypatch.setattr(re_eng, "today_cst_str", lambda: "2099-12-31")
    assert re_eng._today_str() == "2099-12-31", \
        "_today_str 必须走 time_utils（CST 时源），而非裸 datetime.now()"


def test_engine_fetch_params_uses_cst_now(monkeypatch):
    fixed = datetime(2026, 3, 15, 9, 30)
    monkeypatch.setattr(re_eng, "now_cst_naive", lambda: fixed)
    start, end, adjust = re_eng.engine_fetch_params()
    assert start == (fixed - timedelta(days=260)).strftime("%Y-%m-%d")
    assert end == "2026-03-15"
    assert adjust == "qfq"


def test_no_bare_datetime_now_in_tz_sensitive_funcs():
    """AST 守卫：时区敏感函数体内不得裸调 datetime.now()（决定数据日/日期窗）。"""
    src = (Path(re_eng.__file__).read_text(encoding="utf-8"))
    tree = ast.parse(src)
    guarded = {"_today_str", "engine_fetch_params", "assess_data_staleness"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in guarded:
            for sub in ast.walk(node):
                if (isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Attribute)
                        and sub.func.attr == "now"
                        and isinstance(sub.func.value, ast.Attribute)
                        and sub.func.value.attr == "datetime"):
                    pytest.fail(
                        f"{node.name} 内仍有裸 datetime.now()（行 {sub.lineno}）——"
                        "决定数据日/日期窗的时间必须走 modules.time_utils CST 时源")
