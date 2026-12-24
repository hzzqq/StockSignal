import logging  # noqa: I001

logger = logging.getLogger(__name__)

def latest_quote_time(quote_times):
    """返回行情报价时间列表中的【最新】一条（用于"行情更新于"等展示）。
    空列表返回 "—"。quote_times 为 ISO 字符串时字典序即时间序，max 取最新。
    锐评 R11：自选股监控页曾误用 min（取最早），系统性低估数据新鲜度。
    """
    if not quote_times:
        return "—"
    return max(quote_times)
"""后端 / 测试共用的轻量数据工具（D2 收尾段：v1 页面骨架与纯渲染函数已全部退役）。

保留四个真实消费者在用的符号：
- ``get_fetcher()``：进程级 ``StockFetcher`` 单例（backend/ai_engine 等 21 文件引用）；
- ``hist_cached(code)``：``backend/api/read_routes.py`` 活调；
- ``to_numeric_clean(expr)``：``tests/test_page_import_health.py`` 契约锁定；
- ``latest_quote_time(quote_times)``：``tests/test_latest_quote_time.py`` 契约锁定。
"""
from modules.fetcher import StockFetcher


_FETCHER = None


def get_fetcher():
    """进程内 StockFetcher 单例（D2-前段：原 @st.cache_resource 改模块级单例，
    语义等价——同进程仅实例化一次；headless 可安全导入与调用）。"""
    global _FETCHER
    if _FETCHER is None:
        _FETCHER = StockFetcher()
    return _FETCHER


# ──────────────────────────────────────────────────────────
# R-02 批次3：跨页重复纯函数下沉（pages/50+54 / pages/70+76）
# ──────────────────────────────────────────────────────────

def hist_cached(code: str):
    """R-02: 个股日线历史（前复权）。下沉自 pages/71 + pages/72 相同实现。

    函数内 lazy import akshare；失败抛异常由调用方兜底。
    """
    import akshare as ak
    return ak.stock_zh_a_hist(symbol=code, period="daily", adjust="qfq")


def to_numeric_clean(expr):
    """R-09: 将 Series / array-like 安全转为数值并丢弃 NaN。

    下沉自 5 页 16 处重复的 ``pd.to_numeric(x, errors='coerce').dropna()`` 模板：
    pages/13 ×3 / pages/47 ×1 / pages/50 ×11 / pages/73 ×1。

    函数内 lazy import pandas，保持 page_utils 顶层零重型依赖。
    """
    import pandas as pd
    return pd.to_numeric(expr, errors="coerce").dropna()