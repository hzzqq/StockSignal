"""
tests/test_ratelimit.py
=======================
进程内滑动窗口限流（backend.utils.ratelimit）测试。

用 Flask app context 提供 current_app.config，覆盖：窗口内放行/拒绝、
计数隔离、重置、关闭开关、退化配置保护（上限<=0 / 窗口<=0 不锁死登录）。
"""
import flask
import pytest

import backend.utils.ratelimit as rl


@pytest.fixture
def ctx(monkeypatch):
    app = flask.Flask(__name__)
    app.config["RATE_LIMIT_ENABLED"] = True
    app.config["RATE_LIMIT_MAX"] = 3
    app.config["RATE_LIMIT_WINDOW"] = 60
    with app.app_context():
        rl.reset_rate_limit()
        yield app
        rl.reset_rate_limit()


def test_allowed_within_limit(ctx):
    assert rl.is_allowed("a|u") is True
    assert rl.is_allowed("a|u") is True
    assert rl.is_allowed("a|u") is True
    # 第 4 次超过上限
    assert rl.is_allowed("a|u") is False


def test_reset_clears(ctx):
    for _ in range(3):
        rl.is_allowed("a|u")
    assert rl.is_allowed("a|u") is False
    rl.reset_rate_limit()
    assert rl.is_allowed("a|u") is True


def test_disabled_always_allows(ctx):
    flask.current_app.config["RATE_LIMIT_ENABLED"] = False
    for _ in range(10):
        assert rl.is_allowed("a|u") is True


def test_different_keys_independent(ctx):
    for _ in range(3):
        assert rl.is_allowed("a|u1") is True
    # 另一个用户独立计数
    assert rl.is_allowed("a|u2") is True


def test_get_hit_count(ctx):
    for _ in range(2):
        rl.is_allowed("a|u")
    assert rl.get_hit_count("a|u") == 2
    assert rl.get_hit_count("a|other") == 0


def test_make_key_format():
    assert rl.make_key("1.2.3.4", "alice") == "1.2.3.4|alice"


def test_max_zero_does_not_lock_out(ctx):
    """退化配置保护：上限<=0 不应拒绝一切登录。"""
    flask.current_app.config["RATE_LIMIT_MAX"] = 0
    for _ in range(5):
        assert rl.is_allowed("a|u") is True


def test_window_zero_does_not_crash(ctx):
    """窗口<=0 时退化为每次放行（清空式窗口），不崩溃也不死锁。"""
    flask.current_app.config["RATE_LIMIT_WINDOW"] = 0
    for _ in range(5):
        assert rl.is_allowed("a|u") is True


def test_negative_max_does_not_lock_out(ctx):
    flask.current_app.config["RATE_LIMIT_MAX"] = -1
    for _ in range(5):
        assert rl.is_allowed("a|u") is True


# ───────────── IP 全局桶（跨用户名防轮换爆破） ─────────────
def test_ip_bucket_blocks_username_rotation(ctx):
    flask.current_app.config["RATE_LIMIT_IP_MAX"] = 3
    for _ in range(3):
        assert rl.is_allowed_ip("1.2.3.4") is True
    # 同一 IP 第 4 次（换任何用户名）都被 IP 桶拒绝
    assert rl.is_allowed_ip("1.2.3.4") is False
    # 另一个 IP 独立计数
    assert rl.is_allowed_ip("5.6.7.8") is True


def test_reset_clears_ip_bucket(ctx):
    flask.current_app.config["RATE_LIMIT_IP_MAX"] = 1
    assert rl.is_allowed_ip("1.2.3.4") is True
    assert rl.is_allowed_ip("1.2.3.4") is False
    rl.reset_rate_limit()
    assert rl.is_allowed_ip("1.2.3.4") is True


def test_ip_max_zero_does_not_lock_out(ctx):
    flask.current_app.config["RATE_LIMIT_IP_MAX"] = 0
    for _ in range(5):
        assert rl.is_allowed_ip("1.2.3.4") is True


# ───────────── refresh 独立桶（多标签页续期不被登录桶误杀） ─────────────
def test_refresh_bucket_independent_from_login(ctx):
    """登录桶打满不影响 refresh 桶：多标签页/频繁刷新不会被踢下线。"""
    flask.current_app.config["RATE_LIMIT_MAX"] = 1
    flask.current_app.config["RATE_LIMIT_REFRESH_MAX"] = 5
    key = "1.2.3.4|u"
    assert rl.is_allowed(key) is True
    assert rl.is_allowed(key) is False  # 登录桶已满
    for _ in range(5):
        assert rl.is_allowed_refresh(key) is True  # refresh 桶独立且额度更高
    assert rl.is_allowed_refresh(key) is False


def test_refresh_bucket_reset_and_degenerate(ctx):
    flask.current_app.config["RATE_LIMIT_REFRESH_MAX"] = 1
    assert rl.is_allowed_refresh("a|u") is True
    assert rl.is_allowed_refresh("a|u") is False
    rl.reset_rate_limit()
    assert rl.is_allowed_refresh("a|u") is True
    flask.current_app.config["RATE_LIMIT_REFRESH_MAX"] = 0
    for _ in range(5):
        assert rl.is_allowed_refresh("a|u") is True


# ───────────── 渐进延迟 ─────────────
def test_backoff_seconds_schedule(ctx):
    """前 2 次无延迟，之后 0.25s/次递增，上限 1.5s。"""
    flask.current_app.config["RATE_LIMIT_MAX"] = 100
    key = "a|u"
    assert rl.backoff_seconds(key) == 0.0  # 尚未命中
    expected = (0.0, 0.0, 0.25, 0.5)
    for exp in expected:
        assert rl.is_allowed(key) is True
        assert rl.backoff_seconds(key) == exp
    for _ in range(10):
        rl.is_allowed(key)
    assert rl.backoff_seconds(key) == 1.5
