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





