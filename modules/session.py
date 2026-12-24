"""
"""
from __future__ import annotations  # noqa: I001

import json
import logging
import os
import time

import jwt
from datetime import datetime  # noqa: F401

import streamlit as st  # noqa: I001 - D2-后段订正：恢复顶层导入。PEP 562 __getattr__
# 只能拦截属性访问，拦不住函数体内的裸名 st（init_session_state 等 67 处在调用期
# NameError）；streamlit 库本身 headless 可导入（conftest 兜底桩覆盖无 venv 场景），
# monkeypatch.setattr(session, "st", stub) 测试范式不受影响。

from modules.request_utils import http_get, http_post
from modules.site_config import API_BASE
from modules.time_utils import now_cst_naive  # noqa: F401

# D2 解耦订正（docs/frontend-v2/V1-RETIREMENT-EXECUTION-PLAN.md §14）：
# 原 session_api / session_user 的顶层 re-export 块已删除——纯网络层（api_get 族）
# 真理源迁至 modules/api_client.py（backend/ 生产消费者已改指）；UI 渲染符号
# （session_user / ui_kit / page_guard）属 D2-后段死代码清理范围，v1 渲染路径的
# 旧消费者不再受支持。

FONT_DEFAULT = "medium"  # 原 modules.ui_theme 常量（ui_theme 已退役；唯一消费者在本模块，值硬拷贝）


# 与子模块共用同名 logger（同一实例）：test_exception_logging 等按名注入继续生效
logger = logging.getLogger("modules.session")


KEY_TOKEN = "auth_token"
KEY_USER = "auth_user"
QP_TOKEN = "token"
QP_USER = "u"
QP_PREFS = "prefs"  # 用户偏好（主题/字体）持久化参数
_TOKEN_INVALID = "___token_invalid_sentinel___"
_TOKEN_EXPIRED = "___token_expired_sentinel___"
_REFRESH_REJECTED = "___refresh_rejected_sentinel___"

def init_session_state() -> None:
    """
    在每个页面入口先调一次，从 session_state / query_params 恢复登录态。
    必须在页面最开头调用（任何其它 st.xxx 之前，st.set_page_config 之后）。

    刷新「保持登录」的根本机制：
    1) 登录成功 → token 写入 session_state + URL query_params
    2) 每次页面加载 → 先从 session_state 取；没有则从 URL query_params 恢复
       （F5 刷新时浏览器保留 URL，token 仍在 query_params 中 → 直接恢复，无需网络）
    3) 立刻把 token「回写」到 URL query_params，保证刷新瞬间 URL 一定带 token。
       （st.switch_page 默认会清空 query 参数，所以每次加载都要补回，
        否则导航后再刷新就会掉登录。）
    """
    if KEY_TOKEN not in st.session_state:
        st.session_state[KEY_TOKEN] = None
    if KEY_USER not in st.session_state:
        st.session_state[KEY_USER] = None

    # 1) session_state 里已有 → 直接用；否则 2) 从 URL query_params 恢复
    if not st.session_state[KEY_TOKEN]:
        _restore_from_query_params()
    # 2.5) T-206：localStorage 兜底已废弃删除。原 auth_persist 用 st.markdown 注入
    #      <script>，被 Streamlit 剥离（从未生效）；且其「补回 URL 并跳转父页」依赖
    #      component iframe 导航父窗口，被 sandbox（无 allow-top-navigation）拦截——
    #      架构上不可行，勿再引入。登录态持久化现由 URL query_params 承载：登录写、
    #      每帧 _sync_query_params 把 token 回写 URL。

    # 3) 把已恢复的 token「回写」到 URL query_params（刷新保持登录的根本保障）。
    # 原实现漏了这一步，导致仅凭 localStorage 兜底恢复的 token 始终未同步回 URL，
    # 一旦 localStorage 也被清空便直接掉登录，且违背本模块「URL 为登录态主存储」的契约。
    # _sync_query_params 仅在值变化时写入，幂等、不会触发 rerun 死循环。
    if st.session_state.get(KEY_TOKEN):
        _sync_query_params()

    # 4) 恢复用户偏好（主题 / 字体）：先试 URL query_params（刷新/导航可靠）；
    #    若 URL 无偏好但 localStorage 有（浏览器关闭后再打开），则从 localStorage 兜底恢复。
    _prefs = _restore_prefs_from_query_params()
    if _prefs:
        st.session_state.setdefault("theme_mode", _prefs.get("theme_mode", "dark"))
        st.session_state.setdefault("font_size", _prefs.get("font_size", FONT_DEFAULT))
        st.session_state.setdefault("ui_style", _prefs.get("ui_style", "classic"))
    # prefs_persist 本地兜底已随 D2 退役（v1 localStorage 注入从未被 Streamlit 支持）；
    # 偏好恢复现仅走 URL query_params 单一路径。
    _sync_prefs_query_params()

    # 记录当前页面作用域（供「个股分析」强制暗色等按页面生效的逻辑使用，
    # 不改写全局 theme_mode，避免访问该页后其它页面被意外变暗）。
    # _active_page 由各页面在顶部用 __file__ 设置，这里仅做兜底默认值。
    st.session_state.setdefault("_active_page", "")

    # 清理旧版侧边栏/嵌入相关缓存键，避免旧状态影响新导航（闪一下旧侧边栏）
    for _old_key in ("_embed_active", "_sidebar_collapsed", "_old_nav", "_nav_cache"):
        st.session_state.pop(_old_key, None)



def _restore_from_query_params() -> None:
    """从 URL query_params 读取 token，恢复到 session_state。

    快速路径：URL 里直接带 user JSON，无需网络请求即可瞬时恢复（刷新立即生效）。
    兜底：调 /api/auth/me 校验 token 并取回 user。
    """
    try:
        qp = st.query_params
        token = qp.get(QP_TOKEN)
        if not token:
            return

        # 快速路径：直接还原 user（刷新无网络依赖）
        user = None
        raw_user = qp.get(QP_USER)
        if raw_user:
            try:
                user = json.loads(raw_user)
            except Exception as e:
                logger.warning(f"[session] 处理异常: {e}")
                user = None

        # 兜底：URL 无 user 或解析失败 → 校验 token 取回
        if not isinstance(user, dict):
            user = _verify_token(token)

        if isinstance(user, dict):
            st.session_state[KEY_TOKEN] = token
            st.session_state[KEY_USER] = user
        elif user is _TOKEN_EXPIRED:
            # T-158：过期先静默续期——成功即恢复登录（_try_refresh 内部已 set_auth
            # 更新三层存储）；后端明确拒绝才走失效清理；网络瞬态保留现有登录态
            # （与下方「校验网络异常保留登录态」同语义，避免后端抖动误踢）。
            r = _try_refresh()
            if r is True:
                return
            if r is _REFRESH_REJECTED:
                _clear_query_params()
        elif user is _TOKEN_INVALID:
            # token 明确失效（过期/伪造）→ 清掉 URL 参数（T-206：localStorage 兜底
            # 已删除，无需再同步清理）。
            _clear_query_params()
        else:
            # None = 网络/服务端瞬态错误：保留现有 token 与登录态，后端恢复后自动恢复
            logger.warning("[session] token 校验网络异常，保留现有登录态，待后端恢复")
    except Exception as e:
        logger.warning(f"[session] _restore_from_query_params error: {e}")



def _sync_query_params() -> None:
    """
    把当前 session 里的 token/user 回写到 URL query_params。
    这是「刷新保持登录」的根本保障：无论怎样导航，页面加载后 URL 都会补回 token，
    下次 F5 时 query_params 直接恢复登录态，状态与刷新前完全一致。
    仅在值变化时写入，避免无意义的 rerun 死循环。
    """
    token = st.session_state.get(KEY_TOKEN)
    if not token:
        return
    try:
        qp = st.query_params
        if qp.get(QP_TOKEN) != token:
            qp[QP_TOKEN] = token
        user = st.session_state.get(KEY_USER)
        if user is not None:
            # 头像体积大（base64），不写进 URL，避免地址栏爆掉；
            # 刷新后由 /api/auth/me 重新拉取（见 get_avatar_data_url）。
            u_safe = {k: v for k, v in user.items() if k != "avatar"}
            u_str = json.dumps(u_safe, ensure_ascii=False)
            if qp.get(QP_USER) != u_str:
                qp[QP_USER] = u_str
    except Exception as e:
        logger.warning(f"[session] _sync_query_params error: {e}")



def _me_response_valid(data) -> bool:
    """纯函数：判断 /api/auth/me 的 `data`（user 对象）是否构成已登录的有效证明。

    接受以下任一结构（且 data 必须是 dict）：
      - 含 truthy 的 'username'
      - 含 truthy 的 'uid'
      - 嵌套 user 字典含 truthy 的 'username'
    空字符串 / None / 非 dict 一律视为无效。
    """
    if not isinstance(data, dict):
        return False
    if data.get("username"):
        return True
    if data.get("uid"):
        return True
    nested = data.get("user")
    if isinstance(nested, dict) and nested.get("username"):
        return True
    return False



def _verify_token(token: str):
    """调 /api/auth/me 验证 token。

    返回：
      - user dict           ：有效
      - _TOKEN_INVALID 哨兵  ：后端明确返回 401/403 或 status!=ok，token 已失效/伪造，应清登录态
      - None                ：网络错误/超时/5xx 等瞬态异常，无法判定，调用方应保留现有登录态
    """
    try:
        resp = http_get(
            f"{API_BASE}/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
            timeout=3,
        )
        if resp.status_code == 200:
            body = resp.json()
            if body.get("status") == "ok":
                data = body.get("data") or {}
                # /api/auth/me 返回 data 即为 user 对象（扁平结构）
                # 兼容 username / uid / 嵌套 user.username 多种有效登录证明
                if _me_response_valid(data):
                    # 兼容：若 data 内仍嵌套 user 键，返回内层 user 对象
                    if isinstance(data.get("user"), dict):
                        return data["user"]
                    return data
            # 200 但 status!=ok（如 token 过期但非标准 401）→ 视为无效
            return _TOKEN_INVALID
        if resp.status_code in (401, 403):
            # T-158：区分「过期」与「无效」——过期可静默续期，伪造/无效不可
            try:
                code = (resp.json() or {}).get("code")
            except Exception as e:
                logger.warning(f"[session] 401 body 解析异常: {e}")
                code = None
            if code == "token_expired":
                return _TOKEN_EXPIRED
            return _TOKEN_INVALID
        # 5xx / 其他状态码：服务端瞬态，保留登录态
        return None
    except Exception as e:
        logger.warning(f"[session] 处理异常: {e}")
        # 网络错误/超时：无法判定，保留现有登录态，不踢出（修复刷新时后端抖动被误踢）
        return None



def _try_refresh():
    """静默续期（T-158）：用现有 token 换新 access token。

    返回：
      - True               ：续期成功，新 token/user 已通过 set_auth 写入三层存储
      - _REFRESH_REJECTED  ：后端明确拒绝（超窗/用户禁用/伪造）→ 调用方应清登录态
      - None               ：网络瞬态/5xx，无法判定 → 调用方应保留登录态
    """
    token = st.session_state.get(KEY_TOKEN)
    if not token:
        return _REFRESH_REJECTED
    try:
        resp = http_post(
            f"{API_BASE}/api/auth/refresh",
            headers={"Authorization": f"Bearer {token}"},
            timeout=3,
        )
        if resp.status_code == 200:
            body = resp.json()
            if body.get("status") == "ok":
                data = body.get("data") or {}
                new_token = data.get("token")
                user = data.get("user")
                if new_token and isinstance(user, dict) and _me_response_valid(user):
                    set_auth(new_token, user)
                    logger.info("[session] token 已静默续期")
                    return True
            # 200 但 status!=ok / data 不完整：按明确拒绝处理（异常响应不值得重试）
            return _REFRESH_REJECTED
        if resp.status_code in (401, 403):
            return _REFRESH_REJECTED
        # 5xx / 其他：服务端瞬态
        return None
    except Exception as e:
        logger.warning(f"[session] refresh 网络异常: {e}")
        return None



def set_auth(token: str, user: dict) -> None:
    """登录 / 注册成功时调用：写入 session_state + URL query_params + 浏览器 localStorage。"""
    st.session_state[KEY_TOKEN] = token
    st.session_state[KEY_USER] = user
    # 应用后端保存的偏好（按账号），覆盖默认值，实现「换设备也不丢设置」
    _apply_user_settings(user)
    try:
        st.query_params[QP_TOKEN] = token
        st.query_params[QP_USER] = json.dumps(user, ensure_ascii=False)
    except Exception as e:
        logger.warning(f"[session] set_auth query_params error: {e}")



def clear_auth() -> None:
    """退出登录时调用：清除 session_state + URL query_params。"""
    st.session_state[KEY_TOKEN] = None
    st.session_state[KEY_USER] = None
    _clear_query_params()



def _clear_query_params() -> None:
    try:
        qp = st.query_params
        for k in (QP_TOKEN, QP_USER):
            if k in qp:
                del qp[k]
    except Exception as e:
        logger.warning(f"[session] _clear_query_params error: {e}")



def _current_prefs() -> dict:
    """从 session_state 收集当前偏好。"""
    return {
        "theme_mode": st.session_state.get("theme_mode", "dark"),
        "font_size": st.session_state.get("font_size", FONT_DEFAULT),
        "ui_style": st.session_state.get("ui_style", "classic"),
    }



def _restore_prefs_from_query_params() -> dict:
    """从 URL query_params 读取 prefs JSON，返回 dict（无则空）。"""
    try:
        raw = st.query_params.get(QP_PREFS)
        if raw:
            return json.loads(raw)
    except Exception as e:
        logger.warning(f"[session] 解析 prefs query 失败: {e}")
    return {}



def _sync_prefs_query_params() -> None:
    """把当前偏好回写到 URL query_params，保证刷新 / 导航后偏好不丢（仅在变化时写，避免重跑死循环）。"""
    try:
        prefs = _current_prefs()
        cur = st.query_params.get(QP_PREFS)
        new = json.dumps(prefs, ensure_ascii=False)
        if cur != new:
            st.query_params[QP_PREFS] = new
    except Exception as e:
        logger.warning(f"[session] _sync_prefs_query_params error: {e}")



def _apply_user_settings(user: dict | None) -> None:
    """把后端返回的用户偏好（theme_mode / font_size）应用到当前会话，覆盖默认值。"""
    settings = (user or {}).get("settings")
    if not isinstance(settings, dict):
        return
    if settings.get("theme_mode") in ("dark", "light"):
        st.session_state["theme_mode"] = settings["theme_mode"]
    if settings.get("font_size"):
        st.session_state["font_size"] = settings["font_size"]
    # D2-收尾段：ui_style / ui_theme 随 v1 退役，仅保留账号级主题与字号偏好。



def save_user_setting(key, value) -> None:
    """把用户自定义设置项（如扫描池）按账号持久化到后端 settings JSON。失败静默忽略。"""
    token = get_token()
    if not token:
        return
    try:
        user = get_user() or {}
        settings = dict(user.get("settings") or {})
        settings[key] = value
        user["settings"] = settings
        st.session_state[KEY_USER] = user
        http_post(
            f"{API_BASE}/api/auth/settings",
            json={"settings": settings},
            headers={"Authorization": f"Bearer {token}"},
            timeout=3,
        )
    except Exception as e:
        logger.warning(f"[session] push_settings_to_backend 失败: {e}")



def get_token() -> str | None:
    return st.session_state.get(KEY_TOKEN)



def mask_token(token, keep_head: int = 4, keep_tail: int = 4) -> str:
    """安全脱敏 token（新能力，供日志/调试展示）：仅保留首尾各 keep_head/keep_tail 位，中间以 * 代替。

    绝不输出完整凭证；空或极短 token 返回占位符，避免反向泄露长度之外的信息。
    这是「可观测性 + 安全」的一次性增强：原先 token 一旦进入日志即整段明文，存在泄露风险。
    """
    if not token:
        return ""
    t = str(token)
    if len(t) <= keep_head + keep_tail:
        return "****"
    return f"{t[:keep_head]}{'*' * (len(t) - keep_head - keep_tail)}{t[-keep_tail:]}"



def get_user() -> dict | None:
    return st.session_state.get(KEY_USER)



def is_authenticated() -> bool:
    """检查是否已登录，并在本地校验 JWT 是否过期。

    仅检查 token 存在会导致「token 已过期但前端仍显示登录」的不一致。
    这里用 PyJWT 无签名验证地解析 exp：
    - 未过期 → True；
    - 已过期（T-158）→ 先试静默续期（滑动窗口内无感换新），续期成功仍算已登录；
      后端明确拒绝才清登录态；网络瞬态保留登录态（后端不可达时踢人只会放大故障）。
    """
    token = st.session_state.get(KEY_TOKEN)
    if not token:
        return False
    try:
        payload = jwt.decode(token, options={"verify_signature": False})
        exp = payload.get("exp")
        if exp and isinstance(exp, (int, float)) and int(exp) < int(time.time()):
            r = _try_refresh()
            if r is True:
                return True
            if r is _REFRESH_REJECTED:
                clear_auth()
                return False
            # None：网络瞬态，保留现有登录态，待后端恢复
            return True
        return True
    except Exception as e:
        logger.warning(f"[session] token 校验异常: {e}")
        return False



def auth_headers() -> dict:
    """返回带 Authorization 的 requests headers dict。"""
    token = get_token()
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}



def is_admin() -> bool:
    user = get_user() or {}
    return user.get("role") == "admin"



__all__ = [
    "logger",
    "KEY_TOKEN",
    "KEY_USER",
    "QP_TOKEN",
    "QP_USER",
    "QP_PREFS",
    "_TOKEN_INVALID",
    "_TOKEN_EXPIRED",
    "_REFRESH_REJECTED",
    "init_session_state",
    "_restore_from_query_params",
    "_sync_query_params",
    "_me_response_valid",
    "_verify_token",
    "_try_refresh",
    "set_auth",
    "clear_auth",
    "_clear_query_params",
    "_current_prefs",
    "_restore_prefs_from_query_params",
    "_sync_prefs_query_params",
    "_apply_user_settings",
    "save_user_setting",
    "get_token",
    "mask_token",
    "get_user",
    "is_authenticated",
    "auth_headers",
    "is_admin",
    "API_BASE",
]
