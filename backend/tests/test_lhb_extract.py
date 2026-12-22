"""backend/tests/test_lhb_extract.py — A3/E6 龙虎榜双源兜底 + 热股榜热度守卫。

对齐 v1 ``pages/10_行情看板.py:202 _load_lhb`` 与 :248 ``fragment_lhb``：
- 东财主源失败自动切新浪备源，支持 7 日回看；
- ``heat`` 逐条按 v1 公式 ``_anorm + 0.3 * abs(涨跌幅)`` 计算；
- 每条记录标真实 ``source``，全失败诚实空/None，不伪造榜单条目；
- AST 依赖红线：禁止 import streamlit / modules.session / modules.page_utils。

全部通过 monkeypatch 注入假 akshare，不触网。
"""
import ast
import sys
from pathlib import Path

import pandas as pd
import pytest

from modules import lhb

ROOT = Path(__file__).resolve().parents[2]
LHB_FILE = ROOT / "modules" / "lhb.py"


class _FakeAk:
    """假 akshare：记录调用并按需返回东财 / 新浪数据。"""

    def __init__(self, em=None, em_exc=None, sina_by_date=None, sina_exc=None):
        self.em = em
        self.em_exc = em_exc
        self.sina_by_date = sina_by_date or {}
        self.sina_exc = sina_exc
        self.em_calls = []
        self.sina_calls = []

    def stock_lhb_detail_em(self, start_date=None, end_date=None):
        self.em_calls.append((start_date, end_date))
        if self.em_exc is not None:
            raise self.em_exc
        return self.em.copy() if self.em is not None else None

    def stock_lhb_detail_daily_sina(self, date=None):
        self.sina_calls.append(date)
        if self.sina_exc is not None:
            raise self.sina_exc
        df = self.sina_by_date.get(date)
        return df.copy() if df is not None else pd.DataFrame()


def _em_df(dates=None):
    d = dates or ["20260915"] * 3
    return pd.DataFrame({
        "代码": ["000001", "000002", "600000"],
        "名称": ["A", "B", "C"],
        "上榜原因": ["日涨幅偏离值达7%", "连续三个交易日", "换手率达20%"],
        "涨跌幅": [10.0, -5.0, 3.2],
        "龙虎榜买入额": [1e8, 2e8, 0.0],
        "龙虎榜卖出额": [0.5e8, 0.0, 1e8],
        "龙虎榜净买额": [0.5e8, 2e8, -1e8],
        "龙虎榜成交额": [1.5e8, 2e8, 1e8],
        "收盘价": [11.0, 22.0, 33.0],
        "上榜日": d,
    })


def _sina_df():
    """新浪 daily 明细：列名与东财略有差异，且无日期列。"""
    return pd.DataFrame({
        "代码": ["300001", "300002"],
        "名称": ["S1", "S2"],
        "上榜原因": ["涨幅偏离值", "换手率"],
        "涨跌幅": [8.0, -2.0],
        "买入额": [4e8, 0.0],
        "卖出额": [0.0, 2e8],
        "净买额": [4e8, -2e8],
        "成交额": [4e8, 2e8],
        "收盘价": [15.0, 16.0],
    })


# ─────────────────── 1) 东财主源成功 + 7 日回看 ───────────────────

def test_dual_source_eastmoney_success_with_heat(monkeypatch):
    fake = _FakeAk(em=_em_df())
    monkeypatch.setitem(sys.modules, "akshare", fake)

    df = lhb.fetch_lhb_dual_source("20260915", today="20260915")

    assert fake.em_calls == [("20260908", "20260915")], "东财应 7 日回看"
    assert fake.sina_calls == [], "主源成功不应切备源"
    assert df is not None and len(df) == 3
    assert list(df["股票代码"]) == ["000001", "000002", "600000"]
    assert list(df["source"]) == ["eastmoney"] * 3
    # v1: amounts=[1.5e8, 2e8, 1e8], amax=2e8 → anorm=[0.75,1,0.5]; chg=[10,5,3.2]
    assert list(df["heat"]) == [3.75, 2.5, 1.46]
    assert lhb.data_date(df) == "20260915"
    assert lhb.summarize(df) is not None


def test_dual_source_7day_lookback_filters_future_and_picks_latest(monkeypatch):
    raw = _em_df(dates=["20260914"] * 3)
    raw = pd.concat([raw, _em_df(dates=["20260916"] * 3)], ignore_index=True)
    fake = _FakeAk(em=raw)
    monkeypatch.setitem(sys.modules, "akshare", fake)

    df = lhb.fetch_lhb_dual_source("20260914", today="20260916")

    assert df is not None and len(df) == 3
    assert list(df["上榜日"]) == ["20260914"] * 3
    assert lhb.data_date(df) == "20260914"
    assert list(df["source"]) == ["eastmoney"] * 3


# ─────────────────── 2) 主源失败切新浪备源 ───────────────────

def test_dual_source_falls_back_to_sina_with_real_source(monkeypatch):
    sina = _sina_df()
    fake = _FakeAk(
        em_exc=RuntimeError("东财不可用"),
        sina_by_date={"20260914": sina},
    )
    monkeypatch.setitem(sys.modules, "akshare", fake)

    df = lhb.fetch_lhb_dual_source("20260915", today="20260915")

    assert fake.sina_calls == ["20260915", "20260914"], "备源应逐日回看"
    assert df is not None and len(df) == 2
    assert list(df["source"]) == ["sina", "sina"], "备源数据必须标 sina，不谎称东财"
    assert list(df["股票代码"]) == ["300001", "300002"]
    assert list(df["上榜日"]) == ["20260914", "20260914"]
    assert lhb.data_date(df) == "20260914"
    # amounts=[4e8, 2e8], amax=4e8 → anorm=[1,0.5]; chg=[8,2] → heat=[3.4, 1.1]
    assert list(df["heat"]) == [3.4, 1.1]


def test_dual_source_empty_primary_switches_to_sina(monkeypatch):
    fake = _FakeAk(
        em=pd.DataFrame(),
        sina_by_date={"20260915": _sina_df()},
    )
    monkeypatch.setitem(sys.modules, "akshare", fake)

    df = lhb.fetch_lhb_dual_source("20260915", today="20260915")

    assert df is not None and fake.em_calls
    assert set(df["source"]) == {"sina"}


# ─────────────────── 3) 双源全失败诚实空 ───────────────────

def test_dual_source_all_fail_returns_none_without_fabrication(monkeypatch):
    fake = _FakeAk(em_exc=RuntimeError("东财挂"), sina_exc=RuntimeError("新浪挂"))
    monkeypatch.setitem(sys.modules, "akshare", fake)

    assert lhb.fetch_lhb_dual_source("20260915", today="20260915") is None

    payload = lhb.get_lhb_payload("20260915", today="20260915")
    assert payload["records"] == []
    assert payload["available"] is False
    assert payload["source"] is None
    assert payload["source_label"] is None
    assert payload["data_date"] is None
    assert payload["data_date_available"] is False
    assert payload["note"], "诚实空态需给出说明"


# ─────────────────── 4) heat 公式边界 ───────────────────

def test_compute_heat_v1_boundaries():
    df = pd.DataFrame({
        "买方金额": [0.0, 1e8, None, "bad"],
        "卖方金额": [0.0, 0.0, None, float("nan")],
        "涨跌幅": [-7.0, 0.0, None, float("nan")],
    })
    heat = lhb.compute_heat(df)
    # 全零金额 → anorm=0；chg 取绝对值；非法/缺失按 0（与 v1 一致）
    assert list(heat) == [2.1, 1.0, 0.0, 0.0]


def test_compute_heat_zero_amax_and_rounding():
    df = pd.DataFrame({
        "龙虎榜买入额": [1e8, 3e8],
        "龙虎榜卖出额": [0.0, 0.0],
        "涨跌幅": [0.0, -1.0],
    })
    assert list(lhb.compute_heat(df)) == [0.33, 1.3]
    assert lhb.compute_heat(pd.DataFrame()).empty


# ─────────────────── 5) AST 依赖红线 ───────────────────

def test_ast_no_forbidden_imports():
    tree = ast.parse(LHB_FILE.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    forbidden = ("streamlit", "modules.session", "modules.page_utils")
    assert not any(m == f or m.startswith(f + ".") for m in imported for f in forbidden), (
        f"modules/lhb.py 不得依赖 {forbidden}，实际 import={sorted(imported)}"
    )


# ─────────────────── 6) 公开 API / 向后兼容 ───────────────────

def test_get_lhb_payload_record_keys_and_source(monkeypatch):
    monkeypatch.setitem(sys.modules, "akshare", _FakeAk(em=_em_df()))
    payload = lhb.get_lhb_payload("20260915", today="20260915")

    assert set(payload) == {
        "request_date", "data_date", "data_date_available",
        "source", "source_label", "records", "available", "note",
    }
    assert payload["available"] is True
    assert payload["source"] == "eastmoney"
    assert payload["source_label"] == "东方财富"
    assert payload["data_date"] == "20260915"
    assert len(payload["records"]) == 3
    for rec in payload["records"]:
        assert set(rec.keys()) == set(lhb.RECORD_COLUMNS)
        assert rec["source"] == "eastmoney"
        assert isinstance(rec["heat"], float)


def test_lhb_records_missing_columns_honest_none():
    df = pd.DataFrame({"股票代码": ["000001"], "股票名称": [None]})
    recs = lhb.lhb_records(df)
    assert len(recs) == 1
    assert set(recs[0]) == set(lhb.RECORD_COLUMNS)
    assert recs[0]["股票代码"] == "000001"
    assert recs[0]["股票名称"] is None
    assert recs[0]["source"] is None
    assert recs[0]["heat"] == 0.0
    assert lhb.lhb_records(None) == []


def test_fetch_lhb_backward_compatible(monkeypatch):
    fake = _FakeAk(em=_em_df(dates=["20260915"] * 3))
    monkeypatch.setitem(sys.modules, "akshare", fake)

    df = lhb.fetch_lhb("20260915")
    assert fake.em_calls == [("20260915", "20260915")]
    assert fake.sina_calls == []
    assert "source" not in df.columns and "heat" not in df.columns

    with_heat = lhb.fetch_lhb("20260915", with_heat=True)
    assert set(with_heat["source"]) == {"eastmoney"}
    assert list(with_heat["heat"]) == [3.75, 2.5, 1.46]

    via_fallback = lhb.fetch_lhb("20260915", fallback=True, today="20260915")
    assert set(via_fallback["source"]) == {"eastmoney"}
    assert "heat" in via_fallback.columns
