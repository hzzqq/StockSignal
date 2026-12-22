"""
backend/tests/test_paper_equity_snapshot.py
-------------------------------------------
A2 批次守卫：模拟盘净值快照（E2）并入成交写端点的真实验收。

v1 语义真理源：pages/42_模拟交易.py 的 _snapshot（分钟去重 + 500 上限）与
_recompute（assets = cash + Σ(现价×持仓)，现价取不到回退成本价）。

覆盖：
  * 成交后净值点落盘：assets 用实时行情计算，GET /api/v2/read/paper-trades 可回读；
  * 现价不可用 → 按成本价回退（v1 :63 同款），响应 message 如实披露回退码，绝不静默；
  * 分钟去重：同分钟内多笔成交只保留末位一个净值点（v1 同款）；
  * 500 点上限：超过即裁剪最旧的；
  * 清仓后（零持仓）assets = cash，纯现金点照写（真实值，非伪造）；
  * 净值快照写入失败不阻断成交落盘（成交是主语义，快照尽力而为）。

隔离约束：与 test_paper_write_routes.py 同款——独立 SQLite、
read_routes._DATA_DIR 重定向 tmp_path、_live_prices 注入确定性行情、
禁止 pytest.skip、禁止仅断言 200 的伪测试。
"""
from __future__ import annotations

import json
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pytest  # noqa: E402

import backend.api.paper_write_routes as pwr  # noqa: E402
from backend.api import read_routes  # noqa: E402
from backend.api.paper_write_routes import bp as paper_write_bp  # noqa: E402
from backend.app import create_app  # noqa: E402
from backend.config import Config  # noqa: E402
from backend.extensions import db  # noqa: E402
from backend.models import User  # noqa: E402

CODE = "600519"


@pytest.fixture
def app(tmp_path, monkeypatch):
    """真实 Flask app + 独立 SQLite；账本数据根重定向 tmp_path；行情可控注入。"""
    db_file = tmp_path / "app.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(read_routes, "_DATA_DIR", data_dir)

    class _TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_file.as_posix()}"
        RATE_LIMIT_ENABLED = False
        TESTING = True
        JWT_EXPIRES_SECONDS = 3600

    application = create_app(_TestConfig)
    if "paper_write" not in application.blueprints:
        application.register_blueprint(paper_write_bp)
    with application.app_context():
        db.create_all()
        if User.query.filter_by(username="demo").first() is None:
            u = User(username="demo", role="user")
            u.set_password("Pass@123")
            db.session.add(u)
        db.session.commit()
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth(client):
    r = client.post("/api/auth/login", json={"username": "demo", "password": "Pass@123"})
    assert r.status_code == 200, r.text[:300]
    token = r.get_json()["data"]["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def quotes(monkeypatch):
    """可控行情注入：测试内用 quotes.update({...}) 设置 code → 现价。"""
    table = {}
    monkeypatch.setattr(pwr, "_live_prices", lambda codes: {c: table[c] for c in codes if c in table})
    return table


def _post(client, auth, **overrides):
    body = {"code": CODE, "side": "买", "price": 100.0, "qty": 100, "name": "测试标的"}
    body.update(overrides)
    return client.post("/api/v2/paper-trades", json=body, headers=auth)


def _get_book(client, auth):
    r = client.get(f"/api/v2/read/paper-trades?user=demo", headers=auth)
    assert r.status_code == 200, r.text[:300]
    return r.get_json()["data"]


# ───────────────── 1. 实时行情驱动净值点 ─────────────────
def test_equity_point_uses_live_quote(client, auth, quotes):
    quotes[CODE] = 120.0
    r = _post(client, auth)
    assert r.status_code == 200, r.text[:300]
    assert "净值点已写入" in r.get_json()["message"], r.get_json()
    assert "回退" not in r.get_json()["message"], r.get_json()

    book = _get_book(client, auth)
    # cash 990000 + 120×100 = 1,002,000（现价计市值，非成本价）
    assert len(book["equity"]) == 1, book["equity"]
    t, assets = book["equity"][0]
    assert assets == 1002000.0, book["equity"]
    assert isinstance(t, str) and len(t) == 16 and t[4] == "-" and t[10] == " ", book["equity"]


def test_equity_fallback_to_avg_cost_is_disclosed(client, auth, quotes):
    quotes.clear()  # 行情不可用 → 成本价回退
    r = _post(client, auth)
    assert r.status_code == 200, r.text[:300]
    assert "成本价回退" in r.get_json()["message"], r.get_json()
    assert CODE in r.get_json()["message"], "回退码必须如实透出"

    book = _get_book(client, auth)
    # 现价不可用 → 按成本价 100 计市值：990000 + 100×100 = 1,000,000
    assert len(book["equity"]) == 1 and book["equity"][0][1] == 1000000.0, book["equity"]


def test_cash_only_point_when_position_cleared(client, auth, quotes):
    quotes[CODE] = 120.0
    _post(client, auth)
    r = _post(client, auth, side="卖", price=120.0, qty=100)
    assert r.status_code == 200, r.text[:300]

    book = _get_book(client, auth)
    assert CODE not in book["positions"], book
    # 清仓后 assets = cash = 1000000 + 12000 - 12000... 精确算：买扣 10000，卖加 12000 → 1002000
    assert len(book["equity"]) == 1, book["equity"]  # 同分钟去重：两笔只留末位一个点
    assert book["equity"][0][1] == 1002000.0, book["equity"]


# ───────────────── 2. 分钟去重与 500 上限（v1 _snapshot 同款） ─────────────────
def test_same_minute_dedup_keeps_last_point(client, auth, quotes):
    quotes[CODE] = 110.0
    _post(client, auth)
    r2 = _post(client, auth, price=101.0, qty=100)
    assert r2.status_code == 200, r2.text[:300]

    book = _get_book(client, auth)
    assert len(book["equity"]) == 1, f"同分钟应去重为一个点: {book['equity']}"
    # 末位状态：cash 1000000-10000-10100=979900，持仓 200 股，现价 110 → 979900+22000=1,001,900
    assert book["equity"][0][1] == 1001900.0, book["equity"]


def test_equity_capped_at_500_points(client, auth, quotes, tmp_path, monkeypatch):
    quotes[CODE] = 100.0
    # 预置 500 个旧净值点（旧时间戳），再成交一笔 → 裁剪后仍 500 且末位是新点
    seeded = [[f"2026-01-01 00:{i % 60:02d}", 1000000.0 + i] for i in range(500)]
    book = {
        "init_cash": 1000000.0, "cash": 1000000.0,
        "positions": {}, "trades": [], "equity": seeded,
    }
    fp = tmp_path / "data" / "paper_demo.json"
    fp.write_text(json.dumps(book, ensure_ascii=False), encoding="utf-8")

    r = _post(client, auth)
    assert r.status_code == 200, r.text[:300]

    on_disk = _get_book(client, auth)
    eq = on_disk["equity"]
    assert len(eq) == 500, f"超过 500 应裁剪: {len(eq)}"
    assert eq[0] == seeded[1], "裁剪应丢最旧的点"
    assert eq[-1][1] == 990000.0 + 100.0 * 100, eq[-1]  # cash 990000 + 现价 100×100


# ───────────────── 3. 快照尽力而为：失败不阻断成交 ─────────────────
def test_equity_failure_does_not_block_trade(client, auth, tmp_path, monkeypatch):
    monkeypatch.setattr(
        pwr, "_record_equity",
        lambda book: (_ for _ in ()).throw(RuntimeError("快照炸了")),
    )
    r = _post(client, auth)
    assert r.status_code == 200, r.text[:300]
    j = r.get_json()
    assert "净值快照写入失败" in j["message"], j
    trade = j["data"]
    assert trade["id"] == 1 and trade["amount"] == 10000.0, trade

    book = _get_book(client, auth)
    assert len(book["trades"]) == 1 and book["cash"] == 990000.0, book
    assert book["equity"] == [], "快照失败不得留下半截净值点"

    fp = tmp_path / "data" / "paper_demo.json"
    assert json.loads(fp.read_text(encoding="utf-8")) == book, "落盘与回读不一致"
