"""
tests/test_config.py
===================
集中配置（backend.config）测试。

配置项在模块 import 时从环境变量读取（类属性），因此用例通过 monkeypatch 环境变量 +
importlib.reload 重新求值。重点守护：整型配置项（JWT_EXPIRES_SECONDS /
RATE_LIMIT_MAX / RATE_LIMIT_WINDOW）对非法/缺失值安全回退默认，不再让后端 import 时崩溃。
"""
import importlib
import os

import pytest

import backend.config as cfg_mod

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_ENV_KEYS = [
    "JWT_EXPIRES_SECONDS", "RATE_LIMIT_MAX", "RATE_LIMIT_IP_MAX", "RATE_LIMIT_REFRESH_MAX",
    "RATE_LIMIT_WINDOW", "STOCKSIGNAL_RATE_LIMIT_ENABLED", "STOCKSIGNAL_SECRET", "CORS_ORIGINS",
]


@pytest.fixture
def fresh_config(monkeypatch):
    for k in _ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    mod = importlib.reload(cfg_mod)
    yield mod.Config
    importlib.reload(cfg_mod)  # 还原为真实环境


def _reload(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return importlib.reload(cfg_mod).Config


def test_defaults(fresh_config):
    # T-158：access token 默认 1 小时（泄露可用窗口收敛），滑动刷新窗口仍 7 天
    assert fresh_config.JWT_EXPIRES_SECONDS == 3600
    assert fresh_config.JWT_REFRESH_SECONDS == 604800
    assert fresh_config.RATE_LIMIT_MAX == 5
    assert fresh_config.RATE_LIMIT_IP_MAX == 30
    assert fresh_config.RATE_LIMIT_REFRESH_MAX == 30
    assert fresh_config.RATE_LIMIT_WINDOW == 60
    assert fresh_config.RATE_LIMIT_ENABLED is True
    # T-144 缺陷③②修复后的新默认：SECRET_KEY 不再是公开弱默认（随机持久化），
    # CORS 默认收敛到本机前后端来源（不再通配 '*'）。
    assert fresh_config.SECRET_KEY != "dev-only-change-me-in-production"
    assert len(str(fresh_config.SECRET_KEY)) >= 32
    assert "*" not in str(fresh_config.CORS_ORIGINS)
    assert "localhost:8899" in str(fresh_config.CORS_ORIGINS)


def test_jwt_expires_override(fresh_config, monkeypatch):
    C = _reload(monkeypatch, JWT_EXPIRES_SECONDS="3600")
    assert C.JWT_EXPIRES_SECONDS == 3600


def test_rate_limit_override(fresh_config, monkeypatch):
    C = _reload(monkeypatch, RATE_LIMIT_MAX="20", RATE_LIMIT_IP_MAX="40",
                RATE_LIMIT_REFRESH_MAX="50", RATE_LIMIT_WINDOW="120")
    assert C.RATE_LIMIT_MAX == 20
    assert C.RATE_LIMIT_IP_MAX == 40
    assert C.RATE_LIMIT_REFRESH_MAX == 50
    assert C.RATE_LIMIT_WINDOW == 120


def test_malformed_jwt_expires_falls_back(fresh_config, monkeypatch):
    """回归：非法整型 env 不应让后端 import 时 int() 崩溃，应回退默认。"""
    C = _reload(monkeypatch, JWT_EXPIRES_SECONDS="abc")
    assert C.JWT_EXPIRES_SECONDS == 3600


def test_empty_jwt_expires_falls_back(fresh_config, monkeypatch):
    C = _reload(monkeypatch, JWT_EXPIRES_SECONDS="")
    assert C.JWT_EXPIRES_SECONDS == 3600


def test_malformed_rate_limit_max_falls_back(fresh_config, monkeypatch):
    C = _reload(monkeypatch, RATE_LIMIT_MAX="xyz")
    assert C.RATE_LIMIT_MAX == 5


def test_malformed_rate_limit_window_falls_back(fresh_config, monkeypatch):
    C = _reload(monkeypatch, RATE_LIMIT_WINDOW="oops")
    assert C.RATE_LIMIT_WINDOW == 60


def test_rate_limit_enabled_toggle(fresh_config, monkeypatch):
    assert _reload(monkeypatch, STOCKSIGNAL_RATE_LIMIT_ENABLED="0").RATE_LIMIT_ENABLED is False
    assert _reload(monkeypatch, STOCKSIGNAL_RATE_LIMIT_ENABLED="1").RATE_LIMIT_ENABLED is True


def test_chmod_failure_left_trace():
    """T-160/T-176 防回潮：SECRET_KEY chmod 失败必须留痕——曾被旧会话工作副本
    整文件回写回退为 except OSError: pass（静默），本断言钉死不回潮。"""
    src = open(os.path.join(_ROOT, "backend", "config.py"), encoding="utf-8").read()
    assert "chmod 失败" in src, "config.py chmod 留痕被移除（回潮）"
    assert "except OSError:\n            pass" not in src, "chmod 又回到静默吞异常"
