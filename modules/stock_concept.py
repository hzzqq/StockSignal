"""个股所属概念 / 行业兜底（从 v1 pages/10_行情看板.py::_get_stock_concept 迁移）。

v1 语义：优先取 fetcher.get_stock_concept(code)，取不到时用 akshare
``stock_individual_info_em(symbol=code)`` 的「行业」行兜底，作为龙虎榜
「所属概念」列展示。本模块收敛为纯函数，无 Streamlit / 页面层依赖，
供后端 ``GET /api/v2/read/stock-profile`` 的 concept 字段复用。

诚实红线：取数失败、字段缺失、空值一律返回 None（或对应键为 None），
绝不补 0 / 编造概念 / 填充「—」占位字符串。
"""
import logging

logger = logging.getLogger(__name__)

_INFO_ITEM_INDUSTRY = "行业"
_INFO_ITEM_CONCEPT = "概念"


def _clean_text(value) -> str | None:
    """把原始单元格转成非空字符串；None / NaN / 空白一律返回 None。"""
    if value is None:
        return None
    try:
        if value != value:  # float('nan') / pandas.NA 自比较为假（不依赖 pandas）
            return None
    except Exception:  # ui_audit_exempt: 不可比较值按缺失处理，不伪造
        pass
    text = str(value).strip()
    if not text or text.lower() in ("nan", "none"):
        return None
    return text


def _extract_info_value(info, item: str) -> str | None:
    """从 akshare 个股信息 DataFrame（或注入的 dict）读指定 item 的 value。"""
    if info is None:
        return None
    if isinstance(info, dict):
        return _clean_text(info.get(item))
    if getattr(info, "empty", False):
        return None
    columns = getattr(info, "columns", None)
    if columns is None or "item" not in columns or "value" not in columns:
        return None
    try:
        rec = info[info["item"] == item]
        if getattr(rec, "empty", True):
            return None
        return _clean_text(rec["value"].iloc[0])
    except Exception:  # ui_audit_exempt: 畸形 DataFrame 按字段缺失诚实降级  # noqa: BLE001
        return None


def _normalize_concept(res) -> str | None:
    """v1 口径：序列用「、」拼接，单值转字符串；空值 -> None。"""
    if isinstance(res, (list, tuple, set)):
        parts = [p for p in (_clean_text(x) for x in res) if p]
        return "、".join(parts) if parts else None
    return _clean_text(res)


def get_stock_concept(code: str, fetcher=None) -> dict | None:
    """取个股行业与所属概念（v1 _get_stock_concept 的后端纯函数版）。

    :param code: 6 位股票代码（允许 str / int，转成字符串使用）。
    :param fetcher: 注入源，便于离线测试，可为
        - 带 ``get_stock_concept(code)`` 方法的对象（v1 首选概念源）；
        - 可调用对象 ``fetcher(symbol=code)``，返回 ak.stock_individual_info_em
          形态的 DataFrame 或 ``{"行业": ..., "概念": ...}`` dict；
        - 带 ``stock_individual_info_em(symbol=code)`` 的模块/对象（如 akshare）；
        - None：默认懒加载 ``akshare.stock_individual_info_em``。
    :return: ``{"industry": str | None, "concept": str | None}``；
        行业与概念均取不到时返回 None，禁止补 0 或占位符。
        concept 优先级：get_stock_concept > 信息表「概念」> 信息表「行业」（v1 兜底）。
    """
    code_text = _clean_text(code)
    if not code_text:
        return None

    concept = None
    info_fetcher = None

    if fetcher is not None:
        getter = getattr(fetcher, "get_stock_concept", None)
        if callable(getter):
            try:
                concept = _normalize_concept(getter(code_text))
            except Exception as e:  # noqa: BLE001 - 首选源失败后走信息表兜底
                logger.info("get_stock_concept 失败 code=%s: %s", code_text, e)
        if callable(fetcher):
            info_fetcher = fetcher
        elif callable(getattr(fetcher, "stock_individual_info_em", None)):
            info_fetcher = fetcher.stock_individual_info_em

    info = None
    if info_fetcher is not None:
        try:
            info = info_fetcher(symbol=code_text)
        except Exception as e:  # noqa: BLE001 - 注入源失败按取数失败诚实降级
            logger.info("stock_individual_info_em 失败 code=%s: %s", code_text, e)
    elif fetcher is None:
        try:
            import akshare as ak  # 懒加载：模块导入不触网、不强依赖 akshare

            info = ak.stock_individual_info_em(symbol=code_text)
        except Exception as e:  # noqa: BLE001 - 网络/接口失败返回 None
            logger.info("akshare stock_individual_info_em 失败 code=%s: %s", code_text, e)

    industry = _extract_info_value(info, _INFO_ITEM_INDUSTRY)
    if concept is None:
        concept = _extract_info_value(info, _INFO_ITEM_CONCEPT)
    if concept is None:
        concept = industry  # v1 兜底语义：行业即「所属概念」列展示值

    if industry is None and concept is None:
        return None
    return {"industry": industry, "concept": concept}
