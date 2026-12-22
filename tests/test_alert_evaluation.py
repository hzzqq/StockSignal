"""E1 抽取守卫：modules/alert_evaluation.py 四类预警判定 + 依赖红线。

抽取自 pages/47_价格预警.py，语义必须与页面版一致：
- 三态 (triggered, detail)：None=待验证，绝不谎报 False；
- params JSON 损坏按「未配置」/默认 2.0× 回退；
- 模块零 streamlit 依赖（D2 解耦红线）。
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules import alert_evaluation as ae  # noqa: E402


class _FakeFetcher:
    """注入式 fetcher：可预设现价与日线记录。"""

    def __init__(self, price=None, daily=None):
        self._price = price
        self._daily = daily or []

    def get_realtime_quote(self, code, as_index=None):
        if self._price is None:
            return {}
        return {"current": self._price}

    def get_daily(self, code, start=None, end=None, adjust="qfq"):
        return self._daily


# ── 依赖红线：零 streamlit / 零 session / 零 page_utils（AST 解析真实 import）──

def test_no_streamlit_dependency():
    import ast
    src = (ROOT / "modules" / "alert_evaluation.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    banned = {"streamlit", "modules.session", "modules.page_utils"}
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    hit = found & banned
    assert not hit, f"禁依赖泄漏: {hit}"


# ── validate_alert_condition（纯函数，与页面版一致）──

def test_validate_threshold():
    assert ae.validate_alert_condition('threshold', '3.5') == (True, None)
    ok, err = ae.validate_alert_condition('threshold', '-1')
    assert not ok and '大于 0' in err
    ok, err = ae.validate_alert_condition('threshold', '')
    assert not ok


def test_validate_cross():
    ok, err = ae.validate_alert_condition('cross', '1', None)
    assert not ok and '第二个数值' in err


def test_validate_unknown_kind():
    ok, err = ae.validate_alert_condition('weird', '1')
    assert not ok and '不支持' in err


# ── price 类：现价比价 ──

def test_price_above_triggered():
    a = {"id": 1, "stock_code": "600519", "alert_type": "price",
         "condition": "above", "target_price": 10.0}
    trig, detail = ae.evaluate_alert(a, fetcher=_FakeFetcher(price=12.0))
    assert trig is True and "12.00" in detail


def test_price_below_not_triggered():
    a = {"id": 1, "stock_code": "600519", "alert_type": "price",
         "condition": "below", "target_price": 10.0}
    trig, _ = ae.evaluate_alert(a, fetcher=_FakeFetcher(price=12.0))
    assert trig is False


def test_price_unavailable_is_none_not_false():
    """行情不可用 = 待验证（None），绝不谎报 False。"""
    a = {"id": 1, "stock_code": "600519", "alert_type": "price",
         "condition": "above", "target_price": 10.0}
    trig, detail = ae.evaluate_alert(a, fetcher=_FakeFetcher(price=None))
    assert trig is None and detail == "行情不可用"


def test_price_no_fetcher_is_none():
    a = {"id": 1, "stock_code": "600519", "alert_type": "price",
         "condition": "above", "target_price": 10.0}
    trig, _ = ae.evaluate_alert(a, fetcher=None)
    assert trig is None


# ── pattern 类：params 损坏 / 未配置 / 正常扫描 ──

def _kline(n=30, volume=None):
    import pandas as pd
    rows = []
    for i in range(n):
        r = {"date": f"2026-01-{(i % 28) + 1:02d}", "open": 10, "close": 10.5,
             "high": 11, "low": 9.5}
        r["volume"] = volume[i] if volume else 1000 + i
        rows.append(r)
    return rows


def test_pattern_unconfigured_is_none():
    a = {"id": 2, "stock_code": "600519", "alert_type": "pattern", "params": None}
    trig, detail = ae.evaluate_alert(a, fetcher=_FakeFetcher())
    assert trig is None and detail == "未配置形态"


def test_pattern_params_corrupt_falls_back_to_unconfigured():
    a = {"id": 2, "stock_code": "600519", "alert_type": "pattern", "params": "{bad json"}
    trig, detail = ae.evaluate_alert(a, fetcher=_FakeFetcher())
    assert trig is None and detail == "未配置形态"


def test_pattern_insufficient_data_is_false():
    a = {"id": 2, "stock_code": "600519", "alert_type": "pattern",
         "params": json.dumps({"pattern_name": "均线金叉"})}
    trig, detail = ae.evaluate_alert(a, fetcher=_FakeFetcher(daily=_kline(5)))
    assert trig is False and detail == "日线数据不足"


def test_pattern_cache_reuses_result():
    """同 (code, pattern) 2 分钟内命中缓存：第二次不重新扫描。"""
    import modules.alert_evaluation as m
    calls = []

    def fake_daily(code, days, fetcher=None):
        calls.append(code)
        import pandas as pd
        df = pd.DataFrame(_kline(40))
        from modules.cleaner import DataCleaner
        return DataCleaner.full_pipeline(df)

    orig = m._daily_df
    m._daily_df = fake_daily
    m._eval_cache.clear()
    try:
        a = {"id": 2, "stock_code": "000001", "alert_type": "pattern",
             "params": json.dumps({"pattern_name": "不存在的形态XYZ"})}
        r1 = ae.evaluate_alert(a, fetcher=_FakeFetcher())
        r2 = ae.evaluate_alert(a, fetcher=_FakeFetcher())
        assert len(calls) == 1  # 第二次走缓存
        assert r1 == r2
    finally:
        m._daily_df = orig
        m._eval_cache.clear()


# ── volume 类：量比（各用例唯一 stock_code，避免 2 分钟 TTL 缓存键碰撞）──

def test_volume_triggered_when_ratio_high():
    vol = [100] * 5 + [400]  # 当日 400 vs 前5日均量 100 → 4.0×
    a = {"id": 3, "stock_code": "600519", "alert_type": "volume",
         "params": json.dumps({"volume_ratio": 2.0})}
    trig, detail = ae.evaluate_alert(a, fetcher=_FakeFetcher(daily=_kline(6, volume=vol)))
    assert trig is True and "4.00" in detail


def test_volume_params_corrupt_defaults_2x():
    vol = [100] * 5 + [300]  # 3.0× ≥ 默认 2.0×
    a = {"id": 3, "stock_code": "600520", "alert_type": "volume", "params": "{bad"}
    trig, detail = ae.evaluate_alert(a, fetcher=_FakeFetcher(daily=_kline(6, volume=vol)))
    assert trig is True and "2.00" in detail


def test_volume_insufficient_is_false():
    a = {"id": 3, "stock_code": "600521", "alert_type": "volume",
         "params": json.dumps({"volume_ratio": 2.0})}
    trig, detail = ae.evaluate_alert(a, fetcher=_FakeFetcher(daily=_kline(3)))
    assert trig is False and detail == "成交量数据不足"


# ── announcement 类：未配置 / 未知类型 ──

def test_announcement_unconfigured_is_none():
    a = {"id": 4, "stock_code": "600519", "alert_type": "announcement", "params": None}
    trig, detail = ae.evaluate_alert(a, fetcher=None)
    assert trig is None and detail == "未配置关键词"


def test_unknown_type_is_none():
    a = {"id": 9, "stock_code": "600519", "alert_type": "weird"}
    trig, detail = ae.evaluate_alert(a, fetcher=None)
    assert trig is None and detail == "未知类型"


# ── 并行壳：批量 + 超时兜底 ──

def test_parallel_empty():
    assert ae.evaluate_alerts_parallel([]) == []


def test_parallel_results_align_and_timeout_fallback(monkeypatch):
    """结果与输入按序对齐；任务异常 → 如实「评估超时或失败」。"""
    def boom(a, fetcher=None):
        raise RuntimeError("x")
    monkeypatch.setattr(ae, "evaluate_alert", boom)
    alerts = [{"id": 1, "stock_code": "600519", "alert_type": "price",
               "condition": "above", "target_price": 1}]
    out = ae.evaluate_alerts_parallel(alerts, fetcher=None)
    assert len(out) == 1
    trig, detail = out[0]
    assert trig is False and detail == "评估超时或失败"
