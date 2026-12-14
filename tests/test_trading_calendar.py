"""tests/test_trading_calendar.py —— A 股交易日历单测（2026 官方休市表内置）。

覆盖：普通工作日/周末判定、法定长假（元旦/春节/清明/劳动/端午/中秋/国庆）、
prev_trading_day 跨周末与跨长假回退、无表年份回退。
"""
from datetime import date
import logging

import pytest

import modules.trading_calendar as tc
from modules.trading_calendar import is_trading_day, prev_trading_day

# 2026 官方休市区间（上交所年度休市安排）
_HOLIDAY_SPOTS = [
    date(2026, 1, 2),      # 元旦休市
    date(2026, 2, 18),     # 春节休市
    date(2026, 4, 5),      # 清明休市
    date(2026, 5, 4),      # 劳动节休市
    date(2026, 6, 20),     # 端午休市
    date(2026, 9, 26),     # 中秋休市
    date(2026, 10, 5),     # 国庆休市
]


class TestIsTradingDay:
    @pytest.mark.parametrize("d", _HOLIDAY_SPOTS)
    def test_holiday_not_trading(self, d):
        assert is_trading_day(d) is False

    def test_weekend_not_trading(self):
        assert is_trading_day(date(2026, 11, 1)) is False   # 周日
        assert is_trading_day(date(2026, 10, 31)) is False  # 周六

    def test_regular_weekday_trading(self):
        assert is_trading_day(date(2026, 11, 2)) is True    # 周一
        assert is_trading_day(date(2026, 10, 30)) is True   # 周五

    def test_day_after_holiday_trading(self):
        assert is_trading_day(date(2026, 2, 24)) is True    # 春节后首个交易日
        assert is_trading_day(date(2026, 10, 8)) is True    # 国庆后首个交易日


class TestPrevTradingDay:
    def test_plain_weekday(self):
        assert prev_trading_day(date(2026, 11, 2)) == date(2026, 10, 30)  # 周一 → 上周五

    def test_weekend_skip(self):
        assert prev_trading_day(date(2026, 11, 1)) == date(2026, 10, 30)  # 周日 → 周五

    def test_holiday_skip(self):
        # 春节后首个交易日 2/24 的前一交易日应为 2/13（2/14 周六、2/15~2/23 休市）
        assert prev_trading_day(date(2026, 2, 24)) == date(2026, 2, 13)
        # 国庆后首个交易日 10/8 的前一交易日应为 9/30（9/25~10/7 休市，9/28~9/30 为交易日）
        assert prev_trading_day(date(2026, 10, 8)) == date(2026, 9, 30)

    def test_weekday_skips_self(self):
        # 盘前语义：参考日 = 今天的前一交易日（10-30 的前一交易日 = 10-29）
        assert prev_trading_day(date(2026, 10, 30)) == date(2026, 10, 29)


# ── T-1320：2027 官方休市表 + 覆盖状态诚实性 ──
# 数据源：国务院办公厅《关于2027年部分节假日安排的通知》（国办发明电〔2026〕10 号）

_2027_HOLIDAY_SPOTS = [
    date(2027, 1, 2),    # 元旦
    date(2027, 2, 9),    # 春节（2/5~2/13）
    date(2027, 4, 4),    # 清明
    date(2027, 5, 4),    # 劳动节
    date(2027, 6, 9),    # 端午
    date(2027, 9, 15),   # 中秋
    date(2027, 10, 5),   # 国庆
]

# 国务院通知里「调休上班」的周末：对交易所而言仍休市（周末本就不开市）
_2027_MAKEUP_WEEKENDS = [
    date(2027, 1, 31), date(2027, 2, 14), date(2027, 5, 8),
    date(2027, 9, 26), date(2027, 10, 9),
]

_2027_FIRST_TRADING_AFTER = [
    date(2027, 1, 4),    # 元旦后
    date(2027, 2, 15),   # 春节后（2/14 周日）
    date(2027, 4, 6),    # 清明后
    date(2027, 5, 6),    # 劳动节后
    date(2027, 6, 10),   # 端午后
    date(2027, 9, 16),   # 中秋后
    date(2027, 10, 8),   # 国庆后
]


class TestCalendar2027:
    """缺陷背景：只内置 2026 表时，2027 元旦/春节/国庆全被判为交易日（实测）。"""

    @pytest.mark.parametrize("d", _2027_HOLIDAY_SPOTS)
    def test_holiday_not_trading(self, d):
        assert is_trading_day(d) is False

    @pytest.mark.parametrize("d", _2027_MAKEUP_WEEKENDS)
    def test_makeup_weekend_still_closed(self, d):
        assert d.weekday() >= 5, "这批日期应是周末（调休上班但交易所休市）"
        assert is_trading_day(d) is False

    @pytest.mark.parametrize("d", _2027_FIRST_TRADING_AFTER)
    def test_first_trading_day_after_holiday(self, d):
        assert is_trading_day(d) is True

    def test_prev_trading_day_crosses_new_year(self):
        # 2027-01-01~03 休市 → 1/4 的前一交易日必须是 2026-12-31，不是 2027-01-01
        assert prev_trading_day(date(2027, 1, 4)) == date(2026, 12, 31)


class TestCalendarStatus:
    """覆盖状态必须诚实：缺表就是缺表，不许包装成「功能正常」。"""

    def test_covered_year_reports_official(self):
        st = tc.calendar_status(date(2027, 6, 1))
        assert st["covered"] is True and st["mode"] == "official"
        assert st["note"] is None
        assert 2026 in st["covered_years"] and 2027 in st["covered_years"]

    def test_missing_year_is_declared_not_hidden(self):
        st = tc.calendar_status(date(2030, 6, 1))
        assert st["covered"] is False
        assert st["mode"] == "weekday_fallback"
        assert st["note"] and "2030" in st["note"], "缺表必须写明影响与修法"

    def test_fallback_warns_only_once(self, caplog):
        tc._warned_fallback_years.discard(2030)
        d = date(2030, 6, 3)
        while d.weekday() >= 5:
            d = date.fromordinal(d.toordinal() + 1)
        with caplog.at_level(logging.WARNING, logger="modules.trading_calendar"):
            assert tc.is_trading_day(d) is True
            tc.is_trading_day(date.fromordinal(d.toordinal() + 1))
        hits = [r for r in caplog.records if "2030" in r.getMessage()]
        assert len(hits) == 1, f"降级告警应只打一次，实测 {len(hits)} 条"
