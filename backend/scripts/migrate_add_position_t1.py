"""
backend/scripts/migrate_add_position_t1.py
------------------------------------------
一次性迁移：为 real_positions 增加 T+1 锁定列（locked_qty / locked_date）。

- 仅在 SQLite 后端执行；用 PRAGMA table_info 探测列是否存在，缺失则 ALTER TABLE 加列。
- 加列后回填 available = quantity（老代码本来就「全部可卖」，避免历史 available 卡死）。
- init_db.py 会在建表后自动调用；也可单独运行：
    python -m backend.scripts.migrate_add_position_t1
"""
from __future__ import annotations

import os
import sqlite3
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from backend.app import create_app  # noqa: E402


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
        cur.execute("PRAGMA table_info(real_positions)")
        cols = {row[1] for row in cur.fetchall()}
        if not cols:
            # 表尚不存在：create_all 会按新模型建表，无需迁移
            return False
        changed = False
        if "locked_qty" not in cols:
            cur.execute(
                "ALTER TABLE real_positions ADD COLUMN locked_qty INTEGER NOT NULL DEFAULT 0"
            )
            changed = True
        if "locked_date" not in cols:
            cur.execute(
                "ALTER TABLE real_positions ADD COLUMN locked_date VARCHAR(10)"
            )
            changed = True
        if changed:
            # 老代码全部持仓可卖；回填为全部可用，新逻辑从下一次买入开始计锁。
            cur.execute(
                "UPDATE real_positions SET available = quantity, locked_qty = 0, locked_date = NULL"
            )
            conn.commit()
        return changed
    finally:
        conn.close()


def main() -> None:
    app = create_app()
    with app.app_context():
        changed = migrate(app)
    print("[+] position T+1 迁移：" + ("已加列" if changed else "列已存在，跳过"))


if __name__ == "__main__":
    main()
