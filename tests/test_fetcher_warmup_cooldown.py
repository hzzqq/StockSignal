# -*- coding: utf-8 -*-
"""预热 / 登录失败的冷却守卫（T-1285）。

真实代价：`BaseFetcher.__init__` 无条件预热，而预热在离线或数据源不可用时
（BaoStock 账号黑名单）会走一次真实网络往返，实测单次约 11s；旧实现允许连续
失败 3 次，于是**每个新实例**都白等，串行跑批时首个用例被拖到 33s（同一用例
单独跑仅 1.82s）。生产首次页面加载同样吃这笔。

修法：失败后进入冷却窗口，窗口内直接返回，不再打网络。本守卫钉住三件事：
  1. 预热失败后，同一窗口内的后续调用**一次网络都不打**；
  2. 冷却过期后允许重试（不能一失败就永久禁死）；
  3. 登录失败同样进冷却，且退出登录会清掉冷却（账号恢复后能自愈）。
"""
import pytest

import modules.fetcher  # noqa: F401  先按生产顺序初始化，直接 import fetcher_base 会触发循环导入
from modules import _feed_io, fetcher_base


@pytest.fixture
def fresh_warmup_state(monkeypatch):
    """把类级预热状态复位，避免受其它用例已置位的 _stocks_loaded 影响。"""
    fb = fetcher_base.BaseFetcher
    monkeypatch.setattr(fb, "_stocks_loaded", False, raising=False)
    monkeypatch.setattr(fb, "_warmup_failures", 0, raising=False)
    monkeypatch.setattr(fb, "_warmup_cooldown_until", 0.0, raising=False)
    monkeypatch.setattr(fetcher_base, "load_config", lambda *a, **k: {})
    return fb


def _failing_stock_db(calls):
    def _fail(self):
        calls.append(1)
        raise RuntimeError("simulated: data source unreachable")
    return _fail


def test_warmup_failure_skips_retries_within_cooldown(fresh_warmup_state, monkeypatch):
    """★ 失败后同一冷却窗口内多次调用，只打一次网络。"""
    fb = fresh_warmup_state
    calls = []
    monkeypatch.setattr(fb, "_ensure_stock_db", _failing_stock_db(calls))

    for _ in range(5):
        fb._warmup_stock_db()

    assert len(calls) == 1, (
        f"冷却失效：5 次预热触发了 {len(calls)} 次数据源访问，"
        "每个实例都会白等一次网络往返"
    )
    assert fb._warmup_cooldown_until > 0, "失败后没有记录冷却截止时间"


def test_warmup_retries_after_cooldown_expires(fresh_warmup_state, monkeypatch):
    """冷却过期后必须允许重试——不能一失败就永久禁死（数据源可能恢复）。"""
    fb = fresh_warmup_state
    calls = []
    monkeypatch.setattr(fb, "_ensure_stock_db", _failing_stock_db(calls))

    fb._warmup_stock_db()
    assert len(calls) == 1

    # 模拟冷却到期
    fb._warmup_cooldown_until = 0.0
    fb._warmup_stock_db()
    assert len(calls) == 2, "冷却过期后没有重试，永久禁死会导致数据源恢复也无法自愈"


def test_login_failure_enters_cooldown(monkeypatch):
    """★ 登录永久性失败（如黑名单）后不再重复 bs.login()。"""
    bo = _feed_io._BaoStockFetcher
    monkeypatch.setattr(bo, "_login_done", False, raising=False)
    monkeypatch.setattr(bo, "_login_cooldown_until", 0.0, raising=False)
    monkeypatch.setattr(_feed_io, "_is_bs_available", lambda: True)

    calls = []

    class _Resp:
        error_code = "-1"
        error_msg = "黑名单用户，请与管理员联系"

    class _FakeBs:
        @staticmethod
        def login():
            calls.append(1)
            return _Resp()

        @staticmethod
        def logout():
            return None

    monkeypatch.setattr(_feed_io, "bs", _FakeBs)

    assert bo._ensure_login() is False
    for _ in range(4):
        assert bo._ensure_login() is False

    assert len(calls) == 1, (
        f"登录失败后仍重试了 {len(calls)} 次；黑名单属永久性失败，重试只是白等"
    )


def test_logout_clears_login_cooldown(monkeypatch):
    """退出登录应清掉冷却，让下次能重新尝试（账号恢复后自愈）。"""
    bo = _feed_io._BaoStockFetcher
    monkeypatch.setattr(bo, "_login_done", False, raising=False)
    monkeypatch.setattr(bo, "_login_cooldown_until", float("inf"), raising=False)

    class _FakeBs:
        @staticmethod
        def logout():
            return None

    monkeypatch.setattr(_feed_io, "bs", _FakeBs)
    bo._ensure_logout()
    assert bo._login_cooldown_until == 0.0


def test_cooldown_window_is_bounded():
    """冷却窗口必须有界且合理（太长会让数据源恢复后长时间不可用）。"""
    fb = fetcher_base.BaseFetcher
    assert 30 <= fb._WARMUP_COOLDOWN_SECONDS <= 1800
    assert 30 <= _feed_io._BaoStockFetcher._LOGIN_COOLDOWN_SECONDS <= 1800
