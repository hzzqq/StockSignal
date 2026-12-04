"""tests/test_api_auth_coverage.py

锁死后端鉴权基线：**``backend/api/**`` 下每一个 Flask 路由都必须显式携带
鉴权装饰器（``@jwt_required`` 或 ``@admin_required``）**。

为什么只扫 ``backend/api/``：
- ``backend/auth/routes.py`` 里的登录/注册/刷新本身就是「未认证入口」，刻意不鉴权；
- ``backend/admin_ui.py`` 是独立 HTML 后台，不走 /api 蓝图；
- 因此 ``backend/api/`` 是「必须全部鉴权」的受保护面。

这是「源码级防回退」测试：将来任何人新增 /api 路由却忘了加 @jwt_required，
本测试立刻失败，而不用等到线上出现越权（IDOR / 数据泄露）才被发现。

若将来确实需要开放某个公开 /api 端点（例如健康检查），请把它加入
``PUBLIC_ALLOWLIST`` 并在注释中写明原因——即「显式登记」而非「默默裸奔」。

2026-08-28 新增（Cycle 62）。
"""
import ast
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

AUTH_DECORATORS = {"jwt_required", "admin_required"}
ROUTE_METHODS = ("route", "get", "post", "put", "delete", "patch")

# 显式登记的公开端点。
# 新增公开端点时必须同时在此登记 + 写明原因。
# /public-overview：登录页公开摘要（frontend-v2 LoginPage），2026-11-17 设计即为
# 无鉴权脱敏只读（未登录用户可见项目规模/健康度），数据经 _sanitize 脱敏，
# 不含任何持仓/账户/用户信息。2026-11-20 补登记（auth 守卫漏登记漂移修复）。
# /public-index-intraday + /public-picks：登录页左栏行情台补充面板（2026-11-21 老板
# 需求：上证分时 + 今日股票/板块推荐），同为无鉴权脱敏只读——分时只透传 time/close，
# 推荐只含 top_long 前 5 代码/名称/预测分与行业净额前 3 原文，无任何持仓/账户/用户信息。
# /client-log：前端未捕获异常上报（T-392），刻意匿名可写——页面崩在登录前也要能上报；
# 只写白名单字段、单条截断、按 IP 限流 30 条/60s，不读任何用户数据，不含凭据。
PUBLIC_ALLOWLIST = {
    "/public-overview",
    "/public-index-intraday",
    "/public-picks",
    "/client-log",
}


def _decorator_names(node):
    names = []
    for d in node.decorator_list:
        f = d.func if isinstance(d, ast.Call) else d
        if isinstance(f, ast.Attribute):
            names.append(f.attr)
        elif isinstance(f, ast.Name):
            names.append(f.id)
    return names


def _route_of(node):
    """返回 (方法, 路径) 或 None。"""
    for d in node.decorator_list:
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) \
                and d.func.attr in ROUTE_METHODS:
            if d.args and isinstance(d.args[0], ast.Constant):
                return d.func.attr.upper(), d.args[0].value
            return d.func.attr.upper(), "<dynamic>"
    return None


def test_every_api_route_has_auth_decorator():
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend", "api")
    unprotected = []
    total = 0
    for path in sorted(glob.glob(os.path.join(root, "**", "*.py"), recursive=True)):
        try:
            tree = ast.parse(open(path, encoding="utf-8").read())
        except Exception as e:  # pragma: no cover
            raise AssertionError(f"无法解析 {path}: {e}")
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            route = _route_of(node)
            if not route:
                continue
            method, route_path = route
            total += 1
            if route_path in PUBLIC_ALLOWLIST:
                continue
            names = set(_decorator_names(node))
            if not (names & AUTH_DECORATORS):
                unprotected.append((path, node.name, method, route_path))

    # 受保护面不应为空（防止 glob/路径写错导致测试假通过）
    assert total >= 50, f"扫描到的 /api 路由仅 {total} 个，疑似路径或解析有误"

    assert not unprotected, (
        "发现未鉴权的 /api 路由（应加 @jwt_required 或 @admin_required，"
        "若确为公开端点请登记到 PUBLIC_ALLOWLIST）:\n"
        + "\n".join(f"  {p}::{fn}  {m} {rp}" for p, fn, m, rp in unprotected)
    )
