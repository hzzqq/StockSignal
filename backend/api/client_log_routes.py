"""POST /api/client-log —— 前端异常上报（只写日志，不落库、不回显请求体）。

设计要点：
  * **匿名可用**：前端渲染错误可能发生在登录页，强制 JWT 会丢掉最有价值的首屏异常；
    作为补偿，端点只写白名单字段 + 进程内限流 + 单条截断。
  * **只记录白名单字段**：message / stack / route / userAgent / source / ip，
    绝不回显 Cookie、Authorization 或请求体全文。
  * **JSONL 逐行写**：json.dumps 会把字符串里的换行转义，天然防日志注入。
  * **限流**：默认 30 条 / 60s / IP，防止匿名端点被刷爆磁盘。
  * **轮转**：文件超过 5 MB 时改名为 .1（保留一份），单进程 + 锁，零依赖。
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from datetime import UTC, datetime  # noqa: UP017 - 与项目其余后端模块保持一致

from flask import Blueprint, current_app, request

from ..utils.response import fail, ok

bp = Blueprint("client_log", __name__, url_prefix="/api")

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_DEFAULT_PATH = os.path.join(_ROOT, "logs", "client_errors.jsonl")

_MAX_MESSAGE = 2000
_MAX_STACK = 6000
_MAX_ROUTE = 500
_MAX_UA = 500
_MAX_SOURCE = 100
_MAX_FILE_BYTES = 5 * 1024 * 1024

_RATE_MAX = 30
_RATE_WINDOW = 60.0
_rate: dict[str, deque] = {}
_rate_lock = threading.Lock()
_file_lock = threading.Lock()


def _reset_state_for_test() -> None:
    """测试接缝：清空限流计数。"""
    with _rate_lock:
        _rate.clear()


def _allow(ip: str) -> bool:
    now = time.monotonic()
    with _rate_lock:
        dq = _rate.get(ip)
        if dq is None:
            dq = deque()
            _rate[ip] = dq
        while dq and now - dq[0] > _RATE_WINDOW:
            dq.popleft()
        if len(dq) >= _RATE_MAX:
            return False
        dq.append(now)
        return True


def _clip(value: object, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _client_ip() -> str:
    xff = request.headers.get("X-Forwarded-For", "")
    if xff:
        return xff.split(",")[0].strip() or "unknown"
    return request.remote_addr or "unknown"


def _log_path() -> str:
    return current_app.config.get("CLIENT_LOG_PATH") or _DEFAULT_PATH


def _append(record: dict) -> None:
    path = _log_path()
    line = json.dumps(record, ensure_ascii=False)
    with _file_lock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            if os.path.exists(path) and os.path.getsize(path) > _MAX_FILE_BYTES:
                os.replace(path, path + ".1")
        except OSError as e:
            # 日志轮转失败不阻断本条写入（最多文件继续变大，不丢数据、不影响用户）；留痕便于排查磁盘/句柄问题
            current_app.logger.debug("[client-log] 日志轮转失败（%s）：%s", path, e)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")


@bp.post("/client-log")
def report_client_error():
    ip = _client_ip()
    if not _allow(ip):
        return fail("上报过于频繁，请稍后再试", code="rate_limited", http_status=429)

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return fail("请求体必须是 JSON 对象", code="invalid_argument", http_status=400)

    message = _clip(payload.get("message"), _MAX_MESSAGE).strip()
    if not message:
        return fail("message 必填", code="invalid_argument", http_status=400)

    record = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "message": message,
        "stack": _clip(payload.get("stack"), _MAX_STACK),
        "route": _clip(payload.get("route"), _MAX_ROUTE),
        "user_agent": _clip(payload.get("userAgent"), _MAX_UA),
        "source": _clip(payload.get("source"), _MAX_SOURCE),
        "ip": ip,
    }
    try:
        _append(record)
    except OSError:
        # 磁盘不可写属环境问题，不让上报自身变成 500 噪音
        return fail("日志写入失败", code="io_error", http_status=500)
    return ok(None, message="已记录")
