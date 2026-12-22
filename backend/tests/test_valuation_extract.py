# -*- coding: utf-8 -*-
"""E4/E5 估值能力抽取守卫测试（modules/valuation.py）。

覆盖：
  1. AST 依赖红线：解析真实 import 语句，禁止 streamlit / modules.session /
     modules.page_utils（substring 会撞 docstring，必须用 AST）；
  2. E4 industry_pe_median：样本不足 / 正常中位数 / 负值-缺失过滤 / 无补 0；
  3. E5 collect_valuation：字段全集逐字对齐 v1 `_collect_valuation`、
     注入数据真计算、缺数诚实（None + unavailable）、本股行装配。

零网络：仅注入 fake fetcher 与 monkeypatch 取数函数。
"""
from __future__ import annotations

import ast
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)
for _p in (PROJECT_ROOT, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from modules import valuation as val  # noqa: E402


# ─────────────────────────── 注入数据夹具 ───────────────────────────

class FakeFetcher:
    """只暴露 v1 契约：get_sector_stocks / get_fundamentals。"""

    def __init__(self, sector=None, fundamentals=None, sector_error=False, fund_error=False):
        self.sector = sector if sector is not None else pd.DataFrame(columns=["code", "name"])
        self.fundamentals = fundamentals or {}
        self.sector_error = sector_error
        self.fund_error = fund_error
        self.fund_calls = []

    def get_sector_stocks(self, industry):
        if self.sector_error:
            raise RuntimeError("sector source down")
        return self.sector

    def get_fundamentals(self, code):
        self.fund_calls.append(code)
        if self.fund_error:
            raise RuntimeError("fundamentals source down")
        return self.fundamentals.get(code, {})


def _sector(codes):
    return pd.DataFrame({"code": codes, "name": [f"N{c}" for c in codes]})


def _fund(pe=None, pb=None, roe=None, name=None, industry=None):
    d = {"name": name, "pe_ttm": pe, "pb": pb, "roe": roe, "industry": industry}
    return {k: v for k, v in d.items() if v is not None}


def _series(n=25):
    """真实数据日区间 + 25 点 PE/PB 序列（与 fetch_pe_pb_series 同结构）。"""
    pe = [float(10 + i) for i in range(n)]
    pb = [float(1 + i * 0.1) for i in range(n)]
    return {
        "pe": pe,
        "pb": pb,
        "pe_series": [(f"2024-01-{i + 1:02d}", v) for i, v in enumerate(pe)],
        "pb_series": [(f"2024-01-{i + 1:02d}", v) for i, v in enumerate(pb)],
        "span": "2024-01-01 ~ 2024-01-25",
        "n_pe": n,
        "n_pb": n,
    }


_V1_KEYS = {"code", "industry", "band", "ind", "peers", "dupont", "cur_pb"}


# ─────────────────────────── AST 依赖红线 ───────────────────────────

def test_valuation_no_ui_dependency_ast():
    """解析真实 import 语句：valuation.py 不得依赖 streamlit 页面层。"""
    path = os.path.join(PROJECT_ROOT, "modules", "valuation.py")
    tree = ast.parse(open(path, encoding="utf-8").read(), filename=path)
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            imports.extend(f"{mod}.{a.name}" for a in node.names)
            imports.append(mod)
    forbidden = ("streamlit", "modules.session", "modules.page_utils")
    for name in forbidden:
        assert not any(imp == name or imp.startswith(name + ".") for imp in imports), (
            f"禁止依赖 {name}，实际 imports={imports}"
        )


# ─────────────────────────── E4 同行业 PE 中位数 ───────────────────────────

@pytest.mark.parametrize("pes", [[], [12.0], [12.0, 18.0]])
def test_industry_pe_median_insufficient_samples(pes):
    """样本不足 3 只 -> median None + 明确不足原因，绝不补 0/假样本。"""
    codes = [f"60{i:04d}" for i in range(len(pes))]
    f = FakeFetcher(
        sector=_sector(codes),
        fundamentals={c: _fund(pe=p) for c, p in zip(codes, pes)},
    )
    res = val.industry_pe_median("白酒", fetcher=f)
    assert res["industry"] == "白酒"
    assert res["n"] == len(pes)
    assert res["median"] is None
    assert res["status"] == "unavailable"
    assert "不足" in res["reason"]
    assert set(res) == {"industry", "n", "median", "status", "reason"}


@pytest.mark.parametrize("pes,expected", [
    ([10.0, 20.0, 30.0], 20.0),
    ([10.0, 20.0, 30.0, 40.0], 25.0),
])
def test_industry_pe_median_normal(pes, expected):
    """正常样本按 v1 中位数口径计算（奇数取中位、偶数取中间两数均值）。"""
    codes = [f"60{i:04d}" for i in range(len(pes))]
    f = FakeFetcher(
        sector=_sector(codes),
        fundamentals={c: _fund(pe=p, name=f"N{c}") for c, p in zip(codes, pes)},
    )
    res = val.industry_pe_median("白酒", fetcher=f)
    assert res["status"] == "ok"
    assert res["n"] == len(pes)
    assert res["median"] == pytest.approx(expected)
    assert res["reason"] == ""


def test_industry_pe_median_filters_invalid_and_caps_20():
    """非正/缺失/NaN PE 不进样本，成分股至多取前 20 只，不造样本。"""
    codes = [f"{600000 + i:06d}" for i in range(25)]
    f = FakeFetcher(sector=_sector(codes), fundamentals={
        codes[0]: _fund(pe=10.0),
        codes[1]: _fund(pe=-5.0),
        codes[2]: _fund(pe=0.0),
        codes[3]: _fund(pe=None),
        codes[4]: _fund(pe=float("nan")),
        codes[5]: _fund(pe=30.0),
        codes[6]: _fund(pe=20.0),
    })
    res = val.industry_pe_median("白酒", fetcher=f)
    assert res["n"] == 3
    assert res["median"] == pytest.approx(20.0)
    assert len(f.fund_calls) <= 20
    assert all(c in codes[:20] for c in f.fund_calls)


def test_industry_pe_median_sector_failure_is_honest():
    """行业成分接口失败 -> n=0 / median=None / unavailable，不抛异常、不补数。"""
    f = FakeFetcher(sector_error=True)
    res = val.industry_pe_median("白酒", fetcher=f)
    assert res == {"industry": "白酒", "n": 0, "median": None,
                   "status": "unavailable", "reason": "同行业 PE 有效样本不足（0 < 3）"}


# ─────────────────────────── E5 估值分位深钻装配 ───────────────────────────

def test_collect_valuation_full_keys_and_values(monkeypatch):
    """字段全集逐字对齐 v1，且各子块复用现有纯函数真计算。"""
    codes = ["600001", "600002", "600003", "600004"]
    f = FakeFetcher(
        sector=_sector(codes),
        fundamentals={
            "600001": _fund(pe=10.0, pb=1.0, roe=8.0, name="A"),
            "600002": _fund(pe=15.0, pb=1.5, roe=12.0, name="B"),
            "600003": _fund(pe=20.0, pb=2.0, roe=16.0, name="C"),
            "600004": _fund(pe=25.0, pb=2.5, roe=20.0, name="D"),
        },
    )
    monkeypatch.setattr(val, "fetch_pe_pb_series", lambda code: _series())
    monkeypatch.setattr(val, "fetch_dupont_inputs", lambda code: {
        "roe": 12.0, "net_margin": 10.0, "asset_turnover": 0.6, "equity_multiplier": 2.0,
    })

    out = val.collect_valuation("600001", fetcher=f, industry="白酒", pe_ttm=10.0)
    assert set(out) == _V1_KEYS
    assert out["code"] == "600001"
    assert out["industry"] == "白酒"
    assert out["cur_pb"] == pytest.approx(3.4)  # _series()[-1] = 1 + 24*0.1

    band = out["band"]
    assert band["span"] == "2024-01-01 ~ 2024-01-25"
    assert band["pe"]["status"] == "ok" and band["pe"]["n"] == 25
    assert band["pe"]["current"] == pytest.approx(10.0)
    assert band["pe"]["percentile"] == pytest.approx(4.0)
    assert band["pb"]["status"] == "ok" and band["pb"]["current"] == pytest.approx(3.4)

    ind = out["ind"]
    assert ind["status"] == "ok" and ind["n"] == 4
    assert ind["median"] == pytest.approx(17.5)
    assert ind["rank"] == 1 and ind["percentile"] == pytest.approx(25.0)

    peers = out["peers"]
    assert peers["status"] == "ok" and peers["n"] == 4
    assert peers["medians"]["pe"] == pytest.approx(17.5)
    assert len(peers["rows"]) == 4
    assert peers["rows"][0]["code"] == "600001"  # 本股已在样本内，不重复插入
    assert peers["rows"][0]["market_cap"] is None

    du = out["dupont"]
    assert du["status"] == "ok" and du["consistent"] is True
    assert du["implied_roe"] == pytest.approx(12.0)


def test_collect_valuation_inserts_self_when_missing_from_sample(monkeypatch):
    """本股不在行业成分内时按 v1 插到同业矩阵首位，缺数留 None。"""
    f = FakeFetcher(
        sector=_sector(["600002", "600003", "600004"]),
        fundamentals={
            "600002": _fund(pe=15.0), "600003": _fund(pe=20.0), "600004": _fund(pe=25.0),
        },
    )
    monkeypatch.setattr(val, "fetch_pe_pb_series", lambda code: None)
    monkeypatch.setattr(val, "fetch_dupont_inputs", lambda code: None)
    out = val.collect_valuation("600001", fetcher=f, industry="白酒", pe_ttm=12.0)
    assert set(out) == _V1_KEYS
    assert out["band"] is None
    assert out["cur_pb"] is None
    peers = out["peers"]
    assert peers["status"] == "ok" and peers["n"] == 4
    assert peers["rows"][0]["code"] == "600001"
    assert peers["rows"][0]["name"] == "本股"
    assert peers["rows"][0]["pe"] == pytest.approx(12.0)
    assert peers["rows"][0]["pb"] is None
    assert peers["rows"][0]["roe"] is None
    assert peers["rows"][0]["n_valid"] == 1


def test_collect_valuation_missing_data_honesty(monkeypatch):
    """全链路缺数：band=None / ind+peers unavailable / dupont unavailable / 不补 0。"""
    monkeypatch.setattr(val, "fetch_pe_pb_series", lambda code: None)
    monkeypatch.setattr(val, "fetch_dupont_inputs", lambda code: None)
    f = FakeFetcher(sector_error=True, fund_error=True)
    out = val.collect_valuation("600001", fetcher=f, industry=None, pe_ttm=None)
    assert set(out) == _V1_KEYS
    assert out["industry"] == "—"
    assert out["cur_pb"] is None
    assert out["band"] is None
    assert out["ind"] == {"status": "unavailable", "reason": "行业样本不可用"}
    assert out["peers"] == {"status": "unavailable", "reason": "行业样本不可用"}
    assert out["dupont"] == {"status": "unavailable", "missing": ["财务指标"],
                             "reason": "杜邦因子取数失败（财务指标接口未返回）"}


def test_collect_valuation_missing_pe_ttm_honest(monkeypatch):
    """当前 PE 缺失时 band.current/percentile 为 None，行业相对分位不可用。"""
    codes = ["600001", "600002", "600003"]
    f = FakeFetcher(sector=_sector(codes), fundamentals={
        "600001": _fund(pe=None), "600002": _fund(pe=20.0), "600003": _fund(pe=30.0),
    })
    monkeypatch.setattr(val, "fetch_pe_pb_series", lambda code: _series())
    monkeypatch.setattr(val, "fetch_dupont_inputs", lambda code: None)
    out = val.collect_valuation("600001", fetcher=f, industry="白酒", pe_ttm=None)
    assert out["band"]["pe"]["current"] is None
    assert out["band"]["pe"]["percentile"] is None
    assert out["band"]["pe"]["zone"] == "不可用"
    assert out["ind"]["status"] == "unavailable"
    assert "非正" in out["ind"]["reason"]


def test_collect_valuation_autofill_industry_and_pe_from_fetcher(monkeypatch):
    """只传 (code, fetcher) 时从 get_fundamentals 补全 industry/pe_ttm，零 now() 兜底。"""
    codes = ["600001", "600002", "600003"]
    f = FakeFetcher(sector=_sector(codes), fundamentals={
        "600001": _fund(pe=15.0, pb=1.8, industry="白酒", name="本股"),
        "600002": _fund(pe=12.0), "600003": _fund(pe=24.0),
    })
    monkeypatch.setattr(val, "fetch_pe_pb_series", lambda code: None)
    monkeypatch.setattr(val, "fetch_dupont_inputs", lambda code: None)
    out = val.collect_valuation("600001", fetcher=f)
    assert out["industry"] == "白酒"
    assert out["ind"]["status"] == "ok" and out["ind"]["current"] == pytest.approx(15.0)
    assert out["peers"]["status"] == "ok"
