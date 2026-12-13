"""data_health 侧 P1 截止日取值守卫（T-1294 / T-1296）。

真实缺陷：`_p1_event_latest_date` 曾每次 `new P1SignalLoader()`，而 loader 的 ttl 缓存
是**实例级**的 → 缓存从未生效，每次扫描目录 + 解析 11MB 信号文件（单次 1.8s）。
T-1296 把单例收口到 `modules.p1_signal.get_shared_loader`，本文件只钉 data_health 侧：
  1. 必须走共享 loader，并显式传 sentiment 档 TTL；
  2. latest_date 原样透传（不加工、不兜底成今天）；
  3. 取数异常 → None（不编造），且不影响 health_rows 其它源。

共享 loader 自身的「复用 / 到期重建」语义由 tests/test_p1_shared_loader.py 守卫。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import modules.data_health as dh  # noqa: E402
import modules.p1_signal as p1  # noqa: E402
from modules.cache_utils import TTL_TIERS  # noqa: E402


class _FakeLoader:
    value = "2026-12-11"
    raises = None
    calls = 0

    def latest_date(self, model):
        assert model == "ev", f"取截止日应只用 ev 模型，实际 {model}"
        type(self).calls += 1
        if type(self).raises:
            raise type(self).raises
        return type(self).value


@pytest.fixture(autouse=True)
def _patch_shared(monkeypatch):
    _FakeLoader.value = "2026-12-11"
    _FakeLoader.raises = None
    _FakeLoader.calls = 0
    captured: dict = {}

    def _fake_shared(ttl=None):
        captured["ttl"] = ttl
        return _FakeLoader()

    monkeypatch.setattr(p1, "get_shared_loader", _fake_shared)
    return captured


def test_uses_shared_loader_with_sentiment_ttl(_patch_shared):
    assert dh._p1_event_latest_date() == "2026-12-11"
    assert _patch_shared["ttl"] == TTL_TIERS["sentiment"], "应显式传 sentiment 档 TTL"


def test_passes_through_latest_date():
    _FakeLoader.value = "2026-01-02"
    assert dh._p1_event_latest_date() == "2026-01-02"


def test_returns_none_on_failure():
    """异常时返回 None（不编造日期），下次仍会重试。"""
    _FakeLoader.raises = RuntimeError("信号目录不可读")
    assert dh._p1_event_latest_date() is None
    _FakeLoader.raises = None
    assert dh._p1_event_latest_date() == "2026-12-11"


def test_health_rows_survives_p1_failure():
    """P1 取数失败只让该源变 unknown，不影响其它源的判定与返回结构。"""
    _FakeLoader.raises = RuntimeError("boom")
    rows = dh.health_rows()
    assert isinstance(rows, list) and rows, "health_rows 不应因单源失败返回空"
    p1_row = next(r for r in rows if r["key"] == "p1_event")
    assert p1_row["as_of"] is None and p1_row["status"] == "unknown"
