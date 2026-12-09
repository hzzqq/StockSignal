"""
backend/utils/ratelimit.py
---------------------------
进程内内存滑动窗口限流。

设计要点：
- 仅用于 /api/auth/login、/api/auth/register 防爆破，纯后端、无外部依赖。
- 两级计数：
  ① 用户名桶 key = f"{ip}|{username}"，默认 60s/5 次（不同用户互不叠加）；
  ② IP 全局桶，默认 60s/30 次（跨用户名，兜住「同一 IP 轮换用户名」）；
  ③ 刷新桶：/auth/refresh 独立计数（默认 60s/30 次），不与登录共享——
     refresh 只认已签发凭证，共桶会让多标签页/频繁刷新被误杀。
- 渐进延迟：同一用户名桶窗口内命中超过 2 次后，每次认证前多等 0.25s（上限
  1.5s），降低快速撞库速率；正常误输一两次无感。
- 容量保护：唯一 key 过多时清理已过期/空的桶，避免内存无界增长。
- 提供测试接缝：RATE_LIMIT_ENABLED 开关、reset_rate_limit()、get_hit_count()，
  便于集成测试规避跨用例干扰（不会误伤 test_security.py 的 12 个断言）。

注意：进程内内存方案在多 worker / 多进程部署下不共享计数；生产如需全局限流
应换 Redis 等共享存储，本模块接口（is_allowed/is_allowed_ip/backoff_seconds/
reset/get_hit_count）保持不变即可替换实现。
"""
from __future__ import annotations  # noqa: I001

import threading
import time
from collections import deque
from typing import Dict, Deque  # noqa: UP035

from flask import current_app

# 进程内存储：key -> 时间戳双端队列（单调递增时钟）
_store: Dict[str, Deque[float]] = {}  # noqa: UP006
# IP 全局桶：ip -> 时间戳双端队列（跨用户名）
_ip_store: Dict[str, Deque[float]] = {}  # noqa: UP006
# 刷新桶：与登录/注册分离——refresh 只凭已签发凭证续期，不是密码爆破入口；
# 与登录共桶会导致「多开标签页 / 频繁刷新超过 5 次/60s 就被踢回登录页」。
_refresh_store: Dict[str, Deque[float]] = {}  # noqa: UP006
# 多用户并发登录时，多个线程会同时读写 _store；用锁保护避免竞态（丢计数 / RuntimeError）
_lock = threading.Lock()
# 容量保护阈值：两级桶 key 总数超过该值时触发一次过期清理
_PRUNE_THRESHOLD = 4096


def _enabled() -> bool:
    return bool(current_app.config.get("RATE_LIMIT_ENABLED", True))


def _max() -> int:
    try:
        return int(current_app.config.get("RATE_LIMIT_MAX", 5))
    except (TypeError, ValueError):
        return 5


def _ip_max() -> int:
    try:
        return int(current_app.config.get("RATE_LIMIT_IP_MAX", 30))
    except (TypeError, ValueError):
        return 30


def _refresh_max() -> int:
    try:
        return int(current_app.config.get("RATE_LIMIT_REFRESH_MAX", 30))
    except (TypeError, ValueError):
        return 30


def _window() -> float:
    try:
        return float(current_app.config.get("RATE_LIMIT_WINDOW", 60))
    except (TypeError, ValueError):
        return 60.0


def make_key(ip: str, username: str) -> str:
    """构造计数 key；username 已去空格处理。"""
    return f"{ip}|{username}"


def _prune_expired(now: float, win: float) -> None:
    """容量保护：清掉已过期/空的桶（调用方必须已持锁）。"""
    if len(_store) + len(_ip_store) + len(_refresh_store) <= _PRUNE_THRESHOLD:
        return
    for table in (_store, _ip_store, _refresh_store):
        for k in [k for k, dq in table.items() if not dq or now - dq[-1] > win]:
            table.pop(k, None)


def _check_bucket(table: dict[str, deque[float]], key: str, cap: int) -> bool:
    """滑动窗口放行判定（调用方必须已持锁）；放行时记一次。"""
    now = time.monotonic()
    win = _window()
    dq = table.get(key)
    if dq is None:
        dq = deque()
        table[key] = dq
    # 清掉窗口外的时间戳
    while dq and now - dq[0] > win:
        dq.popleft()
    if len(dq) >= cap:
        return False
    dq.append(now)
    _prune_expired(now, win)
    return True


def is_allowed(key: str) -> bool:
    """
    滑动窗口判断是否放行。返回 True 表示允许本次请求（并记一次）。
    开关关闭时恒放行（测试/本地调试用）。
    """
    if not _enabled():
        return True

    # 退化配置保护：上限 <= 0 时不应「拒绝一切」，否则误配会把所有登录请求
    # 全部挡在门外造成可用性事故；此时退化为放行（等价于关闭限流）。
    if _max() <= 0:
        return True

    # 退化配置保护：窗口 <= 0 时退化为「每次放行」（清空式窗口），
    # 与 test_window_zero_does_not_crash 的约定一致，避免窗口归零后误锁所有请求。
    if _window() <= 0:
        return True

    with _lock:
        return _check_bucket(_store, key, _max())


def is_allowed_ip(ip: str) -> bool:
    """IP 全局桶放行判定（跨用户名），默认 30 次/60s。

    与 `is_allowed`（IP+用户名）叠加使用：同一 IP 轮换用户名时由本桶兜住；
    关闭开关 / 退化配置语义与 `is_allowed` 完全一致。
    """
    if not _enabled():
        return True
    if _ip_max() <= 0:
        return True
    if _window() <= 0:
        return True
    with _lock:
        return _check_bucket(_ip_store, ip or "", _ip_max())


def is_allowed_refresh(key: str) -> bool:
    """刷新凭证独立桶放行判定（默认 30 次/60s，与登录/注册桶互不影响）。

    背景（2026-12-09 移动端巡检实测）：refresh 与 login 共桶 5 次/60s 时，
    快速开 6 个标签页就会把用户踢回登录页。refresh 只认已签发凭证，不承担
    密码爆破防护，因此单独放宽；仍保留上限防凭证被滥用。
    """
    if not _enabled():
        return True
    if _refresh_max() <= 0:
        return True
    if _window() <= 0:
        return True
    with _lock:
        return _check_bucket(_refresh_store, key, _refresh_max())


def backoff_seconds(key: str) -> float:
    """渐进延迟（秒）：窗口内前 2 次为 0，之后每多 1 次 +0.25s，上限 1.5s。

    调用方在认证前 `time.sleep(backoff_seconds(key))`。注意本函数应在
    `is_allowed(key)` 之后调用——计数已包含当前这次尝试。
    """
    if not _enabled():
        return 0.0
    now = time.monotonic()
    win = _window()
    with _lock:
        dq = _store.get(key)
        if not dq:
            return 0.0
        hits = sum(1 for t in dq if now - t <= win)
    return min(1.5, max(0, hits - 2) * 0.25)


def reset_rate_limit() -> None:
    """清空全部计数（测试接缝）。"""
    with _lock:
        _store.clear()
        _ip_store.clear()
        _refresh_store.clear()


def get_hit_count(key: str) -> int:
    """返回当前窗口内某 key 的命中次数（测试接缝）。"""
    now = time.monotonic()
    win = _window()
    with _lock:
        dq = _store.get(key)
        if not dq:
            return 0
        return sum(1 for t in dq if now - t <= win)
