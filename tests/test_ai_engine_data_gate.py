"""
tests/test_ai_engine_data_gate.py — 星辰 AI「取数失败禁止编造研报」诚实闸门守卫。

背景（用户实证缺陷）：问「深科技 000021 后市研判」，工具解析失败、零真实数据时，
LLM 仍按 SYSTEM_PROMPT 的「结论框 + 多情景推演 + 概率」模板编造出
「红盘率 5.7% / PMI 49.3 / [S1][S2] / 概率 25/50/25」的伪研报。

本守卫锁定三层防线：
1. SYSTEM_PROMPT 第 8 条数据边界（永远在 system 里）；
2. _build_llm_prompt 对失败标的注入数据闸门警示 + 返回 data_status；
3. ai_answer 在「有标的意图但零真实数据」时拒绝调用 LLM，走诚实降级回答。

全程离线：monkeypatch llm_client / _resolve_multiple / _gather_one_stock。
Mutation 目标：① 删 ai_answer 的闸门分支 → test_zero_data_no_llm 必红；
② 删 SYSTEM_PROMPT 第 8 条 → test_system_prompt_data_boundary 必红；
③ 删 _build_llm_prompt 闸门警示 → test_failed_stock_gate_warning 必红。
"""
import pytest

from modules import ai_engine


_FABRICATED = (
    "⚠️ 数据状态：本次工具解析失败。基于公开常识的框架性分析：\n"
    "| 方向 | 无法判断 |\n"
    "| 概率 | 乐观 25% / 中性 50% / 悲观 25% |\n"
    "全市场情绪冰点（红盘率约 5.7%）[S1]，制造业 PMI 49.3 [S2]。"
    "*以上为模型推演，不构成投资建议。*"
)


class _FakeLLM:
    """捕获型 fake：记录调用次数/参数，返回一段典型的「编造研报」。"""

    def __init__(self, answer=_FABRICATED):
        self.calls = []
        self._answer = answer

    def is_configured(self):
        return True

    def answer_with_llm(self, system, prompt, history=None, max_tokens=0, timeout=0, model=None):
        self.calls.append({"system": system, "prompt": prompt})
        return self._answer

    def resolve_model(self, choice=None, style=None):
        return choice or None


@pytest.fixture()
def zero_data_env(monkeypatch):
    """零数据环境：用户问到具体标的，但工具取数全部失败。"""
    fake = _FakeLLM()
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    monkeypatch.setattr(
        ai_engine, "_resolve_multiple",
        lambda q: [{"code": "000021", "name": "深科技"}],
    )
    monkeypatch.setattr(ai_engine, "_gather_one_stock", lambda code, name: None)
    return fake


# ─────────────────────────────────────────────────────────────
#  防线 1：SYSTEM_PROMPT 数据边界
# ─────────────────────────────────────────────────────────────
def test_system_prompt_data_boundary():
    """系统提示词必须含数据边界硬约束，且三个变体都继承（mutation 删除即红）。"""
    assert "数据边界" in ai_engine.SYSTEM_PROMPT
    assert "一律禁止编造" in ai_engine.SYSTEM_PROMPT
    assert "基于公开常识" in ai_engine.SYSTEM_PROMPT
    for variant in (
        ai_engine.SYSTEM_PROMPT_REPORT,
        ai_engine.SYSTEM_PROMPT_DEBATE,
        ai_engine.SYSTEM_PROMPT_TEACH,
    ):
        assert "数据边界" in variant, "style 变体必须继承数据边界约束"


# ─────────────────────────────────────────────────────────────
#  防线 2：_build_llm_prompt 闸门警示 + data_status
# ─────────────────────────────────────────────────────────────
def test_failed_stock_gate_warning(monkeypatch):
    """取数失败的标的，必须在 prompt 里注入闸门警示，且 data_status 如实标记。"""
    monkeypatch.setattr(ai_engine, "_gather_one_stock", lambda code, name: None)
    prompt, status = ai_engine._build_llm_prompt(
        "深科技后市怎么走",
        [{"code": "000021", "name": "深科技"}],
        None, None, None, False,
    )
    assert "数据闸门" in prompt
    assert "深科技" in prompt
    assert "取数失败" in prompt
    assert status["requested_codes"] == ["000021"]
    assert status["available_codes"] == []
    assert status["has_real_data"] is False


def test_partial_data_status_ok(monkeypatch):
    """部分标的取数成功 → has_real_data=True，失败标的仍带闸门警示。"""
    def _fake_gather(code, name):
        if code == "000021":
            return None
        return (code, name, {"ticker": code, "current_price": 10.0}, [])

    monkeypatch.setattr(ai_engine, "_gather_one_stock", _fake_gather)
    prompt, status = ai_engine._build_llm_prompt(
        "对比深科技和贵州茅台",
        [{"code": "000021", "name": "深科技"}, {"code": "600519", "name": "贵州茅台"}],
        None, None, None, False,
    )
    assert status["has_real_data"] is True
    assert "000021" not in status["available_codes"]
    assert "600519" in status["available_codes"]
    assert "深科技" in prompt and "取数失败" in prompt  # 失败标的有警示


# ─────────────────────────────────────────────────────────────
#  防线 3：ai_answer 拒绝零数据研报
# ─────────────────────────────────────────────────────────────
def test_zero_data_no_llm(zero_data_env):
    """核心守卫：有标的意图但零真实数据 → 绝不调用 LLM，返回诚实降级。

    Mutation：删掉 ai_answer 里 `if resolved and not has_real_data` 分支 →
    LLM 被调用 → 本测试必红。
    """
    fake = zero_data_env
    out = ai_engine.ai_answer("深科技（000021）后市怎么走")
    assert fake.calls == [], "零真实数据时禁止调用 LLM（否则必然编造研报）"
    ans = out["answer"]
    assert "数据不可用" in ans or "数据暂不可用" in ans
    assert "深科技" in ans
    # 用户贴出的所有编造痕迹一律不得出现
    for bad in ("5.7%", "49.3", "[S1]", "[S2]", "25%", "50%",
                "概率", "关键位", "置信度", "基于公开常识", "框架性分析"):
        assert bad not in ans, f"降级回答不得含编造/研判痕迹: {bad}"
    assert out["independent"] is True


def test_page_context_cannot_mask_failed_subject(monkeypatch):
    """被问标的取数全失败时，页面其他股票数据不得掩盖失败 → 仍拒绝喂 LLM。

    1824197 闸门的真实漏洞：原用 bool(ctx_map) 判全局数据可用性，若
    analysis_result（当前页面个股）取数成功，has_real_data=True 会放行 LLM，
    让它对被失败的标的编造「结论框 + 25/50/25 概率 + 红盘率/PMI」伪研报。
    """
    fake = _FakeLLM()
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    monkeypatch.setattr(
        ai_engine, "_resolve_multiple",
        lambda q: [{"code": "600584", "name": "长电科技"}],
    )

    def _fake_gather(code, name):
        if code == "600584":
            return None  # 被问标的取数失败
        return (code, name, {"ticker": code, "current_price": 10.0}, [])  # 页面其他股票成功

    monkeypatch.setattr(ai_engine, "_gather_one_stock", _fake_gather)
    out = ai_engine.ai_answer(
        "长电科技（600584）后市研判",
        context={"analysis_result": {"ticker": "000001", "display_name": "平安银行"}},
    )
    assert fake.calls == [], "被问标的失败不得因页面其他数据成功而放行 LLM"
    assert "数据不可用" in out["answer"]
    assert "长电科技" in out["answer"]


def test_failed_subject_status_not_masked_by_page_data(monkeypatch):
    """data_status 必须区分「全局有数据」与「被问标的有数据」。"""
    def _fake_gather(code, name):
        if code == "600584":
            return None
        return (code, name, {"ticker": code, "current_price": 10.0}, [])

    monkeypatch.setattr(ai_engine, "_gather_one_stock", _fake_gather)
    _, status = ai_engine._build_llm_prompt(
        "长电科技（600584）后市研判",
        [{"code": "600584", "name": "长电科技"}],
        None, None, {"ticker": "000001", "display_name": "平安银行"}, False,
    )
    assert status["has_real_data"] is True, "页面其他股票成功 → 全局确实有数据"
    assert status["has_requested_data"] is False, "但被问标的无数据，硬闸门须据此拦截"


def test_zero_data_no_fabrication_even_if_llm_forced(monkeypatch):
    """即使绕过闸门强制 LLM，system 里也必须带数据边界（双保险）。"""
    fake = _FakeLLM()
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    monkeypatch.setattr(ai_engine, "_resolve_multiple", lambda q: [])  # 开放式问题
    ai_engine.ai_answer("今天市场怎么看")
    assert len(fake.calls) == 1
    assert "数据边界" in fake.calls[0]["system"]


def test_partial_data_still_calls_llm(monkeypatch):
    """部分标的取数成功 → 正常走 LLM，不误伤（闸门只在全失败时生效）。"""
    fake = _FakeLLM(answer="基于真实数据的研报正文")
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    monkeypatch.setattr(
        ai_engine, "_resolve_multiple",
        lambda q: [
            {"code": "000021", "name": "深科技"},
            {"code": "600519", "name": "贵州茅台"},
        ],
    )

    def _fake_gather(code, name):
        if code == "000021":
            return None
        return (code, name, {"ticker": code, "current_price": 10.0}, [])

    monkeypatch.setattr(ai_engine, "_gather_one_stock", _fake_gather)
    out = ai_engine.ai_answer("对比深科技和贵州茅台")
    assert len(fake.calls) == 1, "部分数据可用时不应拦截 LLM"
    assert out["answer"] == "基于真实数据的研报正文"


def test_open_question_still_calls_llm(monkeypatch):
    """开放式问题（无标的意图）→ 正常走 LLM，保持既有体验。"""
    fake = _FakeLLM(answer="开放式回答")
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    monkeypatch.setattr(ai_engine, "_resolve_multiple", lambda q: [])
    out = ai_engine.ai_answer("A股当前整体方向怎么看")
    assert len(fake.calls) == 1
    assert out["answer"] == "开放式回答"


# ─────────────────────────────────────────────────────────────
#  防线 4：真实取数链路失败形态（用户实证缺陷二次复现，2026-11-30）
# ─────────────────────────────────────────────────────────────
#  背景：上面所有用例 mock 的是 _gather_one_stock → None，但真实链路失败时
#  _gather_one_stock 返回 (code, name, None, [])（非 None），仍进 ctx_map，
#  把失败标的误标为「有数据」→ 闸门失效 → LLM 编造伪研报。扮演用户真跑 5 类
#  场景全部复现（5.7% / 49.3 / [S1][S2] / 25-50-25 / 基于公开常识）。
def _break_source(monkeypatch, fail_codes):
    """让底层数据源对指定标的抛异常，保留真实 _gather_one_stock 全链路。"""
    def fake_run_analysis(code, fetcher=None):
        if fail_codes == "ALL" or code in fail_codes:
            raise RuntimeError(f"[扮演用户] 数据源失败 {code}")
        return {"ticker": code, "current_price": 10.0, "composite": 60,
                "verdict": "持有", "change_pct": 1.2, "industry": "测试",
                "technical": {}, "pos_pct": 50, "neg_pct": 30}
    monkeypatch.setattr(ai_engine, "run_analysis", fake_run_analysis)
    ai_engine._CACHE.clear()


def test_real_failure_tuple_not_counted_as_data(monkeypatch):
    """真实失败形态 (code,name,None,[]) 不得进 ctx_map，闸门警示必须注入。"""
    _break_source(monkeypatch, "ALL")
    prompt, status = ai_engine._build_llm_prompt(
        "长电科技（600584）后市研判", [{"code": "600584", "name": "长电科技"}],
        None, None, None, False,
    )
    assert status["requested_codes"] == ["600584"]
    assert status["available_codes"] == [], "res=None 的失败标的不算有数据"
    assert status["has_requested_data"] is False, "硬闸门必须据此拦截"
    assert "数据闸门" in prompt and "取数失败" in prompt


def test_real_failure_no_llm_no_fabrication(monkeypatch):
    """真实链路：被问标的取数失败 → 不调用 LLM，降级回答无编造痕迹。"""
    fake = _FakeLLM()
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    _break_source(monkeypatch, "ALL")
    out = ai_engine.ai_answer("长电科技（600584）后市研判", style="report")
    assert fake.calls == [], "真实失败链路也绝不能放行 LLM"
    ans = out["answer"]
    assert "数据不可用" in ans and ("长电科技" in ans or "600584" in ans)
    for bad in ("5.7%", "49.3", "[S1]", "[S2]", "25%", "50%",
                "概率", "关键位", "置信度", "基于公开常识", "框架性分析"):
        assert bad not in ans, f"降级回答不得含编造痕迹: {bad}"


def test_page_context_cannot_mask_real_failure(monkeypatch):
    """真实链路：被问标的失败 + 页面另一只成功 → 仍拦截。"""
    fake = _FakeLLM()
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    _break_source(monkeypatch, "600584")
    out = ai_engine.ai_answer(
        "长电科技（600584）后市研判",
        context={"analysis_result": {"ticker": "000001", "display_name": "平安银行"}},
        style="report",
    )
    assert fake.calls == []
    assert "数据不可用" in out["answer"]


def test_followup_history_stock_gate_real(monkeypatch):
    """多轮纯追问「它呢」：历史标的取数失败 → 继承为被问标的并拦截。"""
    fake = _FakeLLM()
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    _break_source(monkeypatch, "ALL")
    out = ai_engine.ai_answer(
        "它呢",
        context={"history": [
            {"role": "user", "content": "长电科技（600584）怎么样"},
            {"role": "assistant", "content": "好的"},
        ]},
        style="report",
    )
    assert fake.calls == [], "历史标的取数失败不得因当前问题无代码而放行 LLM"
    assert "数据不可用" in out["answer"]
    assert "长电科技" in out["answer"] or "600584" in out["answer"]


def test_partial_real_success_still_calls_llm(monkeypatch):
    """部分标的真实取数成功 → 放行 LLM，不误伤（闸门只在被问标的全失败时生效）。"""
    fake = _FakeLLM(answer="基于真实数据的研报")
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    monkeypatch.setattr(ai_engine, "_resolve_multiple", lambda q: [
        {"code": "600519", "name": "贵州茅台"}, {"code": "600584", "name": "长电科技"},
    ])
    _break_source(monkeypatch, "600584")
    out = ai_engine.ai_answer("对比贵州茅台和长电科技", style="report")
    assert len(fake.calls) == 1, "另一只标的有真实数据 → 不拦截"
    assert out["answer"] == "基于真实数据的研报"


def test_explicit_code_resolves_even_if_name_service_down(monkeypatch):
    """名称服务不可用时，明确给出的 6 位代码仍须解析成标的（闸门否则失效）。"""
    class _NoNameFetcher:
        def get_stock_basic(self, code):
            raise RuntimeError("名称服务不可用")
        def search_stocks(self, query, limit=5):
            return []
    monkeypatch.setattr(ai_engine, "get_fetcher", lambda: _NoNameFetcher())
    r = ai_engine._resolve_stock("600584")
    assert r is not None, "6 位代码必须兜底解析，不能因名称服务失败而丢弃标的"
    assert r["code"] == "600584"


def test_followup_history_stock_with_data_still_calls_llm(monkeypatch):
    """多轮追问：历史标的取数成功 → 应放行 LLM（闸门不得误伤有数据的追问）。"""
    fake = _FakeLLM(answer="基于真实数据的追问回答")
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    # 当前问题「它呢」无代码；历史问题「长电科技（600584）怎么样」能解析出标的
    monkeypatch.setattr(ai_engine, "_resolve_multiple", lambda q: (
        [] if q == "它呢" else [{"code": "600584", "name": "长电科技"}]
    ))
    _break_source(monkeypatch, "ALL")  # 下面覆盖为历史标的成功
    # 让历史标的有真实数据：单独覆盖 run_analysis 对 600584 返回成功
    def ok_source(code, fetcher=None):
        return {"ticker": code, "current_price": 10.0, "composite": 60,
                "verdict": "持有", "change_pct": 1.2, "industry": "测试",
                "technical": {}, "pos_pct": 50, "neg_pct": 30}
    monkeypatch.setattr(ai_engine, "run_analysis", ok_source)
    ai_engine._CACHE.clear()
    out = ai_engine.ai_answer(
        "它呢",
        context={"history": [{"role": "user", "content": "长电科技（600584）怎么样"}]},
        style="report",
    )
    assert len(fake.calls) == 1, "历史标的有真实数据时追问应放行 LLM，不得误伤"
    assert out["answer"] == "基于真实数据的追问回答"
