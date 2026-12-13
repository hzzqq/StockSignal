"""akshare 1.20.x 接口更名兼容层（单一映射源）。

背景
----
akshare 自 1.20.41 起批量更名接口（官方更名表：
https://akshare.akfamily.xyz/changelog.html#changelog-rename），项目内 20+ 调用点
与测试双桩仍使用旧名。逐处改名会让测试桩、源码级守卫（如「Flask 进程内禁止
直调 stock_zh_index_daily」）大面积漂移，且升级期间需要同时兼容两个版本。

做法
----
``import modules`` 时做一次幂等别名安装：

* 旧名仍存在（akshare < 1.20）：完全 no-op，行为不变；
* 旧名不存在而新名存在（akshare >= 1.20）：把旧名指向新名；
* 两者都不存在：跳过，由调用方既有 try/except 如实降级。

只做名字转发，不改参数语义。唯一的参数名变化是
``stock_individual_fund_flow(stock=..., market=...)`` → 新版
``stock_fund_flow_individual_hist_em(symbol=..., market=...)``，用适配器同时
接受 ``stock=`` 与 ``symbol=``。

移除且无替代的接口
------------------
``macro_usa_ism_pmi`` / ``macro_usa_non_farm`` / ``macro_usa_unemployment_rate``
/ ``macro_usa_ppi`` / ``macro_usa_gdp_monthly`` / ``macro_bank_usa_interest_rate``
均为 akshare 1.20.42 移除且无替代接口，本层不做映射；
``modules.macro_data.fetch_indicator`` 取不到时按既有诚实语义返回 ``None``。
"""
from __future__ import annotations

import logging
import sys
from importlib.abc import Loader, MetaPathFinder

import inspect

logger = logging.getLogger(__name__)

# 旧名 -> 新名（仅收录本项目实际调用；来源 akshare 1.20.41 ~ 1.20.48 官方更名表）
RENAMED: dict[str, str] = {
    # 资金流
    "stock_fund_flow_industry": "stock_fund_flow_industry_ths",
    "stock_fund_flow_concept": "stock_fund_flow_concept_ths",
    "stock_individual_fund_flow": "stock_fund_flow_individual_hist_em",
    "stock_market_fund_flow": "stock_fund_flow_market_em",
    # 指数 / 行情
    "stock_zh_index_daily": "index_zh_daily_sina",
    "index_zh_a_hist": "index_zh_hist_em",
    "index_zh_a_hist_min_em": "index_zh_hist_min_em",
    "stock_zh_a_hist": "stock_zh_a_hist_em",
    "stock_zh_a_daily": "stock_zh_a_hist_sina",
    "stock_zh_a_spot": "stock_zh_a_spot_sina",
    # 行业 / 外汇 / 债券
    "sw_index_third_info": "index_third_info_sw",
    "forex_hist_em": "fx_hist_em",
    "forex_spot_em": "fx_realtime_em",
    "bond_zh_us_rate": "bond_zh_us_yield_em",
    "currency_boc_sina": "fx_boc_rate_sina",
    "index_us_stock_sina": "index_us_daily_sina",
    "stock_hk_index_spot_sina": "index_hk_spot_sina",
    # 宏观 / 融资融券 / 新闻 / 日历
    "macro_china_money_supply": "macro_china_money_supply_em",
    "macro_china_lpr": "interest_rate_lpr_em",
    "macro_china_market_margin_sh": "stock_margin_sse_js",
    "macro_china_market_margin_sz": "stock_margin_szse_js",
    "news_cctv": "alternative_news_cctv",
    "tool_trade_date_hist_sina": "calendar_trade_date_hist_sina",
    # 期货
    "futures_foreign_commodity_realtime": "futures_foreign_realtime_sina",
    "futures_global_spot_em": "futures_global_realtime_em",
}

_installed = False


def _adapt_individual_fund_flow(fn):
    """新版参数名 symbol；旧调用点传 stock=，这里统一转发。"""

    def wrapper(*args, **kwargs):
        if "stock" in kwargs and "symbol" not in kwargs:
            kwargs["symbol"] = kwargs.pop("stock")
        return fn(*args, **kwargs)

    wrapper.__name__ = "stock_individual_fund_flow"
    wrapper.__doc__ = getattr(fn, "__doc__", None)
    return wrapper


def _notice_params_changed(fn) -> bool:
    """判断 ``stock_individual_notice_report`` 是否已是「新版参数」（需要适配）。

    akshare 1.20.44 起该**接口名没变、参数全变了**：
      旧：``security=<代码>, symbol=<公告类型>, begin_date=, end_date=``
      新：``symbol=<代码>, indicator=<公告类型>, start_date=, end_date=``
    用签名探测而不是版本号比较：装的是哪个版本就以它为准，两个版本都能跑。
    """
    try:
        params = set(inspect.signature(fn).parameters)
    except (TypeError, ValueError):
        return False
    return "security" not in params and ("start_date" in params or "indicator" in params)


def _adapt_individual_notice_report(fn):
    """把旧调用点的 kwargs 翻译成新版参数名（位置参数不涉及改名，原样透传）。

    T-1301 缺陷实证：不改的话每次调用都抛
    ``stock_individual_notice_report() got an unexpected keyword argument 'security'``，
    而 ``stock_risk.scan_stock`` 逐股都要调一次公告 → 六维排雷的「公告红旗」维度
    对全市场恒为 unknown，且每只股票白白浪费两次失败请求（缓存层 + 直连重试）。
    """

    def wrapper(*args, **kwargs):
        if "security" in kwargs:
            code = kwargs.pop("security")
            kind = kwargs.pop("symbol", None)   # 旧版 symbol 是「公告类型」
            kwargs["symbol"] = code
            if kind is not None:
                kwargs.setdefault("indicator", kind)
        if "begin_date" in kwargs and "start_date" not in kwargs:
            kwargs["start_date"] = kwargs.pop("begin_date")
        return fn(*args, **kwargs)

    wrapper.__name__ = "stock_individual_notice_report"
    wrapper.__doc__ = getattr(fn, "__doc__", None)
    wrapper._ak_compat_wrapped = True
    return wrapper


# 需要「原地换实现」的适配器：(适配器, 是否需要安装的判定)。与 RENAMED 不同，
# 这些接口**名字没变**，所以不走「旧名缺失才桥接」的逻辑，而是显式覆盖。
_INPLACE_ADAPTERS = {
    "stock_individual_notice_report": (
        _adapt_individual_notice_report, _notice_params_changed),
}


_SPECIAL_ADAPTERS = {
    "stock_individual_fund_flow": _adapt_individual_fund_flow,
}


def install(ak=None) -> list[str]:
    """安装兼容别名（幂等）。返回本次实际安装的旧名列表。

    ``ak`` 仅供测试注入；默认导入真实 akshare，缺包时静默跳过（项目大量
    功能不依赖 akshare，不能在 import modules 阶段炸掉）。
    """
    global _installed
    if _installed:
        return []
    if ak is None:
        try:
            import akshare as ak
        except ImportError:
            return []
    installed: list[str] = []
    for old, new in RENAMED.items():
        if hasattr(ak, old):
            continue
        target = getattr(ak, new, None)
        if target is None:
            continue
        adapter = _SPECIAL_ADAPTERS.get(old)
        setattr(ak, old, adapter(target) if adapter else target)
        installed.append(old)
    # 名字没变、只是参数改名的接口：按签名探测后原地换实现
    for name, (adapter, needs) in _INPLACE_ADAPTERS.items():
        fn = getattr(ak, name, None)
        if fn is None or getattr(fn, "_ak_compat_wrapped", False):
            continue
        try:
            if not needs(fn):
                continue
        except Exception:  # noqa: BLE001 - 探测失败就不适配，保持原行为
            continue
        setattr(ak, name, adapter(fn))
        installed.append(name)
    _installed = True
    if installed:
        logger.info("[ak_compat] akshare 旧接口名已桥接到新版: %s", ", ".join(installed))
    return installed


class _AkshareCompatLoader(Loader):
    """包装真实 loader：akshare 执行完 __init__ 后立即安装旧名别名。"""

    def __init__(self, wrapped):
        self._wrapped = wrapped

    def create_module(self, spec):
        create = getattr(self._wrapped, "create_module", None)
        return create(spec) if create else None

    def exec_module(self, module):
        self._wrapped.exec_module(module)
        install(module)


class _AkshareCompatFinder(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname != "akshare":
            return None
        # 直接用 PathFinder，不遍历 sys.meta_path：后者在部分环境里会回调
        # 到本 finder 造成 find_spec 无限递归（本地 coverage gate 实测）。
        from importlib.machinery import PathFinder

        spec = PathFinder.find_spec(fullname, path)
        if spec is None:
            return None
        if spec.loader is not None and not isinstance(spec.loader, _AkshareCompatLoader):
            spec.loader = _AkshareCompatLoader(spec.loader)
        return spec


def register() -> None:
    """注册 akshare 导入后置钩子（不主动 import akshare）。

    必须避免在 ``import modules`` 时就 import akshare：akshare 会把 pandas/numpy
    拉起来，而 ``pytest-cov --cov=modules.xxx`` 为解析源包会先 import ``modules``，
    随后测试再 import numpy 会触发 CPython 的
    ``ImportError: cannot load module more than once per process``
    （2026-12-05 CI coverage gate 实证）。钩子只在真正有人 import akshare 时生效。
    """
    if not any(isinstance(f, _AkshareCompatFinder) for f in sys.meta_path):
        sys.meta_path.insert(0, _AkshareCompatFinder())
    ak = sys.modules.get("akshare")
    if ak is not None:
        install(ak)
