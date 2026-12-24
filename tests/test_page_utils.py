"""page_utils 轻量离线测试（不依赖 Streamlit 运行时）。"""
from modules.page_utils import (
    get_fetcher,
)
from modules.fetcher import StockFetcher


def test_get_fetcher_returns_stockfetcher():
    """get_fetcher 单例返回 StockFetcher 实例。"""
    f = get_fetcher()
    assert isinstance(f, StockFetcher)
