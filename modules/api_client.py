"""后端 API 调用封装（headless 网络层·D2-前段解耦产物）。

职责：与 ``modules/session_api.py``（D2-后段退役对象，① 类）行为契约完全一致的
统一请求实现与 HTTP 动词薄封装，但**零 streamlit 顶层依赖、零 ①② 模块依赖**，
供 backend/ 与任何无 Streamlit 运行时的环境安全导入。

D2-前段（docs/frontend-v2/V1-RETIREMENT-EXECUTION-PLAN.md §12.6 口径）：
- ``backend/api/nl_execute_routes.py`` 等生产消费者自本模块导入 ``api_get``；
- ``modules/session.py`` 顶层 re-export 已解除，v1 UI 渲染路径的旧消费者属
  D2-后段死代码清理范围。

与原实现的差异（headless 适配，均在无 UI 环境才触发）：
- 401 分支：尽力调用 ``session.clear_auth`` 清登录态（延迟导入，失败静默跳过），
  **不做 st.rerun**（headless 无 UI 可重跑；Streamlit 会话内的旧行为由
  session_api 原版继续承担，直至 D2-后段退役）。
- 认证头：从 streamlit session_state 读取 token（与 session.get_token 同源同键），
  runtime 不存在时返回无认证头 —— 后台/脚本环境显式降级，绝不臆造凭证。

logger 沿用 ``"modules.session"`` 单例名：既有按名打补丁/过滤继续生效。
"""
from __future__ import annotations

import logging
import time

import requests

from modules.cache_utils import API_CLIENT_WATCHLIST_TTL, cached_ttl
from modules.site_config import API_BASE

# 与 modules/session.py::KEY_TOKEN 对齐的字面量（session 为 ①② 聚合壳，
# D2-后段退役；此处独立定义避免跨壳依赖，两端语义由守卫注释锁定）。
_KEY_TOKEN = "auth_token"

# 与主入口共用同名 logger（getLogger 单例），既有按名打补丁/过滤继续生效
logger = logging.getLogger("modules.session")


def _safe_json(resp) -> dict:
    try:
        return resp.json()
    except Exception as e:
        logger.warning(f"[session] 处理异常: {e}")
        return {"message": f"非 JSON 响应 (HTTP {resp.status_code})"}


def _current_token() -> str | None:
    """读取当前登录 token（与 session.get_token 同源）。

    Streamlit runtime 不存在（backend/脚本/headless 环境）时返回 None：
    显式降级为无认证请求，绝不臆造凭证。
    """
    try:
        import streamlit as st
    except Exception:  # noqa: BLE001, ui_audit_exempt - 未装/未运行 streamlit：headless 常态，显式无凭证降级
        return None
    try:
        return st.session_state.get(_KEY_TOKEN)
    except Exception:  # noqa: BLE001, ui_audit_exempt - 无 runtime context（脚本内 import streamlit）：显式无凭证降级
        return None


def _auth_headers() -> dict:
    token = _current_token()
    return {"Authorization": f"Bearer {token}"} if token else {}


def _clear_auth_headless() -> None:
    """401 清态（headless 尽力而为）：session 可导入则复用其清态逻辑，否则跳过。

    session.py 为 ①② 聚合壳（D2-后段退役）；退役后本函数自然走跳过分支，
    行为退化为「仅返回 401 交调用方」——与 headless 语义一致。
    """
    try:
        from modules.session import clear_auth  # noqa: I001 延迟导入避循环
        clear_auth()
    except Exception:  # noqa: BLE001 - headless/退役后：无登录态可清
        pass


def _api_request(method: str, path: str, *, payload=None, timeout: int = 5, **kwargs):
    """统一的带重试后端请求（瞬态网络错误兜底），api_get/post/put/delete 的公共实现。

    行为契约与 session_api 原版一致：
      - 成功：返回 (status_code, 响应 dict)
      - 网络异常（连接重置/超时/DNS 等瞬态错误）：重试 2 次（0.4s / 0.8s 退避），
        仍失败返回 (-1, {"message": ...})
      - 401：尽力清登录态（headless 下不做 UI rerun），不在此重试
    仅对瞬态网络错误重试；401/4xx/5xx 属有效响应，立即交给调用方。
    """
    url = f"{API_BASE}{path}"
    # 后端地址恒为内网/本地（默认 127.0.0.1:5050 或容器同网主机），必须绕过本机
    # 正向代理（如 127.0.0.1:2945），否则请求被路由到代理导致连接被掐
    # （RemoteDisconnected），误报网络错误。仅当调用方未显式指定代理时生效。
    if "proxies" not in kwargs:
        kwargs["proxies"] = {"http": None, "https": None}
    headers = dict(kwargs.pop("headers", {}) or {})
    headers.update(_auth_headers())
    last_exc = None
    for attempt in range(3):
        try:
            if method == "GET":
                resp = requests.get(url, headers=headers, timeout=timeout, **kwargs)
            else:
                resp = requests.request(
                    method, url, json=(payload or {}), headers=headers,
                    timeout=timeout, **kwargs
                )
        except requests.exceptions.RequestException as e:
            logger.warning(f"[session] 处理异常: {e}")
            last_exc = e
            if attempt < 2:
                time.sleep(0.4 * (attempt + 1))
                continue
            return -1, {"message": f"网络错误: {e}"}
        if resp.status_code == 401:
            # token 失效：尽力清登录态。headless 环境（backend/脚本）无 UI 可 rerun，
            # 清态失败或无会话时静默跳过，401 交调用方处理。
            _clear_auth_headless()
        return resp.status_code, _safe_json(resp)
    return -1, {"message": f"网络错误: {last_exc}"}


def api_get(path: str, timeout: int = 5, **kwargs):
    return _api_request("GET", path, timeout=timeout, **kwargs)


def api_post(path: str, payload: dict | None = None, timeout: int = 5, **kwargs):
    return _api_request("POST", path, payload=payload, timeout=timeout, **kwargs)


def api_put(path: str, payload: dict | None = None, timeout: int = 5, **kwargs):
    return _api_request("PUT", path, payload=payload, timeout=timeout, **kwargs)


def api_delete(path: str, timeout: int = 5, **kwargs):
    return _api_request("DELETE", path, timeout=timeout, **kwargs)


def api_market_alerts(limit: int = 50, offset: int = 0) -> dict:
    """返回 {items, unread_count, total, last_seen}；失败返回空 dict。"""
    code, body = api_get(f"/api/market-alerts?limit={limit}&offset={offset}", timeout=8)
    if code == 200 and isinstance(body, dict) and body.get("status") == "ok":
        data = body.get("data")
        if isinstance(data, dict):
            return data
    return {}


def api_mark_alert_read(alert_id: int) -> tuple:
    return api_post(f"/api/market-alerts/{int(alert_id)}/read", timeout=8)


def api_mark_all_alerts_read() -> tuple:
    return api_post("/api/market-alerts/read-all", timeout=8)


def api_quote(ticker: str, timeout: int = 5) -> dict | None:
    """
    实时五档行情（后端 GET /api/quote?ticker=）。

    优先走后端；失败（网络错误 / 非 200 / 响应非 ok / data 非 dict）时返回 None，
    由调用方回退到本地 fetcher.get_realtime_quote。
    成功判定键为响应信封的 status=="ok"（见 backend/utils/response.py）。
    """
    if not ticker:
        return None
    code, body = api_get(f"/api/quote?ticker={ticker}", timeout=timeout)
    if code == 200 and isinstance(body, dict) and body.get("status") == "ok":
        data = body.get("data")
        if isinstance(data, dict):
            return data
    return None


def api_kline(symbol: str, start: str | None = None, end: str | None = None,
              period: str = "daily", adjust: str = "qfq", timeout: int = 5) -> list | None:
    """
    历史 K 线（后端 GET /api/kline?symbol=...）。支持 daily/weekly/monthly。

    返回 records 列表（与 StockFetcher.get_kline 的 df.to_dict("records") 一致），
    调用方需用 pd.DataFrame(records) 还原 DataFrame 用法。
    失败（网络错误 / 非 200 / 响应非 ok / data 非 list）时返回 None，
    由调用方回退到本地 fetcher.get_kline。
    """
    if not symbol:
        return None
    params = f"symbol={symbol}&start={start or '2024-01-01'}&period={period}&adjust={adjust}"
    if end:
        params += f"&end={end}"
    code, body = api_get(f"/api/kline?{params}", timeout=timeout)
    if code == 200 and isinstance(body, dict) and body.get("status") == "ok":
        data = body.get("data")
        if isinstance(data, list):
            return data
    return None


def api_intraday(symbol: str, trade_date: str | None = None, timeout: int = 5) -> dict | None:
    """
    个股分时数据（后端 GET /api/intraday?symbol=...）。

    返回 dict（含 records / prev_close / trade_date），或 None（失败/无数据）。
    失败由调用方回退到本地 fetcher.get_stock_intraday_sina。
    """
    if not symbol:
        return None
    params = f"symbol={symbol}"
    if trade_date:
        params += f"&date={trade_date}"
    code, body = api_get(f"/api/intraday?{params}", timeout=timeout)
    if code == 200 and isinstance(body, dict) and body.get("status") == "ok":
        data = body.get("data")
        if isinstance(data, dict):
            return data
    return None


def api_junk_stocks() -> list:
    """GET /api/junk-stocks，返回当前用户的垃圾股列表。"""
    code, body = api_get("/api/junk-stocks", timeout=5)
    if code == 200 and isinstance(body, dict) and body.get("status") == "ok":
        data = body.get("data")
        if isinstance(data, list):
            return data
    return []


def api_add_junk_stock(code: str, note: str = "") -> dict:
    """POST /api/junk-stocks"""
    code, body = api_post("/api/junk-stocks", {"stock_code": code, "note": note}, timeout=5)
    return body if isinstance(body, dict) else {}


def api_remove_junk_stock(item_id: int) -> dict:
    """DELETE /api/junk-stocks/{id}"""
    code, body = api_delete(f"/api/junk-stocks/{item_id}", timeout=5)
    return body if isinstance(body, dict) else {}


def api_user_score(code: str) -> int | None:
    """GET /api/user-scores/{code}，返回用户打分或 None。"""
    code, body = api_get(f"/api/user-scores/{code}", timeout=5)
    if code == 200 and isinstance(body, dict) and body.get("status") == "ok":
        data = body.get("data")
        if isinstance(data, dict):
            return int(data.get("score", 0))
    return None


def _get_watchlist_uncached() -> list:
    """GET /api/watchlist 原始请求（cached_ttl 包装层见 get_watchlist）。"""
    code, body = api_get("/api/watchlist", timeout=5)
    if code == 200 and isinstance(body, dict):
        data = body.get("data")
        if isinstance(data, list):
            return data
    return []


def get_watchlist() -> list:
    """获取当前用户自选股列表（TTL 30s 进程内缓存，避免每页重复请求）。失败返回 []。

    行为对齐：原实现为 @st.cache_data(ttl=30)（无参 → 全局单键）；
    本版改用项目标准 cached_ttl(ttl=30, key="api_client:watchlist")，语义等价。
    """
    return cached_ttl(API_CLIENT_WATCHLIST_TTL, "api_client:watchlist", _get_watchlist_uncached)


def api_save_user_score(code: str, score: int, name: str = "") -> dict:
    """POST /api/user-scores"""
    code, body = api_post("/api/user-scores", {"stock_code": code, "stock_name": name, "score": score}, timeout=5)
    return body if isinstance(body, dict) else {}


def save_avatar_to_backend(data_url: str, timeout: int = 5) -> dict:
    """把头像 base64 data URL 保存到后端（按账号持久化）。返回后端响应 dict。"""
    return api_post("/api/auth/avatar", {"avatar": data_url}, timeout=timeout)
