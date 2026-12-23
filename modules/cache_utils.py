"""统一 TTL 缓存工具（R87）。

收口 ``fundflow`` / ``shepherd`` 等多处散落的 ``_cached`` 实现，提供单一
线程安全、fn 在锁外执行的 TTL 缓存。

设计要点：
- ``_CACHE`` / ``_CACHE_LOCK`` 作为**唯一**真相源，供需要直接 ``_CACHE.clear()``
  的测试/历史兼容代码引用（fundflow、shepherd 将其别名到本模块同名对象）。
- ``cached_ttl`` 锁内快速读 / 锁内快速写；**fn() 在锁外执行**，避免慢速取数
  串行化所有键的缓存访问（R85 double-check）。
- Streamlit 的 ``@st.cache_data`` / ``@st.cache_resource`` 处理 DataFrame 哈希与
  跨 session 共享，不在本模块范围，保持不变。
"""

import threading
import time
from typing import Any, Callable, Dict, Tuple  # noqa: UP035

# 全局共享缓存（按 key 字符串索引 -> (timestamp, value)）
_CACHE: Dict[str, Tuple[float, Any]] = {}  # noqa: UP006
_CACHE_LOCK = threading.Lock()


def cached_ttl(ttl: float, key: str, fn: Callable[[], Any],
               skip_empty: bool = False) -> Any:
    """基于时间戳的轻量 TTL 缓存。

    - 线程安全（锁内快速读 / 锁内快速写）。
    - fn() 在锁**外**执行，避免慢速取数串行化所有键的缓存访问（R85）。
    - 同一 key 的并发 miss 会重复计算（可接受权衡，fn 自身应有超时边界）。
    - ttl<=0 视作「永不过期」由调用方控制；本函数不做特判，过期判定即 ``(now-hit[0])<ttl``。
    - skip_empty=True 时，fn 返回 None 或 ``hasattr(val,'empty') and val.empty``
      （空 DataFrame / 空集合）则不缓存——避免把网络瞬时失败的空结果锁一整个 TTL。
    """
    now = time.time()
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and (now - hit[0]) < ttl:
            return hit[1]
    # 锁外执行昂贵取数：不阻塞其他键的缓存访问
    val = fn()
    if skip_empty:
        _is_empty = (val is None) or (hasattr(val, "empty") and bool(val.empty))
        if _is_empty:
            return val
    with _CACHE_LOCK:
        _CACHE[key] = (time.time(), val)
    return val


def clear_cache() -> int:
    """清空全部缓存条目；返回被清除的条目数（诚实语义：返回真实删除行数）。"""
    with _CACHE_LOCK:
        n = len(_CACHE)
        _CACHE.clear()
    return n


# ── T-272③：页面层 TTL 分级常量（单一真理源）────────────────────────
# 新增 st.cache_data / cached_ttl 调用请引用档位（如 TTL_TIERS["sentiment"]），
# 不再手写裸数字。存量 ~80 处裸 TTL 维持现状（行为零变化），由
# tests/test_cache_ttl_tiers.py 的快照守卫「增量守门」：新增未登记裸 TTL 即红。
# 特殊交互语义 TTL（如 1s「强制重算」、nonce 击穿）不在档位内，走快照白名单。
TTL_TIERS = {
    "realtime": 15,       # 盘中快变：盯盘/排行（页面实测 15~30s 档短端）
    "quote": 60,          # 行情类
    "sentiment": 300,     # 情绪/资金/P1 信号（5 分钟，对齐 P1SignalLoader ttl）
    "fundamental": 1800,  # 基本面/宏观（30 分钟，日频数据）
}

# backend 端点缓存时效具名常量（2026-11-29 迁移：守卫只拦裸数字字面量，算式/常量引用合法）。
# public_top_sectors 的 30min 为产品刻意分层（登录页行业资金流容忍 30min），非漏网。
PUBLIC_INDEX_TTL = TTL_TIERS["sentiment"]
PUBLIC_TOP_SECTORS_TTL = 1800
W4B_FINANCIAL_TTL = 3 * 3600
SP_CORE_TTL = 3600
FUNDFLOW_ENDPOINT_TTL = 600
# D2-后段：api_client 自选股 / theme_heat 概念资金流缓存（原 st.cache_data ttl 硬拷贝，语义不变）
API_CLIENT_WATCHLIST_TTL = 30
THEME_CONCEPTS_TTL = 120
