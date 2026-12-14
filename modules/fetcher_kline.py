"""fetcher_kline — 日/周/分钟 K 线方法（含 get_daily 降级链）"""

import io  # noqa: F401, I001
import json  # noqa: F401
import os  # noqa: F401
import re  # noqa: F401
import sqlite3  # noqa: F401
import threading  # noqa: F401
import time
import warnings  # noqa: F401
import logging as _logging  # noqa: F401
import urllib.request
import urllib.error
import urllib.parse  # noqa: F401
import contextlib  # noqa: F401
import socket  # 捕获瞬时网络错误（超时/连接重置/DNS）做重试兜底  # noqa: F401
from datetime import datetime, timedelta  # noqa: F401
import concurrent.futures as _cf
import yaml  # load_config 用到；原在抽离块内，抽到 _feed_io 后在此补回  # noqa: F401
import pandas as pd  # 原在抽离块内，StockFetcher 大量使用 DataFrame
import numpy as np  # 原在抽离块内，StockFetcher 用到 np.  # noqa: F401

from modules.time_utils import now_cst_str, now_cst_naive  # noqa: F401
from modules.fetcher_core import _build_cache_key
# T-1314：已知无源市场（如北交所日线）不再白等两轮四源竞速；结论带有效期与逃生阀。
from modules.source_matrix import blocked_reason as _source_blocked_reason
# T-1315：抛错时把「该市场无可用源」的定性结论带给调用方，替代误导性的「换 600519 验证」。
from modules.source_matrix import explain_unavailable as _source_explain_unavailable
from modules.timeout_exec import _pool as _shared_pool  # T-383：四源竞速复用进程级共享池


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
import modules._market_data_io as _mdi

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
# T-250：日线全量键（daily_full / daily_fullcov）接线所需纯函数与常量。
from modules.fetcher_core import (  # noqa: F401
    _daily_interval_covers,
    _daily_slice_by_window,
    _daily_date_str,
    _legacy_daily_cache_key,
    CACHE_NO_EXPIRE_SECONDS,
    DAILY_FULL_MIN_SLICE_ROWS,
    DAILY_TTL_HOURS_TODAY,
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

# T-1310：源「停更」判定阈值（自然日）。新浪日 K 是全量返回后按窗口过滤，
# 北交所实测最新数据停在 2025-04-30（源整体停更），若只报「日期范围外/无数据」，
# 运维会误判成网络故障或代码 bug。数据最新日早于请求起点超过该天数 → 明确报「源停更」。
_SOURCE_STALE_DAYS = 30



# R75 锁：flag 必须延迟读 modules.fetcher 模块对象（与 _feed_io._is_bs_available 同模式），
# 禁止 from _feed_io import _AK_OK（值拷贝会让 monkeypatch fetcher._AK_OK 失效）。
import modules.fetcher as _fetcher_mod


class KlineMixin:
    """Kline 领域方法 mixin（机械搬移自 fetcher.py，签名/降级语义不变）。"""

    def _fetch_level(self, level, symbol, start, end, adjust):
        """单数据源抓取 + 标准化：并行竞速用。

        返回 (df_or_None, error_or_None)。L1=akshare / L2=BaoStock / L3=新浪 / L4=东方财富。
        每个源独立在子线程中执行，先成功者胜出，避免「顺序降级逐个网络超时」的累加等待。
        每个源调用均经 ``observe_source`` 记录成功率/耗时，供数据源健康度横幅使用。
        任何单源的异常（含 TypeError）都在此降级；但**真实异常原因必须带进 err**，
        不得一律写成「无数据」——历史缺陷：observe_source 吞掉 ProxyError 后，
        四源探测页出现「大字不通 / 小字无数据」，运维无从判断是网络故障还是源返回空。
        """
        rename_map = {
            "日期": "date", "开盘": "open", "收盘": "close",
            "最高": "high", "最低": "low", "成交量": "volume",
            "成交额": "amount", "涨跌幅": "change_pct",
        }
        # 归一化日期为 Timestamp，避免 df['date'](Timestamp) 与字符串直接比较抛 TypeError
        try:
            _sd = pd.to_datetime(start)
        except Exception as e:
            logger.warning(f"[fetcher] 处理异常: {e}")
            _sd = pd.Timestamp.min
        try:
            _ed = pd.to_datetime(end)
        except Exception as e:
            logger.warning(f"[fetcher] 处理异常: {e}")
            _ed = pd.Timestamp.max

        def _call(source, fn, inner_errors=None):
            """带出两层吞噬的真实异常：observe_source 层 + 各 fetcher 内部 except 层。

            真·空数据（源返回空表 / klines 为空）时两处都不会写入 → (None, None)，
            绝不把「没数据」虚报成「网络故障」。
            """
            errors: list[str] = []
            res = observe_source(source, level, fn, error_out=errors)
            if inner_errors:
                errors.extend(inner_errors)
            return res, (errors[0] if errors else None)

        def _fail(label, err, fallback="无数据"):
            """有异常如实带出类型与原因（截断防超长 URL 撑爆 UI）；无异常才是「无数据」。"""
            if err:
                return None, f"{label}: {str(err)[:180]}"
            return None, f"{label}: {fallback}"

        try:
            if level == "L1" and _fetcher_mod._AK_OK:
                import akshare as ak  # 局部导入：与 _AK_OK 同源，可用时才引用
                df, call_err = _call(
                    "akshare",
                    lambda: _retry_request(
                        lambda: ak.stock_zh_a_hist(
                            symbol=symbol, period="daily",
                            start_date=start.replace("-", ""),
                            end_date=end.replace("-", ""),
                            adjust=adjust,
                        ),
                        max_retries=0,
                    ),
                )
                if df is not None:
                    df = df.rename(columns=rename_map)
                    df = self._safe_kline_df(df)
                    if df is not None:
                        return df, None
                return _fail("akshare", call_err)

            if level == "L2":
                bs_err: list[str] = []
                df, call_err = _call(
                    "baostock",
                    lambda: _BaoStockFetcher.fetch_kline(
                        symbol, start, end, adjust=adjust, error_out=bs_err),
                    bs_err,
                )
                if df is not None:
                    df = self._safe_kline_df(df)
                    if df is not None:
                        return df, None
                return _fail("BaoStock", call_err)

            if level == "L3":
                sina_err: list[str] = []
                df, call_err = _call(
                    "sina",
                    lambda: _SinaFetcher.fetch_kline(symbol, start, end, error_out=sina_err),
                    sina_err,
                )
                if df is not None:
                    df = self._safe_kline_df(df)
                    if df is not None:
                        # date 已统一为 datetime，下面的比较绝不会再抛 TypeError
                        src_last = df["date"].max()  # 源返回的最后一根（可能是半年前）
                        df = df[(df["date"] >= _sd) & (df["date"] <= _ed)]
                        if not df.empty:
                            return df, None
                        # T-1310：源能返回数据但停在请求窗口之前 —— 是「源停更」而非网络故障。
                        # 北交所实测：新浪最新 2025-04-30，请求 2026-10~12 → 窗口内无数据。
                        if src_last < _sd and (_sd - src_last).days > _SOURCE_STALE_DAYS:
                            return None, (
                                f"新浪: 源停更（该标的最近数据 {src_last.date()}，"
                                f"比请求起点早 {(_sd - src_last).days} 天），非网络故障"
                            )
                return _fail("新浪", call_err, "日期范围外/无数据")

            if level == "L4":
                em_err: list[str] = []
                df, call_err = _call(
                    "eastmoney",
                    lambda: _UrllibFetcher.fetch_kline(
                        symbol, start, end, adjust=adjust, error_out=em_err),
                    em_err,
                )
                if df is not None:
                    df = self._safe_kline_df(df)
                    if df is not None:
                        return df, None
                return _fail("东方财富", call_err)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[fetcher] 处理异常: {e}")
            return None, f"{level}: {type(e).__name__}"
        return None, f"{level}: 无数据"

    def get_daily(self, symbol, start="2024-01-01", end=None, adjust="qfq",
                  meta_out=None):
        """
        获取个股日线行情。
        降级链（v3 并行竞速）：akshare / BaoStock / 新浪 / 东方财富 四源并发，
        先成功者胜出（耗时由「各源之和」降为「最慢单源」）；全部失败再走缓存兜底。

        T-248 诚实元数据出口：``meta_out`` 传 dict 时回填
        ``{source: live|cache|cache_fallback, is_stale: bool, as_of: 内容日期}``——
        L5 旧缓存兜底命中时 ``source=cache_fallback / is_stale=True``，调用方据此
        如实标注「数据截至 X 日」而非拿旧数据当新数据。不传（默认 None）行为零变化。

        T-250 daily 缓存治本（按 标的+复权 存全量，读取时按日期切片）：
        - 读：双读兼容——先查全量键 ``daily_full_{symbol}_{adjust}``（请求窗口被
          覆盖区间完整罩住时切片直返，换日期区间不再回源），miss 再反查旧形态
          区间键（既有缓存继续命中），双双 miss 才进四源竞速；
        - 写：LIVE 成功后旧区间键照写（向后兼容），并经 _write_daily_full 与既有
          全量序列按 date 增量合并（绝不整段覆盖丢旧行），cov 只记实际包含区间。

        性能优化（v2）：
        - BaoStock 走连接池（每次查询不复登），13s -> 3s
        - 股票存在性预检改为只在 BaoStock 不可用时跑
        - akshare RemoteDisconnected 后立即跳过，不等重试
        - 缓存命中率优先：cache_days 内直接返回
        """
        if end is None:
            end = now_cst_str("%Y-%m-%d")

        def _meta(source, is_stale, df):
            if isinstance(meta_out, dict):
                meta_out.clear()
                meta_out.update({"source": source, "is_stale": is_stale,
                                 "as_of": _df_last_date(df)})

        # 旧形态区间键一律经兼容反查构造（与 _build_cache_key("daily",...) 逐字节
        # 一致，见 tests/test_cache_key_normalization.py AST 守卫），不再直接调
        # 单一真源的 "daily" 类型——该类型仅作双读兼容回查存在。
        cache_key = _legacy_daily_cache_key(symbol, start, end, adjust)
        # L0 key 必须带库身份：多实例（测试 tmp 库 / 多 data dir）同 key 不得串库
        l0_key = f"{getattr(self, 'db_path', id(self))}|{cache_key}"

        # ── T-257 L0 内存缓存：重复交互免 SQLite 重读+JSON 重解析（SS_L0_TTL=0 关闭）──
        if _fetcher_mod._L0_TTL > 0:
            with _fetcher_mod._L0_LOCK:
                ent = _fetcher_mod._L0_CACHE.get(l0_key)
            if ent is not None and time.monotonic() - ent["ts"] <= _fetcher_mod._L0_TTL:
                observe_cache_hit("L0", True)  # T-272①：L0 命中计数
                if ent["is_stale"]:
                    # L0 回放缓存兜底数据时重放埋点：每次「用旧数据」都如实计数
                    _fetcher_mod.observe_cache_fallback("L5", True, f"{symbol} as_of={ent['as_of']}(L0)")
                if isinstance(meta_out, dict):
                    meta_out.clear()
                    meta_out.update({"source": ent["source"],
                                     "is_stale": ent["is_stale"],
                                     "as_of": ent["as_of"]})
                return ent["df"].copy()
            # T-272①：L0 未命中（含无记录与已过期两种）
            observe_cache_hit("L0", False)
            if ent is not None:
                with _fetcher_mod._L0_LOCK:
                    _fetcher_mod._L0_CACHE.pop(l0_key, None)

        def _l0_put(df, source, is_stale):
            """命中成功路径写 L0（存副本防调用方原地改写污染；容量满按最旧逐出）。"""
            if _fetcher_mod._L0_TTL <= 0:
                return
            with _fetcher_mod._L0_LOCK:
                _fetcher_mod._L0_CACHE[l0_key] = {"df": df.copy(), "source": source,
                                     "is_stale": is_stale,
                                     "as_of": _df_last_date(df),
                                     "ts": time.monotonic()}
                while len(_fetcher_mod._L0_CACHE) > _fetcher_mod._L0_MAX:
                    _fetcher_mod._L0_CACHE.pop(min(_fetcher_mod._L0_CACHE, key=lambda k: _fetcher_mod._L0_CACHE[k]["ts"]), None)

        conn = self._get_conn()
        try:
            # ── T-250：daily_full 全量键快路径 ──
            # 若覆盖区间元数据完整包含本次请求区间，且全量行未过期 → 直接切片返回，
            # 跳过四源竞速（换任何日期区间都命中同一把 daily_full 键，不再回源）。
            # 诚实红线：cov 残缺 / 无界请求 / 未覆盖 → 一律回源，绝不拿残缺序列冒充完整区间。
            today_str = now_cst_str("%Y-%m-%d")
            max_age_hours = DAILY_TTL_HOURS_TODAY if end == today_str else None
            cov = self._read_cache(
                conn, "daily_cache",
                _build_cache_key("daily_fullcov", symbol=symbol, adjust=adjust),
                as_dataframe=False, max_age_seconds=CACHE_NO_EXPIRE_SECONDS,
            )
            if isinstance(cov, dict) and _daily_interval_covers(cov, start, end):
                # F 批次 D1（qfq 基准漂移修复）：整行 updated_at 在每次合并时都被
                # 刷新，无法代表窗口外旧行的真实抓取年龄——前复权除权后新抓窗口内
                # 是新基准、窗口外是旧基准，混串且永不重取。故此处**不过期**读出
                # 全量行，改由 _daily_full_slice_fresh 按「请求区间内最老行的
                # fetched_at」判新鲜；不新鲜则走下方原逻辑回源重取，合并自然替换旧行。
                full_key = _build_cache_key("daily_full", symbol=symbol, adjust=adjust)
                cached_full = self._read_cache(
                    conn, "daily_cache", full_key,
                    max_age_seconds=CACHE_NO_EXPIRE_SECONDS,
                )
                if cached_full is not None and not cached_full.empty:
                    sliced = _daily_slice_by_window(cached_full, start, end)
                    if (not sliced.empty
                            and len(sliced) >= DAILY_FULL_MIN_SLICE_ROWS
                            and self._daily_full_slice_fresh(
                                conn, full_key, sliced, end, today_str)):
                        sliced = sliced.drop(columns=["fetched_at"], errors="ignore")
                        observe_cache_hit("L1", True)  # T-272①：L1 SQLite 命中计数
                        _meta("cache", False, sliced)
                        _l0_put(sliced, "cache", False)
                        return sliced

            # 缓存优先（旧形态 daily 区间键，逐字节不变）
            cached = self._read_cache(conn, "daily_cache", cache_key, max_age_hours=max_age_hours)
            if cached is not None:
                observe_cache_hit("L1", True)  # T-272①：L1 SQLite 命中计数
                _meta("cache", False, cached)
                _l0_put(cached, "cache", False)
                return cached
            observe_cache_hit("L1", False)  # T-272①：L1 未命中（进入四源竞速）

            df = None
            errors = []

            # ── 并行竞速：四源（akshare / BaoStock / 新浪 / 东方财富）并发，先成功者胜出 ──
            # T-383：改用进程级共享池（timeout_exec._pool），不再每次调用自建 4 线程池；
            # 竞速语义（FIRST_COMPLETED + 两轮各 10s 硬边界）与取消策略完全保留。
            # T-1314：该市场已证实无可用源且结论未过期 → 不再白等两轮竞速（约 20s）。
            # 只省时间、不改变诚实语义：L5 缓存兜底照常尝试，全失败仍如实抛错。
            skip_reason = _source_blocked_reason(symbol, "daily")
            if skip_reason:
                logger.info("[StockFetcher] %s 跳过四源竞速：%s", symbol, skip_reason)
                errors.append(skip_reason)
            levels = ["L1", "L2", "L3", "L4"]
            futs = ({} if skip_reason else
                    {_shared_pool().submit(self._fetch_level, lv, symbol, start, end, adjust): lv
                     for lv in levels})
            try:
                # 第一轮：任一源完成即检查（成功立即采用，不再等慢源）
                done, not_done = _cf.wait(futs, timeout=10, return_when=_cf.FIRST_COMPLETED)
                for fut in done:
                    res_df, res_err = fut.result()
                    if res_df is not None and not res_df.empty:
                        df = res_df
                        logger.debug(f"[StockFetcher] {futs[fut]} OK {symbol} (并行竞速)")
                        break
                    else:
                        if res_err:
                            errors.append(res_err)
                # 若第一轮未命中（先完成的是失败源），再等剩余源（最多再 10s）
                if df is None and not_done:
                    done2, still_pending = _cf.wait(not_done, timeout=10)
                    for fut in done2:
                        res_df, res_err = fut.result()
                        if res_df is not None and not res_df.empty:
                            df = res_df
                            logger.debug(f"[StockFetcher] {futs[fut]} OK {symbol} (并行竞速)")
                            break
                        else:
                            if res_err:
                                errors.append(res_err)
                    if df is None and still_pending:
                        # 共享池被其他页面批量取数占满时，竞速任务可能仍在排队；
                        # 如实留痕（否则会把「排队没轮到」误判成「四源全挂」）。
                        logger.warning(
                            "[StockFetcher] %s 竞速两轮未返回，%d 个源仍待执行（共享池排队？）",
                            symbol, len(still_pending),
                        )
            finally:
                # 共享池是进程级单例，**不可** shutdown（会让其他页面的取数一起失效）；
                # 只取消尚未开始的任务；已在跑的靠传输层超时（10s）自然结束、线程回池复用。
                for _f in futs:
                    if not _f.done():
                        _f.cancel()

            # ── L5: 缓存兜底（T-248：复权一致过滤 + 窗口裁剪 + 行数下限）──
            if df is None or df.empty:
                stale = self._read_stale_cache(conn, "daily_cache", _build_cache_key("daily_prefix", symbol=symbol),
                                               adjust=adjust, start=start, end=end,
                                               min_rows=60)
                if stale is None:
                    # T-250：旧前缀 LIKE 扫描不覆盖新全量键形态（daily_full_{sym}_{adj}
                    # 不匹配 daily_{sym} 前缀）；全量行是真实抓取过的序列，作为兜底
                    # 同样按窗口切片 + min_rows=60 门槛，is_stale 如实标注。
                    stale_full = self._read_cache(conn, "daily_cache",
                                                  _build_cache_key("daily_full", symbol=symbol, adjust=adjust),
                                                  max_age_seconds=CACHE_NO_EXPIRE_SECONDS)
                    if isinstance(stale_full, pd.DataFrame) and not stale_full.empty:
                        stale_sliced = _daily_slice_by_window(stale_full, start, end)
                        if len(stale_sliced) >= 60:
                            stale = stale_sliced.drop(columns=["fetched_at"], errors="ignore")
                if stale is not None:
                    logger.debug(f"[StockFetcher] L5-缓存兜底 OK {symbol}")
                    _fetcher_mod.observe_cache_fallback("L5", True,
                                           f"{symbol} as_of={_df_last_date(stale)}")
                    _meta("cache_fallback", True, stale)
                    _l0_put(stale, "cache_fallback", True)
                    return stale
                _fetcher_mod.observe_cache_fallback("L5", False, f"{symbol} 无可用兜底缓存")
                errors.append("缓存: 无可用数据")

            # ── 全部失败 -> 仍然抛出，但用更友好的中文错误 ──
            if df is None or df.empty:
                detail = "、".join(errors) if errors else "未知原因"
                stock_name = self._code_to_name.get(symbol, "未知")
                # T-1315：该市场已证实无可用源时，别再建议「换 600519 验证网络」——
                # 对北交所那是死循环（茅台能取 ≠ 北交所能取），误导性比没说更差。
                market_note = _source_explain_unavailable(symbol, "daily")
                if market_note:
                    raise RuntimeError(
                        f"无法获取 {stock_name}({symbol}) 的K线数据。\n原因：{market_note}"
                    )
                raise RuntimeError(
                    f"无法获取 {stock_name}({symbol}) 的K线数据，请确认代码正确。\n"
                    f"原因：{detail}。建议用 600519(贵州茅台) 等大盘股验证网络，或稍后重试。"
                )

            # 标准化输出列
            required = ["date", "open", "close", "high", "low", "volume"]
            available = [c for c in required if c in df.columns]
            df = df[available + [c for c in ["amount", "change_pct"] if c in df.columns]]
            df = df.sort_values("date").reset_index(drop=True)
            self._write_cache(conn, "daily_cache", cache_key, df)
            # ── T-250：写回 daily_full 全量键 ──
            # 并集合并既有 daily_full 序列（按 date 去重），cov 记录**真实数据区间**
            # （union 后实际 min/max 日期），绝不夸大覆盖范围；仅 LIVE 成功才写，避免用 stale 污染。
            self._write_daily_full(conn, symbol, adjust, df)
            _meta("live", False, df)
            _l0_put(df, "live", False)
            return df
        finally:
            conn.close()

    # ── T-250：daily_full 全量键写回（并集合并 + 诚实覆盖区间）──
    def _write_daily_full(self, conn, symbol, adjust, new_df):
        """把一次 LIVE 取到的日线并集合并进 daily_full 全量序列，并写回覆盖区间元数据。

        诚实红线（与 fetcher_core 文档一致）：
        - cov 只记录 daily_full **真实包含**的日期区间（union 后实际 min/max），
          绝不写比实际数据更宽的覆盖（否则下次请求会被误判为已覆盖而返回残缺切片）；
        - 仅合并既有 daily_full（若存在）与新序列，按 date 去重，避免重复行；
        - 不改动任何调用方拿到的返回值（本方法纯副作用：写缓存）。
        """
        if new_df is None or not isinstance(new_df, pd.DataFrame) or new_df.empty:
            return
        if "date" not in new_df.columns:
            return
        full_key = _build_cache_key("daily_full", symbol=symbol, adjust=adjust)
        cov_key = _build_cache_key("daily_fullcov", symbol=symbol, adjust=adjust)
        try:
            existing = self._read_cache(
                conn, "daily_cache", full_key, max_age_seconds=CACHE_NO_EXPIRE_SECONDS
            )
        except Exception:  # noqa: BLE001 - 读取失败不阻断主流程，按无既有处理
            existing = None
        if existing is not None and not existing.empty and "date" in existing.columns:
            # 诚实并集合并：两边 date 统一为 datetime，避免 str/Timestamp 混排导致 sort_values 报错。
            # F 批次 D1：新抓行逐行打 fetched_at（本次抓取时刻），供快路径按
            # 「请求区间内最老行年龄」判新鲜——这是消灭 qfq 基准漂移混串的根基。
            fetch_ts = now_cst_naive()
            new_norm = new_df.copy()
            new_norm["date"] = pd.to_datetime(new_norm["date"], errors="coerce")
            new_norm["fetched_at"] = fetch_ts
            existing_norm = existing.copy()
            existing_norm["date"] = pd.to_datetime(existing_norm["date"], errors="coerce")
            if "fetched_at" in existing_norm.columns:
                # 既有行保留原始抓取时间（逐行年龄保持真实）；个别缺失行回填本次合并时刻
                existing_norm["fetched_at"] = existing_norm["fetched_at"].where(
                    existing_norm["fetched_at"].notna(), fetch_ts
                )
            else:
                # 旧存量行（修复前落盘）无原始抓取时间，统一回填为本次合并时刻——
                # 诚实说明：这等价于「从本次起重新计时」（一次性成本），之后逐行
                # 年龄随真实抓取滚动，不再被整行 updated_at 刷新伪装成新鲜。
                existing_norm["fetched_at"] = fetch_ts
            merged = (
                pd.concat([existing_norm, new_norm], ignore_index=True)
                .drop_duplicates(subset=["date"], keep="last")
                .sort_values("date")
                .reset_index(drop=True)
            )
        else:
            new_norm = new_df.copy()
            new_norm["date"] = pd.to_datetime(new_norm["date"], errors="coerce")
            new_norm["fetched_at"] = now_cst_naive()
            merged = new_norm.sort_values("date").reset_index(drop=True)
        # fetched_at 统一为 datetime64（混合 str/Timestamp 会让 to_json(date_format="iso") 报错）
        merged["fetched_at"] = pd.to_datetime(merged["fetched_at"], errors="coerce")
        self._write_cache(conn, "daily_cache", full_key, merged)
        dates = pd.to_datetime(merged["date"], errors="coerce").dropna()
        if not dates.empty:
            cov = {
                "start": _daily_date_str(dates.min()),
                "end": _daily_date_str(dates.max()),
            }
            self._write_cache(conn, "daily_cache", cov_key, cov)

    def _daily_full_slice_fresh(self, conn, full_key, sliced, end, today_str) -> bool:
        """daily_full 快路径新鲜度判定（F 批次 D1：qfq 基准漂移修复）。

        整行 updated_at 每次合并都会刷新，无法反映窗口外旧行的真实抓取年龄；
        改按**请求区间内最老行的 fetched_at 年龄**判新鲜：

        - 末端含当日：沿用既有「当日 6h」口径（A股 15:00 收盘后源端才产出当日
          完整日线，收盘后必须回源取当日新值）；
        - 纯历史区间：config ``cache_days`` 口径（历史收盘价本身不变，但前复权
          qfq 基准会随新除权除息回溯调整，超龄重取以免价格口径漂移——与
          fetcher_core 的 TTL 策略注释同源）；qfq 与非 qfq 统一口径，非 qfq
          重复抓无害；
        - 切片无 fetched_at 列（修复前旧存量行）或个别行缺失/损坏：无完整逐行
          信息 → 按旧行为整行 updated_at 兜底判定（当日 6h / 历史 cache_days），
          下一轮合并回填 fetched_at 后自动恢复逐行真实年龄。
        """
        if "fetched_at" in sliced.columns:
            ages = pd.to_datetime(sliced["fetched_at"], errors="coerce")
            if ages.notna().all():
                if end == today_str:
                    threshold_seconds = DAILY_TTL_HOURS_TODAY * 3600
                else:
                    threshold_seconds = float(getattr(self, "cache_days", 7)) * 86400
                age_seconds = (
                    now_cst_naive() - ages.min().to_pydatetime()
                ).total_seconds()
                return age_seconds <= threshold_seconds
            # 个别行 fetched_at 缺失/损坏 → 无完整逐行信息，落整行兜底
        if end == today_str:
            return self._read_cache(conn, "daily_cache", full_key,
                                    max_age_hours=DAILY_TTL_HOURS_TODAY) is not None
        return self._read_cache(conn, "daily_cache", full_key) is not None

    def get_kline(self, symbol, start="2024-01-01", end=None, period="daily", adjust="qfq"):
        """
        获取个股日/周/月/年 K 线。
        period: daily | weekly | monthly | yearly
        降级链：优先 akshare 真实周期；失败时由日线聚合。
        yearly 无 akshare 原生周期，直接走 L2 真实日线聚合（YE），绝不伪造/复制日线。
        """
        period = (period or "daily").lower()
        if period not in ("daily", "weekly", "monthly", "yearly"):
            raise ValueError("period 必须是 daily/weekly/monthly/yearly 之一")
        if end is None:
            end = now_cst_str("%Y-%m-%d")
        if period == "daily":
            return self.get_daily(symbol, start, end, adjust)

        cache_key = _build_cache_key("kline", period=period, symbol=symbol, start=start, end=end, adjust=adjust)
        conn = self._get_conn()
        try:
            today_str = now_cst_str("%Y-%m-%d")
            max_age_hours = DAILY_TTL_HOURS_TODAY if end == today_str else None
            cached = self._read_cache(conn, "daily_cache", cache_key, max_age_hours=max_age_hours)
            if cached is not None:
                return cached

            df = None
            errors = []
            # L1: akshare 真实周期（yearly 无原生 period，跳过 L1 直接走 L2 日线聚合）
            if _fetcher_mod._AK_OK and period != "yearly":
                import akshare as ak  # 局部导入：与 _AK_OK 同源
                try:
                    df = _retry_request(
                        lambda: ak.stock_zh_a_hist(
                            symbol=symbol, period=period,
                            start_date=start.replace("-", ""),
                            end_date=end.replace("-", ""),
                            adjust=adjust,
                        ),
                        max_retries=0,
                    )
                    if df is not None and not df.empty:
                        df = df.rename(columns={
                            "日期": "date", "开盘": "open", "收盘": "close",
                            "最高": "high", "最低": "low", "成交量": "volume",
                            "成交额": "amount", "涨跌幅": "change_pct",
                        })
                        # 防御式标准化：日期解析异常 / 缺列 直接降级，不让 TypeError 中断 L1
                        df = self._safe_kline_df(df)
                        if df is not None:
                            logger.debug(f"[StockFetcher] L1-akshare {period} OK {symbol}")
                        else:
                            df = None
                except Exception as e:
                    if 'Connection' not in type(e).__name__ and 'Remote' not in type(e).__name__:
                        errors.append(f"akshare: {type(e).__name__}")
                    logger.info(f"[StockFetcher] L1-akshare {period} FAIL {symbol}: {type(e).__name__}")
                    df = None

            # L2: 日线聚合
            if df is None or df.empty:
                try:
                    daily = self.get_daily(symbol, start, end, adjust)
                    if daily is not None and not daily.empty:
                        df = self._resample_kline(daily, period)
                        logger.debug(f"[StockFetcher] L2-resample {period} OK {symbol}")
                    else:
                        errors.append("日线聚合: 无数据")
                except Exception as e:
                    logger.warning(f"[fetcher] 处理异常: {e}")
                    # T-1315：只记类型名会把日线层精心构造的原因（源停更 / 已跳过竞速）全丢掉，
                    # 周/月/年线用户于是永远看不到「为什么取不到」；换行压平防 detail 变多行、截断防超长。
                    _why = str(e).replace("\n", " ")[:150]
                    errors.append(f"日线聚合: {_why}")

            if df is None or df.empty:
                detail = "、".join(errors) if errors else "未知原因"
                stock_name = self._code_to_name.get(symbol, "未知")
                # T-1315：同上，市场已证实无源时不再给「换 600519 验证」的误导建议。
                market_note = _source_explain_unavailable(symbol, "daily")
                if market_note:
                    raise RuntimeError(
                        f"无法获取 {stock_name}({symbol}) 的{period}K线数据。\n原因：{market_note}"
                    )
                raise RuntimeError(
                    f"无法获取 {stock_name}({symbol}) 的{period}K线数据，请确认代码正确。\n"
                    f"原因：{detail}。建议用 600519(贵州茅台) 等大盘股验证网络，或稍后重试。"
                )

            required = ["date", "open", "close", "high", "low", "volume"]
            available = [c for c in required if c in df.columns]
            df = df[available + [c for c in ["amount", "change_pct"] if c in df.columns]]
            df = df.sort_values("date").reset_index(drop=True)
            self._write_cache(conn, "daily_cache", cache_key, df)
            return df
        finally:
            conn.close()

    def get_index(self, symbol="000001", start="2024-01-01", end=None):
        """指数日线行情（实现见 modules._market_data_io.fetch_index）。"""
        return _mdi.fetch_index(self, symbol, start, end)

    def get_index_minute(self, symbol="000001", trade_date=None):
        """指数当日 1 分钟 K 线（实现见 modules._market_data_io.fetch_index_minute）。"""
        return _mdi.fetch_index_minute(self, symbol, trade_date)
