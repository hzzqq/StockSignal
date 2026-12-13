"""tests/test_macro_data.py — 宏观指标模块守卫。

重点锁三条：
  ① 正常解析：能从 akshare 风格的宽表里按子串挑出「日期列 + 数值列」，
     并正确算出最新值 / 前值 / 变化 / 数据日期
  ② 失败降级：akshare 缺失或抛异常 → 返回 None，**不臆造任何数值**
  ③ 解读口径：PMI 荣枯线 50 的判断正确；无数据时不编解读
     （解读是规则生成的，必须在 UI 标注，不得冒充 AI 洞见）

测试用假的 akshare 模块注入 sys.modules，不触网。
"""
import os
import sys

import pandas as pd
import pytest

from modules import macro_data as md


class _FakeAk:
    """假的 akshare：只提供本项目用到的几个宏观接口。"""

    def __init__(self, raise_on=None):
        self.raise_on = raise_on or set()

    def _maybe(self, key):
        if key in self.raise_on:
            raise RuntimeError("上游不可用")

    def macro_china_pmi(self):
        self._maybe("pmi")
        return pd.DataFrame({
            "月份": ["2026-01", "2026-02", "2026-03"],
            "制造业-指数": [49.2, 49.8, 50.4],
            "制造业-同比增长": [1.1, 1.2, 1.3],
        })

    def macro_china_cpi(self):
        self._maybe("cpi")
        return pd.DataFrame({
            "月份": ["2026-01", "2026-02"],
            "全国-当月": [100.2, 100.5],
            "全国-同比增长": [0.4, 0.9],
        })

    def macro_china_lpr(self):
        self._maybe("lpr")
        return pd.DataFrame({"日期": ["2026-02-20"], "LPR1Y": [3.10], "LPR5Y": [3.60]})

    # ----------------------------- 全球指标（对应新增的 12 个） -----------------------------
    def macro_usa_ism_pmi(self):
        self._maybe("us_ism_pmi")
        return pd.DataFrame({
            "日期": ["2026-01-01", "2026-02-01", "2026-03-01"],
            "今值": [47.5, 49.1, 50.3], "预测值": [48.0, 49.0, 50.0], "前值": [47.0, 47.5, 49.1],
        })

    def macro_usa_cpi_yoy(self):
        self._maybe("us_cpi")
        return pd.DataFrame({
            "日期": ["2026-01-01", "2026-02-01"],
            "今值": [3.1, 2.8], "预测值": [3.0, 2.9], "前值": [3.4, 3.1],
        })

    def macro_usa_ppi(self):
        self._maybe("us_ppi")
        return pd.DataFrame({
            "日期": ["2026-01-01", "2026-02-01"],
            "今值": [2.0, 1.6], "预测值": [2.1, 1.8], "前值": [2.5, 2.0],
        })

    def macro_usa_non_farm(self):
        self._maybe("us_nonfarm")
        return pd.DataFrame({
            "日期": ["2026-01-01", "2026-02-01"],
            "今值": [180.0, 120.0], "预测值": [170.0, 150.0], "前值": [200.0, 180.0],
        })

    def macro_usa_gdp_monthly(self):
        self._maybe("us_gdp")
        return pd.DataFrame({
            "日期": ["2026-01-01", "2026-02-01"],
            "今值": [2.3, 2.5], "预测值": [2.2, 2.4], "前值": [2.1, 2.3],
        })

    def macro_usa_unemployment_rate(self):
        self._maybe("us_unemployment")
        return pd.DataFrame({
            "日期": ["2026-01-01", "2026-02-01"],
            "今值": [4.1, 4.0], "预测值": [4.1, 4.0], "前值": [4.2, 4.1],
        })

    def bond_zh_us_rate(self):
        self._maybe("us_treasury_10y")
        return pd.DataFrame({
            "SOLAR_DATE": ["2026-03-01", "2026-03-02"],
            "中国国债收益率10年": [2.30, 2.31],
            "美国国债收益率10年": [4.20, 4.25],
            "美国国债收益率2年": [4.00, 4.02],
            "美国GDP年增率": [2.3, 2.3],
        })

    def fx_pair_quote(self):
        self._maybe("usd_cny")
        return pd.DataFrame({
            "货币对": ["USDCNY", "USDJPY", "EURUSD"],
            "买报价": [7.12, 150.3, 1.08],
            "卖报价": [7.13, 150.5, 1.09],
        })

    def currency_boc_sina(self):
        self._maybe("usd_cny_boc")
        return pd.DataFrame({
            "日期": ["2026-03-01", "2026-03-02"],
            "中行汇买价": [710.20, 711.00],
            "央行中间价": [712.00, 713.40],
            "中行折算价": [712.00, 713.40],
        })

    def index_us_stock_sina(self, symbol=".INX"):
        self._maybe(f"sina_us_{symbol}")
        vals = [5200.0, 5250.0] if symbol == ".INX" else [16000.0, 16200.0]
        return pd.DataFrame({
            "date": ["2026-03-01", "2026-03-02"],
            "open": vals, "high": [v + 10 for v in vals],
            "low": [v - 10 for v in vals], "close": vals,
            "volume": [1e9, 1e9], "amount": [1e11, 1e11],
        })

    def stock_hk_index_spot_sina(self):
        self._maybe("hsi_sina")
        return pd.DataFrame({
            "代码": ["CES100", "HSI"], "名称": ["中华港股通精选100指数", "恒生指数"],
            "最新价": [5079.7, 24211.35], "涨跌额": [117.1, 425.56],
            "涨跌幅": [2.36, 1.79], "昨收": [4962.6, 23785.79],
        })

    def macro_bank_usa_interest_rate(self):
        self._maybe("fed_funds_rate")
        # 返回 Series（索引=日期，值=利率%），与 akshare 真实 rtype 一致
        return pd.Series([4.50, 4.75], index=["2026-02-01", "2026-03-01"])

    def index_global_hist_em(self, symbol="美元指数"):
        self._maybe("index_global_hist_em")
        self._maybe("dxy")
        if symbol == "美元指数":
            vals = [102.5, 103.1]
        elif symbol == "标普500":
            vals = [5200.0, 5250.0]
        elif symbol == "纳斯达克":
            vals = [16000.0, 16200.0]
        elif symbol == "恒生指数":
            vals = [18000.0, 18200.0]
        else:
            vals = [100.0, 101.0]
        return pd.DataFrame({
            "日期": ["2026-03-01", "2026-03-02"],
            "代码": ["X", "X"], "名称": [symbol, symbol],
            "今开": [vals[0], vals[1]], "最新价": [vals[0], vals[1]],
            "最高": [vals[0] + 1, vals[1] + 1], "最低": [vals[0] - 1, vals[1] - 1],
            "振幅": [0.2, 0.2],
        })

    def forex_hist_em(self, symbol="USDCNH"):
        self._maybe("forex_hist_em")
        # 东方财富外汇历史行情：列含 日期/最新价；已是每美元报价（无需 ÷100）
        return pd.DataFrame({
            "日期": ["2026-03-01", "2026-03-02"],
            "代码": ["USDCNH", "USDCNH"],
            "名称": ["美元兑离岸人民币", "美元兑离岸人民币"],
            "今开": [7.12, 7.15],
            "最新价": [7.13, 7.16],
            "最高": [7.14, 7.17],
            "最低": [7.11, 7.14],
            "振幅": [0.3, 0.3],
        })

@pytest.fixture()
def fake_ak(monkeypatch):
    def _install(raise_on=None):
        mod = _FakeAk(raise_on)
        monkeypatch.setitem(sys.modules, "akshare", mod)
        return mod
    return _install


def test_fetch_indicator_parses_latest_and_prev(fake_ak):
    """按 value_hint 挑中「制造业-指数」，而不是同表的同比增长列。"""
    fake_ak()
    got = md.fetch_indicator("pmi")
    assert got is not None
    assert got["value"] == 50.4, "应取最新一期，且选中 PMI 指数列而非同比增长列"
    assert got["prev"] == 49.8
    assert abs(got["change"] - 0.6) < 1e-6
    # 2026-11-08 宏观入库改造：date 统一归一化为 ISO（'2026-03' → '2026-03-01'）。
    # 理由：date 是 macro_history 的主键组成部分，月度串 '2026-03' 与日度串
    # '2026-03-01' 会指向两个不同的键；且季度串 '2026年第1季度' 此前原样透出，
    # 下游排序/陈旧判定全部失真。归一化后全站口径一致（详见
    # modules/macro_data._normalize_macro_date）。
    assert got["date"] == "2026-03-01"
    assert got["unit"] == "%"


def test_fetch_indicator_uses_hint_over_numeric_fallback(fake_ak):
    """CPI 表里有「全国-当月」和「全国-同比增长」，必须命中同比列。"""
    fake_ak()
    got = md.fetch_indicator("cpi")
    assert got is not None
    assert got["value"] == 0.9, "应按 hint 命中同比增长列，而不是当月值 100.5"
    assert got["prev"] == 0.4


def test_fetch_indicator_single_row_has_no_prev(fake_ak):
    """只有一行时 prev 应为 None，而不是拿自己当参照编一个变化量。"""
    fake_ak()
    got = md.fetch_indicator("lpr")
    assert got is not None
    assert got["value"] == 3.10
    assert got["prev"] is None
    assert got["change"] is None


def test_fetch_indicator_returns_none_on_error(fake_ak):
    """上游抛异常 → None，绝不臆造。"""
    fake_ak(raise_on={"pmi"})
    assert md.fetch_indicator("pmi") is None


def test_fetch_indicator_unknown_key_returns_none(fake_ak):
    fake_ak()
    assert md.fetch_indicator("not_a_macro_key") is None


def test_fetch_all_marks_failures_as_none(fake_ak):
    """fetch_all 里失败的指标对应 None，成功的照常返回，不能整体崩掉。"""
    fake_ak(raise_on={"cpi"})
    data = md.fetch_all()
    assert set(data) == {m["key"] for m in md.MACRO_INDICATORS}
    assert data["cpi"] is None
    assert data["pmi"] is not None


def test_interpret_pmi_below_and_above_threshold():
    below = md.interpret("pmi", 49.0, 49.5)
    above = md.interpret("pmi", 50.5, 49.5)
    assert "收缩" in below and "上方" not in below
    assert "扩张" in above


def test_interpret_cpi_tones():
    assert "通缩" in md.interpret("cpi", 0.2)
    assert "通胀压力" in md.interpret("cpi", 3.5)


def test_interpret_no_data_never_fabricates():
    red = md.interpret("pmi", None)
    assert "不臆造" in red


# ---------------------------------------------------------------------------
# 2026-09 新增：全球指标（美股/美债/美元/汇率/美国宏观）解析守卫
# ---------------------------------------------------------------------------
def test_fetch_indicator_global_us_cpi_parses_今值(fake_ak):
    """美国 CPI 必须命中「今值」列，而非预测值/前值。"""
    fake_ak()
    got = md.fetch_indicator("us_cpi")
    assert got is not None
    assert got["value"] == 2.8
    assert got["prev"] == 3.1
    assert got["region"] == "全球"
    assert got["unit"] == "%"


def test_fetch_indicator_global_us_ppi_and_ism(fake_ak):
    fake_ak()
    ppi = md.fetch_indicator("us_ppi")
    ism = md.fetch_indicator("us_ism_pmi")
    assert ppi and ppi["value"] == 1.6
    assert ism and ism["value"] == 50.3 and ism["prev"] == 49.1


def test_fetch_indicator_global_us_nonfarm_and_unemployment(fake_ak):
    fake_ak()
    nf = md.fetch_indicator("us_nonfarm")
    un = md.fetch_indicator("us_unemployment")
    assert nf and nf["value"] == 120.0 and nf["unit"] == "千人"
    assert un and un["value"] == 4.0


def test_fetch_indicator_global_dxy_uses_最新价(fake_ak):
    """美元指数必须命中「最新价」列，且能带上 symbol 参数。"""
    fake_ak()
    dxy = md.fetch_indicator("dxy")
    assert dxy is not None
    assert dxy["value"] == 103.1
    assert dxy["date"] == "2026-03-02"
    sp = md.fetch_indicator("us_sp500")
    assert sp and sp["value"] == 5250.0


def test_parse_us_treasury_10y_picks_us_column(fake_ak):
    """美债 10Y 必须从混合表里挑出「美国国债收益率10年」，而不是中国的。"""
    fake_ak()
    got = md.fetch_indicator("us_treasury_10y")
    assert got is not None
    assert got["value"] == 4.25
    assert got["prev"] == 4.20
    assert got["unit"] == "%"


def test_parse_usdcny_falls_back_to_fx_pair_when_boc_down(fake_ak):
    """主源（中行牌价）失败 → 回落 fx_pair_quote 备源，且必须筛出 USDCNY 行
    而不是 USDJPY/EURUSD。"""
    fake_ak(raise_on={"usd_cny_boc"})
    got = md.fetch_indicator("usd_cny")
    assert got is not None
    assert got["value"] == 7.12
    assert got["prev"] is None  # 实时报价无前期对照


def test_usd_cny_primary_boc_mid_price(fake_ak):
    """主源 = 中行央行中间价（每100美元口径 ÷100）。"""
    fake_ak()
    got = md.fetch_indicator("usd_cny")
    assert got is not None
    assert got["value"] == pytest.approx(7.134)
    assert got["prev"] == pytest.approx(7.12)
    assert got["date"] == "2026-03-02"


def test_global_regime_score_computes(fake_ak):
    """六分项都在时（含收益率曲线 + 中美利差），应给出 0-100 的评分与各分项。"""
    fake_ak()
    reg = md.global_regime_score()
    assert reg is not None
    assert 0 <= reg["score"] <= 100
    assert set(reg["sub"].keys()) == {"dxy", "us_treasury_10y", "us_cpi", "usd_cny",
                                      "yield_curve", "cn_us_spread"}
    assert reg["yield_curve"] is not None
    assert reg["yield_curve"] > 0  # 10Y-2Y 为正（未倒挂）
    # 中美10Y利差 = 中债10Y(2.31) − 美债10Y(4.25) = -1.94（倒挂，减分）
    assert reg["cn_us_spread"] == pytest.approx(-1.94)
    # DXY=103.1 → 50+(100-103.1)*3 = 40.7；其余偏高+利差倒挂也压低评分，整体 < 50
    assert reg["score"] < 50


def test_fetch_indicator_cn_treasury_10y(fake_ak):
    """中债 10Y：同一 bond_zh_us_rate 宽表取「中国国债收益率10年」列。"""
    fake_ak()
    got = md.fetch_indicator("cn_treasury_10y")
    assert got is not None
    assert got["value"] == pytest.approx(2.31)
    assert got["prev"] == pytest.approx(2.30)
    assert got["date"] == "2026-03-02"


def test_cn_us_yield_spread_normal_and_inverted(fake_ak):
    """中美利差 = 中债10Y − 美债10Y；fake 数据为倒挂（负值）。"""
    fake_ak()
    sp = md.cn_us_yield_spread()
    assert sp is not None
    assert sp["value"] == pytest.approx(-1.94)
    assert sp["inverted"] is True
    assert sp["date"] == "2026-03-02"


def test_cn_us_yield_spread_missing_returns_none(fake_ak):
    """任一腿取不到 → None，不臆造。"""
    fake_ak({"us_treasury_10y"})
    assert md.cn_us_yield_spread() is None
    assert md.yield_curve_slope() is None


def test_interpret_cn_treasury_10y(fake_ak):
    """中债 10Y 解读必须带对A股分析（规则解读，非 AI 洞见）。"""
    fake_ak()
    assert "对A股" in md.interpret("cn_treasury_10y", 2.31, 2.30)


def test_global_regime_score_none_when_all_fail(fake_ak):
    """四分项全取不到时返回 None，绝不臆造一个评分。"""
    fake_ak(raise_on={"dxy", "us_cpi", "us_treasury_10y", "usd_cny",
                      "usd_cny_boc"})
    assert md.global_regime_score() is None


# ── T-260：东财主源挂掉时新浪备源回退 ──
def test_us_sp500_falls_back_to_sina_when_em_down(fake_ak):
    fake_ak(raise_on={"index_global_hist_em"})
    got = md.fetch_indicator("us_sp500")
    assert got is not None
    assert got["value"] == 5250.0 and got["prev"] == 5200.0
    assert got["date"] == "2026-03-02"


def test_hsi_falls_back_to_sina_spot(fake_ak):
    fake_ak(raise_on={"index_global_hist_em"})
    got = md.fetch_indicator("hsi")
    assert got is not None
    assert got["value"] == 24211.35
    assert got["prev"] == pytest.approx(23785.79), "prev = 最新价 − 涨跌额"


def test_interpret_covers_a_share_analysis(fake_ak):
    """解读规则必须带对A股的分析（用户 2026-10-12 需求）。"""
    fake_ak()
    cases = [("pmi", 50.4, 49.8), ("us_treasury_10y", 4.25, 4.20),
             ("dxy", 103.5, 103.0), ("us_sp500", 5250.0, 5200.0),
             ("usd_cny", 7.13, 7.12), ("us_nasdaq", 16200.0, 16000.0),
             ("hsi", 24211.35, 23785.79)]
    for key, v, p in cases:
        assert "对A股" in md.interpret(key, v, p), f"{key} 解读缺对A股分析"


def test_fetch_all_includes_global_keys(fake_ak):
    """fetch_all 的 key 集合应覆盖全部指标（6 国内 + 14 全球：含美联储利率/美债2Y）。"""
    fake_ak()
    data = md.fetch_all()
    global_keys = [m["key"] for m in md.MACRO_INDICATORS if m["region"] == "全球"]
    assert len(global_keys) == 15
    for k in global_keys:
        assert k in data


def test_fetch_indicator_fed_funds_rate(fake_ak):
    """美联储利率来自 Series（index=日期, value=利率%），需正确解析最新/前值/日期。"""
    fake_ak()
    got = md.fetch_indicator("fed_funds_rate")
    assert got is not None
    assert got["value"] == 4.75
    assert got["prev"] == 4.5
    assert got["date"] == "2026-03-01"
    assert got["region"] == "全球"
    assert got["unit"] == "%"


def test_fetch_indicator_us_treasury_2y(fake_ak):
    """美债 2Y 必须从混合表里挑出「美国国债收益率2年」。"""
    fake_ak()
    got = md.fetch_indicator("us_treasury_2y")
    assert got is not None
    assert got["value"] == 4.02
    assert got["prev"] == 4.00


def test_parse_fed_funds_series():
    s = pd.Series([4.50, 4.75], index=["2026-02-01", "2026-03-01"])
    out = md._parse_fed_funds_series(s)
    assert out["value"] == 4.75 and out["prev"] == 4.5 and out["date"] == "2026-03-01"
    assert md._parse_fed_funds_series(pd.Series([], dtype=float)) is None
    assert md._parse_fed_funds_series(None) is None


def test_parse_us_treasury_2y_from_df():
    df = pd.DataFrame({
        "SOLAR_DATE": ["2026-03-01", "2026-03-02"],
        "美国国债收益率2年": [4.00, 4.02],
        "美国国债收益率10年": [4.20, 4.25],
    })
    out = md._parse_us_treasury_2y(df)
    assert out["value"] == 4.02 and out["prev"] == 4.00
    assert md._parse_us_treasury_2y(None) is None


def test_yield_curve_slope_normal_and_inverted(fake_ak, monkeypatch):
    """10Y-2Y 正常为正；任一缺失→None；倒挂（10Y<2Y）→ inverted=True。"""
    fake_ak()
    s = md.yield_curve_slope()
    assert s is not None
    assert s["value"] == pytest.approx(0.23, abs=1e-6)
    assert s["inverted"] is False

    def _fake_fetch(key):
        if key == "us_treasury_10y":
            return {"value": 4.0, "date": "2026-03-02"}
        if key == "us_treasury_2y":
            return {"value": 4.5, "date": "2026-03-02"}
        return None

    monkeypatch.setattr(md, "fetch_indicator", _fake_fetch)
    s2 = md.yield_curve_slope()
    assert s2 is not None
    assert s2["value"] == pytest.approx(-0.5)
    assert s2["inverted"] is True


# ── 2026-11-19 缺口2：恒生指数备源 date 不得 now() 兜底 ────────────────────
def test_hk_spot_fallback_uses_real_date_from_data(fake_ak, monkeypatch):
    """数据行自带真实日期 → date 用真实值，且不等于抓取当天。"""
    ak = fake_ak(raise_on={"index_global_hist_em"})  # 主源挂掉 → 走新浪备源
    real_date = "2026-03-02"
    today = pd.Timestamp.now().strftime("%Y-%m-%d")
    assert real_date != today  # 固定一个与今天不同的历史日期

    def _hk_with_date():
        return pd.DataFrame({
            "名称": ["恒生指数"], "最新价": [24211.35], "涨跌额": [425.56],
            "日期": [real_date],  # 数据自带的真实数据日期
        })

    monkeypatch.setattr(ak, "stock_hk_index_spot_sina", _hk_with_date)
    got = md.fetch_indicator("hsi")
    assert got is not None
    assert got["value"] == 24211.35
    assert got["date"] == real_date
    assert got["date"] != today, "备源 date 不能用 now() 兜底"

    # 格式归一化：带时间戳的字符串也归一为 YYYY-MM-DD
    def _hk_with_ts():
        return pd.DataFrame({
            "名称": ["恒生指数"], "最新价": [24211.35], "涨跌额": [425.56],
            "日期": ["2026/03/02 16:08:00"],
        })

    monkeypatch.setattr(ak, "stock_hk_index_spot_sina", _hk_with_ts)
    got2 = md.fetch_indicator("hsi")
    assert got2 is not None and got2["date"] == "2026-03-02"


def test_hk_spot_fallback_without_date_returns_none_date(fake_ak, monkeypatch):
    """数据无日期字段 → date=None（诚实，不兜底 now）。"""
    ak = fake_ak(raise_on={"index_global_hist_em"})
    monkeypatch.setattr(ak, "stock_hk_index_spot_sina", lambda: pd.DataFrame({
        "名称": ["恒生指数"], "最新价": [24211.35], "涨跌额": [425.56],
    }))
    # 直接解析层：不得带 now()
    parsed = md._parse_hk_spot_sina(ak.stock_hk_index_spot_sina())
    assert parsed is not None
    assert parsed["date"] is None
    # 完整取数链路：date 仍为 None
    got = md.fetch_indicator("hsi")
    assert got is not None
    assert got["date"] is None


def test_hk_spot_fallback_no_date_never_pollutes_macro_history(fake_ak, monkeypatch, tmp_path):
    """无真实日期的备源点绝不写入 macro_history（不落 now() 假日期）。"""
    from modules import macro_store

    db = tmp_path / "macro_hk_nodate.db"
    monkeypatch.setenv("MACRO_DB_PATH", str(db))
    monkeypatch.setenv("MACRO_STORE_ENABLED", "1")
    macro_store.init_macro_db()

    ak = fake_ak(raise_on={"index_global_hist_em"})
    monkeypatch.setattr(ak, "stock_hk_index_spot_sina", lambda: pd.DataFrame({
        "名称": ["恒生指数"], "最新价": [24211.35], "涨跌额": [425.56],
    }))
    got = md.fetch_indicator("hsi")
    assert got is not None and got["date"] is None
    assert macro_store.read_macro_latest("hsi") is None
    assert macro_store.macro_store_stats()["total"] == 0


def test_fetch_all_runs_parallel_via_fetch_many(fake_ak, monkeypatch):
    """T-1299：fetch_all 必须走项目并发 helper。

    此前是 22 个指标串行遍历（整批耗时＝各指标之和，实测稳态 1.5s）；
    改并发后整批 ≈ 最慢单指标，且单指标异常/超时仍落 None。
    """
    from modules import fetch_parallel

    seen = {"tasks": None}

    def _fake_fetch_many(tasks, **kw):
        task_list = list(tasks)
        seen["tasks"] = task_list
        return {k: fn() for k, fn in task_list}

    monkeypatch.setattr(fetch_parallel, "fetch_many", _fake_fetch_many)
    monkeypatch.setattr(md, "fetch_indicator", lambda k: {"key": k, "value": 1.0})
    out = md.fetch_all()
    assert seen["tasks"] is not None, "fetch_all 未走 fetch_parallel.fetch_many（退回串行了）"
    assert len(seen["tasks"]) == len(md.MACRO_INDICATORS)
    assert set(out) == {m["key"] for m in md.MACRO_INDICATORS}, "并发后 key 集合不得缺"


def test_global_regime_score_reuses_given_indicators(monkeypatch):
    """T-1299：传入 fetch_all 的结果时不得再回源。

    实测 usd_cny 单指标 579ms，同一请求里曾被白跑两次（fetch_all + 评分链），
    us_treasury_10y 更是三次（评分 + 曲线斜率 + 中美利差）。
    """
    calls = []

    def _count(k):
        calls.append(k)
        return None

    monkeypatch.setattr(md, "fetch_indicator", _count)
    indicators = {
        "dxy": {"key": "dxy", "value": 100.0, "date": "2026-12-01"},
        "us_treasury_10y": {"key": "us_treasury_10y", "value": 4.0, "date": "2026-12-01"},
        "us_cpi": {"key": "us_cpi", "value": 3.0, "date": "2026-09-01"},
        "usd_cny": {"key": "usd_cny", "value": 7.1, "date": "2026-12-01"},
        "us_treasury_2y": {"key": "us_treasury_2y", "value": 3.6, "date": "2026-12-01"},
        "cn_treasury_10y": {"key": "cn_treasury_10y", "value": 1.8, "date": "2026-12-01"},
    }
    got = md.global_regime_score(indicators)
    assert got is not None and got["score"] > 0
    assert calls == [], f"传入了已取结果却仍回源：{calls}"

    # 缺某个 key 时才允许回源（且只补那一个）
    partial = {k: v for k, v in indicators.items() if k != "dxy"}
    md.global_regime_score(partial)
    assert calls == ["dxy"], f"缺 key 应只补取该 key，实际：{calls}"


def test_fetch_indicator_keeps_newer_stored_value_when_source_is_stale(fake_ak, monkeypatch, tmp_path):
    """T-1299：源返回的日期比库里已有的还旧 → 展示库内较新值，且窗口内不重复回源。

    实证：中行牌价源（akshare 现名 fx_boc_rate_sina）目前只到 2023-11-10，
    而库里已有 2026-11-06；旧实现每个请求都回源 579ms，还把 2023 年的汇率当「当前值」。
    """
    from modules import macro_store

    monkeypatch.setenv("MACRO_DB_PATH", str(tmp_path / "macro_stale_src.db"))
    monkeypatch.setenv("MACRO_STORE_ENABLED", "1")
    monkeypatch.setattr(md, "_LAST_ATTEMPT", {})
    macro_store.init_macro_db()
    assert macro_store.write_macro_point(
        key="usd_cny", date="2026-11-06", value=6.7168, prev=6.71, source="中国银行")
    # 把抓取时间改老（超过日频 TTL）——真实场景里库里那条是几天前抓的，
    # 否则会被「TTL 内直接命中」提前返回，走不到「源比库旧」的分支。
    import sqlite3
    from datetime import datetime as _dt, timedelta as _td
    old_ts = (_dt.now() - _td(days=30)).isoformat()
    conn = sqlite3.connect(os.environ["MACRO_DB_PATH"])
    with conn:
        conn.execute("UPDATE macro_history SET fetched_at=? WHERE key=?", (old_ts, "usd_cny"))
    conn.close()

    fake_ak()  # 假源：中行牌价只到 2026-03-02
    first = md.fetch_indicator("usd_cny")
    assert first is not None
    assert first["value"] == 6.7168, "不得用更旧的源值覆盖库内较新值"
    assert first["date"] == "2026-11-06"
    assert first["from_cache"] is True, "展示的是库内那条较新观测"
    assert first["stale"] is True, "库里那条已过 TTL，必须如实标 stale"

    # 回源窗口内不得再打网络：把 akshare 换成一访问就炸
    class _BoomAk:
        def __getattr__(self, name):
            raise AssertionError(f"窗口内不应再回源：ak.{name}")

    monkeypatch.setitem(sys.modules, "akshare", _BoomAk())
    second = md.fetch_indicator("usd_cny")
    assert second["value"] == 6.7168 and second["date"] == "2026-11-06"


def test_yield_curve_slope_missing_returns_none(fake_ak, monkeypatch):
    monkeypatch.setattr(md, "fetch_indicator", lambda k: None)
    assert md.yield_curve_slope() is None


def test_interpret_fed_funds_and_2y():
    assert "对A股" in md.interpret("fed_funds_rate", 5.25, 5.0)
    assert "对A股" in md.interpret("us_treasury_2y", 4.02, 4.0)
    # 无数据不编造
    assert "不臆造" in md.interpret("fed_funds_rate", None)


# ── T-248：离岸人民币 USD/CNH（forex_hist_em）守卫 ──
def test_usd_cnh_entry_wired(fake_ak):
    """MACRO_INDICATORS 含 usd_cnh，且接线 forex_hist_em + args=("USDCNH") + 全球区。"""
    fake_ak()
    spec = md._SPEC["usd_cnh"]
    assert spec["fn"] == "forex_hist_em"
    assert spec.get("args") == ("USDCNH",)
    assert spec["parse"] is md._parse_usd_cnh
    assert spec["region"] == "全球"


def test_parse_usd_cnh_shape():
    """直接验证 parse：末行=最新值、次末行=前值、不做 ÷100；None/空→None。"""
    df = pd.DataFrame({
        "日期": ["2026-03-01", "2026-03-02"],
        "最新价": [7.13, 7.16],
        "今开": [7.12, 7.15],
    })
    out = md._parse_usd_cnh(df)
    assert out["value"] == 7.16
    assert out["prev"] == 7.13
    assert out["date"] == "2026-03-02"
    assert md._parse_usd_cnh(None) is None
    assert md._parse_usd_cnh(pd.DataFrame()) is None


def test_fetch_usd_cnh_from_fake(fake_ak):
    """经 fetch_indicator 走真实解析链路，返回标准结构（含 change）。"""
    fake_ak()
    got = md.fetch_indicator("usd_cnh")
    assert got is not None
    assert got["value"] == 7.16
    assert got["prev"] == 7.13
    assert got["change"] == pytest.approx(0.03)
    assert got["region"] == "全球"
    assert "CNH" in got["name"]


def test_fetch_usd_cnh_none_on_failure(fake_ak):
    """主源 forex_hist_em 抛异常 → None（诚实契约，不编造）。"""
    fake_ak(raise_on={"forex_hist_em"})
    assert md.fetch_indicator("usd_cnh") is None


def test_forex_hist_em_default_symbol_is_usdcnh():
    """源码级钉死：akshare.forex_hist_em 默认 symbol == "USDCNH"（防上游改默认）。不触网。"""
    import inspect
    import akshare as ak_real
    sig = inspect.signature(ak_real.forex_hist_em)
    assert sig.parameters["symbol"].default == "USDCNH"
