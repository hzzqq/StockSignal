# -*- coding: utf-8 -*-
"""并行跑全量的前置条件守卫（T-1284）。

背景：串行全量单次约 950s，会撞上工具/CI 常见的 15 分钟上限，只能人工拆 3 批再拼账。
实测 `-n 4` 提速约 1.4x（可一次跑完），但并行的正确性完全依赖三件事，任何一件被
改掉都会变成「假绿或随机红」，所以钉成守卫：

  1. 依赖声明在 pyproject —— 否则换台机器 `-n` 直接不可用；
  2. conftest 的数据隔离必须是「**未显式设置才用 tmp**」—— 若改成无条件用 tmp，
     显式指定 DATABASE_URL 调试就失效；若改成读取预设值，多个 worker 会共用
     同一个 sqlite 文件，并发写锁 → 随机 database is locked；
  3. offline guard 必须在**模块级**执行（session 级永久生效）—— 若降级成 fixture 级，
     复原后延后触网会让 worker 卡死，并行下会拖垮整批。

为什么值得并行：实测 -n 2 与 -n 12 耗时几乎相同（88s vs 88s），说明收益不来自 CPU
核数，而来自「每个 worker 独立进程、天然规避跨文件状态污染」——串行时首个用例会被
前面某个文件留下的全局状态拖到 33s（单独跑同一用例仅 1.82s）。
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_pyproject_declares_pytest_xdist():
    """依赖声明必须在 pyproject，换机器才能 `pytest -n 4`。"""
    txt = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "pytest-xdist" in txt, "pyproject 未声明 pytest-xdist，-n 在干净环境会直接报错"


def test_conftest_data_isolation_defers_to_explicit_env():
    """隔离必须尊重显式赋值：未设置才用 tmp（多 worker 各自独立库的前提）。"""
    src = (ROOT / "conftest.py").read_text(encoding="utf-8")
    assert 'if not os.environ.get("SS_DATA_DIR")' in src, \
        "SS_DATA_DIR 隔离被改成无条件覆盖，显式调试参数会失效"
    assert 'if not os.environ.get("DATABASE_URL")' in src, \
        "DATABASE_URL 隔离被改成无条件覆盖，显式调试参数会失效"


def test_conftest_offline_guard_runs_at_module_level():
    """offline guard 必须是 session 级（模块顶层调用），不能降级成 fixture。"""
    tree = ast.parse((ROOT / "conftest.py").read_text(encoding="utf-8"))
    module_calls = {
        n.value.func.id
        for n in tree.body
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)
        and isinstance(n.value.func, ast.Name)
    }
    for fn in ("_install_offline_guard", "_install_data_isolation",
               "_install_sqlite_memory_journal"):
        assert fn in module_calls, f"{fn}() 被移出模块级调用，并行下隔离会失效"


def test_worker_can_start_with_xdist_installed():
    """xdist 真的可导入（装了但版本不兼容时 -n 会静默退化成串行）。"""
    import xdist  # noqa: F401

    assert hasattr(xdist, "__version__")
