"""
backend/app.py
==============
StockSignal 管理后端入口。

本文件专门修一处高危问题：登录后响应体里夹杂了 HTML 标签、调试信息。
修复策略：
  1. 所有路由（无论业务层、auth 层、debug 接口）必须返回 utils.response.ok/fail 包装的 JSON。
  2. 全局 errorhandler 覆盖 ApiError、HTTPException、Exception 三类，
     强制走 JSON，绝不放行 Flask 默认的 HTML 错误页。
  3. 关闭 PROPAGATE_EXCEPTIONS；开启 JSON 排序 + UTF-8。
  4. 错误信息不暴露内部实现：
        - 生产模式不返回 traceback、文件路径、模块名
        - 仅允许 EXPOSE_INTERNAL_ERROR=1 调试时再打开
"""
from __future__ import annotations  # noqa: I001
import logging
import os
import time
from flask import Flask
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from .config import Config
from .extensions import db
from .utils.response import fail
from .utils.errors import ApiError


def _enable_sqlite_concurrency(app: Flask) -> None:
    """针对 SQLite 配置并发友好的连接参数，从根本消除多用户并发写入导致的
    「database is locked / 接口堵塞」。

    做法：
      - WAL 日志模式：允许并发读 + 单写互不阻塞（读永不等待写）。
      - busy_timeout=30s：写冲突时等待而非立即报错。
      - synchronous=NORMAL：WAL 下兼顾性能与安全的推荐档。
      - 每个请求结束 db.session.remove()：连接及时归还连接池，避免高并发占满。
    仅对文件型 SQLite 生效；内存库/其他数据库自动跳过，不影响单元测试。
    """
    from sqlalchemy import event

    # 方言判定收敛到 db_dialect 单一真源：
    # - SQLite：保留 WAL + busy_timeout + synchronous（既有行为逐字节不变）；
    # - PostgreSQL：MVCC 天然并发友好，无需（也不支持）SQLite PRAGMA，直接跳过。
    from backend.db_dialect import Dialect, dialect_from_url

    uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if dialect_from_url(uri) is not Dialect.SQLITE:
        return
    if uri.startswith("sqlite:///:memory:"):
        return  # 内存库每连接独立，WAL 无意义

    # db.engine 必须在应用上下文内访问（FSA 3.x 要求），否则报
    # "Working outside of application context"
    with app.app_context():
        engine = db.engine

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_con, con_record):  # noqa: ANN001
            cur = dbapi_con.cursor()
            try:
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA busy_timeout=30000")
                cur.execute("PRAGMA synchronous=NORMAL")
                cur.execute("PRAGMA foreign_keys=ON")
            finally:
                cur.close()

    @app.teardown_appcontext
    def _close_db_session(exc=None):  # noqa: ANN001
        db.session.remove()


def create_app(config_object: type = Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)

    # ---- 扩展 ----
    db.init_app(app)
    CORS(app, resources={r"/api/*": {"origins": app.config.get("CORS_ORIGINS", "*")}})

    # ---- 多用户并发：SQLite 启用 WAL + busy_timeout，并归还连接 ----
    _enable_sqlite_concurrency(app)

    # ---- 蓝图 ----
    from .auth.routes import bp as auth_bp  # noqa: I001
    from .api.dashboard import bp as dashboard_bp
    from .api.admin_routes import bp as admin_bp
    from .api.stock_routes import bp as stock_bp
    from .api.config_routes import bp as config_bp
    from .api.market_routes import bp as market_bp
    from .api.task_routes import bp as task_bp
    from .api.chat_routes import bp as chat_bp
    from .api.alert_routes import bp as alert_bp
    from .api.stock_tag_routes import bp as stock_tag_bp
    from .api.forum_routes import bp as forum_bp
    from .api.market_alert_routes import bp as market_alert_bp
    from .api.order_routes import bp as order_bp
    from .api.research_routes import bp as research_bp
    from .api.recommend_routes import bp as recommend_bp
    from .api.read_routes import bp as read_bp
    from .api.pattern_routes import bp as pattern_bp
    from .api.paper_write_routes import bp as paper_write_bp
    from .api.portfolio_write_routes import bp as portfolio_write_bp
    from .api.earnings_routes import bp as earnings_bp
    from .api.export_routes import bp as export_bp
    from .api.nl_execute_routes import bp as nl_execute_bp
    from .api.client_log_routes import bp as client_log_bp
    from .api.advisor_note_routes import bp as advisor_note_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(stock_bp)
    app.register_blueprint(config_bp)
    app.register_blueprint(market_bp)
    app.register_blueprint(task_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(alert_bp)
    app.register_blueprint(stock_tag_bp)
    app.register_blueprint(forum_bp)
    app.register_blueprint(market_alert_bp)
    app.register_blueprint(order_bp)
    app.register_blueprint(research_bp)
    app.register_blueprint(recommend_bp)
    app.register_blueprint(read_bp)
    app.register_blueprint(pattern_bp)
    app.register_blueprint(paper_write_bp)
    app.register_blueprint(portfolio_write_bp)
    app.register_blueprint(earnings_bp)
    app.register_blueprint(export_bp)
    app.register_blueprint(nl_execute_bp)
    # 前端异常上报（匿名可写、白名单字段、进程内限流；详见 api/client_log_routes.py）
    app.register_blueprint(client_log_bp)
    app.register_blueprint(advisor_note_bp)

    # ---- 市场指标异动定时调度器（守护线程，测试/禁用环境自动跳过）----
    try:
        from .market_alert_engine import start_alert_scheduler
        start_alert_scheduler(app)
    except Exception as e:  # noqa: BLE001
        app.logger.warning("启动市场异动调度器失败（不影响主服务）：%s", e)

    # ---- 智能条件单定时调度器（守护线程，测试/禁用环境自动跳过）----
    try:
        from .conditional_engine import start_conditional_scheduler
        start_conditional_scheduler(app)
    except Exception as e:  # noqa: BLE001
        app.logger.warning("启动条件单调度器失败（不影响主服务）：%s", e)

    # ---- 券商委托回报对账调度器（交易时段守护线程，测试/禁用环境自动跳过）----
    try:
        from .broker.reconcile import start_reconcile_scheduler
        start_reconcile_scheduler(app)
    except Exception as e:  # noqa: BLE001
        app.logger.warning("启动委托回报对账调度器失败（不影响主服务）：%s", e)

    # ---- 自驱研究调度器（H1+ 方向 B，守护线程，测试/禁用环境自动跳过）----
    # 盯到市场异动 → 自驱发起只读研究 → 落库 research_runs（复用 H1 只读红线 + 有界 clamp）
    try:
        from .research_watch import start_research_watch_scheduler
        start_research_watch_scheduler(app)
    except Exception as e:
        app.logger.warning("启动自驱研究调度器失败（不影响主服务）：%s", e)

    # ---- 每日荐股调度器（T-233，守护线程，交易日 15:30 后生成；测试/禁用环境自动跳过）----
    try:
        from .recommend_scheduler import start_recommend_scheduler
        start_recommend_scheduler(app)
    except Exception as e:
        app.logger.warning("启动荐股调度器失败（不影响主服务）：%s", e)

    # ---- 每日数据刷新调度器（T-324 方向A，工作日 ≥17:35 增量刷新牧羊人历史 +
    #      P1 停更告警；测试/禁用环境自动跳过）----
    try:
        from .data_refresh_engine import start_data_refresh_scheduler
        start_data_refresh_scheduler(app)
    except Exception as e:
        app.logger.warning("启动数据刷新调度器失败（不影响主服务）：%s", e)

    # ---- P1 信号同步调度器（守护线程：单向同步 + 体检 + 状态快照，幂等；
    #      与 data_refresh 的「跨仓停更告警」分工，测试/禁用环境自动跳过）----
    try:
        from .p1_sync_scheduler import start_p1_sync_scheduler
        start_p1_sync_scheduler(app)
    except Exception as e:
        app.logger.warning("启动 P1 同步调度器失败（不影响主服务）：%s", e)

    # ---- 冷启动预热行业资金流缓存：避免登录页 public-picks 首访吃满东财超时 ----
    # warm_fundflow_caches 幂等 + 后台 daemon 线程 + 失败静默降级，绝不阻塞启动。
    try:
        from modules.fundflow import warm_fundflow_caches
        warm_fundflow_caches()
    except Exception:  # 预热失败不影响服务可用性，取数端自有降级
        logging.getLogger(__name__).warning("[app] fundflow 预热钩子调用失败", exc_info=True)

    # ---- 全局错误处理：把任何出口都锁回 JSON ----
    _register_error_handlers(app)
    _register_security_headers(app)
    _register_monitoring(app)
    _register_json_enforcement(app)

    # 关闭异常传播，避免默认 handler 漏出 HTML
    app.config["PROPAGATE_EXCEPTIONS"] = False
    app.config["TRAP_HTTP_EXCEPTIONS"] = False
    # JSON 字段顺序稳定。Flask 3.x 的 JSONProvider stub 未声明 sort_keys，
    # 直接赋值会触发 mypy attr-defined；此前用 setattr 规避，却又触发 ruff B010
    # （常量属性名不该用 setattr）。这里改用精准类型豁免，让 lint 与类型检查同时过。
    app.json.sort_keys = False  # type: ignore[attr-defined]

    # 可用性加固：限制请求体大小，防止超大 payload 造成内存/DoS。
    # ⚠️ 历史缺陷（2026-11-20 探针实测修复）：Flask 默认 config 已预置
    # MAX_CONTENT_LENGTH=None，旧写法 setdefault(…, 2MB) 是死代码从未生效，
    # 超大请求会一路穿透到端点层。显式赋值 + 可用环境变量覆盖。
    # 上限必须 > review-images 的 5MB 图片限制（端点自身 5MB 校验先于 413 触发），
    # 故对显式配置的过小值钳到 6MB 下限；部署可用 STOCKSIGNAL_MAX_UPLOAD_MB 覆盖。
    try:
        _max_upload_mb = max(6, int(os.environ.get("STOCKSIGNAL_MAX_UPLOAD_MB", "10")))
    except (TypeError, ValueError):
        _max_upload_mb = 10
    app.config["MAX_CONTENT_LENGTH"] = _max_upload_mb * 1024 * 1024

    # ---- 健康检查（同样走 ok() 包装；含 DB 连通性探针）----
    @app.get("/api/health")
    def health():
        from sqlalchemy import text

        from .utils.response import ok

        components: dict[str, str] = {"backend": "alive"}
        try:
            with db.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            components["database"] = "ok"
        except Exception as exc:  # 探针失败不应让健康检查本身 500
            components["database"] = "error"
            components["database_detail"] = str(exc)[:200]

        status = "alive" if components.get("database") == "ok" else "degraded"
        return ok(
            data={
                "service": "stocksignal-backend",
                "status": status,
                "components": components,
            }
        )

    # ---- 后端管理界面（适配前端金融风格；独立的有意 HTML 页，非 API）----
    # 说明：全局 errorhandler 仍对异常返回 JSON；本路由仅成功路径返回 text/html，
    # 同源调用既有鉴权 API，不注入任何用户输入，无 XSS 风险。
    from .admin_ui import render_admin_ui

    @app.get("/")
    @app.get("/admin")
    def admin_ui():
        return render_admin_ui()

    # ---- 网页作品集静态托管（webapps/，追加式收录，见 webapps/README.md）----
    # send_from_directory 自带 safe_join 防目录穿越（../、..%2f 等）；
    # 回归测试：backend/tests/test_webapps_static_route.py。
    from pathlib import Path

    from flask import send_from_directory

    webapps_dir = Path(__file__).resolve().parent.parent / "webapps"

    @app.get("/webapps/<path:filename>")
    def webapps_static(filename: str):
        return send_from_directory(webapps_dir, filename)

    # ---- OpenAPI 契约面（T-159）：机器可读 spec + Swagger UI 文档页 ----
    from .openapi import register_openapi

    register_openapi(app)

    return app


# =====================================================================
# 错误处理
# =====================================================================

def _register_json_enforcement(app: Flask) -> None:
    """API 边界加固：变异请求（POST/PUT/PATCH）到 /api/ 必须携带 JSON 正文。

    非 JSON 媒体类型（form / multipart 等）一律返回结构化 415，
    避免畸形/表单体绕过 get_json 解析、造成非预期行为或被表单 CSRF 式提交利用。
    空正文（无 body）放行，由路由自行校验必填字段。
    """
    from .utils.response import fail  # noqa: I001
    from flask import request

    @app.before_request
    def _require_json():
        if not request.path.startswith("/api/"):
            return None
        if request.method not in ("POST", "PUT", "PATCH"):
            return None
        # 最小白名单豁免：图片上传端点必须走 multipart/form-data（文件二进制
        # 无法用 JSON 承载），此处仅对精确路径放行，其余 JSON 强制校验不变。
        _MULTIPART_WHITELIST = {
            "/api/v2/read/review-images",
            # 87 语音事件：音频二进制只能走 multipart，无法用 JSON 承载。
            "/api/v2/read/voice-events",
        }
        if request.path in _MULTIPART_WHITELIST:
            return None
        ct = request.headers.get("Content-Type") or ""
        if not ct:
            # 无 Content-Type：交由路由自行校验必填字段（保持既有行为）
            return None
        if not ct.startswith("application/json"):
            # 与 auth._parse_json 一致：非 JSON 媒体类型返回 422 结构化信封
            return fail(
                message="请求体必须为 JSON",
                code="validation_error",
                http_status=422,
            )
        return None


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def _api_error(err: ApiError):
        return err.to_response()

    @app.errorhandler(HTTPException)
    def _http_error(err: HTTPException):
        # 任何 werkzeug HTTP 异常（404/405/415/...）一律 JSON
        # 注意：name 字段可能含 HTML，按需做安全消息替换
        code = (err.name or "http_error").lower().replace(" ", "_")
        code_map = {
            "not_found": (404, "资源不存在"),
            "method_not_allowed": (405, "请求方法不被允许"),
            "unsupported_media_type": (415, "不支持的媒体类型"),
            "bad_request": (400, "请求参数错误"),
            "forbidden": (403, "无权限访问"),
            "unauthorized": (401, "未授权"),
            "request_entity_too_large": (413, "请求体过大"),
            "internal_server_error": (500, "服务内部错误"),
        }
        if code in code_map:
            http_status, safe_msg = code_map[code]
        else:
            safe_msg = "请求被拒绝"
            http_status = err.code or 500
        return fail(
            message=safe_msg,
            code=code if code in code_map else "http_error",
            http_status=http_status,
        )

    @app.errorhandler(Exception)
    def _unhandled(err: Exception):
        # 关键：未捕获异常绝不放行原始 traceback / HTML
        # 服务端记录日志（运维需要），但响应体严格脱敏
        app.logger.exception("Unhandled exception: %s", type(err).__name__)
        expose = app.config.get("EXPOSE_INTERNAL_ERROR", False)
        if expose:
            # 仅调试模式才返回类型/消息；不允许回 HTML
            return fail(
                message=f"{type(err).__name__}: {err}",
                code="internal_error",
                http_status=500,
            )
        return fail(
            message="服务内部错误",
            code="internal_error",
            http_status=500,
        )


def _register_security_headers(app: Flask) -> None:
    @app.after_request
    def _add_headers(resp):
        ct = resp.headers.get("Content-Type", "")
        # 安全网：把「意外」的非 JSON 响应强制为 JSON，避免 Flask 默认 HTML 错误页泄漏。
        # 有意的管理界面 HTML 页（text/html）与导出文件（text/markdown）必须保留，不能被误改成 JSON 头。
        # 图片字节响应（复盘笔记图片回显，image/png|jpeg|gif|webp，均经服务端白名单
        # + magic bytes 校验后回显）同为有意二进制响应，一并保留。
        _FILE_MIMES = ("application/zip", "application/pdf",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       "image/png", "image/jpeg", "image/gif", "image/webp")
        if ("text/html" not in ct and "text/markdown" not in ct
                and not ct.startswith("application/json")
                and not ct.startswith(_FILE_MIMES)):
            try:
                resp.headers["Content-Type"] = "application/json; charset=utf-8"
            except Exception as e:
                app.logger.debug("响应 Content-Type 兜底设置失败：%s", e)
        # 安全头
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Cache-Control", "no-store")
        return resp


def _register_monitoring(app: Flask) -> None:
    """注册请求监控：统计 QPS、延迟、错误率、活跃用户。"""
    from .monitor import record_request  # noqa: I001
    from .auth.service import decode_token  # 复用 token 解析（不强制鉴权）

    @app.before_request
    def _mark_start():
        from flask import g
        g._req_start = time.time()

    @app.after_request
    def _track(resp):
        from flask import g, request
        start = getattr(g, "_req_start", None)
        if start is None:
            return resp
        latency_ms = (time.time() - start) * 1000.0
        # 端点标签：method + rule（去掉动态参数细节）
        rule = request.endpoint or request.path
        endpoint = f"{request.method} {rule}"
        is_error = resp.status_code >= 400
        uid = None
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            try:
                payload = decode_token(auth[7:])
                uid = payload.get("sub") or payload.get("user_id")
            except Exception as e:
                # 匿名请求 / token 过期或无效均属正常路径，仅 debug 留痕
                app.logger.debug("解析 Bearer token 失败（按匿名请求处理）：%s", e)
        try:
            record_request(endpoint, latency_ms, is_error, uid)
        except Exception as e:
            # 指标采集失败会静默掩盖监控盲区，必须 warning
            app.logger.warning("记录请求监控指标失败：%s", e)
        return resp


# =====================================================================
# 入口
# =====================================================================

logging.basicConfig(level=logging.INFO)
app = create_app()


if __name__ == "__main__":
    # 仅本地启动使用。生产请用 gunicorn / uvicorn + asgi-wsgi 桥。
    # 严禁 debug=True 暴露到公网。
    app.run(host="127.0.0.1", port=5050, debug=False)
