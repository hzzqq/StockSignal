"""modules/report_periods.py —— A 股定期报告期的单源推导（T-1321）。

为什么需要它：报告期此前是**写死的字符串**——
  - ``backend/api/earnings_routes.py`` 的白名单停在 ``20260630``，2026 三季报
    （20260930，10/31 已过披露截止）根本查不了，2027 年报更会整批失效；
  - ``modules/fundflow_health.py`` 的默认期写死 ``20260930`` / ``2026年报``，
    随时间推移只会悄悄查越来越旧的期，体检报告却显示「正常」。
两者都属于「时间炸弹」：不报错，只是越用越旧（与 T-1320 交易日历同族）。

推导规则（A 股定期报告法定披露截止日，保守只取「已过截止日」的期）：
  | 报告期 | 截止日 |
  |---|---|
  | 一季报 0331 | 当年 4/30 |
  | 半年报 0630 | 当年 8/31 |
  | 三季报 0930 | 当年 10/31 |
  | 年报 1231 | 次年 4/30 |

  于是：5/1–8/31 → 本年一季报；9/1–10/31 → 本年中报；
  11/1–12/31 → 本年三季报；1/1–4/30 → 上年三季报（年报尚未全部披露，保守取 Q3）。

诚实边界：这是「全市场法定截止日」推导，个别公司会提前披露；保守取值只会让我们
少看到最新一两期，绝不会拿尚未披露的期去查（那才是真错）。
"""
from __future__ import annotations

import re
from datetime import date

QUARTER_ENDS = ("0331", "0630", "0930", "1231")

_ORDER = list(QUARTER_ENDS)


def latest_disclosed_period(today: date | None = None) -> str:
    """最近一个「法定披露截止日已过」的报告期，格式 YYYYMMDD。"""
    d = today or date.today()
    y = d.year
    md = (d.month, d.day)
    if md >= (11, 1):
        return f"{y}0930"
    if md >= (9, 1):
        return f"{y}0630"
    if md >= (5, 1):
        return f"{y}0331"
    return f"{y - 1}0930"


def latest_annual_report_label(today: date | None = None) -> str:
    """「年报披露日历」的年度标签，形如 ``2026年报``（fundflow 披露日历口径）。

    年报披露窗口是次年 1–4 月，所以 1–4 月对应上一年度的年报；5 月起进入本年度
    的预约披露期。这个标签只是取数参数（不是事实陈述），接口取不到会如实返回空。
    """
    d = today or date.today()
    return f"{d.year if d.month >= 5 else d.year - 1}年报"


def _prev_period(p: str) -> str:
    """上一个报告期（0331 的上一期是上一年年报 1231）。"""
    y, half = int(p[:4]), p[4:]
    i = _ORDER.index(half)
    return f"{y - 1}1231" if i == 0 else f"{y}{_ORDER[i - 1]}"


def recent_report_periods(n: int = 5, today: date | None = None) -> list[str]:
    """最近 n 个报告期（新 → 旧），供下拉/白名单使用。"""
    if n <= 0:
        return []
    cur = latest_disclosed_period(today)
    out = []
    for _ in range(n):
        out.append(cur)
        cur = _prev_period(cur)
    return out


def is_valid_report_period(period, today: date | None = None) -> bool:
    """是否为合法报告期：8 位数字 + 季末（0331/0630/0930/1231）+ 不晚于今天。

    刻意不用「枚举白名单」：枚举每年都要人改，漏改就是功能失效。这里只校验形状与
    时间边界，任何历史季末都放行（历史财报仍然可查）。
    """
    s = str(period or "").strip()
    if not re.fullmatch(r"\d{8}", s):
        return False
    if s[4:] not in QUARTER_ENDS:
        return False
    d = today or date.today()
    return s <= d.strftime("%Y%m%d")


def period_label(period: str) -> str:
    """报告期 → 中文标签（如 20260930 → 2026 三季报）。"""
    s = str(period or "").strip()
    if not re.fullmatch(r"\d{8}", s):
        return s
    name = {"0331": "一季报", "0630": "中报", "0930": "三季报", "1231": "年报"}.get(s[4:], s[4:])
    return f"{s[:4]} {name}"
