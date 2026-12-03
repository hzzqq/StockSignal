"""
backend/tests/test_xingchen_market_intent.py — 星辰 AI「大盘意图接真数据」诚实守卫。

背景（老板实测）：问「今日大盘怎么看」→ 回答「数据不可用…本次上下文只有深科技(000021)」。
根因：无大盘意图 → 命中 explain 正则「怎么」→ 后端 _resolve_multiple 解析不出股票 →
从 history 回退出上一轮 000021 → prompt 只有个股数据 → LLM 按第 8 条数据边界如实拒答。

本守卫锁定四层：
1. _is_market_query：市场级关键词 + 无个股才判大盘（带代码的问题走个股链路）；
2. _market_snapshot_block：只读本地真实快照，缺失字段写「暂无数据」，不补 0 / 不用 now()；
   指数取数失败只写暂无数据，不阻断整段回答；
3. ai_answer：大盘问题阻断 history_stock 回退，注入真实数据块后正常走 LLM；
   快照读不到则诚实降级，绝不喂 LLM 编造；
4. SYSTEM_PROMPT 第 460 行「数据边界（最高优先级）」原文一字不改（AST 断言）。

全程离线：快照路径 monkeypatch 到 tmp，指数 monkeypatch get_fetcher/_market_index_line。
Mutation 目标：① 去掉 history 阻断 → test_history_stock_blocked 必红；
② 删数据块注入 → test_prompt_has_market_block 必红；③ 缺失字段补 0 → 缺失字段测试必红；
④ 删/改第 460 行闸门原文 → test_data_boundary_line_460_unchanged 必红。
"""
import ast
import json
from pathlib import Path

import pandas as pd
import pytest

from modules import ai_engine


# 第 460 行原文（一字不改的硬契约；AST 从 SYSTEM_PROMPT 常量取值后精确比对）
_GATE_LINE_460 = """8. **数据边界（最高优先级，覆盖第 1/4 条的格式要求）**：你只能引用下方上下文【已解析股票】【当前页面】等数据块**明确给出**的数字、日期与来源。数据块里没有的数字（价格、涨跌幅、概率百分比、指数点位、宏观指标如 PMI/红盘率/资金流）与引用标记（如 [S1][S2]）**一律禁止编造**。若被问的标的标注为「分析失败」或数据块为空/缺失，必须明确说"数据暂不可用，无法研判"，并提示用户重试或提供数据；**禁止**用"基于公开常识的框架性分析"包装臆测，禁止在没有数据的情况下给出方向、关键位、置信度或情景概率。宁可少说，不可编造。"""

_MARKET_SCENE_RULE = "- **大盘 / 市场行情**：基于【大盘全景·真实数据】块"


class _FakeLLM:
    """捕获型 fake：记录 prompt，返回固定回答（零网络）。"""

    def __init__(self, answer="基于真实大盘数据的回答"):
        self.calls = []
        self._answer = answer

    def is_configured(self):
        return True

    def answer_with_llm(self, system, prompt, history=None, max_tokens=0, timeout=0, model=None):
        self.calls.append({"system": system, "prompt": prompt, "history": history})
        return self._answer

    def resolve_model(self, choice=None, style=None):
        return choice or None


def _write_snapshot(tmp_path, payload):
    p = tmp_path / "daily_snapshot.json"
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return p


def _no_index(monkeypatch):
    """指数行固定为暂无数据，避免测试触碰网络。"""
    monkeypatch.setattr(
        ai_engine, "_market_index_line", lambda *a, **k: "- 上证指数：暂无数据",
    )


@pytest.fixture()
def market_env(monkeypatch, tmp_path):
    """大盘问题的标准离线环境：真实字段快照 + 无指数网络 + 无个股解析。"""
    path = _write_snapshot(tmp_path, {
        "date": "2026-12-03",
        "temperature": 67.7,
        "cycle": "修复确认",
        "indicators": {
            "up_count": 3368, "down_count": 1690, "limit_up": 88, "limit_down": 16,
            "red_ratio": 66.5, "median_chg": 0.55, "turnover_amt": 16440.4,
        },
    })
    monkeypatch.setattr(ai_engine, "_MARKET_SNAPSHOT_PATH", path)
    _no_index(monkeypatch)
    monkeypatch.setattr(ai_engine, "_resolve_multiple", lambda q: [])
    return path


# ─────────────────────────────────────────────────────────────
#  1) 大盘意图识别
# ─────────────────────────────────────────────────────────────
def test_is_market_query_positive(monkeypatch):
    monkeypatch.setattr(ai_engine, "_resolve_multiple", lambda q: [])
    for q in (
        "今日大盘怎么看", "上证指数多少", "创业板行情", "两市成交额", "市场温度如何",
        "大势如何", "沪深涨跌家数", "全市场情绪", "大盘情绪",
    ):
        assert ai_engine._is_market_query(q) is True, f"{q} 应判为大盘问题"


def test_is_market_query_negative(monkeypatch):
    monkeypatch.setattr(ai_engine, "_resolve_multiple", lambda q: [])
    assert ai_engine._is_market_query("贵州茅台怎么走") is False, "个股名问题不得进大盘链路"
    assert ai_engine._is_market_query("今天市场怎么看") is False, "「市场」alone 不是市场级关键词"

    # 带 6 位代码 + 「指数」关键词 → 必须走个股链路（模拟解析器已解析出标的）
    monkeypatch.setattr(
        ai_engine, "_resolve_multiple",
        lambda q: [{"code": "600519", "name": "贵州茅台"}] if "600519" in q else [],
    )
    assert ai_engine._is_market_query("600519 属于什么指数") is False


def test_is_market_query_uses_pre_resolved_subjects(monkeypatch):
    """ai_answer 已解析过就不重复解析/联网；显式传 resolved 必须短路。"""
    def _boom(_q):
        raise AssertionError("传入 resolved 时不得再调 _resolve_multiple")

    monkeypatch.setattr(ai_engine, "_resolve_multiple", _boom)
    assert ai_engine._is_market_query("今日大盘怎么看", resolved=[]) is True
    assert ai_engine._is_market_query("今日大盘怎么看", resolved=[{"code": "600519"}]) is False


# ─────────────────────────────────────────────────────────────
#  2) 真实快照数据块
# ─────────────────────────────────────────────────────────────
def test_market_snapshot_block_reads_real_fields(market_env):
    block = ai_engine._market_snapshot_block()
    assert "【大盘全景·真实数据】" in block
    assert "数据日：2026-12-03（非实时·截至该日）" in block
    assert "市场温度：67.7；周期：修复确认" in block
    assert "上涨 3368 / 下跌 1690" in block
    assert "涨停 88 / 跌停 16" in block
    assert "红盘率：66.5；涨跌幅中位数：0.55" in block
    assert "全A成交额：16440.4 亿元" in block
    assert "- 上证指数：暂无数据" in block
    assert "未知" not in block, "date 有真实值时不得写未知"


def test_market_snapshot_block_missing_fields_not_zero(monkeypatch, tmp_path):
    path = _write_snapshot(tmp_path, {
        "date": "2026-12-01",
        "indicators": {"up_count": 5},
    })
    monkeypatch.setattr(ai_engine, "_MARKET_SNAPSHOT_PATH", path)
    _no_index(monkeypatch)

    block = ai_engine._market_snapshot_block()
    assert "上涨 5" in block
    for missing in (
        "市场温度：暂无数据", "周期：暂无数据", "下跌 暂无数据",
        "涨停 暂无数据", "跌停 暂无数据", "红盘率：暂无数据",
        "涨跌幅中位数：暂无数据", "全A成交额：暂无数据",
    ):
        assert missing in block, f"缺失字段必须写暂无数据（不得补 0）：{missing}"
    assert "下跌 0" not in block
    assert "全A成交额：0" not in block


def test_market_snapshot_block_date_fallback_and_missing_file(monkeypatch, tmp_path):
    path = _write_snapshot(tmp_path, {"as_of": "2026-11-30", "indicators": {}})
    monkeypatch.setattr(ai_engine, "_MARKET_SNAPSHOT_PATH", path)
    _no_index(monkeypatch)
    assert "数据日：2026-11-30（非实时·截至该日）" in ai_engine._market_snapshot_block()

    path = _write_snapshot(tmp_path, {"indicators": {}})
    assert "数据日：未知（非实时·截至该日）" in ai_engine._market_snapshot_block()

    monkeypatch.setattr(ai_engine, "_MARKET_SNAPSHOT_PATH", tmp_path / "not_exist.json")
    assert ai_engine._market_snapshot_block() == ""


def test_market_index_line_real_value_and_failure(monkeypatch):
    """指数点位来自真实日线最后一行的 close/date；失败只写暂无数据，不阻断。"""
    class _FakeFetcher:
        def __init__(self, df):
            self.df = df
            self.calls = []

        def get_index(self, symbol="000001", start=None, end=None):
            self.calls.append((symbol, start, end))
            if self.df is None:
                raise RuntimeError("指数源全部失败")
            return self.df

    df = pd.DataFrame({"date": ["2026-12-01", "2026-12-03"],
                       "close": [3180.0, 3200.5]})
    fake = _FakeFetcher(df)
    monkeypatch.setattr(ai_engine, "get_fetcher", lambda: fake)
    assert ai_engine._market_index_line() == "- 上证指数：3200.5（2026-12-03）"
    assert fake.calls[0][0] == "000001"

    monkeypatch.setattr(ai_engine, "get_fetcher", lambda: _FakeFetcher(None))
    assert ai_engine._market_index_line() == "- 上证指数：暂无数据"


def test_market_index_stale_cache_labeled_with_real_date(monkeypatch):
    """陈旧 index_cache 点位必须标「缓存数据」+ 缓存自带真实数据日，绝不标成当日。"""
    class _FakeFetcher:
        def __init__(self, df):
            self.df = df

        def get_index(self, *args, **kwargs):
            return self.df

    stale = pd.DataFrame({"date": ["2026-11-20", "2026-11-28"],
                          "close": [3100.0, 3180.0]})
    monkeypatch.setattr(ai_engine, "get_fetcher", lambda: _FakeFetcher(stale))
    line = ai_engine._market_index_line(reference_date="2026-12-03")
    assert line == "- 上证指数：3180（缓存数据，数据日 2026-11-28；非实时）"
    assert "今日" not in line and "2026-12-03" not in line

    fresh = pd.DataFrame({"date": ["2026-12-01", "2026-12-03"],
                          "close": [3180.0, 3200.5]})
    monkeypatch.setattr(ai_engine, "get_fetcher", lambda: _FakeFetcher(fresh))
    assert ai_engine._market_index_line("2026-12-03") == "- 上证指数：3200.5（2026-12-03）"


def test_index_failure_does_not_block_market_block(monkeypatch, tmp_path):
    """指数网络失败时大盘数据块仍完整返回（只退化一行，不阻断、不编造）。"""
    class _DeadFetcher:
        def get_index(self, *args, **kwargs):
            raise RuntimeError("离线")

    monkeypatch.setattr(ai_engine, "get_fetcher", lambda: _DeadFetcher())
    monkeypatch.setattr(ai_engine, "_MARKET_SNAPSHOT_PATH", _write_snapshot(tmp_path, {
        "date": "2026-12-03", "indicators": {"up_count": 3368, "turnover_amt": 16440.4},
    }))
    block = ai_engine._market_snapshot_block()
    assert "【大盘全景·真实数据】" in block
    assert "上涨 3368" in block
    assert "- 上证指数：暂无数据" in block


# ─────────────────────────────────────────────────────────────
#  3) ai_answer：阻断误继承 + 真数据块注入 + 快照缺失降级
# ─────────────────────────────────────────────────────────────
def test_history_stock_blocked_and_market_block_in_prompt(monkeypatch, tmp_path):
    """核心守卫：本轮大盘问题不得回放上一轮 000021，数据块须进 prompt 且不降级。"""
    fake = _FakeLLM()
    monkeypatch.setattr(ai_engine, "llm_client", fake)

    path = _write_snapshot(tmp_path, {
        "date": "2026-12-03", "temperature": 67.7, "cycle": "修复确认",
        "indicators": {"up_count": 3368, "down_count": 1690, "turnover_amt": 16440.4},
    })
    monkeypatch.setattr(ai_engine, "_MARKET_SNAPSHOT_PATH", path)
    _no_index(monkeypatch)
    monkeypatch.setattr(ai_engine, "_resolve_multiple", lambda q: (
        [] if "大盘" in q else [{"code": "000021", "name": "深科技"}]
    ))

    context = {"history": [
        {"role": "user", "content": "深科技(000021)怎么样"},
        {"role": "assistant", "content": "好的"},
    ]}
    out = ai_engine.ai_answer("今日大盘怎么看", context=context)

    assert len(fake.calls) == 1, "有真实大盘数据时应正常走 LLM，不得降级"
    # 第三层：对话历史也不得透传给 LLM（history 里有上一轮 000021，防止模型跑题）
    passed_history = fake.calls[0]["history"]
    assert passed_history == [], f"大盘问题不得向 LLM 透传历史个股文本，实际={passed_history}"
    prompt = fake.calls[0]["prompt"]
    assert "【大盘全景·真实数据】" in prompt
    assert "数据日：2026-12-03" in prompt
    assert "全A成交额：16440.4 亿元" in prompt
    assert "【用户此前在问的股票】" not in prompt, "历史个股回退必须被阻断"
    assert "【已解析股票】" not in prompt
    assert "数据闸门" not in prompt, "大盘无被问个股，不得触发个股数据闸门"
    assert "000021" not in prompt and "深科技" not in prompt
    assert out["answer"] == "基于真实大盘数据的回答"
    assert "数据不可用" not in out["answer"] and "数据暂不可用" not in out["answer"]


def test_ai_answer_market_snapshot_missing_degrades_without_llm(monkeypatch, tmp_path):
    """快照读不到 → 诚实降级，绝不喂 LLM 编造指数点位/红盘率/成交额。"""
    fake = _FakeLLM()
    monkeypatch.setattr(ai_engine, "llm_client", fake)
    monkeypatch.setattr(ai_engine, "_MARKET_SNAPSHOT_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(ai_engine, "_resolve_multiple", lambda q: [])

    out = ai_engine.ai_answer("今日大盘怎么看")
    assert fake.calls == [], "无真实大盘数据时禁止调用 LLM"
    ans = out["answer"]
    assert "大盘数据暂不可用" in ans
    for bad in ("5.7%", "49.3", "[S1]", "[S2]", "关键位", "概率"):
        assert bad not in ans, f"降级回答不得含编造/研判痕迹: {bad}"
    assert out["independent"] is True


def test_market_rule_fallback_uses_snapshot_not_page_rows(monkeypatch, market_env):
    """LLM 未配置 → 规则兜底只讲真实大盘数据，不许回放历史/页面个股文本。"""
    fake = _FakeLLM()
    monkeypatch.setattr(fake, "is_configured", lambda: False)
    monkeypatch.setattr(ai_engine, "llm_client", fake)

    context = {
        "history": [{"role": "user", "content": "深科技(000021)怎么样"}],
        "_cmp_rows": [{"name": "深科技", "code": "000021",
                       "scores": {"composite": 60}, "signal": "买入"}],
    }
    out = ai_engine.ai_answer("今日大盘怎么看", context=context)
    ans = out["answer"]
    assert fake.calls == [], "LLM 未配置时不应调用 answer_with_llm"
    assert "【大盘全景·真实数据】" in ans
    for real in ("67.7", "66.5", "16440.4", "数据日：2026-12-03", "上证指数：暂无数据"):
        assert real in ans, f"规则兜底回答须含真实大盘数值: {real}"
    for bad in ("深科技", "000021", "当前组合"):
        assert bad not in ans, f"规则大盘回答不得混入个股文本: {bad}"
    assert "三情景" in ans and "触发条件" in ans
    assert out["independent"] is True


def test_build_llm_prompt_market_block_is_independent(monkeypatch):
    """market_block 作为独立块拼入；个股 data_status 判据保持原样。"""
    market_block = "【大盘全景·真实数据】\n- 全A成交额：16440.4 亿元"
    prompt, status = ai_engine._build_llm_prompt(
        "今日大盘怎么看", [], None, None, None, False, market_block=market_block,
    )
    assert prompt.startswith("【大盘全景·真实数据】")
    assert "用户问题：今日大盘怎么看" in prompt
    assert status["requested_codes"] == []
    assert status["has_requested_data"] is False
    assert status["has_real_data"] is False

    # 个股问题不传 market_block 时，data_status 仍按被问标的判定（回归既有行为）
    monkeypatch.setattr(
        ai_engine, "_gather_one_stock",
        lambda code, name: (code, name, {"ticker": code}, []),
    )
    _, stock_status = ai_engine._build_llm_prompt(
        "深科技后市怎么走", [{"code": "000021", "name": "深科技"}],
        None, None, None, False,
    )
    assert stock_status["requested_codes"] == ["000021"]
    assert stock_status["has_requested_data"] is True


# ─────────────────────────────────────────────────────────────
#  4) 诚实闸门原文不变量（AST）
# ─────────────────────────────────────────────────────────────
def test_data_boundary_line_460_unchanged():
    """从源码 AST 取 SYSTEM_PROMPT 常量，逐字比对第 8 条数据边界闸门。"""
    source = Path(ai_engine.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    prompt_value = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "SYSTEM_PROMPT" for t in node.targets):
                if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    prompt_value = node.value.value
                    break
    assert prompt_value is not None, "SYSTEM_PROMPT 必须是字面量字符串（AST 可校验）"
    assert prompt_value.count(_GATE_LINE_460) == 1, "第 460 行数据边界闸门一字不改、不可重复"
    assert "一律禁止编造" in prompt_value
    assert _MARKET_SCENE_RULE in prompt_value, "分场景规范须新增大盘条目，但不改第 8 条原文"
