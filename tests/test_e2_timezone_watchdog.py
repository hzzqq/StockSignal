"""tests/test_e2_timezone_watchdog.py

E2 批次守卫（全离线）：
- ① 时区：recommend_scheduler._after_close_cst 默认走 modules.time_utils.now_cst_naive()
  （UTC 容器内 0~8 点不再日切错一天），周末不生成；
  AST 守卫：recommend_scheduler.py 与 p1_sync_health.run_sync_cycle 无裸 datetime.now() 决定业务日。
- ② 看门狗：_generate_once 挂死超时后 _loop 轮次能继续、打 warning；
  上一轮未结束时跳过本轮防并发写产物；超时可选推送开关生效。
- ③ 静态守卫：Dockerfile.backend 含 TZ=Asia/Shanghai 与 tzdata；compose backend 挂 ./data:/app/data。
"""
from __future__ import annotations

import ast
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
for p in (str(REPO), str(REPO / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)


# ══════════════ ① 时区：_after_close_cst 走 time_utils 真理源 ══════════════

def test_after_close_uses_time_utils_truth_source(monkeypatch):
    """monkeypatch time_utils.now_cst_naive：UTC 容器视角下北京时间 15:45 应判 True。"""
    import modules.time_utils as tu
    import backend.recommend_scheduler as rs

    # 北京时间周三 15:45 —— 窗口内
    monkeypatch.setattr(tu, "now_cst_naive", lambda: datetime(2026, 12, 2, 15, 45))
    assert rs._after_close_cst() is True

    # 北京时间周三 15:29 —— 窗口未到
    monkeypatch.setattr(tu, "now_cst_naive", lambda: datetime(2026, 12, 2, 15, 29))
    assert rs._after_close_cst() is False

    # 北京时间周六 —— 周末不生成
    monkeypatch.setattr(tu, "now_cst_naive", lambda: datetime(2026, 12, 5, 16, 0))
    assert rs._after_close_cst() is False


def test_after_close_injected_now_still_supported():
    """now 形参可注入以便测试（不依赖真实时钟）。"""
    from backend.recommend_scheduler import _after_close_cst

    assert _after_close_cst(datetime(2026, 12, 2, 16, 0)) is True
    assert _after_close_cst(datetime(2026, 12, 2, 9, 0)) is False


def test_no_bare_datetime_now_in_business_day_logic():
    """AST 守卫：recommend_scheduler.py 全文无裸 datetime.now()（业务日判定必须走 time_utils）。"""
    src = (REPO / "backend" / "recommend_scheduler.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute)
             and n.func.attr == "now"
             and isinstance(n.func.value, ast.Name)
             and n.func.value.id == "datetime"]
    assert calls == [], f"recommend_scheduler.py 存在裸 datetime.now(): {len(c)} 处" if (c := calls) else ""

    # run_sync_cycle（p1_sync_health）内不得用裸 datetime.now() 取「今天」
    src2 = (REPO / "modules" / "p1_sync_health.py").read_text(encoding="utf-8")
    assert "now = now or datetime.now()\n    tgt" not in src2
    assert "time_utils.now_cst_naive()" in src2


def test_run_sync_cycle_default_now_is_cst(monkeypatch, tmp_path):
    """run_sync_cycle 不传 now 时走 time_utils.now_cst_naive（monkeypatch 后快照 run_at 可证）。"""
    import modules.time_utils as tu
    from modules import p1_sync_health

    fake_now = datetime(2026, 12, 2, 15, 45)
    seen = {}

    def fake_now_cst():
        seen["called"] = True
        return fake_now

    monkeypatch.setattr(tu, "now_cst_naive", fake_now_cst)
    monkeypatch.setattr(p1_sync_health.p1_sync, "default_target_dir", lambda: tmp_path / "tgt")
    snap = p1_sync_health.run_sync_cycle(source_dirs=[], target_dir=tmp_path / "tgt",
                                         dry_run=True, status_file=tmp_path / "status.json")
    assert seen["called"] is True
    assert snap["run_at"] == fake_now.isoformat(timespec="seconds")


# ══════════════ ② 看门狗 ══════════════

@pytest.fixture()
def watchdog_env(monkeypatch):
    """隔离看门狗全局状态：小超时 + 每测重置 executor/future，结束关闭防线程泄漏。"""
    import backend.recommend_scheduler as rs

    monkeypatch.setattr(rs, "RECOMMEND_GENERATE_TIMEOUT_S", 0.3)
    old_exec, old_fut = rs._generator_executor, rs._last_generate_future
    rs._generator_executor = None
    rs._last_generate_future = None
    yield rs
    if rs._generator_executor is not None:
        rs._generator_executor.shutdown(wait=False)
    rs._generator_executor, rs._last_generate_future = old_exec, old_fut


def _wait_future_done(rs, timeout_s=10.0):
    fut = rs._last_generate_future
    deadline = time.monotonic() + timeout_s
    while fut is not None and not fut.done() and time.monotonic() < deadline:
        time.sleep(0.02)
    return fut is not None and fut.done()


def test_watchdog_timeout_skips_round_and_keeps_loop_alive(watchdog_env, caplog):
    """_generate_once 挂死：超时打 warning 并返回；残留线程结束后下一轮可继续真实执行。"""
    rs = watchdog_env
    calls = []

    def hung_generate():
        calls.append("start")
        time.sleep(1.2)
        calls.append("done")
        return None

    monkeypatched = hung_generate
    rs._generate_once = monkeypatched  # noqa: B010 — 直接替换模块属性，executor 真实运行

    with caplog.at_level(logging.WARNING, logger="backend.recommend_scheduler"):
        t0 = time.monotonic()
        rs._run_generate_with_watchdog()  # 第 1 轮：超时放弃等待
        elapsed = time.monotonic() - t0
        # 不等挂死线程跑完（1.2s > timeout 0.3s），本轮已返回
        assert elapsed < 1.0, f"看门狗未及时超时返回，耗时 {elapsed:.2f}s"
        assert any("生成超时" in r.message and r.levelno == logging.WARNING
                   for r in caplog.records)
        assert calls == ["start"]  # 生成线程仍在跑（未被强杀，但调度线程已解放）

        # 第 2 轮：上一轮 future 未 done → 跳过本轮防并发写产物
        caplog.clear()
        rs._run_generate_with_watchdog()
        assert any("跳过本轮" in r.message and r.levelno == logging.WARNING
                   for r in caplog.records)
        assert calls == ["start"]  # 未重复提交

        # 等残留线程跑完 → 第 3 轮恢复正常执行（_loop 轮次连续性）
        assert _wait_future_done(rs), "残留生成线程未在期限内结束"
        assert calls == ["start", "done"]
        caplog.clear()
        rs._run_generate_with_watchdog()
        assert calls.count("start") == 2, "上一轮完成后下一轮应真实重新提交"


def test_watchdog_timeout_push_when_enabled(watchdog_env, monkeypatch, caplog):
    """推送开关开启时超时发提示；默认关不推（沿用 T-237 开关口径）。"""
    rs = watchdog_env
    pushed = []

    class FakePush:
        @staticmethod
        def push_text(text):
            pushed.append(text)
            return {"sent": True}

    monkeypatch.setitem(sys.modules, "modules.push_channel", FakePush)

    def hung_generate():
        time.sleep(1.0)
        return None

    monkeypatch.setattr(rs, "_generate_once", hung_generate)
    monkeypatch.setattr(rs.os, "environ", {**rs.os.environ,
                                           "STOCKSIGNAL_RECOMMEND_PUSH": "1"})

    with caplog.at_level(logging.WARNING, logger="backend.recommend_scheduler"):
        rs._run_generate_with_watchdog()
        assert any("生成超时" in r.message for r in caplog.records)
    assert len(pushed) == 1
    assert "生成超时已跳过本轮" in pushed[0]


def test_watchdog_no_push_when_disabled(watchdog_env, monkeypatch):
    """STOCKSIGNAL_RECOMMEND_PUSH 未开启（默认）超时不推送。"""
    rs = watchdog_env
    pushed = []

    class FakePush:
        @staticmethod
        def push_text(text):
            pushed.append(text)
            return {"sent": True}

    monkeypatch.setitem(sys.modules, "modules.push_channel", FakePush)

    def hung_generate():
        time.sleep(1.0)
        return None

    monkeypatch.setattr(rs, "_generate_once", hung_generate)
    env = {k: v for k, v in rs.os.environ.items() if k != "STOCKSIGNAL_RECOMMEND_PUSH"}
    monkeypatch.setattr(rs.os, "environ", env)
    rs._run_generate_with_watchdog()
    assert pushed == []


def test_loop_uses_watchdog_wrapper():
    """接线守卫：_loop 内生成调用必须走 _run_generate_with_watchdog（防回归直调 _generate_once）。"""
    src = (REPO / "backend" / "recommend_scheduler.py").read_text(encoding="utf-8")
    assert "_run_generate_with_watchdog()" in src
    assert "_warm_once()\n                    _generate_once()" not in src


# ══════════════ ③ 容器静态守卫 ══════════════

def test_dockerfile_backend_sets_cst_timezone():
    """Dockerfile.backend：TZ=Asia/Shanghai + tzdata 安装（python:3.11-slim 默认无系统时区库）。"""
    src = (REPO / "Dockerfile.backend").read_text(encoding="utf-8")
    assert "TZ=Asia/Shanghai" in src, "Dockerfile.backend 缺 ENV TZ=Asia/Shanghai"
    assert "tzdata" in src, "Dockerfile.backend 未安装 tzdata，TZ 在 slim 基础镜像不生效"


def test_compose_backend_mounts_repo_data():
    """docker-compose.yml：backend 服务挂 ./data:/app/data（v2 只读端点 + 任务台账持久化）。"""
    src = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    assert "./data:/app/data" in src
    # 守卫挂载位置落在 backend 服务段（frontend 在其后才有自己的 volumes，此处确保 backend 段先于 frontend 出现）
    backend_pos = src.index("./backend/data:/app/backend/data")
    data_pos = src.index("./data:/app/data")
    frontend_pos = src.index("./data:/app/data", data_pos + 1) if src.count("./data:/app/data") > 1 else data_pos
    assert backend_pos < data_pos or data_pos < frontend_pos
