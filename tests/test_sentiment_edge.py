"""tests/test_sentiment_edge.py

情绪「有统计依据的极值信号层」守卫（2026-09-10）。

背景（老板反馈「项目还是没做到准确预测情绪」，于是做了实证）
------------------------------------------------------------
``scripts/analyze_sentiment_predictive_power.py`` 把 2007–2026 的 4785 天逐日喂给
``forecast_next_day``，得到三个必须写进代码的结论（2026-09-11 P3 修正后）：

  1. **方向不可预测**：引擎的偏多/偏空输出在历史样本上近乎噪音（偏多仅 6 天、偏空 240 天，
     5 日尺度偏空 z=-10.27 显著为负）；0-100「次日情绪评分」与次日收益的 IC≈0（≈-0.03），
     十分位单调性 IC≈0.02。普通交易日的次日方向**不可预测**。
  2. **生产层只用尺度无关的占比类特征**：历史基座是逐年长大的**采样**（2009 年 26 只 →
     2025 年 1669 只），绝对家数阈值跨年代不可比；且 limit_down 已于 P1/P2 用 v1 缓存
     **全历史还原为真实值**（实证报告里「跌停>100家」现可触发 130 天），但生产层为跨年代
     一致仍只用占比类。
  3. **唯一经样本外 + Bonferroni 校正活下来的规律**：极端恐慌 → 次日反弹
     （walk-forward：跌停占比前10% 触发 296 天 62.5% vs 49.8% z=+4.36；
      样本外 top10% 次日上涨 64.0% z=+3.39。均用全历史可比的「次日红盘日」标签）。
     「触及跌停占比」因 touch_down 全历史缺失（仅近窗 14 天有值）→ 触发 0 天，**不发布**。

本文件锁死：尺度无关、无未来信息、只在有依据时表态、缺失时优雅降级。
"""
import ast
import json
import logging
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from modules import sentiment_edge as se          # noqa: E402
from modules import shepherd_forecast as sf        # noqa: E402

CAL_PATH = os.path.join(ROOT, "data", "sentiment_edge_calibration.json")
CAL_SCRIPT = os.path.join(ROOT, "scripts", "calibrate_sentiment_edge.py")


def _cal(features, base=0.4651):
    return dict(
        generated_at="2026-09-10 00:00:00", method="walk-forward", warmup=500,
        quantile=0.9, min_trigger_samples=20, base_next_day_up_rate=base,
        date_range=["2020-04-20", "2026-09-02"], features=features,
        strength_ic={"touch_down_ratio": 0.1556},
    )


def _feat(key, thr, pub=True, up_rate=0.667, n=78, z=3.57):
    return {key: dict(
        key=key, name=key, how="ratio", sign="high", expected_direction="up",
        why="panic reversal", production_threshold=thr, publishable=pub,
        walk_forward=dict(trigger_days=n, up_days=int(up_rate * n), up_rate=up_rate,
                          base_rate=0.4651, mean_next_day=0.9, z=z, p=0.0004,
                          significant=True),
    )}


@pytest.fixture
def cal_file(tmp_path, monkeypatch):
    """写出临时校准件并把环境变量指过去（避免污染真实 data/）。"""
    def _write(payload):
        p = tmp_path / f"cal_{len(list(tmp_path.iterdir()))}.json"
        p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        monkeypatch.setenv(se.ENV_PATH, str(p))
        return p
    return _write


# ── 1. 优雅降级 ─────────────────────────────────────────────────

def test_missing_calibration_degrades_gracefully(tmp_path, monkeypatch):
    monkeypatch.setenv(se.ENV_PATH, str(tmp_path / "nope.json"))
    r = se.panic_reversal({"limit_down": 90, "up_count": 100, "down_count": 1500})
    assert r["available"] is False
    assert r["triggered"] is False
    assert r["abstain"] is True
    assert "校准件" in r["reason"] or "不存在" in r["reason"]
    assert r["statement"]


def test_malformed_calibration_does_not_raise(tmp_path, monkeypatch):
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    monkeypatch.setenv(se.ENV_PATH, str(p))
    r = se.panic_reversal({"limit_down": 90})
    assert r["available"] is False
    assert r["abstain"] is True


def test_calibration_without_features_key_rejected(tmp_path, monkeypatch):
    p = tmp_path / "nofeat.json"
    p.write_text(json.dumps({"hello": 1}), encoding="utf-8")
    monkeypatch.setenv(se.ENV_PATH, str(p))
    assert se.load_calibration()["available"] is False


# ── 2. 数值安全：缺失不得被当成 0（0 会造成假触发/假安全）────────

def test_num_rejects_missing_and_nan():
    assert se._num({}, "k") is None
    assert se._num({"k": None}, "k") is None
    assert se._num({"k": "abc"}, "k") is None
    assert se._num({"k": float("nan")}, "k") is None
    assert se._num({"k": 0.0}, "k") == 0.0          # 真 0 是有效值
    assert se._num({"k": "3.5"}, "k") == 3.5


def test_day_sample_requires_positive():
    assert se.day_sample({"up_count": 100, "down_count": 200, "flat_count": 0}) == 300
    assert se.day_sample({"up_count": 0, "down_count": 0, "flat_count": 0}) is None
    assert se.day_sample({}) is None


def test_ratios_are_scale_invariant():
    """占比必须与采样规模无关：同样的比例、10 倍样本量 → 同样的占比。"""
    small = {"up_count": 80, "down_count": 90, "flat_count": 10,
             "limit_down": 8, "touch_down": 12}
    big = {"up_count": 800, "down_count": 900, "flat_count": 100,
           "limit_down": 80, "touch_down": 120}
    r1, r2 = se.ratios(small), se.ratios(big)
    assert r1 and r2
    for k in r1:
        assert r1[k] == pytest.approx(r2[k], rel=1e-9), f"{k} 未随样本规模保持不变"


def test_ratios_without_sample_returns_empty():
    assert se.ratios({"limit_down": 5}) == {}


# ── 3. 只在极值区表态 / 其余弃权 ─────────────────────────────────

def test_trigger_on_extreme_panic(cal_file):
    cal_file(_cal(_feat("limit_down_ratio", 0.334)))
    r = se.panic_reversal({"limit_down": 95, "up_count": 120, "down_count": 1500,
                           "flat_count": 20, "touch_down": 0})
    assert r["triggered"] is True
    assert r["abstain"] is False
    assert r["prob"] == pytest.approx(0.667, abs=1e-6)
    assert r["base_rate"] == pytest.approx(0.4651, abs=1e-6)
    assert r["edge_pp"] == pytest.approx(20.2, abs=0.1)
    assert r["hits"][0]["n"] == 78 and r["hits"][0]["z"] == 3.57
    assert "统计概率" in r["statement"]


def test_abstain_on_normal_day(cal_file):
    cal_file(_cal(_feat("limit_down_ratio", 0.334)))
    r = se.panic_reversal({"limit_down": 2, "up_count": 800, "down_count": 700,
                           "flat_count": 50, "touch_down": 1})
    assert r["triggered"] is False
    assert r["abstain"] is True
    assert r["prob"] is None and r["edge_pp"] is None
    assert "不表态" in r["statement"]


def test_non_publishable_feature_never_triggers(cal_file):
    """样本不足/不显著的特征必须被忽略——这是「有依据才说话」的硬门槛。"""
    cal_file(_cal(_feat("limit_down_ratio", 0.001, pub=False)))
    r = se.panic_reversal({"limit_down": 999, "up_count": 1, "down_count": 1,
                           "flat_count": 0})
    assert r["triggered"] is False
    assert r["hits"] == []


def test_missing_indicator_does_not_trigger(cal_file):
    cal_file(_cal(_feat("limit_down_ratio", 0.334)))
    # 缺 limit_down → 占比算不出来 → 不得触发
    r = se.panic_reversal({"up_count": 100, "down_count": 1500, "flat_count": 20})
    assert r["triggered"] is False


def test_strength_hint_is_labelled_as_weak(cal_file):
    cal_file(_cal(_feat("limit_down_ratio", 0.334)))
    r = se.panic_reversal({"up_count": 800, "down_count": 700, "flat_count": 50,
                           "touch_down": 30})
    assert r["strength_hint"] is not None
    assert "弱信号" in r["strength_hint"]["hint"]
    assert "仅风险提示" in r["strength_hint"]["hint"]


# ── 4. 与引擎的接线 ─────────────────────────────────────────────

def test_forecast_next_day_exposes_edge_key():
    r = sf.forecast_next_day({"zt_fail_ratio": 15.0, "connect_hl": 6.0,
                              "limit_down": 3.0, "up_count": 800,
                              "down_count": 700, "flat_count": 50})
    assert "edge" in r, "forecast_next_day 必须暴露 edge（极值信号层）"
    assert isinstance(r["edge"], dict)
    assert "abstain" in r["edge"] and "triggered" in r["edge"]


def test_forecast_empty_input_edge_is_none():
    assert sf.forecast_next_day({})["edge"] is None


# ── 5. 生产校准件自身必须站得住 ─────────────────────────────────

def test_shipped_calibration_exists_and_is_evidence_backed():
    """校准件**一旦本机存在**，其每个可发布特征都必须真的显著（z≥1.96）。

    ⚠️ 事实澄清（2026-09-17）：该校准件位于 ``data/`` 下、被 ``.gitignore`` 忽略，
    **并不随仓库分发**（旧 docstring 写「随仓库发布」与事实不符）。因此缺失时只能
    skip；但只要它存在，就必须经得起检验——这条是防「本地改过口径却没过校验」的闸。
    """
    if not os.path.exists(CAL_PATH):
        pytest.skip("校准件未生成（运行 scripts/calibrate_sentiment_edge.py）")
    cal = json.load(open(CAL_PATH, encoding="utf-8"))
    assert cal.get("base_next_day_up_rate") is not None
    pub = {k: v for k, v in cal["features"].items() if v.get("publishable")}
    assert pub, "校准件里没有任何可发布特征，等于该层失效"
    for k, v in pub.items():
        wf = v["walk_forward"]
        assert wf["trigger_days"] >= cal["min_trigger_samples"], f"{k} 样本不足却标记可发布"
        assert abs(wf["z"]) >= 1.96, f"{k} 不显著却标记可发布（z={wf['z']}）"
        assert wf["up_rate"] > cal["base_next_day_up_rate"], f"{k} 边际方向不对"


def test_shipped_calibration_uses_ratio_features_only():
    """尺度无关铁律：特征必须是占比类，不得回到绝对家数阈值。

    同上一处：校准件未随仓分发，缺失时 skip；存在则必须全为 ``*_ratio``。（2026-09-17）
    """
    if not os.path.exists(CAL_PATH):
        pytest.skip("校准件未生成")
    cal = json.load(open(CAL_PATH, encoding="utf-8"))
    for k in cal["features"]:
        assert k.endswith("_ratio"), f"特征 {k} 不是占比类，会与采样规模错配"


def test_calibration_script_has_no_lookahead():
    """源码守卫：阈值只允许用第 i 天之前的数据（walk-forward），不得用未来信息。

    历史教训：把全样本分位数当阈值再回测，会得到虚假的显著性。
    """
    src = open(CAL_SCRIPT, encoding="utf-8").read()
    assert "hist[:i]" in src, "阈值必须只用过去数据 hist[:i]"
    assert "quantile(Q)" in src
    tree = ast.parse(src)
    fns = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert "main" in fns
    # 目标可以使用未来（y1 = 次日收益是标签），但阈值段不得出现 shift(-1) 参与分位计算
    thr_block = src[src.index("for i in range(WARMUP"):src.index("# 触发日的次日结果")]
    assert "shift(-1)" not in thr_block, "阈值计算段混入了未来信息"


def test_no_absolute_count_thresholds_in_edge_layer():
    """新增信号层不得引入绝对家数阈值（本项目历史数据的家数被低估约 3 倍）。"""
    src = open(os.path.join(ROOT, "modules", "sentiment_edge.py"), encoding="utf-8").read()
    assert "limit_down > " not in src and "limit_up > " not in src
    assert "占比" in src

# ── 7. 「不知道」不等于「没有」（2026-09-10 修） ─────────────────
#   关键指标全缺时，ratios() 返回空 → 所有特征被跳过 → 若直接走「未触发」分支，
#   就会把「没数据」说成「未进入历史极值区间」——把未知包装成结论。

def test_missing_key_indicators_reports_unknown_not_below(cal_file):
    """指标全缺时必须说「无法判定」，不得说「未进入极值区间」。"""
    cal_file(_cal(_feat("limit_down_ratio", 0.3342)))
    r = se.panic_reversal({})                      # 什么都没给
    assert r["available"] is True
    assert r["triggered"] is False
    assert r["evaluated"] is False, "指标缺失时应标记为「没看过」，而非「看了没到」"
    assert r["abstain"] is True
    assert "无法判定" in r["statement"]
    assert "未进入历史极值区间" not in r["statement"], (
        "指标缺失被当成了「未进入极值」——把未知包装成了结论"
    )


def test_below_threshold_marks_evaluated_true(cal_file):
    """拿到了值、未达阈值 → evaluated=True，才可以说「未进入极值区间」。"""
    cal_file(_cal(_feat("limit_down_ratio", 0.3342)))
    r = se.panic_reversal({"up_count": 2000, "down_count": 2500, "limit_down": 5})
    assert r["evaluated"] is True
    assert r["triggered"] is False
    assert r["abstain"] is True
    assert "未进入历史极值区间" in r["statement"]
    assert "无法判定" not in r["statement"]


def test_triggered_day_is_evaluated(cal_file):
    """触发日同样属于「看过了」。"""
    cal_file(_cal(_feat("limit_down_ratio", 0.3342)))
    r = se.panic_reversal({"up_count": 500, "down_count": 4300, "limit_down": 990})
    assert r["triggered"] is True
    assert r["evaluated"] is True


def test_every_return_branch_of_panic_reversal_carries_evaluated():
    """不变量守卫（AST）：panic_reversal 的每个 return 分支都必须带 evaluated。

    否则新增分支时容易漏掉，页面就会把「没带标志」当成「未触发」展示，
    重演「把未知说成没有」的老毛病。
    """
    src = open(se.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    fn = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "panic_reversal":
            fn = node
    assert fn is not None, "未找到 panic_reversal"

    returns = [n for n in ast.walk(fn) if isinstance(n, ast.Return)]
    assert returns, "panic_reversal 没有 return 分支？解析逻辑已失效"
    missing = []
    for r in returns:
        call = r.value
        assert isinstance(call, ast.Call), f"第 {r.lineno} 行 return 不是 dict(...) 调用"
        keys = {kw.arg for kw in call.keywords}
        if "evaluated" not in keys:
            missing.append(r.lineno)
    assert not missing, f"这些 return 分支缺少 evaluated 字段：{missing} 行"

# ── 8. 校准件必须随仓库发布 + 不可用时页面不能默不作声 ─────────────
#   背景（2026-09-10）：校准件原先只写 data/，而 data/ 被 .gitignore 忽略 →
#   换机器 / 新克隆后这层会「静默消失」（模块降级为 available=False，页面连一句提示都没有）。

def test_calibration_falls_back_to_reports_when_data_missing(tmp_path, monkeypatch):
    """data/ 缺失时必须回退到 reports/ 里随仓库发布的那份，能力不丢。"""
    import shutil

    data_p = tmp_path / "cal_data.json"
    rep_p = tmp_path / "cal_reports.json"
    shutil.copyfile(CAL_PATH, data_p)          # 用真实校准件做样本
    shutil.copyfile(CAL_PATH, rep_p)

    monkeypatch.setattr(se, "CANDIDATE_PATHS", [str(data_p), str(rep_p)])
    monkeypatch.delenv(se.ENV_PATH, raising=False)
    se._cache.update(path=None, mtime=None, data=None)

    assert se.calibration_path() == str(data_p)
    assert se.load_calibration().get("available") is True

    data_p.unlink()                            # 模拟「另一台机器没有 data/」
    se._cache.update(path=None, mtime=None, data=None)
    assert se.calibration_path() == str(rep_p), "data/ 缺失时未回退到 reports/"
    assert se.load_calibration().get("available") is True


def test_both_calibration_copies_missing_degrades_gracefully(tmp_path, monkeypatch):
    monkeypatch.setattr(se, "CANDIDATE_PATHS",
                        [str(tmp_path / "a.json"), str(tmp_path / "b.json")])
    monkeypatch.delenv(se.ENV_PATH, raising=False)
    se._cache.update(path=None, mtime=None, data=None)
    r = se.panic_reversal({"up_count": 100, "down_count": 200, "limit_down": 300})
    assert r["available"] is False and r["abstain"] is True
    assert r["evaluated"] is False


def test_reports_calibration_mirror_is_shipped_and_in_sync():
    """随仓库发布的那份必须存在，且与 data/ 版本内容一致（防只更新一处）。"""
    mirror = os.path.join(ROOT, "reports", "sentiment_edge_calibration.json")
    assert os.path.exists(mirror), (
        "reports/sentiment_edge_calibration.json 缺失 → 换机器后情绪极值层会静默失效"
    )
    if os.path.exists(CAL_PATH):
        a = json.load(open(CAL_PATH, encoding="utf-8"))
        b = json.load(open(mirror, encoding="utf-8"))
        assert a == b, "data/ 与 reports/ 两份校准件不一致（改了要同时重新生成）"


# ── 9. 全字段契约守卫（2027-01-02，针对 mutmut 幸存集中区）────────────────
#   此前测试只断言 1~2 个关键字段，导致 panic_reversal(106) / load_calibration(32)
#   的键名改写、键删除、缓存条件退化、数值边界变异全部存活。这里把四个返回分支与
#   校准件缓存三元组钉死到「精确键集 + 精确值」，不让静默契约漂移逃过守卫。

_PANIC_KEYS = {"available", "triggered", "evaluated", "hits", "prob", "base_rate",
               "edge_pp", "strength_hint", "abstain", "statement", "ratios"}
_UNAVAILABLE_KEYS = (_PANIC_KEYS - {"ratios"}) | {"reason"}
_HIT_KEYS = {"key", "name", "value", "threshold", "prob", "n", "z", "why"}
_STRENGTH_KEYS = {"ic", "value", "hint"}
_STRENGTH_IC = 0.1556
_STRENGTH_HINT = "次日波动可能偏大（弱信号 IC≈0.16，仅风险提示）"


@pytest.fixture(autouse=True)
def _isolate_se_cache(monkeypatch):
    """每例重置模块级 mtime 缓存，避免测试间污染并让缓存契约可独立断言。"""
    monkeypatch.setattr(se, "_cache", {"path": None, "mtime": None, "data": None})


def _cal_full(features, base=0.4651, sic=_STRENGTH_IC):
    c = _cal(features, base=base)
    if sic is None:
        c["strength_ic"] = {}
    return c


def _feat_full(key, thr, pub=True, up_rate=0.667, n=78, z=3.57,
               name=None, why="panic reversal"):
    f = _feat(key, thr, pub=pub, up_rate=up_rate, n=n, z=z)[key]
    f["name"] = name or key
    f["why"] = why
    return {key: f}


# ── 9.1 load_calibration 三条返回路径 + 缓存三元组 ─────────────────────

def test_load_calibration_missing_full_contract(tmp_path, monkeypatch):
    """校准件不存在：精确键集 + 精确 reason + 不写缓存。"""
    p = tmp_path / "nope.json"
    monkeypatch.setenv(se.ENV_PATH, str(p))
    r = se.load_calibration()
    assert set(r) == {"available", "reason"}
    assert r["available"] is False
    assert r["reason"] == f"校准件不存在：{p}；请先运行 scripts/calibrate_sentiment_edge.py"
    assert se._cache == {"path": None, "mtime": None, "data": None}


def test_load_calibration_struct_bad_full_contract(cal_file):
    """缺 features：精确 reason 文案，不得改键名或大小写。"""
    cal_file({"hello": 1})
    r = se.load_calibration()
    assert set(r) == {"available", "reason"}
    assert r["available"] is False
    assert r["reason"] == "校准件结构异常（缺 features 字段）"
    assert se._cache["data"] is None


def test_load_calibration_read_failure_full_contract(tmp_path, monkeypatch, caplog):
    """损坏 JSON：精确键集 + 异常文案进 reason + 告警参数带真实 exc。"""
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    monkeypatch.setenv(se.ENV_PATH, str(p))
    with caplog.at_level(logging.WARNING, logger=se.logger.name):
        r = se.load_calibration()
    assert set(r) == {"available", "reason"}
    assert r["available"] is False
    assert r["reason"].startswith("校准件读取失败：")
    recs = [x for x in caplog.records if "校准件读取失败" in x.getMessage()]
    assert recs, "校准件损坏必须留 warning"
    assert recs[0].getMessage().startswith("[sentiment_edge] 校准件读取失败:")
    assert len(recs[0].args) == 1 and str(recs[0].args[0]) in r["reason"]
    assert se._cache["data"] is None


def test_load_calibration_cache_identity_and_mtime_invalidation(cal_file, monkeypatch):
    """命中缓存返回同一对象；mtime 变化必须重读，缓存三元组精确到 path/mtime/data。"""
    payload = _cal_full(_feat_full("limit_down_ratio", 0.334, name="跌停占比"))
    payload["features"]["limit_down_ratio"]["name"] = "跌停占比"
    p = cal_file(payload)
    monkeypatch.setenv(se.ENV_PATH, str(p))
    mtime = os.path.getmtime(p)

    r1 = se.load_calibration()
    assert r1["available"] is True
    assert set(r1) == set(payload) | {"available"}
    assert r1["features"]["limit_down_ratio"]["name"] == "跌停占比"  # UTF-8 读盘
    assert se._cache == {"path": str(p), "mtime": mtime, "data": r1}
    assert se._cache["data"] is r1

    r2 = se.load_calibration()
    assert r2 is r1, "同 path 同 mtime 必须命中同一缓存对象"

    payload["tag"] = "v2"
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.utime(p, (mtime + 10, mtime + 10))
    r3 = se.load_calibration()
    assert r3 is not r1 and r3["tag"] == "v2", "mtime 变化必须重读"
    assert se._cache["data"] is r3
    assert se._cache["mtime"] == os.path.getmtime(p)


def test_load_calibration_cache_path_switch_same_mtime(tmp_path, monkeypatch):
    """不同 path 即使 mtime 相同也不得复用缓存（防 path 条件被退化）。"""
    p1, p2 = tmp_path / "c1.json", tmp_path / "c2.json"
    c1 = _cal_full(_feat_full("limit_down_ratio", 0.334))
    c2 = dict(c1, tag="p2")
    for p, obj in ((p1, c1), (p2, c2)):
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        os.utime(p, (1700000000.0, 1700000000.0))
    monkeypatch.setenv(se.ENV_PATH, str(p1))
    r1 = se.load_calibration()
    monkeypatch.setenv(se.ENV_PATH, str(p2))
    r2 = se.load_calibration()
    assert r2 is not r1 and r2["tag"] == "p2"
    assert se._cache["path"] == str(p2)


# ── 9.2 panic_reversal 四条返回分支全字段 ───────────────────────────────

def test_panic_reversal_unavailable_full_contract(tmp_path, monkeypatch):
    """校准件缺失分支：11 个键逐字核对，reason 透传 load_calibration。"""
    p = tmp_path / "nope.json"
    monkeypatch.setenv(se.ENV_PATH, str(p))
    r = se.panic_reversal({"limit_down": 90, "up_count": 100})
    assert set(r) == _UNAVAILABLE_KEYS
    assert r == dict(
        available=False, triggered=False, evaluated=False, hits=[], prob=None,
        base_rate=None, edge_pp=None, strength_hint=None, abstain=True,
        statement="情绪极值信号校准件不可用，本次不做方向表态。",
        reason=f"校准件不存在：{p}；请先运行 scripts/calibrate_sentiment_edge.py",
    )


def test_panic_reversal_unavailable_empty_reason_when_cal_omits_it(monkeypatch):
    """cal 不带 reason 时兜底空串，不得变成 None 或占位串。"""
    monkeypatch.setattr(se, "load_calibration", lambda: {"available": False})
    r = se.panic_reversal({})
    assert set(r) == _UNAVAILABLE_KEYS and r["reason"] == ""


def test_panic_reversal_no_evaluable_full_contract(cal_file):
    """无可判定特征：evaluated=False，但 ratios / strength_hint / base_rate 如实带出。"""
    cal_file(_cal_full(_feat_full("limit_down_ratio", None)))
    r = se.panic_reversal({"up_count": 100, "down_count": 100, "touch_down": 5})
    assert set(r) == _PANIC_KEYS
    assert r == dict(
        available=True, triggered=False, evaluated=False, hits=[], prob=None,
        base_rate=0.4651, edge_pp=None,
        strength_hint=dict(ic=_STRENGTH_IC, value=2.5, hint=_STRENGTH_HINT),
        abstain=True,
        statement=("当日关键情绪指标缺失（跌停 / 触及跌停家数，或涨跌家数不全），"
                   "**本次无法判定**是否处于历史极值区间，故不做任何方向表态。"),
        ratios={"touch_down_ratio": 2.5},
    )


def test_panic_reversal_evaluated_not_triggered_full_contract(cal_file):
    """已判定但未达阈值：evaluated=True，strength_hint 为 None（不是空串）。"""
    cal_file(_cal_full(_feat_full("limit_down_ratio", 0.334)))
    r = se.panic_reversal({"up_count": 800, "down_count": 700, "flat_count": 50,
                           "limit_down": 2, "touch_down": 5})
    assert set(r) == _PANIC_KEYS
    assert r == dict(
        available=True, triggered=False, evaluated=True, hits=[], prob=None,
        base_rate=0.4651, edge_pp=None,
        strength_hint=dict(ic=_STRENGTH_IC, value=0.3226, hint=_STRENGTH_HINT),
        abstain=True,
        statement=("当日情绪未进入历史极值区间：**次日方向无统计边际，本模块不表态**"
                   "（现有情绪评分与次日收益 IC≈0，经全历史检验无法超越基准率）。"),
        ratios={"limit_down_ratio": 0.129, "touch_down_ratio": 0.3226},
    )


def test_panic_reversal_triggered_full_contract_multi_hits(cal_file):
    """多特征命中：命中明细键集、均值概率、1 位边际、4 位四舍五入、名称拼接全钉死。"""
    features = {}
    features.update(_feat_full("not_pub", 0.001, pub=False))  # 低阈值但不可发布 → 跳过且其后仍继续
    features["no_thr"] = dict(_feat_full("no_thr", 0.001)["no_thr"])
    del features["no_thr"]["production_threshold"]           # 缺阈值 → 跳过且其后仍继续
    # 首个命中特征故意缺 name / why → 验证 cfg.get("name", key) / cfg.get("why", "") 默认值
    features.update(_feat_full("limit_down_ratio", 0.334, up_rate=0.667))
    for k in ("name", "why"):
        del features["limit_down_ratio"][k]
    features.update(_feat_full("touch_down_ratio", 0.001, up_rate=0.66666, n=100, z=2.5,
                               name="触及跌停", why="强平"))
    cal_file(_cal_full(features))
    r = se.panic_reversal({"up_count": 100, "down_count": 1500, "flat_count": 20,
                           "limit_down": 95, "touch_down": 30})
    assert set(r) == _PANIC_KEYS
    assert len(r["hits"]) == 2
    assert all(set(h) == _HIT_KEYS for h in r["hits"])
    assert r["hits"][0] == dict(key="limit_down_ratio", name="limit_down_ratio",
                                value=round(95 / 1620 * 100, 4), threshold=0.334,
                                prob=0.667, n=78, z=3.57, why="")
    assert r["hits"][1] == dict(key="touch_down_ratio", name="触及跌停",
                                value=round(30 / 1620 * 100, 4), threshold=0.001,
                                prob=0.66666, n=100, z=2.5, why="强平")
    prob = round((0.667 + 0.66666) / 2, 4)      # 0.6668（sum/len，round 4 位）
    edge = round((0.66683 - 0.4651) * 100, 1)   # 20.2（1 位小数，非 20.17）
    assert r["prob"] == prob == 0.6668
    assert r["base_rate"] == 0.4651
    assert r["edge_pp"] == edge == 20.2
    assert r["available"] is True and r["triggered"] is True
    assert r["evaluated"] is True and r["abstain"] is False
    assert set(r["strength_hint"]) == _STRENGTH_KEYS
    assert r["strength_hint"] == dict(ic=_STRENGTH_IC,
                                      value=round(30 / 1620 * 100, 4),
                                      hint=_STRENGTH_HINT)
    assert r["ratios"] == {"limit_down_ratio": round(95 / 1620 * 100, 4),
                           "touch_down_ratio": round(30 / 1620 * 100, 4)}
    assert r["statement"] == (
        "⚠️ **恐慌出清反弹信号触发**（limit_down_ratio、触及跌停 达历史前 10% 分位）："
        f"历史上该形态次日上涨概率 {prob:.1%}，基准 {0.4651:.1%}，"
        f"边际 +{edge}pp（样本 78 天，z=3.57）。"
        "注意：这是**统计概率**，不是确定性预测。"
    )


def test_panic_reversal_threshold_boundary_is_inclusive(cal_file):
    """v == threshold 必须触发（>= 而非 >）。"""
    cal_file(_cal_full(_feat_full("limit_down_ratio", 50.0, up_rate=0.667)))
    r = se.panic_reversal({"up_count": 100, "down_count": 100, "limit_down": 100})
    assert r["triggered"] is True
    assert r["hits"][0]["value"] == 50.0 and r["hits"][0]["threshold"] == 50.0


@pytest.mark.parametrize("sic,touch_down,expected", [
    (None, 30, None),                       # 缺 ic 不得因 or 退化而产出提示
    (_STRENGTH_IC, None, None),             # 缺 touch_down 不得产出提示
    (_STRENGTH_IC, 0, None),                # 真 0 不产提示（>0 非 >=0）
    (_STRENGTH_IC, 1, dict(ic=_STRENGTH_IC, value=1.0, hint=_STRENGTH_HINT)),
])
def test_panic_reversal_strength_hint_guard_matrix(cal_file, sic, touch_down, expected):
    """波动风险提示的 and / >0 门控四象限。"""
    cal_file(_cal_full(_feat_full("limit_down_ratio", 100.0), sic=sic))
    today = {"up_count": 100, "down_count": 0, "flat_count": 0}
    if touch_down is not None:
        today["touch_down"] = touch_down
    r = se.panic_reversal(today)
    assert r["strength_hint"] == expected


def test_panic_reversal_explicit_sample_override(cal_file):
    """显式 sample 覆盖 day_sample(today)，不得被退化成 None。"""
    cal_file(_cal_full(_feat_full("limit_down_ratio", 0.334, up_rate=0.667)))
    r = se.panic_reversal({"limit_down": 10}, sample=100)
    assert r["triggered"] is True
    assert r["ratios"] == {"limit_down_ratio": 10.0}
    assert r["hits"][0]["value"] == 10.0


# ── 10. load_calibration 上游路径与非 dict 载荷边界（2027-01-02）────────────

def test_calibration_path_defaults_to_first_candidate_for_error_hint(
        tmp_path, monkeypatch):
    """两个候选都不存在时报错路径须指向 CANDIDATE_PATHS[0]，而非第二个。"""
    monkeypatch.setattr(se, "CANDIDATE_PATHS",
                        [str(tmp_path / "a.json"), str(tmp_path / "b.json")])
    monkeypatch.delenv(se.ENV_PATH, raising=False)
    assert se.calibration_path() == str(tmp_path / "a.json")
    r = se.load_calibration()
    assert set(r) == {"available", "reason"}
    assert r["reason"] == (
        f"校准件不存在：{tmp_path / 'a.json'}；请先运行 scripts/calibrate_sentiment_edge.py"
    )


def test_load_calibration_rejects_non_dict_json_payload(cal_file):
    """合法 JSON 但不是 dict（如数组）→ 结构异常、不写缓存、不抛。"""
    cal_file([])
    r = se.load_calibration()
    assert set(r) == {"available", "reason"}
    assert r["available"] is False
    assert r["reason"] == "校准件结构异常（缺 features 字段）"
    assert se._cache["data"] is None


# ── 11. ratios / day_sample / panic_reversal 剩余变异体收口（2027-01-02）────

def test_ratios_exact_four_key_contract_and_column_mapping():
    """四列各自独立映射：精确输出键集 + 精确值，钉死 key/col 字符串不被改写。"""
    today = {"up_count": 100, "down_count": 300, "flat_count": 100,
             "limit_down": 10, "touch_down": 20, "limit_up": 30, "hb_wave10": 40}
    r = se.ratios(today)                     # 分母 = 500
    assert set(r) == {"limit_down_ratio", "touch_down_ratio",
                      "limit_up_ratio", "hb_wave_ratio"}
    assert r == {"limit_down_ratio": 2.0, "touch_down_ratio": 4.0,
                 "limit_up_ratio": 6.0, "hb_wave_ratio": 8.0}
    # 显式 sample 覆盖：分母只由 sample 决定，不重算 day_sample
    assert se.ratios(today, sample=200) == {
        "limit_down_ratio": 5.0, "touch_down_ratio": 10.0,
        "limit_up_ratio": 15.0, "hb_wave_ratio": 20.0,
    }


def test_day_sample_accepts_single_count():
    """有效样本数为 1 时仍是合法正分母（s>0 而非 s>1）。"""
    assert se.day_sample({"up_count": 1}) == 1
    assert se.day_sample({"down_count": 1, "flat_count": 0}) == 1
    assert se.day_sample({"up_count": "1", "down_count": 0}) == 1


# panic_reversal 250/259 为不可观测等价：触发分支 hits 非空 → prob 恒为有限 float；
# base 非 None 时三条条件全 True；base 为 None 时原版与两变异版均在 statement 的
# f"基准 {base:.1%}" 处抛同一 TypeError，故无任何输入可区分三者，不构造无效用例。





# ── 10. calibration_summary 全字段契约（消 108 个 no tests 变异体） ─────────

def test_calibration_summary_available_exact_contract(monkeypatch):
    """可用校准件：精确输出键集 + 每个字段精确值，钉死键名/映射与文案。"""
    payload = {
        "available": True,
        "generated_at": "2026-09-10 00:00:00",
        "method": "walk-forward",
        "base_next_day_up_rate": 0.4651,
        "date_range": ["2020-04-20", "2026-09-02"],
        "universe_note": "全A非ST",
        "strength_ic": {"touch_down_ratio": 0.1556},
        "strength_note": "仅统计概率",
        "features": {
            "f1": {"name": "跌停占比", "production_threshold": 0.08,
                   "walk_forward": {"up_rate": 0.667}, "by_year": {"2024": 0.61},
                   "why": "恐慌极值", "publishable": True},
            "f2": {"name": "触跌占比", "production_threshold": 0.12,
                   "walk_forward": {"up_rate": 0.71}, "by_year": {"2025": 0.63},
                   "why": "次级极值", "publishable": False},
        },
    }
    monkeypatch.setattr(se, "load_calibration", lambda: payload)
    out = se.calibration_summary()
    assert set(out) == {
        "available", "generated_at", "method", "base_next_day_up_rate",
        "date_range", "universe_note", "strength_ic", "strength_note", "features",
    }
    assert out == {
        "available": True,
        "generated_at": "2026-09-10 00:00:00",
        "method": "walk-forward",
        "base_next_day_up_rate": 0.4651,
        "date_range": ["2020-04-20", "2026-09-02"],
        "universe_note": "全A非ST",
        "strength_ic": {"touch_down_ratio": 0.1556},
        "strength_note": "仅统计概率",
        "features": {
            "f1": {"name": "跌停占比", "threshold": 0.08,
                   "walk_forward": {"up_rate": 0.667}, "by_year": {"2024": 0.61},
                   "why": "恐慌极值", "publishable": True},
            "f2": {"name": "触跌占比", "threshold": 0.12,
                   "walk_forward": {"up_rate": 0.71}, "by_year": {"2025": 0.63},
                   "why": "次级极值", "publishable": False},
        },
    }


def test_calibration_summary_unavailable_exact_contract(monkeypatch):
    """不可用路径：精确两键 + reason 原样透传；缺 reason 时为空串。"""
    monkeypatch.setattr(
        se, "load_calibration",
        lambda: {"available": False, "reason": "校准件不存在：/tmp/x.json"},
    )
    assert se.calibration_summary() == {
        "available": False, "reason": "校准件不存在：/tmp/x.json",
    }
    monkeypatch.setattr(se, "load_calibration", lambda: {"available": False})
    assert se.calibration_summary() == {"available": False, "reason": ""}


def test_calibration_summary_features_empty_or_missing(monkeypatch):
    """features 为 None / 缺失 / 空 dict 时，输出 features 一律为 {}（不抛、不 None）。"""
    base = {
        "available": True, "generated_at": "2026-09-10", "method": "walk-forward",
        "base_next_day_up_rate": 0.4651, "date_range": ["2020-04-20", "2026-09-02"],
        "universe_note": "全A非ST", "strength_ic": {"touch_down_ratio": 0.1556},
        "strength_note": "仅统计概率",
    }
    for extra in ({"features": None}, {}, {"features": {}}):
        monkeypatch.setattr(se, "load_calibration", lambda d=dict(base, **extra): d)
        out = se.calibration_summary()
        assert out["available"] is True
        assert out["features"] == {}
