"""akshare 1.20 接口更名兼容层守卫（T-409）。

覆盖三条：
  ① 兼容层安装后，项目实际使用的旧接口名全部可解析（>=1.20 走别名，<1.20 原生）；
  ② 映射目标在 >=1.20 必须真实存在（防止上游再次改名后静默跳过）；
  ③ 参数名变化适配器（stock= -> symbol=）与幂等性。
"""
from __future__ import annotations

import akshare as ak
import pytest

from modules import ak_compat


def _version_at_least(major: int, minor: int) -> bool:
    try:
        parts = [int(x) for x in ak.__version__.split(".")[:2]]
    except (AttributeError, ValueError):
        return True  # 版本号不可解析时按新版断言，宁可红也不静默跳过
    return tuple(parts) >= (major, minor)


def test_old_names_resolve_after_install():
    """旧名必须全部可解析。"""
    assert ak_compat.install() == []  # modules 导入时已安装，二次调用幂等
    missing = [old for old in ak_compat.RENAMED if not hasattr(ak, old)]
    assert not missing, f"旧接口名未桥接（akshare {ak.__version__}）: {missing}"


def test_renamed_targets_exist_on_new_akshare():
    """akshare >= 1.20 时，每个映射目标都必须真实存在（上游再改名则红灯）。"""
    if not _version_at_least(1, 20):
        pytest.skip("akshare < 1.20：旧名原生存在，兼容层 no-op")
    missing = [new for new in ak_compat.RENAMED.values() if not hasattr(ak, new)]
    assert not missing, f"映射目标在新版 akshare 中不存在（需更新 RENAMED）: {missing}"


def test_stock_individual_fund_flow_adapter_accepts_stock_kwarg():
    """新版参数名 symbol；旧调用点传 stock= 必须仍能工作。"""
    calls: dict[str, object] = {}

    def fake(symbol=None, market=None):
        calls["symbol"] = symbol
        calls["market"] = market
        return "ok"

    wrapped = ak_compat._adapt_individual_fund_flow(fake)
    assert wrapped(stock="600519", market="sh") == "ok"
    assert calls == {"symbol": "600519", "market": "sh"}


def test_notice_report_adapter_translates_renamed_kwargs():
    """T-1301：stock_individual_notice_report 参数改名（security/symbol/begin_date）。

    实证：不改的话每次调用都抛 ``unexpected keyword argument 'security'``，
    stock_risk 逐股排雷的「公告红旗 / 诉讼处罚」两维对全市场恒为 unknown。
    """

    def fake(symbol=None, indicator=None, start_date=None, end_date=None):
        return {"symbol": symbol, "indicator": indicator,
                "start_date": start_date, "end_date": end_date}

    wrapped = ak_compat._adapt_individual_notice_report(fake)
    got = wrapped(security="600519", symbol="全部",
                  begin_date="2025-12-01", end_date="2026-12-13")
    assert got == {"symbol": "600519", "indicator": "全部",
                   "start_date": "2025-12-01", "end_date": "2026-12-13"}


def test_notice_adapter_only_when_params_changed():
    """旧版 akshare（参数还是 security）不得被适配器改写，避免反向不兼容。"""

    def old_style(security=None, symbol=None, begin_date=None, end_date=None):
        return "old"

    def new_style(symbol=None, indicator=None, start_date=None, end_date=None):
        return "new"

    assert ak_compat._notice_params_changed(old_style) is False
    assert ak_compat._notice_params_changed(new_style) is True


def test_removed_without_replacement_is_not_faked():
    """1.20.42 移除且无替代的美国宏观接口不得伪造映射（诚实降级返回 None）。"""
    removed = {
        "macro_usa_ism_pmi",
        "macro_usa_non_farm",
        "macro_usa_unemployment_rate",
        "macro_usa_ppi",
        "macro_usa_gdp_monthly",
        "macro_bank_usa_interest_rate",
    }
    assert removed.isdisjoint(ak_compat.RENAMED)
