"""G12 回测任务持久化守卫：注册表读写/清洗 + 页面接入契约。"""
from __future__ import annotations

import os

from modules.backtest_runs import (
    clear_runs, format_cost_cell, get_run, list_runs, new_run_id, record_run, sanitize,
)

_PROJECT_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))


def test_new_run_id_unique():
    ids = {new_run_id() for _ in range(30)}
    assert len(ids) == 30


def test_record_get_list(tmp_path):
    p = str(tmp_path / "runs.json")
    r1 = record_run({"ticker": "600519"}, status="success",
                    summary={"total_return_pct": 5.0}, path=p)
    assert r1 and r1["run_id"]
    got = get_run(r1["run_id"], path=p)
    assert got["params"]["ticker"] == "600519"
    assert got["summary"]["total_return_pct"] == 5.0
    r2 = record_run({"ticker": "000001"}, path=p)
    runs = list_runs(limit=10, path=p)
    assert len(runs) == 2
    assert {r["run_id"] for r in runs} == {r1["run_id"], r2["run_id"]}


def test_sanitize_nan_and_numpy():
    import numpy as np
    out = sanitize({"a": np.int64(3), "b": float("nan"), "c": np.float64(1.5),
                    "d": [np.float64(2.0)]})
    assert out["a"] == 3
    assert out["b"] is None
    assert abs(out["c"] - 1.5) < 1e-9
    assert out["d"] == [2.0]


def test_get_run_missing(tmp_path):
    assert get_run("nope", path=str(tmp_path / "runs.json")) is None


def test_clear_runs(tmp_path):
    p = str(tmp_path / "runs.json")
    record_run({"ticker": "x"}, path=p)
    assert clear_runs(path=p) is True
    assert list_runs(path=p) == []


def test_page30_integrates_registry():
    """页面 30 必须接入注册表（记录 run + 展示历史），防被回退。"""
    src_path = os.path.join(_PROJECT_ROOT, "pages", "30_策略回测.py")
    with open(src_path, encoding="utf-8") as f:
        src = f.read()
    assert "backtest_runs" in src, "30 页必须引用 backtest_runs 注册表"
    assert "record_run(" in src, "回测完成后必须记录 run"
    assert "fragment_run_history" in src, "必须渲染历史回测记录"


# ── 成本口径落盘 / 展示（T-1322）──────────────────────────────────
class TestCostParamsRecorded:
    """费率单源化后，run 记录必须带成本，否则解释不了同参数下的收益差异。"""

    def test_format_cost_cell_complete(self):
        cell = format_cost_cell({"commission": 0.00025, "slippage_pct": 0.001,
                                 "stamp_tax_pct": 0.0005})
        assert cell == "佣金 0.025% · 滑点 0.100% · 印花税(卖出) 0.050%"

    def test_legacy_record_not_backfilled(self):
        """旧记录没有成本键 → 如实写「未记录」，绝不补当前默认值。"""
        assert format_cost_cell({}) == "未记录（旧版本）"
        assert format_cost_cell(None) == "未记录（旧版本）"
        legacy = {"ticker": "600519", "start": "2024-01-01", "end": "2024-12-31"}
        assert format_cost_cell(legacy) == "未记录（旧版本）"
        assert "0.0" not in format_cost_cell(legacy), "缺失字段不得被补成 0"

    def test_partial_record_marks_missing_only(self):
        cell = format_cost_cell({"commission": 0.0})
        assert "佣金 0.000%" in cell, "真实 0 费率要保留，不能被当成缺失"
        assert "滑点 —" in cell and "印花税(卖出) —" in cell

    def test_page30_records_three_cost_params(self):
        src = _read_page()
        for key in ("\"commission\":", "\"slippage_pct\":", "\"stamp_tax_pct\":"):
            assert key in src, f"record_run 的 params 缺成本键 {key}（费率变了历史记录无法解释）"
        assert "slippage_pct=SLIPPAGE_RATE" in src and "stamp_tax_pct=STAMP_TAX_RATE" in src, (
            "run 调用须显式传三档成本，否则记录值与实际生效值可能漂移"
        )

    def test_page30_history_shows_cost_column(self):
        src = _read_page()
        assert "成本口径" in src, "历史记录表须展示成本口径列"
        assert "format_cost_cell(p)" in src, "成本列须走统一格式化（缺失如实标注）"


def _read_page() -> str:
    with open(os.path.join(_PROJECT_ROOT, "pages", "30_策略回测.py"), encoding="utf-8") as f:
        return f.read()
