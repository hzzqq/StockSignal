# -*- coding: utf-8 -*-  # noqa: UP009
"""页面冒烟测试自身护栏（2026-12-04 CI SIGSEGV 回归，T-407）。

背景：CI test job 的离线全量 pytest 在 ``tests/test_pages_smoke.py`` 段错误退出 139。
根因两条（faulthandler 栈实证）：
  1) 离线打桩只拦 requests / urllib，而 CI 装到的 akshare 1.20.73 走 curl_cffi /
     自有 http 工具 → 冒烟页真连网；
  2) ``_run_page`` 用 ``with ThreadPoolExecutor`` 包超时，``fut.result(timeout)`` 超时后
     ``__exit__`` 仍 ``shutdown(wait=True)`` 等卡死线程；pytest 前进到下一页后两个
     Streamlit/akshare 线程并发，触发 py_mini_racer(V8) native 段错误。

本守卫钉两件事：
  1. 离线打桩后 socket 层必须**速败**（任何 HTTP 客户端都连不出去）；
  2. ``_run_page`` 超时必须立即返回，不被卡死线程拖住（守护线程 + join）。

mutation 验证：去掉 socket 打桩 → 用例 1 报真实 DNS 错误文案；把 ``join(timeout)``
改回 ``join()`` → 用例 2 耗时断言变红。
"""
from __future__ import annotations

import os
import sys
import time

import pytest
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tests.test_pages_smoke as smoke  # noqa: E402


def test_offline_stub_blocks_socket(monkeypatch):
    """打桩后任何真实网络出口都必须立即失败，且失败来自桩而非真实 DNS/连接。"""
    smoke._offline_network_stub(monkeypatch)

    import socket

    t0 = time.perf_counter()
    with pytest.raises(OSError) as e1:
        socket.create_connection(("example.com", 80), timeout=1)
    with pytest.raises(OSError) as e2:
        socket.getaddrinfo("example.com", 80)
    elapsed = time.perf_counter() - t0

    assert "offline stub" in str(e1.value), f"create_connection 未被桩拦截：{e1.value}"
    assert "offline stub" in str(e2.value), f"getaddrinfo 未被桩拦截：{e2.value}"
    assert elapsed < 1.0, f"离线打桩必须速败，实际耗时 {elapsed:.2f}s"

    # 回归：socketpair 必须仍可用——Streamlit 1.68 AppTest 的 asyncio 事件循环靠它
    # 建 self-pipe（Windows 上走 127.0.0.1 TCP 回环 + connect），拦 socket.connect 会直接
    # 让 AppTest 建不起来（2026-12-04 本地用 Streamlit 1.68 复现到的真问题）。
    a, b = socket.socketpair()
    try:
        a.sendall(b"x")
        assert b.recv(1) == b"x"
    finally:
        a.close()
        b.close()


def test_offline_stub_covers_akshare_http(monkeypatch):
    """akshare 1.20+ 的自有 HTTP 入口也要被桩覆盖（旧版无该模块则跳过）。"""
    if __import__("importlib").util.find_spec("akshare.utils.http") is None:
        pytest.skip("当前 akshare 版本无 utils.http（环境不具备）")
    smoke._offline_network_stub(monkeypatch)
    import akshare.utils.http as ak_http

    with pytest.raises(requests.exceptions.ConnectionError):
        ak_http.request_with_retry("https://example.com")


def test_offline_stub_suppresses_retry_backoff(monkeypatch):
    """离线打桩下长退避睡眠应被抑制（否则单页重试叠加会撞穿 AppTest 120s 超时）。"""
    smoke._offline_network_stub(monkeypatch)
    import time

    t0 = time.perf_counter()
    time.sleep(0.5)
    time.sleep(1.0)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.2, f"退避睡眠未被抑制：{elapsed:.2f}s"


def test_run_page_timeout_does_not_block(monkeypatch):
    """超时后 _run_page 必须立刻返回，不能等卡死线程（旧实现的 CI 段错误诱因）。"""
    class _SlowAppTest:
        def __init__(self):
            self.exception = []

        def run(self):
            time.sleep(3)

    class _FakeAppTest:
        @staticmethod
        def from_file(path, default_timeout=120):  # noqa: ARG004
            return _SlowAppTest()

    monkeypatch.setattr(smoke, "AppTest", _FakeAppTest)

    t0 = time.perf_counter()
    rec = smoke._run_page("/tmp/never_finishes.py", authed=False, timeout_s=0.4)
    elapsed = time.perf_counter() - t0

    assert elapsed < 2.0, f"超时后仍被卡死线程拖住 {elapsed:.1f}s（应 <2s）"
    assert rec["exception_count"] == 1
    assert "超时" in rec["exceptions"][0]
    assert rec["elapsed_ms"] is None
