"""共享 P1 loader 守卫（T-1296）。

背景：``P1SignalLoader`` 的 ttl 缓存是实例级的（self._cache / self._files）。
调用方每次 new 一个实例，缓存就从未生效——每次都要扫描目录 + 解析 11MB 信号文件，
实测单次 1.5~1.8s。同类入口出现过三处（/diagnostics、/ops 的时效、/event-long-list）。

本守卫钉住共享 loader 的四条语义：
  1. 连续调用只构造一次 loader；
  2. TTL 到期后重建（不是永久单例，否则 P1 换文件名后再也发现不了）；
  3. 默认 TTL 取 ``TTL_TIERS["sentiment"]``，与项目档位一致（不写裸数字）；
  4. 事件驱动看多榜确实走共享 loader（不允许回退到直接 new）。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import modules.event_factor as ef  # noqa: E402
import modules.p1_signal as p1  # noqa: E402
from modules.cache_utils import TTL_TIERS  # noqa: E402


class _FakeLoader:
    made = 0
    last_ttl = None

    def __init__(self, source_dirs=None, ttl=None):
        type(self).made += 1
        type(self).last_ttl = ttl
        self.source_dirs = source_dirs or []

    def latest_date(self, model):
        return "2026-12-11"

    def top_long(self, model, n=None):
        return [{"symbol": "sh600519", "pred": 0.02, "rank": 1.0}]


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    _FakeLoader.made = 0
    _FakeLoader.last_ttl = None
    monkeypatch.setattr(p1, "_SHARED_LOADER", {"loader": None, "ts": 0.0})
    monkeypatch.setattr(p1, "P1SignalLoader", _FakeLoader)
    yield
    monkeypatch.setattr(p1, "_SHARED_LOADER", {"loader": None, "ts": 0.0})


def test_reuses_single_instance():
    p1.get_shared_loader()
    p1.get_shared_loader()
    p1.get_shared_loader()
    assert _FakeLoader.made == 1, f"应复用共享实例，实际构造 {_FakeLoader.made} 次"


def test_default_ttl_is_sentiment_tier():
    p1.get_shared_loader()
    assert _FakeLoader.last_ttl == TTL_TIERS["sentiment"], "默认 TTL 必须引用档位常量"


def test_rebuilds_after_ttl():
    p1.get_shared_loader()
    assert _FakeLoader.made == 1
    p1._SHARED_LOADER["ts"] = time.time() - TTL_TIERS["sentiment"] - 1
    p1.get_shared_loader()
    assert _FakeLoader.made == 2, "TTL 到期必须重建（否则发现不了 P1 换文件）"


def test_explicit_ttl_is_honored():
    p1.get_shared_loader(60)
    assert _FakeLoader.last_ttl == 60


def test_event_long_list_uses_shared_loader(monkeypatch):
    """看多榜默认分支必须走共享 loader，不能回退到直接 new（否则又变 1.5s）。"""
    calls = {"n": 0}
    real = p1.get_shared_loader

    def _counted(ttl=None):
        calls["n"] += 1
        return real(ttl)

    monkeypatch.setattr(p1, "get_shared_loader", _counted)
    # event_factor 内部是函数内 import，patch 模块属性即可生效
    rows = ef.event_driven_long_list(top_n=1)
    assert calls["n"] >= 1, "event_driven_long_list 未走共享 loader"
    assert isinstance(rows, list) and rows
