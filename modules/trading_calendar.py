"""modules/trading_calendar.py —— A 股交易日历（fundflow 体检新鲜度参考，方向 3 深化）。

用途
====
fundflow_health 的「参考交易日」此前用「前一个非周末日」近似，遇 A 股法定长假
（春节/国庆等，参考日可能落在休市日）会误报新鲜度红灯。本模块用交易所官方
休市安排消除该误报：

  - is_trading_day(d)：d 为工作日且不在官方休市区间
  - prev_trading_day(d)：从 d-1 起向前找最近交易日

数据源
======
2026 休市安排来自上海证券交易所「年度休市安排」（2026-11-01 访问核实），
与中证网/上海证券报/中新网发布口径一致。区间为闭区间，官方表述已含调休周末。
2027 休市安排来自《国务院办公厅关于2027年部分节假日安排的通知》
（国办发明电〔2026〕10 号，2026-11-05 发布；gov.cn 2026-12-14 抓取核实）。

其他年份（暂无表）：回退「非周末日」近似——**法定节假日会被当成交易日**。
T-1320 实测：仅内置 2026 表时，2027-01-01（元旦）、2027-02-09（春节期间）、
2027-10-01（国庆）全部被判为交易日，`prev_trading_day(2027-01-04)` 也错回 2027-01-01。
此前该退化**完全无声**。现在：无表年份首次判定打一条 warning，
并可用 ``calendar_status()`` 查询覆盖状态，不让系统在退化模式下悄悄跑。
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

logger = logging.getLogger(__name__)

# 2026 年 A 股休市区间（闭区间，交易所官方口径；含周末，双保险冗余）
HOLIDAYS_2026: tuple[tuple[date, date], ...] = (
    (date(2026, 1, 1), date(2026, 1, 3)),      # 元旦
    (date(2026, 2, 15), date(2026, 2, 23)),    # 春节（含 2/14、2/28 周末调休）
    (date(2026, 4, 4), date(2026, 4, 6)),      # 清明节
    (date(2026, 5, 1), date(2026, 5, 5)),      # 劳动节（含 5/9 周末调休）
    (date(2026, 6, 19), date(2026, 6, 21)),    # 端午节
    (date(2026, 9, 25), date(2026, 9, 27)),    # 中秋节（含 9/20 周末调休）
    (date(2026, 10, 1), date(2026, 10, 7)),    # 国庆节（含 10/10 周末调休）
)

# 2027 年 A 股休市区间（国务院办公厅 国办发明电〔2026〕10 号；闭区间，含调休周末）
HOLIDAYS_2027: tuple[tuple[date, date], ...] = (
    (date(2027, 1, 1), date(2027, 1, 3)),      # 元旦
    (date(2027, 2, 5), date(2027, 2, 13)),     # 春节（9 天，1/31、2/14 调休上班）
    (date(2027, 4, 3), date(2027, 4, 5)),      # 清明节
    (date(2027, 5, 1), date(2027, 5, 5)),      # 劳动节（5 天，5/8 调休上班）
    (date(2027, 6, 9), date(2027, 6, 9)),      # 端午节（1 天）
    (date(2027, 9, 15), date(2027, 9, 15)),    # 中秋节（1 天）
    (date(2027, 10, 1), date(2027, 10, 7)),    # 国庆节（7 天，9/26、10/9 调休上班）
)

# 按年索引；其他年份回退非周末近似
_HOLIDAYS_BY_YEAR: dict[int, tuple[tuple[date, date], ...]] = {
    2026: HOLIDAYS_2026,
    2027: HOLIDAYS_2027,
}

# 已提示过「该年无官方休市表」的年份（降级告警只打一次，避免每次判定刷屏）
_warned_fallback_years: set[int] = set()


def _in_holiday(d: date) -> bool:
    ranges = _HOLIDAYS_BY_YEAR.get(d.year)
    if not ranges:
        return False
    return any(start <= d <= end for start, end in ranges)


def is_trading_day(d: date | None = None) -> bool:
    """d 是否为 A 股交易日：工作日 且 不在官方休市区间。

    该年无官方休市表时退化为「工作日」近似（返回值仍按原逻辑），但会打一次
    warning —— 退化必须可被运维看见，不能静默把春节当交易日。
    """
    d = d or date.today()
    if d.weekday() >= 5:
        return False
    if d.year not in _HOLIDAYS_BY_YEAR:
        if d.year not in _warned_fallback_years:
            _warned_fallback_years.add(d.year)
            logger.warning(
                "[trading_calendar] 缺 %d 年官方休市表，已退化为「工作日」近似："
                "该年法定节假日会被判为交易日（请按交易所/国务院公告补 HOLIDAYS_%d）",
                d.year, d.year,
            )
        return True
    return not _in_holiday(d)


def prev_trading_day(today: date | None = None) -> date:
    """从 today-1 起向前找最近交易日（含休市表修正；无表年份回退非周末）。"""
    d = (today or date.today()) - timedelta(days=1)
    while True:
        if is_trading_day(d):
            return d
        d -= timedelta(days=1)


def calendar_status(today: date | None = None) -> dict:
    """交易日历覆盖状态：运维据此判断系统是否在「降级模式」下跑。

    诚实边界：``covered=False`` 时 ``mode=weekday_fallback``，即该年法定节假日会被
    当成交易日 —— 这不是「功能可用」，必须在面板上如实标注，不许包装成正常。
    """
    d = today or date.today()
    covered_years = sorted(_HOLIDAYS_BY_YEAR)
    has_table = d.year in _HOLIDAYS_BY_YEAR
    next_year = d.year + 1
    return {
        "date": d.isoformat(),
        "year": d.year,
        "covered": has_table,
        "covered_years": covered_years,
        "mode": "official" if has_table else "weekday_fallback",
        "next_year_covered": next_year in _HOLIDAYS_BY_YEAR,
        "note": None if has_table else (
            f"{d.year} 年无内置官方休市表，当前按「工作日」近似判定："
            f"该年法定节假日会被当成交易日。请按交易所/国务院公告补 HOLIDAYS_{d.year}。"
        ),
    }
