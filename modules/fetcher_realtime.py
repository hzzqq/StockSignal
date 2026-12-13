"""fetcher_realtime — 实时行情方法"""

import io  # noqa: F401, I001
import json  # noqa: F401
import os  # noqa: F401
import re  # noqa: F401
import sqlite3  # noqa: F401
import threading  # noqa: F401
import time  # noqa: F401
import warnings  # noqa: F401
import logging as _logging  # noqa: F401
import urllib.request
import urllib.error
import urllib.parse
import contextlib  # noqa: F401
import socket  # 捕获瞬时网络错误（超时/连接重置/DNS）做重试兜底  # noqa: F401
from datetime import datetime, timedelta  # noqa: F401
import concurrent.futures as _cf  # noqa: F401
import yaml  # load_config 用到；原在抽离块内，抽到 _feed_io 后在此补回  # noqa: F401
import pandas as pd  # 原在抽离块内，StockFetcher 大量使用 DataFrame
import numpy as np  # 原在抽离块内，StockFetcher 用到 np.  # noqa: F401

from modules.time_utils import now_cst_str, now_cst_naive  # noqa: F401
from modules.site_config import INTRADAY_STALE_DAYS  # T-1309 分时陈旧阈值（配置单源）
from modules.fetcher_core import _build_cache_key


# 底层 I/O 层已抽到 modules._feed_io（P2-1 降耦），此处 re-export 保持全站 import 兼容
from modules._feed_io import (  # noqa: F401
    _safe_urlopen,
    logger,
    _AK_OK,
    _BS_OK,
    CONFIG,
    SOURCE_METRICS,
    _record_source_metric,
    _observe_log,
    observe_source,
    observe_cache_fallback,
    observe_cache_hit,
    get_source_metrics,
    _is_market_open,
    _is_midday_break,
    _validate_sector_data,
    _retry_request,
    _symbol_to_secid,
    _index_to_secid,
    _symbol_to_bs,
    _symbol_to_sina,
    _BaoStockFetcher,
    _SinaFetcher,
    _UrllibFetcher,
)

# 市场数据 I/O 叶子模块（#锐评整改：从 StockFetcher 下沉，零循环依赖）
import modules._market_data_io as _mdi  # noqa: F401

# T-247 Tier1.1：纯函数真身迁 modules.fetcher_core，此处 re-export 同一对象
# （调用点零改动；AST 守卫 tests/test_fetcher_core_tier11.py 锁死防本地定义回潮）
from modules.fetcher_core import (  # noqa: F401
    _df_last_date,
    _get_sina_prefix,
    _get_stock_industry_keywords,
    _proc_cache_get,
    _proc_cache_set,
    _resample_kline,
    _resolve_cache_db_path,
    _safe_ident,
    _safe_kline_df,
    _synth_us_index_intraday,
    SAFE_IDENT_RE,
)

# 代理 IP 池（免费，best-effort 抗封禁）：仅当 SS_PROXY_POOL=1 时启用。
# 通过进程级 HTTPS_PROXY/HTTP_PROXY 让 akshare / requests 继承轮换出口 IP。
# 初始化失败绝不影响主流程（akshare 仍可直连）。baostock 是账号级限流，不受本池影响。
try:
    from modules.proxy_pool import get_proxy_pool as _get_proxy_pool
    _pp = _get_proxy_pool()
    if _pp.enabled:
        _pp.apply_to_env()
except Exception as _pp_err:  # noqa: BLE001
    logger.warning("代理 IP 池初始化失败（已忽略，回退直连）: %s", _pp_err)


# Tier1.1 安全拆分 pilot：纯函数 _safe_json_loads 迁入 modules.fetcher_core，
# 此处 re-export 保持行为零变化（fetcher.py 内部 509/519/547/1174 行调用不受影响）。
from modules.fetcher_core import _safe_json_loads  # noqa: F401, I001



# R75 锁：flag 必须延迟读 modules.fetcher 模块对象（与 _feed_io._is_bs_available 同模式），
# 禁止 from _feed_io import _AK_OK（值拷贝会让 monkeypatch fetcher._AK_OK 失效）。
import modules.fetcher as _fetcher_mod  # noqa: F401


def _index_sina_prefix(code: str) -> str:
    """指数代码 -> 新浪 symbol 前缀（399 开头 -> sz，其余 -> sh）。

    2026-11-21 缺陷修复：旧映射「6 开头 -> sh，其余 -> sz」是**个股**口径，
    用在指数上会把上证指数 000001 错映成 sz000001（平安银行，个股价格十元级），
    登录页/v1 widgets 的「上证分时」实际全是平安银行的分时。
    指数语义：深市指数以 399 开头（399001/399006/399009...），
    沪市/中证指数以 000 开头（000001 上证、000300 沪深300、000905 中证500...），
    无「sz000xxx」的常见 A 股指数，故 000 开头归 sh。
    """
    c = str(code or "").strip()
    return "sz" if c.startswith("399") else "sh"


class RealtimeMixin:
    """Realtime 领域方法 mixin（机械搬移自 fetcher.py，签名/降级语义不变）。"""

    def get_realtime_quote(self, ticker, as_index=None):
        """
        获取 A 股/指数实时五档行情。
        数据源：新浪财经（需要 Referer）。指数代码同样支持。
        返回字典，包含：
          - name: 股票名称
          - open, prev_close, current, high, low
          - volume, amount
          - bid: [{price, volume}, ...] 买一到买五
          - ask: [{price, volume}, ...] 卖一到卖五
          - datetime: 行情时间
        获取失败返回 None。

        :param as_index: 标的类型（T-1306 缺陷修复）。
            - None（历史行为）：走 ``_get_sina_prefix``，指数映射优先——
              于是 ``000001`` 被解析成 **sh000001（上证指数）**；
            - False：强制按个股解析（``000001`` → sz000001 平安银行）。
              个股上下文（行情卡/持仓/条件单/预警/研究页）必须显式传 False，
              否则会拿到指数点位冒充股价（实测 000001 的 high/low/amount 全是上证指数）；
            - True：强制按指数解析。
            个股与指数两条缓存分开（个股键加 ``_stock`` 后缀），同代码互不串值。
        """
        if not ticker:
            return None
        ticker = str(ticker).strip().zfill(6)

        # 新浪代码前缀：as_index=False 强制个股（不做指数特判）；None/True 走历史规则
        if as_index is False:
            prefix = _get_sina_prefix(ticker, {})  # 空映射 = 000001 -> sz 平安银行
        else:
            prefix = self._get_sina_prefix(ticker)

        # 短缓存：交易时间 30 秒，非交易时间 5 分钟
        cache_key = _build_cache_key("rt_quote", ticker=ticker)
        if as_index is False:
            cache_key += "_stock"
        conn = self._get_conn()
        try:
            max_age_seconds = 30 if _is_market_open() else 300
            cached = self._read_cache(
                conn, "rt_quote_cache", cache_key,
                max_age_seconds=max_age_seconds, as_dataframe=False
            )
            if cached is not None:
                return cached

            # 构造新浪代码
            sina_code = f"{prefix}{ticker}"

            url = f"https://hq.sinajs.cn/list={sina_code}"
            req = urllib.request.Request(
                url,
                headers={
                    "Referer": "https://finance.sina.com.cn",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                },
            )
            with _safe_urlopen(req, timeout=10) as resp:
                text = resp.read().decode("gbk", errors="replace")

            # 解析：var hq_str_sh601088="...";
            start = text.find('"')
            end = text.find('"', start + 1)
            if start == -1 or end == -1:
                return None
            data = text[start + 1:end].split(",")
            if len(data) < 32:
                return None

            def _parse_float(val, default=0.0):
                try:
                    return float(val) if val else default
                except Exception as e:
                    logger.warning(f"[fetcher] 处理异常: {e}")
                    return default

            def _parse_int(val, default=0):
                try:
                    return int(float(val)) if val else default
                except Exception as e:
                    logger.warning(f"[fetcher] 处理异常: {e}")
                    return default

            quote = {
                "ticker": ticker,
                "name": data[0],
                "open": _parse_float(data[1]),
                "prev_close": _parse_float(data[2]),
                "current": _parse_float(data[3]),
                "high": _parse_float(data[4]),
                "low": _parse_float(data[5]),
                "volume": _parse_int(data[8]),
                "amount": _parse_float(data[9]),
                "bid": [
                    {"price": _parse_float(data[11]), "volume": _parse_int(data[10])},
                    {"price": _parse_float(data[13]), "volume": _parse_int(data[12])},
                    {"price": _parse_float(data[15]), "volume": _parse_int(data[14])},
                    {"price": _parse_float(data[17]), "volume": _parse_int(data[16])},
                    {"price": _parse_float(data[19]), "volume": _parse_int(data[18])},
                ],
                "ask": [
                    {"price": _parse_float(data[21]), "volume": _parse_int(data[20])},
                    {"price": _parse_float(data[23]), "volume": _parse_int(data[22])},
                    {"price": _parse_float(data[25]), "volume": _parse_int(data[24])},
                    {"price": _parse_float(data[27]), "volume": _parse_int(data[26])},
                    {"price": _parse_float(data[29]), "volume": _parse_int(data[28])},
                ],
                "datetime": f"{data[30]} {data[31]}",
            }

            # T-1308 实测（830799 艾融软件）：新浪对北交所只回名称、价格字段全 0。
            # 0 元不是有效报价（与停牌同形）。T-1309 起先试腾讯单票快照兜底，
            # 再不行才按「该源无行情」返回 None——绝不把 0 写进缓存或当成价格展示。
            if quote["current"] == 0 and quote["prev_close"] == 0:
                fallback = self._qq_quote(ticker)
                if fallback is not None:
                    self._write_cache(conn, "rt_quote_cache", cache_key, fallback)
                    return fallback
                logger.info(
                    f"[StockFetcher] {ticker}({quote['name']}) 无有效报价：新浪价格字段全 0，按不可用处理"
                )
                return None

            self._write_cache(conn, "rt_quote_cache", cache_key, quote)
            return quote
        except Exception as e:
            logger.info(f"[StockFetcher] 获取实时行情失败 ({ticker}): {e}")
            # T-1309：先试腾讯单票快照（同一时刻的新数据，比本地过期缓存新鲜）
            fallback = self._qq_quote(ticker)
            if fallback is not None:
                try:
                    self._write_cache(conn, "rt_quote_cache", cache_key, fallback)
                except Exception as e2:  # noqa: BLE001 - 写缓存失败不影响本次返回
                    logger.debug(f"[fetcher] 兜底结果写缓存失败: {e2}")
                return fallback
            # 数据源不可用 → 回退到「过期缓存」兜底（与 daily/index/sector 同策略）。
            # 避免 akshare/新浪全路挂时实时行情直接变 None，页面行情卡白。
            try:
                stale = self._read_stale_cache(conn, "rt_quote_cache", cache_key, as_dataframe=False)
                if stale is not None:
                    logger.info(f"[StockFetcher] 实时行情回退过期缓存 ({ticker})")
                    return stale
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[fetcher] 处理异常: {e}")
            return None
        finally:
            conn.close()

    def _qq_quote(self, ticker):
        """腾讯 qt.gtimg.cn 单票快照 → 与 ``get_realtime_quote`` 同形 dict | None。

        T-1309：新浪实时源的两个已知空洞——北交所只回名称+0 价、被限流时直接断连。
        腾讯对北交所仍返回真实价（实测 830799 = 34.28），故作为兜底源。
        返回 None 表示「腾讯也拿不到有效价」，绝不补 0、不臆造档位。
        """
        try:
            import requests

            from modules.spot_rank import _qq_headers, _qq_prefix

            resp = requests.get(
                "https://qt.gtimg.cn/q=" + _qq_prefix(ticker),
                headers=_qq_headers(), timeout=6,
            )
            resp.raise_for_status()
            text = resp.content.decode("gbk", errors="replace")
            if '="' not in text:
                return None
            body = text.split('="', 1)[1].rstrip('";').rstrip('"')
            f = body.split("~")
            if len(f) < 50 or not f[3]:
                return None

            def num(v):
                try:
                    val = float(v)
                except (TypeError, ValueError):
                    # ui_audit_exempt: 腾讯字段为空/非数值时按缺失处理，绝不编造数值
                    return None
                return None if (np.isnan(val) or np.isinf(val)) else val

            cur = num(f[3])
            if cur is None or cur == 0:  # 0 元不是有效报价
                return None

            def _pair(i, base):
                """买卖档位：腾讯为「价,量(手)」交替，量换算成股与新浪对齐。"""
                out = []
                for k in range(i):
                    px = num(f[base + 2 * k])
                    vol = num(f[base + 2 * k + 1])
                    if px is None or vol is None:
                        continue
                    out.append({"price": px, "volume": int(vol * 100)})
                return out

            raw_dt = f[30] if len(f) > 30 else ""
            dt = (
                f"{raw_dt[0:4]}-{raw_dt[4:6]}-{raw_dt[6:8]} "
                f"{raw_dt[8:10]}:{raw_dt[10:12]}:{raw_dt[12:14]}"
                if isinstance(raw_dt, str) and len(raw_dt) >= 14 and raw_dt[:14].isdigit()
                else None
            )
            amount_wan = num(f[37]) if len(f) > 37 else None
            # 实测腾讯对北交所只给现价/昨收，最高/最低/成交额/量为 0——
            # 0 元不是真实极值，按缺失（None）输出，前端显示「—」而不是 0。
            high = num(f[33]) if len(f) > 33 else None
            low = num(f[34]) if len(f) > 34 else None
            vol_shou = num(f[36]) if len(f) > 36 else None
            return {
                "ticker": ticker,
                "name": f[1] or None,
                "open": num(f[5]),
                "prev_close": num(f[4]),
                "current": cur,
                "high": high if high not in (None, 0) else None,
                "low": low if low not in (None, 0) else None,
                "volume": int(vol_shou * 100) if vol_shou not in (None, 0) else None,
                "amount": round(amount_wan * 10000, 2) if amount_wan not in (None, 0) else None,
                "bid": _pair(5, 9),
                "ask": _pair(5, 19),
                "datetime": dt,
                "source": "qq",
            }
        except Exception as e:  # noqa: BLE001 - 兜底源失败即「没有更多源」，不抛给调用方
            logger.info(f"[StockFetcher] 腾讯兜底行情不可用 ({ticker}): {e}")
            return None

    def get_global_index_quote(self, info):
        """获取海外指数行情，返回绘图所需的统一字段字典；全部失败返回 None。

        info 约定字段：
          - name:       显示名称（如 "道琼斯"）
          - sina_rt:    新浪实时代码（美股用，如 "gb_$dji"），可选
          - sina_hist:  新浪日线历史符号（富时/韩国用，如 "英国富时100指数"），可选

        返回 dict：name, current, change, change_pct, open, high, low,
                   prev_close, spark_x, spark_y

        数据源策略：
          - 美股 -> 新浪实时快照（hq.sinajs.cn）取最新点位/涨跌；走势 sparkline
                    用实时 OHLC 合成（美股日线不在本地可用）。
          - 富时100 / 韩国KOSPI -> 新浪日线历史（ak.index_global_hist_sina）：
                    最新收盘为当前点位、前收盘为昨收，sparkline 取近 30 日收盘。
        任意来源失败都优雅降级，最坏返回 None（由调用方显示 "暂无数据"）。
        """
        name = info.get("name", "")
        current = change = change_pct = open_ = high = low = prev_close = None
        spark_x = spark_y = None

        # 1) 美股：新浪实时快照
        rt = None
        sina_rt = info.get("sina_rt")
        if sina_rt:
            rt = self._get_sina_global_rt(sina_rt)
            if rt:
                current = rt.get("current")
                open_ = rt.get("open")
                high = rt.get("high")
                low = rt.get("low")
                prev_close = rt.get("prev_close")
                change = rt.get("change")
                change_pct = rt.get("change_pct")

        # 2) 富时/韩国：新浪日线历史
        sym = info.get("sina_hist")
        hist = None
        if sym:
            hist = self._get_sina_global_hist(sym)
        if hist is not None and not hist.empty:
            closes = [float(x) for x in hist["close"].tolist()]
            spark_y = closes[-30:]
            spark_x = list(range(len(spark_y)))
            if current is None and closes:
                current = closes[-1]
            if prev_close is None and len(closes) >= 2:
                prev_close = closes[-2]
            last = hist.iloc[-1]
            try:
                if open_ is None:
                    open_ = float(last.get("open", current) or current)
                if high is None:
                    high = float(last.get("high", current) or current)
                if low is None:
                    low = float(last.get("low", current) or current)
            except Exception as e:
                logger.warning(f"[fetcher] 处理异常: {e}")

        # 美股无日线历史 -> 用实时 OHLC 合成 4 点 sparkline（与 A 股无分钟线兜底一致）
        if spark_y is None and None not in (open_, high, low, current):
            spark_x = [0, 1, 2, 3]
            spark_y = [open_, high, low, current]

        # 兜底：实时给了 current 但没算涨跌 -> 用昨收推算
        if current is not None and prev_close:
            if change is None:
                change = current - prev_close
            if change_pct is None:
                change_pct = (change / prev_close) * 100 if prev_close else 0.0
        elif current is not None and change is not None and prev_close is None:
            prev_close = current - change
            change_pct = (change / prev_close) * 100 if prev_close else 0.0

        if current is None:
            return None

        return {
            "name": name,
            "current": float(current),
            "change": float(change) if change is not None else None,
            "change_pct": float(change_pct) if change_pct is not None else None,
            "open": float(open_) if open_ is not None else None,
            "high": float(high) if high is not None else None,
            "low": float(low) if low is not None else None,
            "prev_close": float(prev_close) if prev_close is not None else None,
            "spark_x": spark_x,
            "spark_y": spark_y,
        }

    def _get_sina_global_rt(self, sina_code):
        """新浪海外指数实时快照解析（美股 DJI/IXIC/INX 等）。返回 dict 或 None。"""
        if not sina_code:
            return None
        try:
            url = f"https://hq.sinajs.cn/list={sina_code}"
            req = urllib.request.Request(
                url,
                headers={
                    "Referer": "https://finance.sina.com.cn",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                },
            )
            with _safe_urlopen(req, timeout=10) as resp:
                text = resp.read().decode("gbk", errors="replace")
            start = text.find('"')
            end = text.find('"', start + 1)
            if start == -1 or end == -1:
                return None
            arr = text[start + 1:end].split(",")
            if len(arr) < 9:
                return None

            def _pf(v, default=0.0):
                try:
                    return float(v) if v not in ("", "-") else default
                except Exception as e:
                    logger.warning(f"[fetcher] 处理异常: {e}")
                    return default

            # 实测字段顺序（2026-07）：
            #   0 名称 | 1 最新 | 2 涨跌幅% | 3 时间
            #   4 涨跌额 | 5 昨收 | 6 今开 | 7 最低 | 8 最高
            return {
                "name": arr[0].strip(),
                "current": _pf(arr[1]),
                "change_pct": _pf(arr[2]),
                "change": _pf(arr[4]),
                "prev_close": _pf(arr[5]),
                "open": _pf(arr[6]),
                "low": _pf(arr[7]),
                "high": _pf(arr[8]),
            }
        except Exception as e:
            logger.info(f"[StockFetcher] 海外指数实时获取失败 ({sina_code}): {e}")
            return None

    def _get_sina_global_hist(self, symbol):
        """新浪日线历史（ak.index_global_hist_sina）。返回 DataFrame 或 None。"""
        if not symbol:
            return None
        try:
            import akshare as ak
            df = ak.index_global_hist_sina(symbol=symbol)
            if df is None or df.empty:
                return None
            return df
        except Exception as e:
            logger.info(f"[StockFetcher] 海外指数日线获取失败 ({symbol}): {e}")
            return None

    def get_index_kline_sina(self, code, scale: int = 5, datalen: int = 48):
        """获取 A 股指数当日/近期分钟级 K 线（新浪 K 线接口，走代理可用）。

        返回 DataFrame[time, open, high, low, close] 或 None。
        code 为纯数字指数代码（000001 / 399001 / 399006 等），
        前缀映射走 _index_sina_prefix（399 开头 -> sz，其余 -> sh）。
        该接口在 Eastmoney 被代理拦截的本环境下，是唯一可用的指数分时来源。
        """
        if not code:
            return None
        sym = f"{_index_sina_prefix(code)}{code}"
        url = (
            "https://quotes.sina.cn/cn/api/json_v2.php/"
            f"CN_MarketDataService.getKLineData?symbol={sym}&scale={scale}"
            f"&ma=no&datalen={datalen}"
        )
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Referer": "https://finance.sina.com.cn",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                },
            )
            with _safe_urlopen(req, timeout=10) as resp:
                text = resp.read().decode("gbk", errors="replace")
            import json as _json
            data = _json.loads(text)
            if not data:
                return None
            rows = []
            for d in data:
                try:
                    rows.append({
                        "time": str(d.get("day", "")),
                        "open": float(d["open"]),
                        "high": float(d["high"]),
                        "low": float(d["low"]),
                        "close": float(d["close"]),
                    })
                except (TypeError, ValueError, KeyError):
                    continue  # ui_audit_exempt: except-pass 新浪分时逐条解析，坏行（缺列/非数值）跳过不编造
            if not rows:
                return None
            df = pd.DataFrame(rows)
            return df.sort_values("time").reset_index(drop=True)
        except Exception as e:
            logger.info(f"[StockFetcher] 新浪指数分时获取失败 ({code}): {e}")
            return None

    def get_stock_intraday_sina(self, symbol, trade_date=None):
        """获取 A 股个股当日/近期分时数据（新浪分钟 K 线接口，走代理可用）。

        返回 (DataFrame[time, open, high, low, close, volume, amount], prev_close, trade_date)
        或 (None, None, None)。

        symbol 为 6 位股票代码；自动映射新浪前缀：6 开头 -> sh，其余 -> sz。
        trade_date 为空时取最近交易日；prev_close 为所选交易日的前一交易日收盘价
        （用于分时图昨收基准线）。新浪分时接口 day 字段形如 '2026-07-24 15:00:00'，
        在 Eastmoney 被代理拦截的本环境下，这是唯一可用的个股分时来源。
        """
        code = str(symbol) if symbol is not None else ""
        if not (code.isdigit() and len(code) == 6):
            return None, None, None
        # T-1307：前缀统一走 market_of（北交所 8/4/92 开头不再错拼 sz）
        prefix = _get_sina_prefix(code, {})
        sym = f"{prefix}{code}"
        url = (
            "https://quotes.sina.cn/cn/api/json_v2.php/"
            f"CN_MarketDataService.getKLineData?symbol={sym}&scale=1"
            f"&ma=no&datalen=480"
        )
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Referer": "https://finance.sina.com.cn",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                },
            )
            with _safe_urlopen(req, timeout=10) as resp:
                text = resp.read().decode("gbk", errors="replace")
            import json as _json
            data = _json.loads(text)
            if not data:
                return None, None, None
            rows = []
            for d in data:
                try:
                    day = str(d.get("day", ""))
                    rows.append({
                        "time": day,
                        "open": float(d["open"]),
                        "high": float(d["high"]),
                        "low": float(d["low"]),
                        "close": float(d["close"]),
                        "volume": float(d.get("volume", 0) or 0),
                        "amount": float(d.get("amount", 0) or 0),
                    })
                except (TypeError, ValueError, KeyError):
                    continue  # ui_audit_exempt: except-pass 腾讯分时逐条解析，坏行（缺列/非数值）跳过不编造
            if not rows:
                return None, None, None
            df = pd.DataFrame(rows).sort_values("time").reset_index(drop=True)
            # 按交易日分桶：取最近交易日为 trade_date（多日桶在客户端按 day[:10] 分）
            df["_date"] = df["time"].str[:10]
            dates = sorted(df["_date"].unique().tolist(), reverse=True)
            if not dates:
                return None, None, None
            target = trade_date if trade_date in dates else dates[0]
            # T-1309：源停更时返回的是很久以前的分时（实测北交所 830799 = 2025-04-30），
            # 「陈旧但非空」比空态更误导 -> 超过 INTRADAY_STALE_DAYS 天视为不可用，
            # 让上层如实显示「暂无分时数据」，而不是画一年前的图。
            try:
                age = (now_cst_naive() - datetime.strptime(str(target)[:10], "%Y-%m-%d")).days
            except (TypeError, ValueError):
                age = None
            if age is not None and age > INTRADAY_STALE_DAYS:
                logger.info(
                    f"[StockFetcher] {code} 分时数据陈旧（{target}，距今 {age} 天 > {INTRADAY_STALE_DAYS} 天），按不可用处理"
                )
                return None, None, None
            sub = df[df["_date"] == target].copy().drop(columns=["_date"])
            if sub.empty:
                return None, None, None
            # prev_close：前一交易日收盘（取不到时用当日首笔开盘近似）
            prev_close = None
            idx = dates.index(target)
            if idx + 1 < len(dates):
                prev_df = df[df["_date"] == dates[idx + 1]]
                if not prev_df.empty:
                    prev_close = float(prev_df.iloc[-1]["close"])
            if prev_close is None:
                prev_close = float(sub.iloc[0]["open"])
            return sub, prev_close, target
        except Exception as e:
            logger.info(f"[StockFetcher] 新浪个股分时获取失败 ({symbol}): {e}")
            return None, None, None
