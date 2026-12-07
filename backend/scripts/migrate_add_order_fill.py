"""
backend/scripts/migrate_add_order_fill.py
-----------------------------------------
一次性迁移：为 real_orders 增加券商回报回写字段。

新增列：
  - filled_qty     已回写累计成交数量（股）
  - filled_amount  已回写累计成交金额（元）
  - broker_status  券商原始状态码/文案
  - synced_at      最近一次回报同步时间

历史数据回填口径：
  - status='filled' 的历史订单：filled_qty=quantity、filled_amount=amount（当时 amount 即成交额）；
  - status='submitted' 的历史订单：amount 归零（旧实现把「委托名义额」写进了成交金额列，
    但该列语义是成交金额，未成交不应记成交额）。

init_db.py 会在建表后自动调用；也可单独运行：
    python -m backend.scripts.migrate_add_order_fill
"""
from __future__ import annotations

import os
import sqlite3
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from backend.app import create_app  # noqa: E402

_COLUMNS = (
    ("filled_qty", "INTEGER NOT NULL DEFAULT 0"),
    ("filled_amount", "FLOAT NOT NULL DEFAULT 0"),
    ("broker_status", "VARCHAR(32)"),
    ("synced_at", "DATETIME"),
)


def migrate(app) -> bool:
    """执行迁移。返回是否发生了加列操作。"""
    uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if not uri.startswith("sqlite"):
        return False
    db_path = uri.replace("sqlite:///", "", 1)
    if not db_path:
        return False

    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(real_orders)")
        cols = {row[1] for row in cur.fetchall()}
        if not cols:
            # 表尚不存在：create_all 会按新模型建表，无需迁移
            return False
        changed = False
        for name, ddl in _COLUMNS:
            if name not in cols:
                cur.execute(f"ALTER TABLE real_orders ADD COLUMN {name} {ddl}")
                changed = True

        # 幂等回填：只补仍为 0 的历史已成交单，重复执行不会二次累加。
        cur.execute(
            "UPDATE real_orders SET filled_qty = quantity, filled_amount = amount "
            "WHERE status = 'filled' AND filled_qty = 0 AND quantity > 0"
        )
        # 未成交委托不得记成交额（旧实现误把委托名义额写入 amount）。
        cur.execute(
            "UPDATE real_orders SET amount = 0, filled_amount = 0 "
            "WHERE status IN ('submitted', 'partial', 'cancelled') AND filled_qty = 0"
        )
        conn.commit()
        return changed
    finally:
        conn.close()


def main() -> None:
    app = create_app()
    with app.app_context():
        changed = migrate(app)
    print("[+] real_orders 回报字段迁移：" + ("已加列" if changed else "列已存在，跳过"))


if __name__ == "__main__":
    main()
