# -*- coding: utf-8 -*-
"""守卫：回测成本默认值与 `modules/trading_costs.py` 单源一致（T-1322）。

背景（真实缺陷，2026-12-14 实证）：同一平台存在两套成本口径——
``trading_costs`` 按现行费率（印花税 2023-08-28 减半至 0.05%、佣金万 2.5），
而 ``backtest._simulate`` 写死 ``commission/slippage_pct/stamp_tax_pct`` 各 0.001
（印花税是减半前的旧税率、佣金是万 10 旧档）。写死值不会随时间更新，
两处互不引用 → 改一处另一处继续沉默过期（与 T-1320/T-1321 同族的时间炸弹）。

收口方案（老板 2026-12-14 拍板）：**默认单源 + 论文显式钉千一**——
- 代码默认值引用 ``trading_costs`` 常量（本守卫锁住）；
- 论文/答辩的千一保守口径由调用点显式传参承载，不靠默认值承载；
- 既有产物脚本（``simulate_virtual_users.py``）显式钉千一，避免产物口径漂移。

契约：
AC1 参数默认值与 trading_costs 常量相等（数值层）；
AC2 ``backtest.py`` 的默认值是常量名（AST Name），不是字面量（源码层，防「恰好相等」的假绿）；
AC3 行为层：显式传千一比默认值每笔多扣 0.05 个百分点（仅卖出侧）；
AC4 策略回测页文案与滑杆默认值跟随单源，不再宣称「默认各 0.1%」；
AC5 benchmark 文档标注收口事实，且既有产物脚本显式钉住千一。
"""
import ast
import io
import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import pandas as pd  # noqa: E402

from modules import trading_costs as tc  # noqa: E402
from modules.backtest import Backtester  # noqa: E402

BACKTEST_PY = os.path.join(_ROOT, "modules", "backtest.py")
PAGE = os.path.join(_ROOT, "pages", "30_策略回测.py")
DOC = os.path.join(_ROOT, "docs", "algorithm_benchmark.md")
SIM_SCRIPT = os.path.join(_ROOT, "scripts", "simulate_virtual_users.py")

_COST_ARGS = {
    "commission": "COMMISSION_RATE",
    "slippage_pct": "SLIPPAGE_RATE",
    "stamp_tax_pct": "STAMP_TAX_RATE",
}


def _read(path):
    with io.open(path, encoding="utf-8") as f:
        return f.read()


class TestDefaultsFollowSingleSource:
    """AC1/AC2：默认值数值相等，且源码里写的是常量名。"""

    @pytest.mark.parametrize("arg,const_name", sorted(_COST_ARGS.items()))
    def test_run_default_equals_trading_costs(self, arg, const_name):
        import inspect

        default = inspect.signature(Backtester.run).parameters[arg].default
        assert default == getattr(tc, const_name), (
            f"Backtester.run 的 {arg} 默认 {default!r} != trading_costs.{const_name} "
            f"{getattr(tc, const_name)!r}——成本口径必须单源，写死会与另一处分叉"
        )

    @pytest.mark.parametrize("arg,const_name", sorted(_COST_ARGS.items()))
    def test_simulate_default_equals_trading_costs(self, arg, const_name):
        import inspect

        default = inspect.signature(Backtester._simulate).parameters[arg].default
        assert default == getattr(tc, const_name), (
            f"Backtester._simulate 的 {arg} 默认 {default!r} != trading_costs.{const_name}"
        )

    def test_defaults_are_name_nodes_not_literals(self):
        """源码层：默认值必须是常量名，防止「碰巧等于现值」的字面量回潮。"""
        tree = ast.parse(_read(BACKTEST_PY))
        found = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name not in ("run", "_simulate"):
                continue
            args = node.args
            defaults = args.defaults
            names = [a.arg for a in args.args[-len(defaults):]] if defaults else []
            for name, default in zip(names, defaults):
                if name in _COST_ARGS:
                    found.setdefault(node.name, {})[name] = default
        assert set(found) == {"run", "_simulate"}, f"未定位到两个方法的成本参数：{found}"
        for fn, params in found.items():
            for arg in _COST_ARGS:
                assert arg in params, f"{fn} 缺少成本参数 {arg}"
                node = params[arg]
                assert isinstance(node, ast.Name), (
                    f"{fn} 的 {arg} 默认值写成了字面量（{ast.dump(node)[:60]}）——"
                    "须引用 trading_costs 常量，否则税率一改就静默分叉"
                )
                assert node.id == _COST_ARGS[arg], (
                    f"{fn} 的 {arg} 默认值引用了 {node.id}，期望 {_COST_ARGS[arg]}"
                )


def _one_trade(stamp_tax_pct=None):
    """跑一笔最简单的买卖（买→持有→卖），返回该笔净收益率。"""
    df = pd.DataFrame({"date": ["2026-01-05", "2026-01-06", "2026-01-07"],
                       "close": [10.0, 10.0, 10.0]})
    bt = Backtester()
    kwargs = {} if stamp_tax_pct is None else {"stamp_tax_pct": stamp_tax_pct}
    _, trades = bt._simulate(df, [1, 0, -1], initial_capital=1_000_000, **kwargs)
    assert len(trades) == 1, trades
    return trades[0]["profit_pct"]


class TestBehavior:
    """AC3：千一保守口径与默认值的行为差异只在卖出侧印花税。"""

    def test_default_matches_trading_costs_round_trip(self):
        """价格不变时一笔往返应恰为「滑点双边 + 佣金双边 + 印花税」的负成本。

        backtest 未计过户费与单笔最低佣金（与 trading_costs 差 0.002pp），落在容差内；
        若默认值退回千一，这里会多扣 0.05pp 直接变红。
        """
        expected = -(
            tc.SLIPPAGE_RATE * 2 + tc.COMMISSION_RATE * 2 + tc.STAMP_TAX_RATE
        ) * 100
        pct = _one_trade()
        assert pct == pytest.approx(expected, abs=0.01), (
            f"默认口径一笔往返净收益 {pct:.4f}%，期望约 {expected:.3f}%"
            "（滑点双边 0.2 + 佣金双边 0.05 + 印花税 0.05）"
        )

    def test_thesis_thousandth_is_stricter_by_half_bp(self):
        base = _one_trade()
        conservative = _one_trade(stamp_tax_pct=0.001)
        diff = base - conservative
        assert diff == pytest.approx(0.05, abs=0.005), (
            f"显式千一比默认多扣 {diff:.4f}pp，期望约 0.05pp（印花税 0.05% 仅卖出）"
        )


class TestPageAndDocsDiscloseSingleSource:
    """AC4/AC5：页面与文档跟单源，旧文案不得残留。"""

    def test_page_no_longer_claims_uniform_tenth_percent(self):
        src = _read(PAGE)
        assert "默认各 0.1%" not in src, "30 页仍声称「默认各 0.1%」，与单源默认值矛盾"
        assert "佣金 0.025%" in src and "印花税 0.05%" in src, "30 页须明示现行费率口径"
        assert "可在下方参数中调整" in src, "须保留「可调」的诚实说明（论文千一口径可复现）"

    def test_page_slider_default_follows_constant(self):
        src = _read(PAGE)
        assert "COMMISSION_RATE" in src, "滑杆默认值须取自 trading_costs 常量"
        assert "value=0.1," not in src, "滑杆仍写死 0.1——页面默认口径会与单源分叉"

    def test_doc_records_the_closure(self):
        src = _read(DOC)
        assert "T-1322" in src, "benchmark 文档缺少 T-1322 收口附注"
        r10 = [ln for ln in src.splitlines() if ln.startswith("| R10")][0]
        assert "trading_costs" in r10, "R10 行须写明默认值取自 trading_costs 单源"

    def test_legacy_product_script_pins_thousandth(self):
        src = _read(SIM_SCRIPT)
        assert "stamp_tax_pct=0.001" in src, (
            "simulate_virtual_users.py 须显式钉千一——否则重跑会让既有产物口径与文档漂移"
        )
