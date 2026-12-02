# -*- coding: utf-8 -*-
"""tests/test_ai_consult_gather_timeout.py — ai_consult 深取数预算守卫。

背景（2026-12-02 实测复现）：问「深科技（000021）」得到「⚠️ 数据不可用，无法研判」
诚实降级。单标的深取数 _gather_one_stock 实测 42.2s 完成（内含 run_analysis
多源降级重试链 eastmoney→sina→akshare→baostock），但 _build_llm_prompt 的外层
fetch_many 未传 timeout → 吃默认整批硬边界 CALL_TIMEOUT_CAP(12s) → 12s < 42.2s
→ 000021 被截断为 None → has_requested_data=False → _no_data_answer 降级模板。

死因是「慢但真实的数据被 12s 截断」的预算错配，不是数据闸门本身。本守卫锁定：
1. 外层 gather 必须显式传 timeout=AI_GATHER_TIMEOUT(90s)（> CALL_TIMEOUT_CAP）；
2. fetch_many 返回 None（真取数失败）时，诚实闸门仍照常拦截——红线不回退。

全程离线：monkeypatch fetch_parallel.fetch_many / _gather_one_stock / llm_client。
Mutation 目标：① 删 fetch_many 调用的 timeout= 参数 → test 1 必红；
② 删 ai_answer 的闸门分支 → test 2 必红；③ 把 AI_GATHER_TIMEOUT 调回 ≤12 → test 3 必红。
"""
import pytest

import modules.fetch_parallel as fetch_parallel
from modules import ai_engine
from modules.site_config import CALL_TIMEOUT_CAP


class _FakeLLM:
    """捕获型 fake：记录调用次数/参数，返回正常研报正文。"""

    def __init__(self):
        self.calls = []

    def is_configured(self):
        return True

    def answer_with_llm(self, system, prompt, history=None, max_tokens=0, timeout=0, model=None):
        self.calls.append({"system": system, "prompt": prompt})
        return "基于真实数据的研报正文"

    def resolve_model(self, choice=None, style=None):
        return choice or None


def _ok_gather(code, name):
    """模拟单标的深取数成功（真实返回形态：四元组，res 为 dict）。"""
    return (code, name, {"ticker": code, "current_price": 10.0, "composite": 60,
                         "verdict": "持有", "change_pct": 1.2, "industry": "测试",
                         "technical": {}, "pos_pct": 50, "neg_pct": 30}, [])


# ─────────────────────────────────────────────────────────────
#  1) 外层 gather 必须显式放宽 timeout
# ─────────────────────────────────────────────────────────────
def test_gather_passes_ai_timeout_to_fetch_many(monkeypatch):
    """_build_llm_prompt 的 fetch_many 必须传 timeout=AI_GATHER_TIMEOUT。

    Mutation：删掉 `timeout=AI_GATHER_TIMEOUT` 参数 → 捕获到 None → 本测试必红。
    """
    captured = {}

    def fake_fetch_many(tasks, max_workers=None, timeout=None):
        captured["max_workers"] = max_workers
        captured["timeout"] = timeout
        return {key: fn() for key, fn in tasks}

    monkeypatch.setattr(fetch_parallel, "fetch_many", fake_fetch_many)
    monkeypatch.setattr(ai_engine, "_gather_one_stock", _ok_gather)
    ai_engine._CACHE.clear()

    prompt, status = ai_engine._build_llm_prompt(
        "深科技（000021）后市怎么走",
        [{"code": "000021", "name": "深科技"}],
        None, None, None, False,
    )
    assert captured["timeout"] == ai_engine.AI_GATHER_TIMEOUT, (
        "外层 gather 必须显式传 AI_GATHER_TIMEOUT，否则慢源标的被默认 "
        f"CALL_TIMEOUT_CAP({CALL_TIMEOUT_CAP}s) 截断成 None"
    )
    assert captured["timeout"] == 90
    # 放宽后「慢但真实」的数据完整进入上下文，不误触降级
    assert status["has_requested_data"] is True
    assert "000021" in status["available_codes"]
    assert "数据闸门" not in prompt


# ─────────────────────────────────────────────────────────────
#  2) fetch_many 返回 None → 诚实闸门照常拦截（红线不回退）
# ─────────────────────────────────────────────────────────────
def test_no_data_gate_when_fetch_many_yields_none(monkeypatch):
    """fetch_many 把标的截断/取数失败为 None 时，ai_answer 仍走 _no_data_answer。

    Mutation：删掉 ai_answer 的 `gate_subjects and not has_requested_data` 分支 →
    LLM 被调用 → 本测试必红。
    """
    fake = _FakeLLM()
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    monkeypatch.setattr(
        ai_engine, "_resolve_multiple",
        lambda q: [{"code": "000021", "name": "深科技"}],
    )
    monkeypatch.setattr(
        fetch_parallel, "fetch_many",
        lambda tasks, max_workers=None, timeout=None: {key: None for key, _fn in tasks},
    )
    ai_engine._CACHE.clear()

    out = ai_engine.ai_answer("深科技（000021）后市怎么走")
    assert fake.calls == [], "被问标的取数为 None 时禁止调用 LLM（诚实红线）"
    assert "数据不可用" in out["answer"]
    assert "深科技" in out["answer"]
    assert out["independent"] is True


# ─────────────────────────────────────────────────────────────
#  3) 常量不变量：预算必须显著大于 CALL_TIMEOUT_CAP
# ─────────────────────────────────────────────────────────────
def test_ai_gather_timeout_exceeds_call_timeout_cap():
    """AI_GATHER_TIMEOUT=90 必须大于 CALL_TIMEOUT_CAP=12（预算错配守卫）。

    Mutation：把 AI_GATHER_TIMEOUT 调回 ≤ CALL_TIMEOUT_CAP → 本测试必红。
    """
    assert ai_engine.AI_GATHER_TIMEOUT == 90
    assert ai_engine.AI_GATHER_TIMEOUT > CALL_TIMEOUT_CAP
