"""守卫自我静音审计（T-1326）：钉住「扫全仓 → 断言为空」但没有扫描面下限的测试。

缺陷形态（空集恒真 / vacuous truth）：
    bad = []
    for f in ALL_FILES.rglob("*.py"):     # 目录改名 / glob 写错 → 一个文件都没扫到
        if 违规(f): bad.append(f)
    assert not bad                        # 循环空转，断言永远通过 → 守卫静默失效

本项目历史上反复吃过「守卫自我静音」的亏（R3：pytest.skip 只在环境不具备时可用；
T-239 审计曾靠 AST 才把裸 except 找全）。这条守卫把入口条件钉住：
  · 违规列表由文件系统遍历累积（append 在 rglob/glob/walk 循环内，或推导来自它）；
  · 断言该列表为空；
  · 函数内没有任何扫描面下限断言（len(x) >= N / x > N / assert files）。

修法：在断言前补一行 `assert len(files) >= N`（N 取真实规模的 60~80%）。
确属「临时目录没有残留才对」这类语义，用 `# guard_scan_exempt: <理由>` 豁免。
"""
from __future__ import annotations

import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCAN_DIRS = ("tests", "backend/tests", "modules/tests")

FS_TOKENS = (
    "rglob(", "glob(", "iterdir(", "os.listdir(", "listdir(", "os.walk(",
    "readdir", "_all_test_paths(", "all_src_files(", "all_files(",
    "iter_py_files(",
)


def _src(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001 - 不可反解时按空串处理（不影响其他节点判定）
        return ""


def _is_fs_iter(node: ast.AST) -> bool:
    text = _src(node)
    return any(tok in text for tok in FS_TOKENS)


def has_lower_bound(fn: ast.AST) -> bool:
    """函数内是否已经断言过扫描面（len(x) >= N / x > N / assert files 真值）。"""
    for n in ast.walk(fn):
        if not isinstance(n, ast.Assert):
            continue
        text = _src(n.test)
        if re.search(r"len\([^)]*\)\s*(>=|>|==|!=)", text):
            return True
        if re.search(r"\b[a-z_][a-z0-9_]*\s*(>=|>)\s*\d+", text, re.I):
            return True
        if isinstance(n.test, ast.Name):
            return True
    return False


def _fs_accumulators(fn: ast.AST) -> set:
    """收集「由文件系统遍历累积」的列表名（append 在 fs 循环内，或推导来自 fs 遍历）。"""
    names = set()
    stack: list[bool] = []

    def walk(node: ast.AST) -> None:
        pushed = 0
        if isinstance(node, (ast.For, ast.AsyncFor)):
            stack.append(_is_fs_iter(node.iter))
            pushed += 1
        if isinstance(node, (ast.ListComp, ast.GeneratorExp, ast.SetComp)):
            for g in node.generators:
                stack.append(_is_fs_iter(g.iter))
                pushed += 1
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "append" and isinstance(node.func.value, ast.Name)
                and any(stack)):
            names.add(node.func.value.id)
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, (ast.ListComp, ast.GeneratorExp, ast.SetComp))
                and (any(stack) or _is_fs_iter(node.value.generators[0].iter))):
            names.add(node.targets[0].id)
        for child in ast.iter_child_nodes(node):
            walk(child)
        for _ in range(pushed):
            stack.pop()

    walk(fn)
    return names


def _vacuous_asserts(fn: ast.AST) -> list[str]:
    risky = _fs_accumulators(fn)
    if not risky:
        return []
    out = []
    for n in ast.walk(fn):
        if not isinstance(n, ast.Assert):
            continue
        t = n.test
        if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not):
            inner = t.operand
            if isinstance(inner, ast.Name) and inner.id in risky:
                out.append(f"assert not {inner.id}")
        if (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name)
                and t.left.id in risky and t.comparators
                and _src(t.comparators[0]) in ("[]", "list()")):
            out.append(f"assert {t.left.id} == []")
    return out


def audit_source(source: str, filename: str = "<memory>") -> list[str]:
    """返回该源码里「会空集恒真的 test 函数」描述列表。"""
    tree = ast.parse(source)
    lines = source.splitlines()
    problems = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not fn.name.startswith("test"):
            continue
        body = "\n".join(lines[fn.lineno - 1: fn.end_lineno or fn.lineno])
        if "guard_scan_exempt:" in body:
            continue
        if has_lower_bound(fn):
            continue
        hits = _vacuous_asserts(fn)
        if hits:
            problems.append(f"{filename}::{fn.name} (L{fn.lineno}) → {'; '.join(hits)}")
    return problems


def test_no_vacuous_path_guards_in_repo():
    """全仓守卫不得空集恒真；扫描面本身也要有下限（防本守卫自己静默）。"""
    problems: list[str] = []
    scanned_files = 0
    scanned_funcs = 0
    for d in SCAN_DIRS:
        base = ROOT / d
        if not base.exists():
            continue
        for f in sorted(base.rglob("test_*.py")):
            try:
                source = f.read_text(encoding="utf-8")
                ast.parse(source)
            except (SyntaxError, UnicodeDecodeError):
                continue
            scanned_files += 1
            scanned_funcs += sum(
                1 for n in ast.walk(ast.parse(source))
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")
            )
            problems.extend(audit_source(source, str(f.relative_to(ROOT))))

    assert scanned_files >= 400, f"只扫到 {scanned_files} 个测试文件，审计本身静默了"
    assert scanned_funcs >= 2000, f"只解析到 {scanned_funcs} 个测试函数，审计本身静默了"
    assert not problems, (
        "以下守卫会在扫描面为空时静默通过（补 assert len(files) >= N，"
        "或加 `# guard_scan_exempt: 理由` 豁免）：\n" + "\n".join(f" - {p}" for p in problems)
    )


def test_scanner_catches_vacuous_guard():
    """反例自测：扫描器必须能抓到「遍历后断言为空」的真实写法。"""
    bad = (
        "def test_demo():\n"
        "    bad = []\n"
        "    for f in ROOT.rglob('*.py'):\n"
        "        if 'x' in f.read_text(encoding='utf-8'):\n"
        "            bad.append(f)\n"
        "    assert not bad\n"
    )
    assert audit_source(bad), "扫描器漏掉了空集恒真写法"

    bad2 = (
        "def test_demo2():\n"
        "    bad = [f for f in ROOT.glob('*.py') if f.name.startswith('_')]\n"
        "    assert bad == []\n"
    )
    assert audit_source(bad2), "扫描器漏掉了列表推导式写法"


def test_scanner_accepts_lower_bound_and_exempt():
    """不误报：有扫描面下限、或明确豁免的函数必须放行。"""
    good = (
        "def test_ok():\n"
        "    files = sorted(ROOT.rglob('*.py'))\n"
        "    assert len(files) >= 10\n"
        "    bad = []\n"
        "    for f in files:\n"
        "        bad.append(f)\n"
        "    assert not bad\n"
    )
    assert audit_source(good) == [], audit_source(good)

    exempt = (
        "def test_tmp_residue():\n"
        "    # guard_scan_exempt: 遍历本次测试的临时目录，空即正确（语义就是没有残留）\n"
        "    leftovers = []\n"
        "    for p in tmp_path.glob('*.tmp'):\n"
        "        leftovers.append(p)\n"
        "    assert leftovers == []\n"
    )
    assert audit_source(exempt) == [], audit_source(exempt)


def test_scanner_ignores_non_fs_loops():
    """行为断言（遍历调用记录列表）不得误判为扫描面守卫。"""
    src = (
        "def test_no_calls():\n"
        "    called = []\n"
        "    for x in [1, 2, 3]:\n"
        "        called.append(x)\n"
        "    assert not called\n"
    )
    assert audit_source(src) == [], audit_source(src)
