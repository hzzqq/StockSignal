# -*- coding: utf-8 -*-
"""
tests/test_calibration.py — 仓位刻度反向校准的规则守卫（离线、确定性）

为何存在：
    calibration.py 会用回测数据「反推」decision.py 的 CYCLE_ADJ 常数。这个能力
    一旦失控（自动改规则 / 小样本拟合 / 调节量无界）就会把噪音当信号写进系统，
    比当初拍脑袋的常数更危险。所以必须锁死三条设计铁律：
        T1 只出建议不自动改规则：as_patch() 只返回 dict，绝不写 decision.py；
        T2 调节量有界：sug_delta 被 clamp 在 ±MAX_DELTA，样本再极端也不越界；
        T3 小样本不表态：样本 <strong_samples 或调节量在噪音阈值内 → actionable=False。
    另锁计算口径：中性不计入 n_call、avg_realized 驱动 sug_delta 的符号与幅度。

运行：pytest tests/test_calibration.py -q
"""

from __future__ import annotations

from pathlib import Path

import modules.calibration as _cal
import modules.decision_track as _track


def _read_decision_src() -> str:
    """读 decision.py 源码（apply_patch 的写回目标，经 __file__ 解析）。"""
    from modules import decision as _dec
    return Path(_dec.__file__).read_text(encoding="utf-8")


# ───────────────────────── 构造离線样本 ─────────────────────────
def _rec(date: str, cycle: str, bias: str, pct: int, realized: float | None):
    """造一条预测记录（hit 按方向一致性算出，与 decision_track 口径一致）。"""
    hit = None
    if realized is not None:
        d = {"偏多": 1, "偏空": -1, "中性": 0}.get(bias, 0)
        a = 1 if realized > 0 else (-1 if realized < 0 else 0)
        hit = None if d == 0 else (d == a)
    return {"date": date, "temp": 50, "cycle": cycle, "bias": bias,
            "pct": pct, "realized": realized, "hit": hit}


def _seed(monkeypatch, recs):
    """把 decision_track 的数据源换成固定记录，全程离线。"""
    monkeypatch.setattr(_track, "_load", lambda: list(recs))
    monkeypatch.setattr(_track, "_save", lambda r: None)


def _n(n: int, cycle: str, bias: str, pct: int, realized: float, start: int = 1):
    """造 n 条同参数样本（日期递增，保证落盘顺序稳定）。"""
    return [_rec(f"2026-01-{i:02d}", cycle, bias, pct, realized)
            for i in range(start, start + n)]


# ───────────────────────── T3 小样本不表态 ─────────────────────────
def test_below_min_samples_hidden(tmp_path, monkeypatch):
    """样本 <min_samples(8) 连观察行都不展示：1~2 条样本的行只会误导，不如不给。"""
    _seed(monkeypatch, _n(5, "退潮", "偏空", 20, -3.0))
    assert _cal.suggestions() == [], "样本 <8 条的分组应被直接过滤"


def test_small_sample_not_actionable(tmp_path, monkeypatch):
    """样本在观察区间（≥8 但 <20）时出建议行，但明确标记不可采纳。"""
    _seed(monkeypatch, _n(12, "退潮", "偏空", 20, -3.0))
    sug = _cal.suggestions()
    assert sug, "样本 ≥8 条应出观察行"
    row = [s for s in sug if s["group"] == "防守期"][0]
    assert row["n_call"] == 12
    assert row["sug_delta"] < 0, "次日平均跌，调节量应为负"
    assert row["actionable"] is False, "样本 <20 条，不应标记为可采纳"
    assert "样本仅" in row["verdict"]


def test_noise_delta_not_actionable(tmp_path, monkeypatch):
    """样本够但调节量在噪音阈值内（|delta|<2）→ 不值得动手改规则。"""
    # realized=-0.4% → delta = round(2 * -0.4) = -1 → 属噪音
    _seed(monkeypatch, _n(25, "退潮", "偏空", 45, -0.4))
    row = [s for s in _cal.suggestions() if s["group"] == "防守期"][0]
    assert row["sug_delta"] == -1
    assert row["actionable"] is False, "调节量属噪音，不应建议改"
    assert "无需调整" in row["verdict"]


# ───────────────────────── T2 调节量有界 ─────────────────────────
def test_delta_clamped_to_max(tmp_path, monkeypatch):
    """极端样本也不越界：单次校准最多 ±MAX_DELTA 点，防过拟合。"""
    _seed(monkeypatch, _n(30, "退潮", "偏空", 10, -20.0))  # 次日平均暴跌 20%
    row = [s for s in _cal.suggestions() if s["group"] == "防守期"][0]
    assert row["sug_delta"] == -_cal.MAX_DELTA, "应被 clamp 在下限"
    assert row["actionable"] is True, "样本足 + 偏差大 → 可采纳"

    _seed(monkeypatch, _n(30, "主升高潮", "偏多", 90, 20.0))  # 次日平均暴涨 20%
    row = [s for s in _cal.suggestions() if s["group"] == "进攻期"][0]
    assert row["sug_delta"] == _cal.MAX_DELTA, "应被 clamp 在上限"


# ───────────────────────── 计算口径 ─────────────────────────
def test_delta_sign_and_magnitude(tmp_path, monkeypatch):
    """调节量 = 2 × 次日平均涨跌：符号跟随实际方向，幅度按 GAIN 换算。"""
    _seed(monkeypatch, _n(25, "退潮", "偏空", 30, -1.5))  # 平均跌 1.5% → -3 点
    row = [s for s in _cal.suggestions() if s["group"] == "防守期"][0]
    assert row["avg_realized"] == -1.5
    assert row["sug_delta"] == -3
    assert row["cur_adj"] is not None, "防守期应能取到当前 CYCLE_ADJ"
    assert row["sug_adj"] == round(row["cur_adj"] + row["sug_delta"], 1)


def test_neutral_not_counted_in_n_call(tmp_path, monkeypatch):
    """中性预测不表态，不计入 n_call 分母（与 summary/by_group 口径一致）。"""
    recs = _n(20, "退潮", "偏空", 30, -2.0) + _n(10, "退潮", "中性", 50, -2.0, start=100)
    _seed(monkeypatch, recs)
    row = [s for s in _cal.suggestions() if s["group"] == "防守期"][0]
    assert row["n_call"] == 20, "中性不表态，不该进分母"
    assert row["n"] == 30, "总记录数仍应统计中性"


def test_edge_is_position_weighted(tmp_path, monkeypatch):
    """暴露收益 = 平均建议仓位/100 × 次日平均实际涨跌，衡量「敢给的仓位值不值」。"""
    _seed(monkeypatch, _n(25, "主升高潮", "偏多", 80, 2.0))
    row = [s for s in _cal.suggestions() if s["group"] == "进攻期"][0]
    assert row["avg_pct"] == 80.0
    assert row["edge"] == round(80 / 100 * 2.0, 3) == 1.6


# ───────────────────────── T1 只出建议，不自动改规则 ─────────────────────────
def test_as_patch_only_contains_actionable(tmp_path, monkeypatch):
    """as_patch 只摊回可采纳的分组，且只改这些分组覆盖的阶段。"""
    from modules import decision as _dec
    # 防守期：25 条、平均跌 2% → delta=-4 → 可采纳
    # 进攻期：仅 3 条、平均涨 5% → 样本不足 → 不采纳
    recs = (_n(25, "退潮", "偏空", 30, -2.0)
            + _n(3, "主升高潮", "偏多", 80, 5.0, start=200))
    _seed(monkeypatch, recs)
    patch = _cal.as_patch()
    assert "退潮" in patch, "可采纳的防守期应摊回退潮阶段"
    assert "主升高潮" not in patch, "样本不足的分组不应出现在补丁里"
    assert patch["退潮"] == int(_dec.CYCLE_ADJ["退潮"]) - 4


def test_as_patch_never_writes_decision(tmp_path, monkeypatch):
    """铁律：as_patch 绝不修改 decision.CYCLE_ADJ（只返回 dict，落地由人决定）。"""
    from modules import decision as _dec
    before = dict(_dec.CYCLE_ADJ)
    _seed(monkeypatch, _n(25, "退潮", "偏空", 30, -2.0))
    _cal.as_patch()
    assert dict(_dec.CYCLE_ADJ) == before, "调用 as_patch 不得改动 CYCLE_ADJ"


# ───────────────────────── verdict 总览 ─────────────────────────
def test_verdict_ready_threshold(tmp_path, monkeypatch):
    """verdict 按 strong_samples 判定是否可校准，并给出还差多少条。"""
    _seed(monkeypatch, _n(7, "退潮", "偏空", 30, -1.0))
    v = _cal.verdict(strong_samples=20)
    assert v["ready"] is False
    assert v["gap"] == 13
    assert "还需 13 条" in v["msg"]

    _seed(monkeypatch, _n(20, "退潮", "偏空", 30, -1.0))
    v = _cal.verdict(strong_samples=20)
    assert v["ready"] is True
    assert v["gap"] == 0


def test_verdict_spread_not_ready(tmp_path, monkeypatch):
    """全局样本已到 strong_samples，但平摊到 4 组无一达标 → ready 必须为 False。

    防止 verdict 报「可校准」而 as_patch 返回空的自相矛盾（test_verdict_ready_threshold
    只压单组，掩盖了平摊场景）。真实数据会平摊到 4 组，这条才是常态守卫。
    """
    recs = (_n(5, "退潮", "偏空", 20, -3.0)
            + _n(5, "冰点", "偏多", 30, 2.0, start=50)
            + _n(5, "主升高潮", "偏多", 80, 2.0, start=100)
            + _n(5, "修复确认", "偏多", 60, 1.0, start=150))
    _seed(monkeypatch, recs)
    v = _cal.verdict(strong_samples=20)
    assert v["n_call"] == 20, "全局表态 20 条"
    assert v["ready"] is False, "无单组达标 → 不应报可校准"
    assert v["any_actionable"] is False
    assert "各周期样本分散" in v["msg"]


def test_empty_history_is_safe(tmp_path, monkeypatch):
    """无样本时全链路返回空/零，不抛（页面首日不炸是底线）。"""
    _seed(monkeypatch, [])
    v = _cal.verdict()
    assert v["n_call"] == 0 and v["ready"] is False
    assert _cal.suggestions() == []
    assert _cal.as_patch() == {}


# ───────────────────────── _cur_adj / as_patch 降级分支 ─────────────────────────
def test_cur_adj_import_failure_returns_none(monkeypatch):
    """decision 不可导入时 cur_adj=None（优雅降级，不炸）。

    ⚠️ 只把 sys.modules 置 None 不够：`from modules import decision` 会走父包
    属性回退（modules.decision 已绑定为 modules 的属性）照样成功——必须把
    父包属性一并摘掉才真正逼出 ImportError。
    """
    import sys
    monkeypatch.setitem(sys.modules, "modules.decision", None)
    monkeypatch.delattr(sys.modules["modules"], "decision", raising=False)
    assert _cal._cur_adj(["主升高潮"]) is None


def test_cur_adj_no_valid_values(monkeypatch):
    """CYCLE_ADJ 覆盖阶段全是非数值 → 均值取不到 → None。"""
    from modules import decision as _dec
    monkeypatch.setattr(_dec, "CYCLE_ADJ", {"主升高潮": None, "修复确认": "x"})
    assert _cal._cur_adj(["主升高潮", "修复确认"]) is None


def test_as_patch_skips_noise_groups(tmp_path, monkeypatch):
    """样本够但调节量属噪音（|delta|<2）→ as_patch 里被 continue 跳过，补丁为空。"""
    # 25 条、平均跌 0.4% → delta=-1 → actionable=False → 不进补丁
    _seed(monkeypatch, _n(25, "退潮", "偏空", 45, -0.4))
    assert _cal.as_patch() == {}


def test_as_patch_import_failure_returns_empty(monkeypatch):
    """decision 不可导入 → 各阶段 cur=None → 无可写键 → 补丁空（不炸）。"""
    import sys
    _seed(monkeypatch, _n(25, "退潮", "偏空", 30, -2.0))
    monkeypatch.setitem(sys.modules, "modules.decision", None)
    monkeypatch.delattr(sys.modules["modules"], "decision", raising=False)
    assert _cal.as_patch() == {}


# ───────────────────────── apply_patch 落地护栏（S11 闭环） ─────────────────────────
def _actionable_recs(n: int = 25, days_ago: int = 0):
    """造「单组可采纳」样本：进攻期 25 条偏多、平均次日涨 2% → delta=+4。

    days_ago>0 时日期回拨（制造 stale 证据）；=0 用昨天（新鲜）。
    """
    from datetime import date, timedelta
    d = (date.today() - timedelta(days=max(days_ago, 1))).isoformat()
    return [_rec(d, "主升高潮", "偏多", 70, 2.0) for _ in range(n)]


def test_apply_patch_rejects_when_not_ready(tmp_path, monkeypatch):
    """verdict 不 ready（无样本）→ 拒绝落地。"""
    _seed(monkeypatch, [])
    r = _cal.apply_patch(dry_run=True)
    assert r["applied"] is False and r["patch"] == {} and r["changed"] is None
    assert "样本" in r["reason"]


def test_apply_patch_rejects_stale_evidence(tmp_path, monkeypatch):
    """样本够但打分证据陈旧（≥8 天前）→ 必须拒绝，防止陈旧回测污染 CYCLE_ADJ。"""
    _seed(monkeypatch, _actionable_recs(days_ago=30))
    v = _cal.verdict()
    assert v["ready"] is True and v["stale"] is True
    r = _cal.apply_patch(dry_run=False)  # 即便显式要求落地也必须拒绝
    assert r["applied"] is False and r.get("stale") is True


def test_apply_patch_dry_run_never_writes(tmp_path, monkeypatch):
    """dry_run=True（默认）只回显将要改什么，绝不写文件。"""
    from modules import decision as _dec
    _seed(monkeypatch, _actionable_recs())
    src_before = _read_decision_src()
    r = _cal.apply_patch(dry_run=True)
    assert r["applied"] is False and r["dry_run"] is True
    assert r["patch"], "可采纳样本应算出非空补丁"
    assert _read_decision_src() == src_before, "dry_run 不得动 decision.py"


def test_apply_patch_writes_tmp_copy(tmp_path, monkeypatch):
    """真落地：改的是 decision.py 的 __file__ 指向（测试里指到 tmp 副本，绝不写真文件），
    写前备份 .bak、写后追加 calibration_apply.log 到 DATA_DIR（tmp）。"""
    from modules import decision as _dec

    _seed(monkeypatch, _actionable_recs())
    monkeypatch.setattr(_track, "DATA_DIR", str(tmp_path))  # apply_patch 调用时读该常量
    fake = tmp_path / "decision.py"
    real_src = Path(_dec.__file__).read_text(encoding="utf-8")
    fake.write_text(real_src, encoding="utf-8")
    monkeypatch.setattr(_dec, "__file__", str(fake))

    r = _cal.apply_patch(dry_run=False, max_abs=15)
    assert r["applied"] is True, r
    assert r["changed"], "应至少落地一个阶段键"

    new_src = fake.read_text(encoding="utf-8")
    for key, nv in r["changed"].items():
        assert f'"{key}": {nv}' in new_src, f"{key} 应按 {nv} 落盘"
        assert nv == max(-15, min(15, nv)), "落地值必须经 max_abs clamp"
    bak = fake.with_suffix(".py.bak")
    assert bak.exists(), "写前必须备份 .bak"
    assert bak.read_text(encoding="utf-8") == real_src
    log = tmp_path / "calibration_apply.log"
    assert log.exists() and "apply CYCLE_ADJ" in log.read_text(encoding="utf-8")


def test_apply_patch_write_failure_is_caught(tmp_path, monkeypatch):
    """写回失败（如目标文件没有 CYCLE_ADJ 块）→ 捕获并如实返回，不炸、不半写。"""
    from modules import decision as _dec

    _seed(monkeypatch, _actionable_recs())
    monkeypatch.setattr(_track, "DATA_DIR", str(tmp_path))
    fake = tmp_path / "decision_broken.py"
    real_src = Path(_dec.__file__).read_text(encoding="utf-8")
    assert "CYCLE_ADJ = {" in real_src
    fake.write_text(real_src.replace("CYCLE_ADJ = {", "CYCLE_ADJ_RENAMED = {"),
                    encoding="utf-8")
    monkeypatch.setattr(_dec, "__file__", str(fake))

    r = _cal.apply_patch(dry_run=False)
    assert r["applied"] is False
    assert "写回失败" in r["reason"]


# ───────────────────────── 全字段契约守卫（mutation 幸存收口） ─────────────────────────
def test_cur_adj_exact_rounding_and_mean(monkeypatch):
    """阶段 CYCLE_ADJ 均值保留 1 位小数：钉死 round(..., 1) 与除法口径。"""
    from modules import decision as _dec
    monkeypatch.setattr(_dec, "CYCLE_ADJ", {"a": 10, "b": 11, "c": 10})
    assert _cal._cur_adj(["a", "b", "c"]) == 10.3  # 31/3=10.333 → round 1 位
    monkeypatch.setattr(_dec, "CYCLE_ADJ", {"a": 10, "b": 11})
    assert _cal._cur_adj(["a", "b"]) == 10.5


def test_suggest_delta_none_non_numeric_non_finite_full_contract(caplog):
    """None / 非数值 / NaN / ±inf 一律 0 且 logger.warning 文案与参数精确。"""
    import logging
    assert _cal._suggest_delta(None) == 0
    with caplog.at_level(logging.WARNING, logger="modules.calibration"):
        caplog.clear()
        assert _cal._suggest_delta("abc") == 0
        assert [r.getMessage() for r in caplog.records] == [
            "[calibration] avg_realized 非数值 'abc'，按 0 处理",
        ]
        caplog.clear()
        assert _cal._suggest_delta(float("nan")) == 0
        assert _cal._suggest_delta(float("inf")) == 0
        assert _cal._suggest_delta(float("-inf")) == 0
        assert [r.getMessage() for r in caplog.records] == [
            "[calibration] avg_realized 非有限值 nan，按 0 处理",
            "[calibration] avg_realized 非有限值 inf，按 0 处理",
            "[calibration] avg_realized 非有限值 -inf，按 0 处理",
        ]


def test_suggestions_available_exact_13_key_contract(tmp_path, monkeypatch):
    """可采纳行：精确 13 键 + 精确值 + 精确 verdict 文案，type 锁 confidence 为 float。"""
    from modules import decision as _dec
    _seed(monkeypatch, _n(20, "主升高潮", "偏多", 80, 1.0))
    rows = _cal.suggestions()
    assert len(rows) == 1
    r = rows[0]
    cycles = sorted(c for c, g in _track.CYCLE_GROUPS.items() if g == "进攻期")
    cur = round(sum(_dec.CYCLE_ADJ.get(c) for c in cycles) / len(cycles), 1)
    assert set(r) == {
        "group", "cycles", "n_call", "n", "avg_pct", "avg_realized", "edge",
        "cur_adj", "sug_delta", "sug_adj", "confidence", "actionable", "verdict",
    }
    assert r == {
        "group": "进攻期",
        "cycles": cycles,
        "n_call": 20, "n": 20,
        "avg_pct": 80.0, "avg_realized": 1.0, "edge": 0.8,
        "cur_adj": cur, "sug_delta": 2, "sug_adj": round(cur + 2, 1),
        "confidence": 1.0, "actionable": True,
        "verdict": "该周期次日平均涨 1.0%，建议仓位刻度上调 2 点",
    }
    assert type(r["confidence"]) is float


def test_suggestions_noise_short_sample_and_verdict_exact_contract(tmp_path, monkeypatch):
    """噪音 / 样本不足 / 下调 verdict 文案与 actionable/confidence 精确值。"""
    # 25 条、avg_realized=-0.4 → delta=-1 → 噪音不调整；confidence 封顶 1.0
    _seed(monkeypatch, _n(25, "退潮", "偏空", 45, -0.4))
    r = _cal.suggestions()[0]
    assert set(r) == {
        "group", "cycles", "n_call", "n", "avg_pct", "avg_realized", "edge",
        "cur_adj", "sug_delta", "sug_adj", "confidence", "actionable", "verdict",
    }
    assert r["sug_delta"] == -1 and r["actionable"] is False
    assert r["confidence"] == 1.0 and type(r["confidence"]) is float
    assert r["verdict"] == "刻度基本合适，无需调整"

    # 12 条、avg_realized=-3.0 → delta=-5（clamp）→ 样本不足文案
    _seed(monkeypatch, _n(12, "退潮", "偏空", 20, -3.0))
    r2 = _cal.suggestions()[0]
    assert r2["confidence"] == 0.6 and type(r2["confidence"]) is float
    assert r2["verdict"] == "样本仅 12 条（需 ≥20），暂不构成调参依据"

    # 25 条、avg_realized=-2.0 → delta=-4 → 下调文案
    _seed(monkeypatch, _n(25, "退潮", "偏空", 30, -2.0))
    r3 = _cal.suggestions()[0]
    assert r3["actionable"] is True
    assert r3["verdict"] == "该周期次日平均跌 2.0%，建议仓位刻度下调 4 点"


def test_suggestions_confidence_two_decimals_and_edge_none_contract(tmp_path, monkeypatch):
    """confidence 保留 2 位小数；avg_pct / avg_realized 缺失时 edge 为 None（非 ''）。"""
    _seed(monkeypatch, _n(10, "主升高潮", "偏多", 80, 2.0))
    r = _cal.suggestions(strong_samples=30)[0]
    assert r["n_call"] == 10 and r["confidence"] == 0.33

    grouped = [{
        "group": "进攻期", "n": 10, "n_call": 10, "avg_pct": None,
        "avg_realized": 1.0,
    }, {
        "group": "防守期", "n": 10, "n_call": 10, "avg_pct": 50.0,
        "avg_realized": None,
    }]
    monkeypatch.setattr(_track, "by_group", lambda min_samples=0: grouped)
    rows = _cal.suggestions()
    assert len(rows) == 2
    assert rows[0]["edge"] is None and rows[1]["edge"] is None
    assert rows[0]["sug_delta"] == 2 and rows[1]["sug_delta"] == 0


def test_as_patch_multiple_actionable_groups_and_strong_samples_contract(tmp_path, monkeypatch):
    """多组可采纳时全部摊回（continue 非 break）；strong_samples 必须透传。"""
    from modules import decision as _dec
    recs = (_n(25, "主升高潮", "偏多", 80, 2.0)
            + _n(25, "退潮", "偏空", 30, -2.0, start=100))
    _seed(monkeypatch, recs)
    p = _cal.as_patch()
    assert "主升高潮" in p and "退潮" in p
    assert p["主升高潮"] == int(_dec.CYCLE_ADJ["主升高潮"]) + 4
    assert p["退潮"] == int(_dec.CYCLE_ADJ["退潮"]) - 4

    _seed(monkeypatch, _n(12, "主升高潮", "偏多", 80, 2.0))
    assert _cal.as_patch(strong_samples=10) == {
        "主升高潮": int(_dec.CYCLE_ADJ["主升高潮"]) + 4,
        "修复确认": int(_dec.CYCLE_ADJ["修复确认"]) + 4,
    }
    assert _cal.as_patch(strong_samples=20) == {}


def test_verdict_exact_10_key_contract_and_stale_boundary(tmp_path, monkeypatch):
    """verdict 精确 10 键 + 精确 msg + stale 阈值恰好等于 CALIB_STALE_DAYS 时为真。"""
    from datetime import date, timedelta
    _seed(monkeypatch, _n(20, "主升高潮", "偏多", 80, 1.0))
    fresh = (date.today() - timedelta(days=1)).isoformat()
    monkeypatch.setattr(_track, "last_scored_date", lambda: fresh)
    v = _cal.verdict(strong_samples=20)
    assert set(v) == {
        "ready", "any_actionable", "stale", "n_call", "n", "strong_samples",
        "gap", "last_scored_date", "stale_days", "msg",
    }
    assert v == {
        "ready": True, "any_actionable": True, "stale": False,
        "n_call": 20, "n": 20, "strong_samples": 20, "gap": 0,
        "last_scored_date": fresh, "stale_days": 1,
        "msg": "样本已足够，可据下方建议人工校准刻度",
    }
    boundary = (date.today() - timedelta(days=_cal.CALIB_STALE_DAYS)).isoformat()
    monkeypatch.setattr(_track, "last_scored_date", lambda: boundary)
    v2 = _cal.verdict(strong_samples=20)
    assert v2["stale"] is True and v2["stale_days"] == _cal.CALIB_STALE_DAYS
    assert v2["msg"] == (
        f"样本数已够（20 条），但最近一次打分停在 {boundary}"
        f"（{_cal.CALIB_STALE_DAYS} 天前），校准补丁基于陈旧回测；建议先刷新 prediction_log 再校准。"
    )

    recs = (_n(5, "退潮", "偏空", 20, -3.0)
            + _n(5, "冰点", "偏多", 30, 2.0, start=50)
            + _n(5, "主升高潮", "偏多", 80, 2.0, start=100)
            + _n(5, "修复确认", "偏多", 60, 1.0, start=150))
    _seed(monkeypatch, recs)
    monkeypatch.setattr(_track, "last_scored_date", lambda: fresh)
    v3 = _cal.verdict(strong_samples=20)
    assert v3["ready"] is False and v3["gap"] == 0


def test_verdict_last_scored_date_with_time_suffix(tmp_path, monkeypatch):
    """last_scored_date 带时间后缀时只取前 10 位日期算 stale_days。"""
    from datetime import date, timedelta
    _seed(monkeypatch, _actionable_recs())
    suffix = (date.today() - timedelta(days=2)).isoformat() + "T10:00:00"
    monkeypatch.setattr(_track, "last_scored_date", lambda: suffix)
    v = _cal.verdict()
    assert v["last_scored_date"] == suffix
    assert v["stale_days"] == 2 and v["stale"] is False


def _fake_decision_copy(monkeypatch, tmp_path):
    """把 decision.__file__ 指到 tmp 副本，杜绝任何落地测试写真文件。"""
    from modules import decision as _dec
    fake = tmp_path / "decision.py"
    fake.write_text(Path(_dec.__file__).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(_dec, "__file__", str(fake))
    return fake


def test_apply_patch_default_dry_run_and_max_abs_clamp(tmp_path, monkeypatch, caplog):
    """默认 dry_run=True 不写；max_abs=15 clamp；返回键集与 info 日志精确。"""
    import logging
    from modules import decision as _dec
    _seed(monkeypatch, _actionable_recs())
    monkeypatch.setattr(_track, "DATA_DIR", str(tmp_path))
    fake = _fake_decision_copy(monkeypatch, tmp_path)
    before = fake.read_text(encoding="utf-8")
    monkeypatch.setattr(_cal, "as_patch", lambda strong_samples=20: {"主升高潮": 30})

    r = _cal.apply_patch()
    assert set(r) == {"applied", "dry_run", "patch", "reason", "changed"}
    assert r == {
        "applied": False, "dry_run": True, "patch": {"主升高潮": 30},
        "changed": None, "reason": "dry-run，未写入；加 --apply 才真正落地",
    }
    assert fake.read_text(encoding="utf-8") == before

    with caplog.at_level(logging.INFO, logger="modules.calibration"):
        caplog.clear()
        r2 = _cal.apply_patch(dry_run=False, max_abs=15)
    assert set(r2) == {"applied", "changed", "patch", "reason"}
    assert r2 == {
        "applied": True, "changed": {"主升高潮": 15},
        "patch": {"主升高潮": 30}, "reason": "已写入",
    }
    assert [rec.getMessage() for rec in caplog.records] == [
        "[calibration] 已落地 CYCLE_ADJ 补丁: {'主升高潮': 15}",
    ]
    assert f'"主升高潮": {int(_dec.CYCLE_ADJ["主升高潮"])}' in before
    assert '"主升高潮": 15' in fake.read_text(encoding="utf-8")
    assert (tmp_path / "calibration_apply.log").read_text(encoding="utf-8").strip().endswith(
        "apply CYCLE_ADJ {'主升高潮': 15}"
    )


def test_apply_patch_stale_exact_five_key_contract(tmp_path, monkeypatch):
    """陈旧证据拒绝落地：精确 5 键 + reason 与 verdict.msg 一致 + stale=True。"""
    _seed(monkeypatch, _actionable_recs(days_ago=30))
    v = _cal.verdict()
    r = _cal.apply_patch(dry_run=False)
    assert set(r) == {"applied", "reason", "patch", "changed", "stale"}
    assert r == {
        "applied": False, "reason": v["msg"], "patch": {}, "changed": None, "stale": True,
    }
    assert "校准补丁基于陈旧回测" in r["reason"]


def test_apply_patch_empty_patch_exact_four_key_contract(tmp_path, monkeypatch):
    """verdict.ready 但 as_patch 为空 → 精确 4 键 + '无值得采纳的建议'。"""
    _seed(monkeypatch, _actionable_recs())
    monkeypatch.setattr(_cal, "as_patch", lambda strong_samples=20: {})
    r = _cal.apply_patch(dry_run=False)
    assert set(r) == {"applied", "reason", "patch", "changed"}
    assert r == {
        "applied": False, "reason": "无值得采纳的建议", "patch": {}, "changed": None,
    }


def test_apply_patch_no_matching_key_exact_four_key_contract(tmp_path, monkeypatch):
    """补丁键在 decision.py 中找不到 → 精确 4 键 + '无匹配键可改'，不改文件。"""
    from modules import decision as _dec
    _seed(monkeypatch, _actionable_recs())
    monkeypatch.setattr(_track, "DATA_DIR", str(tmp_path))
    fake = tmp_path / "decision.py"
    real_src = Path(_dec.__file__).read_text(encoding="utf-8")
    fake.write_text(real_src.replace('"主升高潮":', '"主升高潮XX":'), encoding="utf-8")
    monkeypatch.setattr(_dec, "__file__", str(fake))
    monkeypatch.setattr(_cal, "as_patch", lambda strong_samples=20: {"主升高潮": 30})
    before = fake.read_text(encoding="utf-8")
    r = _cal.apply_patch(dry_run=False)
    assert set(r) == {"applied", "reason", "patch", "changed"}
    assert r == {
        "applied": False, "reason": "无匹配键可改",
        "patch": {"主升高潮": 30}, "changed": None,
    }
    assert fake.read_text(encoding="utf-8") == before


def test_apply_patch_write_failure_exact_contract_and_log(tmp_path, monkeypatch, caplog):
    """写回失败：精确 4 键 + 精确 reason 与 warning 文案参数。"""
    import logging
    from modules import decision as _dec
    _seed(monkeypatch, _actionable_recs())
    monkeypatch.setattr(_track, "DATA_DIR", str(tmp_path))
    fake = tmp_path / "decision_broken.py"
    real_src = Path(_dec.__file__).read_text(encoding="utf-8")
    fake.write_text(real_src.replace("CYCLE_ADJ = {", "CYCLE_ADJ_RENAMED = {"),
                    encoding="utf-8")
    monkeypatch.setattr(_dec, "__file__", str(fake))
    monkeypatch.setattr(_cal, "as_patch", lambda strong_samples=20: {"主升高潮": 30})
    with caplog.at_level(logging.WARNING, logger="modules.calibration"):
        caplog.clear()
        r = _cal.apply_patch(dry_run=False)
    assert set(r) == {"applied", "reason", "patch", "changed"}
    assert r["applied"] is False and r["patch"] == {"主升高潮": 30} and r["changed"] is None
    assert r["reason"] == "写回失败: substring not found"
    assert [rec.getMessage() for rec in caplog.records] == [
        f"[calibration] apply_patch 写回失败: {r['reason'][len('写回失败: '):]}",
    ]


def test_verdict_gap_message_exact_when_below_strong_samples(tmp_path, monkeypatch):
    """样本不足分支：gap 与 msg 中的「还需 N 条」必须精确一致。"""
    from datetime import date, timedelta
    _seed(monkeypatch, _n(7, "退潮", "偏空", 30, -1.0))
    fresh = (date.today() - timedelta(days=1)).isoformat()
    monkeypatch.setattr(_track, "last_scored_date", lambda: fresh)
    v = _cal.verdict(strong_samples=20)
    assert v["gap"] == 13
    assert v["msg"] == ("样本积累中：已表态 7 条，还需 13 条才能开始校准"
                        "（单组需 ≥20 条）")


def test_as_patch_non_actionable_group_between_two_actionable_groups(tmp_path, monkeypatch):
    """两组可采纳之间夹一个样本不足组：continue 不能退化成 break。"""
    from modules import decision as _dec
    recs = (_n(25, "主升高潮", "偏多", 80, 2.0)
            + _n(3, "高潮分化", "偏空", 40, -1.0, start=100)
            + _n(25, "退潮", "偏空", 30, -2.0, start=200))
    _seed(monkeypatch, recs)
    p = _cal.as_patch()
    assert "主升高潮" in p and "退潮" in p
    assert "高潮分化" not in p
    assert p["主升高潮"] == int(_dec.CYCLE_ADJ["主升高潮"]) + 4
    assert p["退潮"] == int(_dec.CYCLE_ADJ["退潮"]) - 4


def test_suggestions_edge_precision_three_decimals(tmp_path, monkeypatch):
    """暴露收益保留 3 位小数（非 4 位）：精确钉死 round(..., 3)。"""
    grouped = [{"group": "进攻期", "n": 10, "n_call": 10,
                "avg_pct": 33.3, "avg_realized": 0.333}]
    monkeypatch.setattr(_track, "by_group", lambda min_samples=0: grouped)
    r = _cal.suggestions()[0]
    assert r["edge"] == round(33.3 / 100.0 * 0.333, 3) == 0.111


def test_apply_patch_default_max_abs_and_negative_clamp(tmp_path, monkeypatch):
    """默认 max_abs=15（非 16）；下界 clamp 用 -max_abs（非 +max_abs）。"""
    from modules import decision as _dec
    _seed(monkeypatch, _actionable_recs())
    monkeypatch.setattr(_track, "DATA_DIR", str(tmp_path))
    fake = _fake_decision_copy(monkeypatch, tmp_path)
    monkeypatch.setattr(_cal, "as_patch", lambda strong_samples=20: {"主升高潮": 30})
    r = _cal.apply_patch(dry_run=False)
    assert r["applied"] is True and r["changed"] == {"主升高潮": 15}
    assert '"主升高潮": 15' in fake.read_text(encoding="utf-8")

    fake.write_text(Path(_dec.__file__).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(_cal, "as_patch", lambda strong_samples=20: {"主升高潮": -30})
    r2 = _cal.apply_patch(dry_run=False)
    assert r2["applied"] is True and r2["changed"] == {"主升高潮": -15}
    assert '"主升高潮": -15' in fake.read_text(encoding="utf-8")
