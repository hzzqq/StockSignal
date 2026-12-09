"""
auth/routes.py
--------------
所有接口严格走 utils.response.ok/fail，禁止直接返回字符串、HTML。
"""
from __future__ import annotations  # noqa: I001
import time
from flask import Blueprint, request, g, current_app
from sqlalchemy import select
from ..extensions import db
from ..utils.response import ok, fail
from ..utils.errors import ValidationError, AuthError
from ..utils.params import parse_int_param
from ..utils.ratelimit import is_allowed, is_allowed_ip, is_allowed_refresh, backoff_seconds, make_key
from ..models import OperationLog, User
from .service import (
    authenticate,
    issue_token,
    issue_refresh_token,
    decode_token,
    register_user,
    refresh_payload,
)
from .decorators import jwt_required

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _set_refresh_cookie(resp, user: User):
    """把刷新凭证写进 HttpOnly Cookie（P2-8）：JS 读不到，XSS 拿不走长期凭证。

    SameSite=Lax：跨站 POST（CSRF 面）不带 Cookie；Path 收窄到 /api/auth。
    Secure 由 STOCKSIGNAL_COOKIE_SECURE 控制（生产 HTTPS 必须开）。
    """
    name = current_app.config.get("REFRESH_COOKIE_NAME", "ss_refresh")
    window = int(current_app.config.get("JWT_REFRESH_SECONDS", 604800))
    resp.set_cookie(
        name,
        issue_refresh_token(user),
        max_age=window,
        httponly=True,
        secure=bool(current_app.config.get("COOKIE_SECURE", False)),
        samesite="Lax",
        path=current_app.config.get("REFRESH_COOKIE_PATH", "/api/auth"),
    )
    return resp


def _read_refresh_token() -> tuple[str, bool]:
    """按「Cookie → Authorization → body.refresh_token」顺序取刷新凭证。

    返回 (token, from_cookie)。Cookie 通道要求 typ=refresh；后两条是历史
    API 客户端的兼容通道，仍走原滑动窗口语义。
    """
    name = current_app.config.get("REFRESH_COOKIE_NAME", "ss_refresh")
    cookie_token = request.cookies.get(name)
    if cookie_token:
        return cookie_token.strip(), True
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        token = auth[len("Bearer "):].strip()
        if token:
            return token, False
    body = request.get_json(silent=True) if request.is_json else None
    if isinstance(body, dict):
        legacy = body.get("refresh_token")
        if isinstance(legacy, str) and legacy.strip():
            return legacy.strip(), False
    return "", False



def _parse_json() -> dict:
    """只接受 application/json 里的 JSON；其它类型直接 422。"""
    if not request.is_json:
        raise ValidationError("请求必须是 application/json 格式")
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError("请求体格式错误")
    return body


def _auth_rate_guard(ip: str, username: str):
    """登录/注册两级限流 + 渐进延迟。

    ① IP+用户名桶（5 次/60s）防单账号爆破；
    ② IP 全局桶（30 次/60s）兜住同一 IP 轮换用户名；
    ③ 同一用户名桶命中超过 2 次后，认证前渐进延迟（0.25s/次，上限 1.5s）。
    超限返回统一 429 响应；放行返回 None。
    """
    key = make_key(ip, username)
    user_ok = is_allowed(key)
    ip_ok = is_allowed_ip(ip)
    if not (user_ok and ip_ok):
        return fail(
            message="请求过于频繁，请稍后再试",
            code="rate_limited",
            http_status=429,
        )
    delay = backoff_seconds(key)
    if delay:
        time.sleep(delay)
    return None


@bp.post("/login")
def login():
    """
    POST /api/auth/login
    body: {"username": "...", "password": "..."}
    返回: {"status":"ok", "data": {"token": "...", "user": {...}}}
    """
    body = _parse_json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    # 长度防御：避免把超长字符串丢给数据库
    if len(username) > 64 or len(password) > 128:
        raise ValidationError("用户名或密码长度不合法")

    # 认证限流：IP+用户名 60s/5 次 + IP 全局桶 60s/30 次 + 渐进延迟，防爆破
    guarded = _auth_rate_guard(request.remote_addr or "", username)
    if guarded is not None:
        return guarded

    user = authenticate(username, password)
    token = issue_token(user)
    # 登录审计（T-144 缺陷①修复）：/api/auth/logins 曾恒空——登录成功从未落
    # OperationLog(action='login')。审计失败绝不阻断登录主流程（回滚+日志）。
    try:
        db.session.add(OperationLog(
            user_id=user.id,
            username=user.username,
            action="login",
            target=user.username,
            detail=f"ip={request.remote_addr or '-'}",
        ))
        db.session.commit()
    except Exception as e:  # noqa: BLE001
        db.session.rollback()
        import logging
        logging.getLogger(__name__).warning("登录审计落库失败: %s", e)
    return _set_refresh_cookie(
        ok(
            data={"token": token, "user": user.to_public()},
            message="登录成功",
        ),
        user,
    )


@bp.post("/register")
def register():
    """
    POST /api/auth/register
    body: {"username": "...", "password": "...", "confirm": "..."}
    开放注册：新用户角色固定为 user（不可自提权），返回 201 + user 公开信息。
    """
    body = _parse_json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    confirm = body.get("confirm") or body.get("confirm_password") or ""

    # 注册限流：同 IP+用户名 60s/5 次 + IP 全局桶，防批量注册/爆破
    guarded = _auth_rate_guard(request.remote_addr or "", username)
    if guarded is not None:
        return guarded

    user = register_user(username, password, confirm)
    return ok(
        data=user.to_public(),
        message="注册成功",
        code="created",
        http_status=201,
    )


@bp.get("/me")
@jwt_required
def me():
    """返回当前登录用户。"""
    return ok(data=g.current_user.to_public())


@bp.post("/refresh")
def refresh():
    """
    POST /api/auth/refresh（T-158 / P2-8）
    凭证来源优先级：HttpOnly Cookie（ss_refresh，typ=refresh）→ Authorization
    Bearer（历史通道）→ body.refresh_token（历史兼容）。
    返回: {"status":"ok", "data": {"token": "<新 access token>", "user": {...}}}

    与 login 的分工：login 认密码、落审计；refresh 只凭「仍在滑动窗口内的
    合法凭证」续期，不落 OperationLog（每次续期都审计会刷爆日志表，续期
    频率与限流共同约束滥用）。refresh 用独立限流桶（同 IP+身份 60s/30 次），
    不与登录密码桶共享，避免多标签页续期被误杀。
    成功时轮换 refresh Cookie，把窗口从本次续期重新起算。
    """
    token, from_cookie = _read_refresh_token()
    if not token:
        raise AuthError("缺少登录凭证", code="missing_token")
    payload = refresh_payload(token, require_refresh_typ=from_cookie)
    # 限流在资格校验之后：伪造 token 活不到这一步，不会污染限流计数。
    # refresh 用独立桶（默认 30 次/60s）：它只凭已签发凭证续期，不与登录密码桶共享，
    # 否则多标签页/频繁刷新超过 5 次/60s 就会把用户踢回登录页。
    if not is_allowed_refresh(make_key(request.remote_addr or "", payload.get("sub") or "")):
        return fail(
            message="请求过于频繁，请稍后再试",
            code="rate_limited",
            http_status=429,
        )
    user = User.query.filter_by(username=payload["sub"]).first()
    if user is None or not user.is_active:
        raise AuthError("用户不存在或已停用", code="user_inactive")
    new_token = issue_token(user)
    return _set_refresh_cookie(
        ok(
            data={"token": new_token, "user": user.to_public()},
            message="续期成功",
        ),
        user,
    )


@bp.post("/avatar")
@jwt_required
def save_avatar():
    """
    POST /api/auth/avatar
    body: {"avatar": "data:image/png;base64,...."}
    把当前用户头像（base64 data URL）按账号持久化到数据库，
    刷新 / 换设备 / 重启后端都不会丢失。仅接受 data:image/ 前缀，限制体积。
    """
    body = _parse_json()
    avatar = body.get("avatar")
    if not isinstance(avatar, str):
        raise ValidationError("头像数据格式不正确")
    # base64 后约 3MB（对应原图 ~2.2MB）；过大直接拒绝，避免撑爆 users 表
    if len(avatar) > 4_000_000:
        raise ValidationError("头像数据过大，请压缩到 3MB 以内")
    if not avatar.startswith("data:image/"):
        raise ValidationError("头像必须是 data:image/ 开头的 base64 图片")
    g.current_user.avatar = avatar
    db.session.commit()
    return ok(data=g.current_user.to_public(), message="头像已保存")


@bp.post("/settings")
@jwt_required
def save_settings():
    """
    POST /api/auth/settings
    body: {"settings": {"theme_mode": "dark", "font_size": "large", ...}}
    把当前用户偏好（主题 / 字号等）按账号持久化到数据库，刷新 / 换设备不丢。
    """
    import json as _json
    body = _parse_json()
    settings = body.get("settings")
    if not isinstance(settings, dict):
        raise ValidationError("settings 必须是对象")
    raw = _json.dumps(settings, ensure_ascii=False)
    if len(raw) > 10_000:
        raise ValidationError("设置数据过大")
    g.current_user.settings = raw
    db.session.commit()
    return ok(data=g.current_user.to_public(), message="设置已保存")


@bp.post("/logout")
def logout():
    """
    注销（P2-8）：必须清掉 HttpOnly 刷新 Cookie，否则用户「登出」后下次
    刷新页面又会被 Cookie 自动续回登录态。因此本端点不要求 access token
    有效（过期也应能登出），只做幂等清理。
    """
    resp = ok(message="已登出")
    name = current_app.config.get("REFRESH_COOKIE_NAME", "ss_refresh")
    resp.delete_cookie(
        name,
        path=current_app.config.get("REFRESH_COOKIE_PATH", "/api/auth"),
        httponly=True,
        secure=bool(current_app.config.get("COOKIE_SECURE", False)),
        samesite="Lax",
    )
    return resp


@bp.get("/token-info")
@jwt_required
def token_info():
    """
    调试/前端用：返回 token 中的非敏感声明。
    """
    auth = request.headers.get("Authorization", "")
    token = auth[len("Bearer "):].strip()
    payload = decode_token(token)
    safe = {k: v for k, v in payload.items() if k in ("sub", "uid", "role", "iat", "exp")}
    return ok(data=safe)


@bp.get("/logins")
@jwt_required
def login_history():
    """
    GET /api/auth/logins?limit=20
    返回当前用户最近的登录记录（来源：OperationLog action='login'），
    供「我的」页展示登录历史。
    """
    from ..extensions import db
    limit = parse_int_param("limit", default=20, hi=50)
    stmt = (
        select(OperationLog)
        .where(OperationLog.user_id == g.current_user.id, OperationLog.action == "login")
        .order_by(OperationLog.id.desc())
        .limit(limit)
    )
    rows = db.session.execute(stmt).scalars().all()
    return ok(
        data=[r.to_dict() for r in rows],
        message="success",
    )
