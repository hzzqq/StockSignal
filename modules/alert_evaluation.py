"""个股预警触发判定（E1 抽取，能力自 pages/47_价格预警.py 迁入 modules）。

四类预警（price / pattern / volume / announcement）的触发评估逻辑原本
内联在 v1 Streamlit 页面（页面访问时前端执行），删页即物理丢失。
本模块把它收进 modules，供后端 ``POST /api/price-alerts/evaluate``
消费——v1 页面退役后触发能力不丢失。

依赖红线：本模块**禁 import** ``streamlit`` / ``modules.session`` /
``modules.page_utils``（均为带 streamlit 的③类模块，D2 批次才解耦）。
数据获取全部走注入的 fetcher（``modules.fetcher.StockFetcher``，
后端进程内经 ``backend/api/market_routes.get_fetcher()`` 单例取得）；
akshare 仅公告类在函数内延迟使用。

语义（诚实优先）：
- 评估结果三态：``(triggered, detail)``，``triggered ∈ {True, False, None}``。
  None = 待验证（行情不可用 / 未配置参数 / 数据不足），**绝不谎报 False**。
- 结果按 ``(类别, code, 参数)`` 做进程级 2 分钟 TTL 缓存（跨调用复用，
  降低重复网络请求；语义与页面版一致）。
- 并行评估走共享有界池 ``modules.fetch_parallel.fetch_many``，
  整批硬边界 timeout=15s，超时项如实返回「评估超时或失败」。
"""
from __future__ import annotations

import json
import logging
import time as _time
from datetime import datetime, timedelta
from threading import Lock as _Lock

from modules.cleaner import DataCleaner
from modules.fetch_parallel import fetch_many
from modules.format_helpers import safe_float, to_float
from modules.technical import full_analysis

logger = logging.getLogger(__name__)

PATTERN_OPTIONS = [
    '均线金叉', '均线死叉', 'MACD金叉', 'MACD死叉', 'KDJ金叉', 'KDJ死叉',
    '底背离', '顶背离', '放量突破', '缩量回调', '一阳穿多线', '十字星',
    '红三兵', '乌云盖顶', '锤头线', '倒锤头',
]

# ── 进程级 TTL 缓存（语义与页面版 pages/47:119-121 一致）──
_EVAL_TTL = 120.0
_eval_cache = {}
_eval_cache_lock = _Lock()


def validate_alert_condition(kind, value, value2=None):
    """纯函数：校验预警条件输入，返回 (ok, error)。

    支持类型（与页面实际数值输入对应）：
      - 'threshold'：数值阈值，必须可解析为数字且 > 0
        （对应价格预警目标价 / 成交量异动量比阈值）。
      - 'percent'：百分比，必须可解析为数字且落在 0~100 之间。
      - 'cross'：需要 value 与 value2 两个数值，任一缺失或非数字即拒绝。
    统一使用 safe_float 做安全解析，避免非数字输入导致崩溃。
    """

    def _num(x):
        if x is None:
            return None
        s = str(x).strip()
        if s == '':
            return None
        return safe_float(s, default=None)
    if kind == 'threshold':
        v = _num(value)
        if v is None:
            return (False, '阈值必须为大于 0 的数字')
        if v <= 0:
            return (False, '阈值必须大于 0')
        return (True, None)
    elif kind == 'percent':
        v = _num(value)
        if v is None:
            return (False, '百分比必须为数字')
        if v < 0 or v > 100:
            return (False, '百分比须落在 0~100 之间')
        return (True, None)
    elif kind == 'cross':
        if value2 is None:
            return (False, '需要第二个数值')
        a = _num(value)
        b = _num(value2)
        if a is None or b is None:
            return (False, '两个数值都必须为有效数字')
        return (True, None)
    return (False, f'不支持的预警类型：{kind}')


def _norm(s):
    return ''.join(str(s).lower().split())


def current_price(code: str, fetcher=None):
    """现价（新浪 / 东方财富实时行情）。不可用返回 None（待验证语义）。"""
    if fetcher is None:
        return None
    try:
        q = fetcher.get_realtime_quote(code, as_index=False)  # T-1306 个股价，勿取指数
    except Exception as e:  # noqa: BLE001
        logger.warning("[alert_evaluation] %s 实时行情获取失败: %s", code, e)
        return None
    if isinstance(q, dict):
        v = to_float(q.get('current'))
        if v is not None:
            return v
    return None


def _daily_df(code: str, days: int, fetcher=None):
    """取近 N 天日线并清洗。返回 DataFrame 或 None。"""
    import pandas as pd
    if fetcher is None:
        return None
    try:
        end = datetime.now().strftime('%Y-%m-%d')
        start = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
        recs = fetcher.get_daily(code, start=start, end=end)
    except Exception as e:  # noqa: BLE001
        logger.warning("[alert_evaluation] %s 日线获取失败: %s", code, e)
        return None
    df = pd.DataFrame(recs) if recs else None
    return DataCleaner.full_pipeline(df)


def evaluate_pattern(code, pattern_name, fetcher=None):
    """扫描个股日线，判断是否出现指定形态。返回 (triggered, detail)。

    结果按 (code, pattern_name) 记忆体缓存 2 分钟（跨调用复用），
    降低重复网络请求。数据不足 → (False, '日线数据不足')。
    """
    import pandas as pd  # noqa: F401 — 保持与页面版一致的惰性导入位
    _key = ('pat', code, pattern_name)
    _now = _time.time()
    with _eval_cache_lock:
        _hit = _eval_cache.get(_key)
    if _hit and _now - _hit[0] < _EVAL_TTL:
        return _hit[1]
    _trig, _detail = (False, '日线数据不足')
    try:
        df = _daily_df(code, 365, fetcher)
        if df is None or df.empty or len(df) < 20:
            _trig, _detail = (False, '日线数据不足')
        else:
            pats = full_analysis(df).get('patterns', []) or []
            names = [_norm(p.get('name', '')) for p in pats]
            chosen = _norm(pattern_name)
            hit = [n for n in names if chosen in n or n in chosen]
            if hit:
                _trig, _detail = (True, f'检测到：{hit[0]}')
            else:
                _trig, _detail = (False, '未出现该形态')
    except Exception as e:  # noqa: BLE001
        _trig, _detail = (False, f'扫描失败：{e}')
    _res = (_trig, _detail)
    with _eval_cache_lock:
        _eval_cache[_key] = (_now, _res)
    return _res


def evaluate_volume(code, threshold, fetcher=None):
    """当日量比（当日成交量 / 近5日均量）≥ 阈值触发。返回 (triggered, detail)。

    结果按 (code, threshold) 记忆体缓存 2 分钟，避免重复计算。
    """
    _key = ('vol', code, threshold)
    _now = _time.time()
    with _eval_cache_lock:
        _hit = _eval_cache.get(_key)
    if _hit and _now - _hit[0] < _EVAL_TTL:
        return _hit[1]
    _trig, _detail = (False, '成交量数据不足')
    try:
        import pandas as pd
        df = _daily_df(code, 30, fetcher)
        if df is None or df.empty or 'volume' not in df.columns or (len(df) < 6):
            _trig, _detail = (False, '成交量数据不足')
        else:
            # 等价于 page_utils.to_numeric_clean（pd.to_numeric coerce + dropna），
            # 内联实现以避免依赖带 streamlit 的 modules.page_utils。
            vols = pd.to_numeric(df['volume'], errors='coerce').dropna()
            if len(vols) < 6:
                _trig, _detail = (False, '成交量数据不足')
            else:
                today = float(vols.iloc[-1])
                prev = vols.iloc[:-1].tail(5)
                ma5 = float(prev.mean()) if len(prev) else float(vols.iloc[-2])
                if ma5 <= 0:
                    _trig, _detail = (False, '基准量为0')
                else:
                    ratio = today / ma5
                    _trig, _detail = (ratio >= threshold, f'量比 {ratio:.2f}×（阈值 {threshold:.2f}×）')
    except Exception as e:  # noqa: BLE001
        _trig, _detail = (False, f'计算失败：{e}')
    _res = (_trig, _detail)
    with _eval_cache_lock:
        _eval_cache[_key] = (_now, _res)
    return _res


def evaluate_announcement(code, keyword):
    """近期新闻/公告含关键词触发。返回 (triggered, detail)。"""
    try:
        import akshare as ak
        df = ak.stock_news_em(symbol=code)
        if df is None or df.empty:
            return (False, '新闻源暂无数据')
        text_cols = [c for c in df.columns if any((k in str(c) for k in ('标题', '内容', '新闻', '摘要')))]  # noqa: UP034
        if not text_cols:
            text_cols = list(df.columns)
        text = ' '.join((str(df[c].iloc[i]) for c in text_cols for i in range(min(len(df), 20))))  # noqa: UP034
        if keyword in text:
            return (True, f'新闻中出现「{keyword}」')
        return (False, f'近 {min(len(df), 20)} 条新闻未出现「{keyword}」')
    except Exception:  # noqa: BLE001
        return (False, '新闻源不可用')


def evaluate_alert(a: dict, fetcher=None):
    """按类型评估单条预警。返回 (triggered_bool_or_None, detail_text)。

    ``a`` 为预警 dict（PriceAlert.to_dict() 或同构），四类派发语义与
    页面版 _eval_alert 逐字一致；params JSON 损坏时按「未配置」/默认值
    处理并 debug 留痕（脏数据可定位，不静默）。
    """
    atype = a.get('alert_type', 'price')
    code = a['stock_code']
    if atype == 'price':
        price = current_price(code, fetcher)
        if price is None:
            return (None, '行情不可用')
        tp = float(a.get('target_price') or 0)
        cond = a.get('condition', 'above')
        triggered = price >= tp if cond == 'above' else price <= tp
        return (triggered, f'现价 {price:.2f} / 目标 {tp:.2f}')
    elif atype == 'pattern':
        pname = ''
        try:
            pname = json.loads(a.get('params') or '{}').get('pattern_name', '')
        except Exception as e:  # noqa: BLE001
            # 历史条件单 params JSON 损坏：按空形态名走「未配置形态」，留痕便于定位脏数据。
            logger.debug("[alert_evaluation] 条件单 %s params 解析失败（pattern）：%s",
                         a.get('id'), e)
        if not pname:
            return (None, '未配置形态')
        return evaluate_pattern(code, pname, fetcher)
    elif atype == 'volume':
        vr = 2.0
        try:
            vr = float(json.loads(a.get('params') or '{}').get('volume_ratio', 2.0))
        except Exception as e:  # noqa: BLE001
            # 历史条件单 params JSON 损坏：量比回退默认 2.0×，留痕便于定位脏数据。
            logger.debug("[alert_evaluation] 条件单 %s params 解析失败（volume），回退 2.0×：%s",
                         a.get('id'), e)
        return evaluate_volume(code, vr, fetcher)
    elif atype == 'announcement':
        kw = ''
        try:
            kw = json.loads(a.get('params') or '{}').get('keyword', '')
        except Exception as e:  # noqa: BLE001
            # 历史条件单 params JSON 损坏：按空关键词走「未配置关键词」，留痕便于定位脏数据。
            logger.debug("[alert_evaluation] 条件单 %s params 解析失败（announcement）：%s",
                         a.get('id'), e)
        if not kw:
            return (None, '未配置关键词')
        return evaluate_announcement(code, kw)
    return (None, '未知类型')


def evaluate_alerts_parallel(alerts, fetcher=None):
    """并行评估多条预警，避免串行网络请求阻塞请求线程。

    走共享有界池（modules.fetch_parallel），整批带硬边界。
    ⚠️ 不可用 ``with ThreadPoolExecutor(...)`` + result(timeout=)：退出 with 时的
    shutdown(wait=True) 会阻塞等慢任务跑完，超时保护被完全抵消——某条公告类
    预警卡住就会拖死请求（历史 bug，页面版注释原文）。
    超时/异常项如实返回 (False, '评估超时或失败')，不谎报其他语义。
    """
    if not alerts:
        return []
    n_workers = min(8, max(1, len(alerts)))
    raw = fetch_many(
        [(i, lambda a=a: evaluate_alert(a, fetcher)) for i, a in enumerate(alerts)],
        max_workers=n_workers, timeout=15)
    return [raw.get(i) if raw.get(i) is not None else (False, '评估超时或失败')
            for i in range(len(alerts))]
