"""
页面级渲染冒烟回归测试（防 _INDEX_INFOS / _dt 类崩溃回归，并覆盖登录门禁后真实内容）。

用 Streamlit AppTest 逐一加载 pages/ 下每个页面，断言渲染过程中**不抛出未捕获异常**。
这是抓「函数内 NameError / AttributeError / KeyError」类崩溃的护栏——普通 import 检查抓不到
（如之前 _INDEX_INFOS、_dt 那种在 render 时才触发的错误）。

与旧版的关键增强（对应自驱迭代「锐评」指出的真问题）：
1. **模拟离线**：monkeypatch requests / urllib / akshare 自有 http / curl_cffi / httpx
   立即抛 ConnectionError，最后由 socket 层兜底（create_connection / getaddrinfo /
   connect 速败）——任何客户端都绝不真连网，逼出各取数函数的 try/except 降级路径。
   （2026-12-04 补：CI 装到 akshare 1.20.73 后 HTTP 改走 curl_cffi，旧打桩漏网导致
   真实联网 + V8 多线程初始化，云端 pytest 段错误 exit 139。）
2. **双态覆盖**：每个页面跑两遍——
   - 游客态（无登录态）：只渲染登录门禁，验证门禁本身不崩。
   - 已登录态（注入合法 JWT + user dict）：逼出门禁后真实业务代码，抓「登录才触发」的崩溃。
   旧版只有游客态，门禁后的代码路径从没被执行过。
3. **错误小部件采集**：除 at.exception（未捕获异常）外，收集 st.error / st.exception 小部件文本，
   写入 tests/.pages_smoke_report.json 供人工排雷（空数据提示属正常，代码崩溃属真 bug）。

设计要点：
- 打桩 st.page_link / st.switch_page 为 no-op：AppTest 运行在无浏览器 URL 上下文，原生会抛 KeyError。
- 不 mock 业务数据：页面用真实（被离线打桩后的）降级路径渲染，重点验证「渲染期不崩」而非「数据对不对」。

运行：pytest tests/test_pages_smoke.py -q
"""

from __future__ import annotations

import glob
import json
import os
import time

import jwt
import pytest
import requests
import streamlit as st
from streamlit.testing.v1 import AppTest

# 中和 AppTest 环境伪象：page_link / switch_page 需要运行时 URL 上下文，headless 下会 KeyError
st.page_link = lambda *a, **k: None  # noqa: E731
st.switch_page = lambda *a, **k: None  # noqa: E731

_PROJECT_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
PAGE_DIR = os.path.join(_PROJECT_ROOT, "pages")
# 首页 app.py 打开频次最高，且现在承载「🎯 今日决策」快照卡片（读本地 JSON 渲染），
# 一旦它崩，用户开屏就白屏 —— 必须与 pages 一并纳入冒烟，不能只测子页面。
ALL_PAGE_FILES = sorted(glob.glob(os.path.join(PAGE_DIR, "*.py"))) + [
    os.path.join(_PROJECT_ROOT, "app.py")
]

# 分批支持：SMOKE_BATCH=i/n 只跑第 i 批（共 n 批），用于绕过单条命令 10 分钟墙。
def _select_batch(files):
    raw = os.environ.get("SMOKE_BATCH", "")
    if "/" in raw:
        try:
            i, n = raw.split("/")
            i, n = int(i), int(n)
            if n > 0 and 0 <= i < n:
                per = (len(files) + n - 1) // n
                return files[i * per:(i + 1) * per]
        except ValueError:
            pass
    return files

PAGE_FILES = _select_batch(ALL_PAGE_FILES)
_BATCH_TAG = os.environ.get("SMOKE_BATCH", "all").replace("/", "_")
REPORT_PATH = os.path.join(os.path.dirname(__file__), f".pages_smoke_report_{_BATCH_TAG}.json")

# 预生成一张「永不过期」的合法 JWT（is_authenticated 仅本地解码 exp，不验签）
# 密钥集中到 modules.site_config.TEST_SMOKE_SECRET（仅测试桩，非生产）
from modules.site_config import TEST_SMOKE_SECRET

_FAKE_TOKEN = jwt.encode(
    {"sub": "demo", "username": "demo", "role": "admin", "exp": int(time.time()) + 999999},
    TEST_SMOKE_SECRET,
    algorithm="HS256",
)
_FAKE_USER = {
    "id": 1,
    "username": "demo",
    "role": "admin",
    "email": "demo@stocksignal.local",
}


def _collect_errors(at: AppTest) -> list[str]:
    """收集页面渲染出的 st.error / st.exception 小部件文本。"""
    out: list[str] = []
    try:
        for w in at.error:
            out.append(getattr(w, "value", str(w)))
    except Exception:
        pass
    try:
        for w in at.exception:
            # at.exception 是 Exception 对象，单独归类
            out.append("EXC:" + str(w))
    except Exception:
        pass
    return out


def _run_page(page_path: str, authed: bool, timeout_s: float = 150.0) -> dict:
    """加载并渲染单个页面。包在**守护线程**里跑，硬超时真正隔离「单页卡死」。

    ⚠️ 2026-12-04 CI 段错误根因之一：旧实现用 ``with ThreadPoolExecutor(...) as ex``，
    超时 ``fut.result(timeout)`` 只是主线程不再等，但 ``__exit__`` 仍会
    ``shutdown(wait=True)`` 把卡死页面的线程等到死；随后 pytest 又继续跑下一页，
    后台线程与下一页并发执行 Streamlit + akshare（py_mini_racer/V8）→ native 段错误
    （Ubuntu CI exit 139）。改成 daemon 线程 + ``join(timeout)``：超时立刻返回，
    不阻塞后续用例，也不阻止解释器退出。
    """
    import threading

    def _do():
        t0 = time.perf_counter()
        at = AppTest.from_file(page_path, default_timeout=120)
        if authed:
            at.session_state["auth_token"] = _FAKE_TOKEN
            at.session_state["auth_user"] = dict(_FAKE_USER)
        at.run()
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        pos_pct = None
        try:
            pos_pct = at.session_state.get("decision_pos_pct")
        except Exception:
            pass
        return {
            "exception_count": len(at.exception),
            "exceptions": [str(e) for e in at.exception[:3]],
            "errors": _collect_errors(at),
            "pos_pct": pos_pct,
            # 页面渲染耗时（离线打桩下的降级路径），供 P2-8 性能基线统计 P50/P95
            "elapsed_ms": elapsed_ms,
        }

    box: dict = {}

    def _target():
        try:
            box["value"] = _do()
        except BaseException as exc:  # noqa: BLE001 - 暂存后在主线程原样抛出
            box["error"] = exc

    th = threading.Thread(target=_target, name="pages-smoke", daemon=True)
    th.start()
    th.join(timeout_s)
    if th.is_alive():
        return {
            "exception_count": 1,
            "exceptions": [f"页面渲染超时(>{int(timeout_s)}s)被强制隔离，疑似卡死: {os.path.basename(page_path)}"],
            "errors": [],
            "elapsed_ms": None,
        }
    if "error" in box:
        raise box["error"]
    return box["value"]


def _isolate_writes(monkeypatch, tmp_path):
    """把页面的落盘路径重定向到临时目录，避免冒烟测试写脏真实的 data/。

    ⚠️ 为什么必须隔离：本测试用 AppTest **真跑页面**，而页面里的落盘逻辑
    （如《市场情绪》页的 record_ladder_snapshot）用的是真实 data/shepherd_ladder_history.json。
    离线 stub 下它会把 stub 出来的假梯队写进生产历史文件，污染晋级率链条 ——
    实测 2026-08-27 那条脏数据就是这么来的：它的 updated_at 落在跑测试的时间点上，
    而日期却取自 stub 的牧羊人 DataFrame，导致「今日梯队」被记到历史日期名下。

    副作用（可接受）：隔离后页面读不到真实历史，会走降级分支；
    本测试只验「不崩」，数据正确性由各模块的专项单测覆盖。
    """
    import modules.shepherd_ladder as _sl
    import modules.decision as _dec

    monkeypatch.setattr(_sl, "LADDER_FILE", str(tmp_path / "ladder_history.json"))
    monkeypatch.setattr(_dec, "SNAPSHOT_PATH", str(tmp_path / "daily_snapshot.json"))
    monkeypatch.setattr(_dec, "ARCHIVE_DIR", str(tmp_path / "snapshots"))


def _offline_network_stub(monkeypatch):
    """离线打桩：让所有页面取数路径**立即失败并走降级**，而非真连网挂起。

    ⚠️ 为什么必须有这层（真问题，非测试洁癖）：
    此前的版本只在文档里声称「monkeypatch requests/urllib 立即抛错」，
    实现里却漏掉了——页面冒烟测试**真去连网**。离线/弱网环境下：
    - 《仓位管理》calc_pnl 逐持仓取日线、《行情看板》《组合收益》批量取数，
      会卡在真实的握手/超时上，单页渲染 >150s 被线程隔离强制杀掉 → 误报失败。
    这层 stub 把网络入口全部速败（ConnectionError / URLError），逼出各取数函数
    既有的 try/except 降级分支——正是用户断网时真实看到的「优雅降级」页面。

    覆盖的四条网络入口：
    1. requests.get / post（akshare 等走 requests 模块级）
    2. requests.Session.get / post / request（akshare 走 Session 实例）
    3. urllib.request.urlopen（_safe_urlopen / news 直连）
    4. baostock.bs.login 直接返回失败（否则 bs.login() 真连 baostock 服务端挂起）
    """
    import requests as _requests
    import urllib.request as _urllib_req
    import urllib.error as _urllib_err

    def _conn_boom(*a, **k):
        raise _requests.exceptions.ConnectionError("offline stub")

    for _target in (_requests, _requests.Session):
        for _attr in ("get", "post", "request"):
            try:
                monkeypatch.setattr(_target, _attr, _conn_boom, raising=True)
            except AttributeError:
                pass

    def _url_boom(*a, **k):
        raise _urllib_err.URLError("offline stub")

    monkeypatch.setattr(_urllib_req, "urlopen", _url_boom, raising=True)

    # akshare 1.20+ 的 HTTP 已改为 curl_cffi / 自有 http 工具（CI 装到 1.20.73），
    # 只打桩 requests/urllib 拦不住：冒烟页会真连网，卡住的页面线程随后与下一页并发
    # 触发 py_mini_racer(V8) 多线程初始化 → native 段错误（2026-12-04 CI exit 139）。
    # 这里按「越具体越先」补三层，最后由 socket 兜底所有出口。
    try:
        import akshare.utils.http as _ak_http

        # akshare 1.20 的 utils.http 并非只有 request_with_retry：部分接口（尤其
        # 同花顺系）直接调 http.get/post，只桩 request_with_retry 会漏网真连网。
        # 这里把全部 HTTP 入口一次性打桩（libcurl 原生 DNS 会绕过 Python socket
        # 打桩，必须在 Python API 层拦住）。
        for _attr in ("request", "get", "post", "get_buffer", "request_with_retry",
                      "curl_request", "curl_get", "curl_post"):
            monkeypatch.setattr(_ak_http, _attr, _conn_boom, raising=False)
    except Exception:
        # 旧版 akshare 无此模块（本地 1.18.x 即如此），由下面的 curl/httpx/socket 守住
        pass

    try:
        import curl_cffi.requests as _curl_req

        for _attr in ("get", "post", "request"):
            monkeypatch.setattr(_curl_req, _attr, _conn_boom, raising=False)
            monkeypatch.setattr(_curl_req.Session, _attr, _conn_boom, raising=False)
    except Exception:
        pass

    try:
        import httpx as _httpx

        for _attr in ("get", "post", "request"):
            monkeypatch.setattr(_httpx, _attr, _conn_boom, raising=False)
            monkeypatch.setattr(_httpx.Client, _attr, _conn_boom, raising=False)
    except Exception:
        pass

    # 最底层兜底：任何走 Python 标准连接的 HTTP 客户端都速败。
    # ⚠️ 只拦 create_connection / getaddrinfo：不能拦 socket.socket.connect——
    # Windows 上 socket.socketpair() 会用 127.0.0.1 TCP 回环兜底并调用 connect，
    # 拦住它会让 Streamlit 1.68 AppTest 的事件循环（asyncio self-pipe）直接建不起来。
    import socket as _socket

    # py_mini_racer(V8)：同花顺系接口在发 HTTP 前先建 V8 并 eval ths.js。
    # V8 在 AppTest 工作线程里初始化后可能留下非守护 native 线程，导致测试全过、
    # 进程却卡在退出（2026-12-05 run 47406260335：batch 3 的 19 例 3 秒全绿，
    # 随后 12 分钟无输出直到 step 超时）。离线冒烟不需要真 V8，直接换 no-op。
    try:
        import py_mini_racer as _pmr

        class _NoopRacer:
            def __init__(self, *a, **k):
                pass

            def eval(self, *a, **k):
                return None

            def execute(self, *a, **k):
                return None

            def call(self, *a, **k):
                return ""

        monkeypatch.setattr(_pmr, "MiniRacer", _NoopRacer, raising=False)
    except Exception:
        pass

    def _socket_boom(*a, **k):
        raise OSError("offline stub: socket disabled")

    monkeypatch.setattr(_socket, "create_connection", _socket_boom, raising=True)
    monkeypatch.setattr(_socket, "getaddrinfo", _socket_boom, raising=True)

    # 离线打桩下所有「重试退避」都是纯浪费：2026-12-04 CI 实测 10_行情看板 单页
    # 40 次 urlopen 重试(0.5s+1.0s) 叠加 akshare 多重退避，直接撞穿 AppTest 120s 上限。
    # 只抑制 >=0.2s 的长睡眠，保留 1ms 级轮询（Streamlit 内部自旋依赖它）。
    import time as _time

    _real_sleep = _time.sleep

    def _fast_sleep(sec):
        if sec and sec >= 0.2:
            return
        _real_sleep(sec)

    monkeypatch.setattr(_time, "sleep", _fast_sleep, raising=True)

    # BaoStock：登录即失败，跳过其真连网路径（_ensure_login 见 error_code!='0' 返回 False）
    try:
        import baostock as bs

        class _FakeLogin:
            error_code = "1"
            error_msg = "offline stub"

        monkeypatch.setattr(bs, "login", lambda *a, **k: _FakeLogin(), raising=True)
        monkeypatch.setattr(bs, "logout", lambda *a, **k: None, raising=True)
    except Exception:
        pass

    # 清空 streamlit 内存缓存，避免上一页/上一轮的离线降级结果被缓存复用
    try:
        st.cache_data.clear()
    except Exception:
        pass


@pytest.mark.parametrize("page_path", PAGE_FILES, ids=lambda p: os.path.basename(p))
def test_page_renders_without_exception(page_path: str, monkeypatch, tmp_path):
    """游客态 + 已登录态下，页面渲染均不应抛出未捕获异常。"""
    _isolate_writes(monkeypatch, tmp_path)
    _offline_network_stub(monkeypatch)
    guest = _run_page(page_path, authed=False)
    authd = _run_page(page_path, authed=True)

    # 汇总写入报告（供排雷），即使本断言通过也保留
    _write_report(page_path, guest, authd)

    # 数据正确性守卫（消除「只验不崩」的安慰剂问题）：
    # 若《今日决策面板》成功算出仓位，则其暴露的 decision_pos_pct 必须落在 [5,95]
    # （极端硬约束已在 decision.derive_position 锁死上沿/下沿）。离线无数据时该值为 None，跳过。
    base = os.path.basename(page_path)
    if base == "54_今日决策面板.py" and authd.get("pos_pct") is not None:
        assert 5 <= authd["pos_pct"] <= 95, (
            f"决策面板算出非法仓位 {authd['pos_pct']}%，应落在 [5,95]"
        )

    msgs = []
    if guest["exception_count"]:
        msgs.append(f"[游客态] {guest['exceptions']}")
    if authd["exception_count"]:
        msgs.append(f"[已登录态] {authd['exceptions']}")
    assert not msgs, (
        f"页面 {os.path.basename(page_path)} 渲染抛出异常:\n" + "\n".join(msgs)
    )


def _write_report(page_path: str, guest: dict, authd: dict):
    report: dict = {}
    if os.path.exists(REPORT_PATH):
        try:
            with open(REPORT_PATH, "r", encoding="utf-8") as f:
                report = json.load(f)
        except Exception:
            report = {}
    report[os.path.basename(page_path)] = {
        "guest_exception": guest["exception_count"],
        "guest_errors": guest["errors"],
        "guest_ms": guest.get("elapsed_ms"),
        "auth_exception": authd["exception_count"],
        "auth_errors": authd["errors"],
        "auth_ms": authd.get("elapsed_ms"),
    }
    try:
        with open(REPORT_PATH, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def test_all_pages_collected():
    """防守：确保 pages/ 下确有页面被收集，防止 glob 失败导致测试空跑。"""
    assert len(ALL_PAGE_FILES) >= 30, f"收集到的页面数异常少: {len(ALL_PAGE_FILES)}"
