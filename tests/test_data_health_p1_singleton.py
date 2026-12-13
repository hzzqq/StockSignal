"""P1 loader 单例复用守卫（T-1294）。

真实缺陷：`_p1_event_latest_date` 每次 `new P1SignalLoader()`，而 loader 的 ttl 缓存
是**实例级**的 → 缓存从未生效，每次都要扫描目录 + 解析 11MB 的 `signal_ev*.json`。
实测单次 1.8s，而 `/diagnostics` 一次请求会调用两次 `health_rows`，端点因此稳定在
2.8~3.2s。修法是进程内复用同一个 loader（到期重建）。

本守卫钉住四条语义，防止以后又改回「每次新建」：
  1. 连续两次取截止日只构造一次 loader；
  2. TTL 到期后重建（不是永久单例，避免永远看不到 P1 换文件）；
  3. latest_date 原样透传，不加工；
  4. 构造/读取异常时返回 None（不编造日期），且异常不写坏缓存。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import modules.data_health as dh  # noqa: E402


class _FakeLoader:
    made = 0
    raises = None
    value = "2026-12-11"

    def __init__(self, source_dirs=None, ttl=None):
        type(self).made += 1
        self.ttl = ttl
        if type(self).raises:
            raise type(self).raises

    def latest_date(self, model):
        assert model == "ev", f"取截止日应只用 ev 模型，实际 {model}"
        if type(self).raises:
            raise type(self).raises
        return type(self).value


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    _FakeLoader.made = 0
    _FakeLoader.raises = None
    _FakeLoader.value = "2026-12-11"
    monkeypatch.setattr(dh, "_P1_LOADER", {"loader": None, "ts": 0.0})
    import modules.p1_signal as p1

    monkeypatch.setattr(p1, "P1SignalLoader", _FakeLoader)
    yield
    monkeypatch.setattr(dh, "_P1_LOADER", {"loader": None, "ts": 0.0})


def test_reuses_single_loader_across_calls():
    """连续两次取截止日只构造一次 loader —— 这正是修复前 1.8s×2 的来源。"""
    assert dh._p1_event_latest_date() == "2026-12-11"
    assert dh._p1_event_latest_date() == "2026-12-11"
    assert _FakeLoader.made == 1, f"期望复用单例，实际构造 {_FakeLoader.made} 次"


def test_rebuilds_after_ttl(monkeypatch):
    """TTL 到期必须重建：永久单例会让 P1 换文件名后再也发现不了。"""
    dh._p1_event_latest_date()
    assert _FakeLoader.made == 1
    ttl = dh.TTL_TIERS["sentiment"]
    dh._P1_LOADER["ts"] = time.time() - ttl - 1  # 人为把上次构造时间调旧
    dh._p1_event_latest_date()
    assert _FakeLoader.made == 2, "TTL 过期后应重建 loader"


def test_passes_through_latest_date():
    _FakeLoader.value = "2026-01-02"
    assert dh._p1_event_latest_date() == "2026-01-02"


def test_returns_none_on_failure_without_poisoning_cache():
    """异常时返回 None（不编造日期），且下次仍会重新尝试而不是缓存坏结果。"""
    _FakeLoader.raises = RuntimeError("信号目录不可读")
    assert dh._p1_event_latest_date() is None
    _FakeLoader.raises = None
    assert dh._p1_event_latest_date() == "2026-12-11"


def test_health_rows_uses_singleton():
    """端到端：health_rows 两次调用也只构造一次 loader（对 /ops 与 /diagnostics 同时生效）。

    不 patch assess_all_sources：那会绕过 source_as_of，测不到真实调用链。
    其它源读的是本机 data/，读不到也只是 None（模块自带容错）。
    """
    dh.health_rows()
    dh.health_rows()
    assert _FakeLoader.made == 1, f"health_rows 未复用单例，构造 {_FakeLoader.made} 次"
