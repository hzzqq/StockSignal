"""tests/test_report_periods.py —— A 股报告期推导单测（T-1321，纯函数零网络）。

背景（与 T-1320 交易日历同族）：报告期曾被写死在代码里——后端业绩预告白名单停在
``20260630``（2026 三季报披露完后根本查不了）、体检默认期写死 ``20260930``。
这类「时间炸弹」不抛错，只是静默越查越旧。这里钉住推导规则：任何人改回写死都会变红。
"""
from __future__ import annotations

from datetime import date

import pytest

from modules.report_periods import (
    QUARTER_ENDS,
    is_valid_report_period,
    latest_annual_report_label,
    latest_disclosed_period,
    period_label,
    recent_report_periods,
)


class TestLatestDisclosedPeriod:
    @pytest.mark.parametrize("today,expected", [
        (date(2026, 12, 14), "20260930"),  # 三季报法定截止 10/31
        (date(2026, 11, 1), "20260930"),
        (date(2026, 10, 31), "20260630"),  # 中报截止 8/31，10/31 已过 → 仍取中报
        (date(2026, 9, 1), "20260630"),
        (date(2026, 8, 31), "20260331"),  # 一季报截止 4/30
        (date(2026, 5, 1), "20260331"),
        (date(2026, 4, 30), "20250930"),  # 年报 4/30 才截止，保守取上年三季报
        (date(2026, 1, 1), "20250930"),
        (date(2027, 1, 2), "20260930"),  # 跨年不跳期：1 月仍看上年三季报
    ])
    def test_boundaries(self, today, expected):
        assert latest_disclosed_period(today) == expected

    def test_never_returns_future_period(self):
        """保守原则：绝不给「尚未披露」的期（那才是真错）。"""
        for d in (date(2026, 1, 1), date(2026, 6, 15), date(2026, 12, 31), date(2027, 7, 1)):
            p = latest_disclosed_period(d)
            assert p <= d.strftime("%Y%m%d")
            assert p[4:] in QUARTER_ENDS


class TestRecentReportPeriods:
    def test_five_quarters(self):
        assert recent_report_periods(5, date(2026, 12, 14)) == [
            "20260930", "20260630", "20260331", "20251231", "20250930",
        ]

    def test_desc_order_unique_and_quarter_ends(self):
        ps = recent_report_periods(9, date(2026, 12, 14))
        assert ps == sorted(ps, reverse=True)
        assert len(set(ps)) == 9
        assert all(p[4:] in QUARTER_ENDS for p in ps)

    def test_non_positive_returns_empty(self):
        assert recent_report_periods(0) == []
        assert recent_report_periods(-3) == []


class TestIsValidReportPeriod:
    @pytest.mark.parametrize("p", ["20260930", "20240630", "20100331", "20301231"])
    def test_accepts_quarter_ends_not_in_future(self, p):
        assert is_valid_report_period(p, date(2031, 1, 1)) is True

    @pytest.mark.parametrize("p", ["20261231", "20991231"])
    def test_rejects_future_period(self, p):
        assert is_valid_report_period(p, date(2026, 12, 14)) is False

    @pytest.mark.parametrize("p", ["20260631", "20260230", "2026", "", "abc", None, "20260131 "])
    def test_rejects_bad_shape(self, p):
        assert is_valid_report_period(p, date(2026, 12, 14)) is False

    def test_today_period_itself_is_valid(self):
        assert is_valid_report_period("20261231", date(2026, 12, 31)) is True


class TestPeriodLabel:
    @pytest.mark.parametrize("p,expected", [
        ("20260930", "2026 三季报"),
        ("20251231", "2025 年报"),
        ("20260331", "2026 一季报"),
        ("20260630", "2026 中报"),
    ])
    def test_quarter_label(self, p, expected):
        assert period_label(p) == expected

    def test_passthrough(self):
        assert period_label("2026年报") == "2026年报"
        assert period_label(None) == ""


class TestAnnualReportLabel:
    @pytest.mark.parametrize("today,expected", [
        (date(2026, 12, 14), "2026年报"),  # 12 月：次年 1–4 月披露的年报
        (date(2027, 3, 15), "2026年报"),
        (date(2027, 4, 30), "2026年报"),
        (date(2027, 5, 1), "2027年报"),
        (date(2026, 1, 5), "2025年报"),
    ])
    def test_window(self, today, expected):
        assert latest_annual_report_label(today) == expected
