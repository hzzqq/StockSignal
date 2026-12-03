# -*- coding: utf-8 -*-
"""v2 生产部署配置守卫（评审 P1-3）。

背景：仓库原先只有 v1 Streamlit 的 Dockerfile/compose，v2 React SPA 构建出的
dist 没有任何静态托管方案——只能靠 vite preview 或开发服务器访问，不能算可部署。
本守卫锁定三件事，防止配置被删/改坏后静默失去可部署性：

1. deploy/nginx.v2.conf：SPA 路由回退 + /api、/webapps 反代到 backend:5050；
2. deploy/Dockerfile.web：Node 构建 + nginx 托管两段式，nginx 配置随镜像带入；
3. docker-compose.yml 的 web 服务挂在 v2 profile，不改变 v1 默认 up 行为。

只扫源文件，不依赖网络 / 数据库 / Docker daemon。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NGINX_CONF = ROOT / "deploy" / "nginx.v2.conf"
WEB_DOCKERFILE = ROOT / "deploy" / "Dockerfile.web"
COMPOSE = ROOT / "docker-compose.yml"


def _read(p: Path) -> str:
    assert p.is_file(), f"缺少部署文件：{p.relative_to(ROOT)}"
    return p.read_text(encoding="utf-8")


def test_nginx_serves_spa_and_proxies_backend():
    conf = _read(NGINX_CONF)
    # 前端路由由 TanStack Router 接管：未知路径必须回到入口壳
    assert "try_files $uri $uri/ /index.html;" in conf
    assert "location /api/" in conf
    assert "proxy_pass http://backend:5050;" in conf
    # 作品集静态资源同样由 Flask 托管
    assert "location /webapps/" in conf
    # 同源部署：不允许自己注入跨域响应头（等于给生产开 CORS）
    assert "Access-Control-Allow-Origin" not in conf


def test_nginx_caches_hashed_assets_but_not_index():
    conf = _read(NGINX_CONF)
    assert "location /assets/" in conf
    assert "expires 365d;" in conf  # 文件名带 hash，可长缓存
    assert "location = /index.html" in conf
    assert "expires -1;" in conf  # 入口壳每次回源，防旧壳指向已删 chunk


def test_web_dockerfile_is_multistage_node_to_nginx():
    df = _read(WEB_DOCKERFILE)
    stages = [ln for ln in df.splitlines() if ln.startswith("FROM ")]
    assert len(stages) == 2, f"应为构建+运行两段式，实际：{stages}"
    assert "node:22" in stages[0]
    assert "nginx:" in stages[1]
    assert "COPY deploy/nginx.v2.conf /etc/nginx/conf.d/default.conf" in df
    assert "COPY --from=build /app/dist /usr/share/nginx/html" in df


def test_dockerignore_excludes_host_node_modules():
    # 宿主 node_modules 是 Windows 平台二进制，进 Linux 构建必然失败且体积巨大
    p = ROOT / ".dockerignore"
    assert p.is_file(), "缺少 .dockerignore"
    ignored = p.read_text(encoding="utf-8")
    assert "frontend-v2/node_modules" in ignored
    assert "frontend-v2/dist" in ignored


def test_compose_web_service_is_opt_in():
    compose = _read(COMPOSE)
    # 必须挂在 v2 profile：直接 up 仍只启动 v1，不改变常驻用法
    assert 'profiles: ["v2"]' in compose
    assert "dockerfile: deploy/Dockerfile.web" in compose
    # 端口不与 v1(8501) / 后端(5050) 冲突
    assert '"8080:80"' in compose
