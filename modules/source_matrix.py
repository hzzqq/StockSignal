"""source_matrix — 「市场 × 数据类型」的源可用性实测结论（单一真理源）。

为什么需要它：``get_daily`` 四源全失败时只抛「请确认代码正确……建议用 600519 验证网络」，
而北交所（如 830799）的失败与网络、代码都无关 —— 是**根本没有源能供**。用户按建议去试
600519 会得到「茅台能取到 → 以为代码没问题 → 830799 依然取不到」的死循环，运维也无从
判断该等网络恢复还是该换源（T-1312 缺陷证据）。

口径（重要）：
- 本表**只登记已知不可用/受限**的格子；未登记的格子一律 ``None``，调用方按常规四源
  降级链处理。不登记「正常」是有意的：源一旦恢复，登记项会过期，而「未登记」永远不会
  误伤可用路径。
- 每条证据必须带**实测日期与具体现象**，不许写「可能/大概」。源行为变了就来改这里，
  并把 ``verified_at`` 一起更新。
"""
from __future__ import annotations

from modules.fetcher_core import market_of

_MARKET_LABEL = {"bj": "北交所", "sh": "沪市", "sz": "深市"}
_KIND_LABEL = {"daily": "日线", "realtime": "实时行情", "intraday": "分时"}

SOURCE_MATRIX = {
    # 2026-12-14 实测（标的 830799 艾融软件）：四源逐一验证，无一能供北交所日线。
    ("bj", "daily"): {
        "status": "no_source",
        "verified_at": "2026-12-14",
        "evidence": (
            ("新浪", "有真实数据但源整体停更，最新只到 2025-04-30"),
            ("腾讯", "fqkline/kline 返回 code=0 但 day 为空，不支持北交所日线"),
            ("BaoStock", "账号进黑名单，且本身不支持北交所"),
            ("东方财富", "push2his 本机 IP 限流（RemoteDisconnected），恢复后需重验"),
        ),
    },
}

# status 合法值：no_source=该市场该类型当前无任何可用源；degraded=可用但受限（预留）
_VALID_STATUS = frozenset({"no_source", "degraded"})


def matrix_entry(market: str, kind: str = "daily") -> dict | None:
    """取「市场 × 数据类型」的已知结论；未登记返回 None（按常规降级链处理）。"""
    return SOURCE_MATRIX.get((market, kind))


def explain_unavailable(symbol, kind: str = "daily") -> str | None:
    """给标的代码返回「为什么取不到」的人话解释；无需解释时返回 None。

    仅当该市场该类型已登记 ``no_source`` 时生成解释 —— 这是「无可用源」而非
    「网络故障」的定性结论，调用方应原样展示给用户/运维，不要改写成「请重试」。
    """
    market = market_of(symbol)
    entry = matrix_entry(market, kind)
    if not entry or entry.get("status") != "no_source":
        return None
    market_label = _MARKET_LABEL.get(market, market)
    kind_label = _KIND_LABEL.get(kind, kind)
    evidence = "；".join(f"{src}={why}" for src, why in entry.get("evidence", ()))
    return (
        f"{market_label}{kind_label}当前没有任何可用数据源（{entry.get('verified_at')} 实测）："
        f"{evidence}。这不是代码问题，也不是你这边网络的问题；沪深标的可正常取数。"
    )
