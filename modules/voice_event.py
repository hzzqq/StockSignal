"""modules/voice_event.py — 语音转写事件因子（真空白补全，2026-11-02 增强）。

为什么补这块：
- 项目焦点「事件因子适配器」已接 P1 真实信号源（modules/event_factor）；但「语音」
  这一输入通道一直缺位——用户口头/录音讲的市场事件无法进入事件因子体系。
- 这是 stock-partner / 功能版块 Skill 映射里反复标注、却始终未落地的空白。

管道（端到端）：
    音频 bytes → ASR 转写 → 事件因子提取（复用 event_factor 透明规则标注）

ASR 实现：复用 modules.llm_client 的 STARFIELD_LLM_API_KEY / base_url
    调 OpenAI Whisper（audio.transcriptions）。兼容端点（本地 vLLM / OpenRouter 等）
    大多不支持 audio 接口 → 捕获降级返回结构化诊断，由调用方诚实提示，不编造转写。

2026-11-02 增强（独立化 / 可发现性 / 诚实降级强化）：
- transcribe_audio_result：返回结构化诊断 {ok,text,status,message}，区分
  empty / no_key / unsupported(404 不支持 audio) / error / ok，让前端给出精确、
  诚实的降级文案，而非一刀切「不可用」。
- classify_urgency / classify_sentiment_lean：确定性词表分类（时间敏感度 /
  情绪倾向），与 event_factor 的「硬逻辑 vs 题材炒作」正交，纯规则、不臆造。
- build_voice_event_card：把转写文本 → 因子 + 紧急度 + 情绪倾向 汇总为一张
  结构化卡片数据，供前端统一渲染（独立、自包含）。

红线（来自 working memory / event_factor）：
- 无音频 / 未配置 key / 转写失败 / 端点不支持 audio → 返回 None / 结构化失败，
  **绝不**返回随机 / 占位 / 臆造的转写文本或事件结论。
- 所有分类都是确定性透明规则，不是模型生成；展示时必须如实标注。
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime
from typing import Dict, List, Optional  # noqa: F401, UP035

from modules.event_factor import annotate_hard_logic
from modules.llm_client import config, is_configured

logger = logging.getLogger(__name__)


# ── 确定性词表（与 event_factor 的硬逻辑/题材炒作正交，纯规则、不臆造）──
# 时间敏感度：突发/已发生 vs 临近 vs 笼统
_URGENT_LExICON = (
    "突发", "刚刚", "昨晚", "今日", "今早", "盘后", "盘前", "已公告", "已中标", "已签约",
    "已批复", "已停产", "已减持", "已增持", "已回购", "已暴雷", "刚刚公告", "最新", "刚刚发布",
)
_SOON_LEXICON = (
    "即将", "下周", "本月", "下月", "预告", "拟", "计划", "将", "预期", "有望", "准备",
    "传将", "称拟", "预计", "即将发布", "待公告", "排队", "本周",
)
# 情绪倾向（利好 / 利空）
_POS_LEXICON = (
    "中标", "预增", "增长", "扩产", "签约", "获批", "利好", "回购", "增持", "盈利", "突破",
    "上涨", "超预期", "扭亏", "订单", "大单", "合作", "扩产", "上调", "景气", "复苏",
)
_NEG_LEXICON = (
    "减持", "预减", "亏损", "退市", "诉讼", "处罚", "下调", "暴雷", "违约", "停产", "下跌",
    "利空", "降级", "调查", "停牌", "商誉减值", "计提", "爆雷", "风险", "警示", "立案",
)


def transcribe_audio_result(
    audio_bytes: bytes,
    filename: str = "audio.webm",
    model: str = "whisper-1",
) -> Dict[str, Optional[str]]:  # noqa: UP006, UP045
    """语音转写（结构化诊断版）。

    返回：
        {"ok": True,  "text": str, "status": "ok",          "message": "转写成功"}
        {"ok": False, "text": None, "status": "empty",        "message": "未检测到音频输入"}
        {"ok": False, "text": None, "status": "no_key",       "message": "未配置 STARFIELD_LLM_API_KEY…"}
        {"ok": False, "text": None, "status": "unsupported",  "message": "base_url 不支持 audio 接口…"}
        {"ok": False, "text": None, "status": "error",        "message": "转写失败：<具体异常>"}
    不编造转写文本；任何异常都降级并返回可读 message，绝不抛出未处理异常。
    """
    if not audio_bytes:
        return {"ok": False, "text": None, "status": "empty", "message": "未检测到音频输入"}
    if not is_configured():
        return {
            "ok": False, "text": None, "status": "no_key",
            "message": "未配置 STARFIELD_LLM_API_KEY，无法语音转写",
        }
    base_url, _model, api_key = config()
    try:
        import openai  # 局部导入，未安装时走 except 降级

        client = openai.OpenAI(base_url=base_url, api_key=api_key, timeout=60)
        resp = client.audio.transcriptions.create(
            model=model,
            file=(filename, audio_bytes),
        )
        text = getattr(resp, "text", None)
        if not text or not str(text).strip():
            return {"ok": False, "text": None, "status": "empty_result",
                    "message": "转写返回为空（音频可能无声或不可识别）"}
        return {"ok": True, "text": str(text).strip(), "status": "ok", "message": "转写成功"}
    except Exception as e:  # noqa: BLE001 - 任何 ASR 故障都降级，不臆造
        msg = str(e)
        # 区分「端点不支持 audio 接口」（兼容服务常返回 404 / audio 相关错误）
        # 与其余网络/SDK 异常，给出更诚实的具体文案。
        if "404" in msg or "not found" in msg.lower() or "audio" in msg.lower():
            status = "unsupported"
            message = (
                f"当前 base_url 不支持 whisper audio 接口（{msg[:120]}）；"
                "请改用 OpenAI 官方端点或支持 audio 的兼容服务。"
            )
        else:
            status = "error"
            message = f"语音转写失败（网络/SDK 异常）：{msg[:160]}"
        logger.warning("[voice_event] %s: %s", status, msg)
        return {"ok": False, "text": None, "status": status, "message": message}


def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "audio.webm",
    model: str = "whisper-1",
) -> Optional[str]:  # noqa: UP045
    """语音转写（兼容旧契约：成功返回文本、其余返回 None）。

    旧接口保留：原调用方与测试仍按 str | None 使用；新调用方请用
    transcribe_audio_result 拿结构化诊断。
    """
    return transcribe_audio_result(audio_bytes, filename, model).get("text")


def extract_event_factors(text: str) -> dict:
    """从转写文本提取事件因子（透明规则标注，复用 event_factor.annotate_hard_logic）。

    返回结构：
        {"available": True, "text": str, "hard_logic": {...}}
        {"available": False, "reason": "空文本"}
    绝不对空文本编造结论。
    """
    if not text or not str(text).strip():
        return {"available": False, "reason": "空文本"}
    hard = annotate_hard_logic([str(text)])
    return {"available": True, "text": str(text), "hard_logic": hard}


def classify_urgency(text: str) -> Dict[str, object]:  # noqa: UP006
    """时间敏感度分类（确定性词表，与硬逻辑/题材炒作正交）。

    返回 {"level": "urgent"|"soon"|"neutral", "keywords": [...], "label": "已发生/临近/笼统"}。
    纯规则、不臆造；无命中即 neutral。
    """
    t = str(text)
    hit_urgent = [k for k in _URGENT_LExICON if k in t]
    hit_soon = [k for k in _SOON_LEXICON if k in t]
    if hit_urgent:
        return {"level": "urgent", "keywords": hit_urgent, "label": "已发生/突发"}
    if hit_soon:
        return {"level": "soon", "keywords": hit_soon, "label": "临近/预告"}
    return {"level": "neutral", "keywords": [], "label": "笼统"}


def classify_sentiment_lean(text: str) -> Dict[str, object]:  # noqa: UP006
    """情绪倾向分类（确定性词表：利好 / 利空 / 中性）。

    返回 {"lean": "positive"|"negative"|"neutral", "keywords": [...],
          "label": "利好/利空/中性"}。命中多者胜；正负同现时标 "mixed" 并附双方关键词。
    纯规则、不臆造；无命中即 neutral。
    """
    t = str(text)
    hit_pos = [k for k in _POS_LEXICON if k in t]
    hit_neg = [k for k in _NEG_LEXICON if k in t]
    if hit_pos and hit_neg:
        return {"lean": "mixed", "keywords": hit_pos + hit_neg,
                "label": "多空交织", "pos": hit_pos, "neg": hit_neg}
    if hit_pos:
        return {"label": "利好", "lean": "positive", "keywords": hit_pos}
    if hit_neg:
        return {"label": "利空", "lean": "negative", "keywords": hit_neg}
    return {"label": "中性", "lean": "neutral", "keywords": []}


def build_voice_event_card(text: str) -> Dict[str, object]:  # noqa: UP006
    """把转写文本汇总为一张结构化卡片数据（因子 + 紧急度 + 情绪倾向）。

    供前端统一渲染为「独立、自包含」的语音事件卡。所有字段均来自确定性规则，
    无命中即标注 neutral/na，绝不编造。
    """
    factors = extract_event_factors(text)
    urgency = classify_urgency(text)
    sentiment = classify_sentiment_lean(text)
    return {
        "text": str(text),
        "factors": factors,
        "urgency": urgency,
        "sentiment": sentiment,
    }


# ── 持久化（2026-11-03 新方向：语音事件跨会话沉淀，数据链闭环）────────────────
# 为什么补：语音→ASR→因子标注这条链此前走到「标注卡」就断了——ve_history 只存
# session_state，刷新即丢，语音事件无法沉淀为可复核的事件数据。
# 存储：data/voice_events/<username>.json（SS_DATA_DIR 隔离，与 nav_freq.json 同模式），
#       atomic_json_dump 原子写防并发损坏；按登录用户隔离，未登录落 _guest.json。
#       2026-11-03 隔离化：旧全局 voice_events.json 不迁移不混桶（不把 A 用户的数据
#       分给 B），保留原地不再读取。
# 诚实红线：转写失败/空文本绝不落盘；读损坏文件→[] 不臆造；清空返回真实条数。
_VOICE_EVENTS_MAX = 200
_USERNAME_SAFE = re.compile(r"[^A-Za-z0-9_.\-]")


def _safe_username(username) -> str:
    """用户名白名单清洗（防路径穿越）：非法字符→下划线，再剥前导点（防 .. 残留）。"""
    u = _USERNAME_SAFE.sub("_", str(username or "").strip()).lstrip(".")
    return u[:64] or "_guest"


def _voice_events_dir() -> str:
    """语音事件持久化目录（SS_DATA_DIR 隔离）。"""
    _data_dir = os.environ.get("SS_DATA_DIR") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"
    )
    return os.path.join(_data_dir, "voice_events")


def _voice_events_path(username=None) -> str:
    """语音事件持久化文件路径：已登录 data/voice_events/<username>.json，
    未登录 _guest.json（按用户隔离，跨会话、跨页共享）。"""
    _u = _safe_username(username)
    return os.path.join(_voice_events_dir(), f"{_u}.json")


def load_voice_events(limit: int = 20, username=None) -> list:
    """读取当前用户的持久化语音事件（新的在前）。文件缺失/损坏 → []（不臆造）。"""
    try:
        _path = _voice_events_path(username)
        if not os.path.exists(_path):
            return []
        with open(_path, "r", encoding="utf-8") as _f:  # noqa: UP015
            _data = json.load(_f)
        if not isinstance(_data, list):
            return []
        _items = [it for it in _data if isinstance(it, dict)]
        return _items[:limit] if isinstance(limit, int) and limit > 0 else _items
    except Exception as _e:
        logger.warning("[voice_event] 读取持久化语音事件失败: %s", _e)
        return []


def save_voice_event(entry: dict, username=None) -> bool:
    """追加一条语音事件到当前用户持久层（新的在前，截断至上限）。fail-safe：失败返回 False。

    诚实红线：entry 无有效 text 一律拒绝写入（转写失败绝不落占位数据）。
    旧文件损坏时重建而非中断（旧数据已不可靠，保留只会持续污染读取）。
    """
    try:
        if not isinstance(entry, dict) or not str(entry.get("text", "")).strip():
            return False
        _path = _voice_events_path(username)
        os.makedirs(os.path.dirname(_path), exist_ok=True)
        _items: list = []
        if os.path.exists(_path):
            try:
                with open(_path, "r", encoding="utf-8") as _f:  # noqa: UP015
                    _old = json.load(_f)
                if isinstance(_old, list):
                    _items = [it for it in _old if isinstance(it, dict)]
            except Exception:
                _items = []
        _items.insert(0, entry)
        _items = _items[:_VOICE_EVENTS_MAX]
        from modules.atomic_io import atomic_json_dump
        atomic_json_dump(_items, _path)
        return True
    except Exception as _e:
        logger.warning("[voice_event] 保存语音事件失败: %s", _e)
        return False


def clear_voice_events(username=None) -> int:
    """清空当前用户持久化语音事件，返回真实清除条数；文件缺失返回 0；失败返回 -1（诚实语义）。"""
    try:
        _path = _voice_events_path(username)
        if not os.path.exists(_path):
            return 0
        try:
            with open(_path, "r", encoding="utf-8") as _f:  # noqa: UP015
                _old = json.load(_f)
            _n = len(_old) if isinstance(_old, list) else 0
        except Exception:
            _n = 0
        os.remove(_path)
        return _n
    except Exception as _e:
        logger.warning("[voice_event] 清空语音事件失败: %s", _e)
        return -1


# ── 事件主表入库（2026-11-03：语音→事件库闭环，复用 23 页 SignalEngine.add_event）──
# 23 页事件管理走本地 SignalEngine（CSV data/events.csv，原子写），不是 backend REST——
# 直接复用同一引擎即零后端改动；构造较重（StockFetcher/EventMiner…），惰性单例仅在
# 用户点击入库时创建。
_VE_ENGINE = None


def _get_signal_engine():
    """SignalEngine 惰性单例（与 23 页 get_engine 同源同款）。"""
    global _VE_ENGINE
    if _VE_ENGINE is None:
        from modules.signal import SignalEngine
        _VE_ENGINE = SignalEngine()
    return _VE_ENGINE


def map_sentiment_to_strength(lean) -> str:
    """语音情绪倾向 → 事件库五档（modules.event_levels.STRENGTH_ORDER 单一真理源）。

    诚实映射：语音规则标注只有「利好/利空/中性/多空交织」的倾向，**无法判定强度**，
    一律落「小」档（小利好/小利空），多空交织与未知 → 中性。绝不冒充「大」档判定。
    """
    from modules.event_levels import STRENGTH_ORDER
    _m = {"positive": "小利好", "negative": "小利空", "mixed": "中性", "neutral": "中性"}
    out = _m.get(str(lean), "中性")
    return out if out in STRENGTH_ORDER else "中性"


def save_voice_event_to_db(entry: dict) -> dict:
    """把已标注语音事件写入事件追踪主表（SignalEngine.add_event → data/events.csv）。

    标题取转写文本（>50 字截断加 …）；日期取标注时间（仅日期部分）；类型由情绪倾向
    映射（见 ``map_sentiment_to_strength``）。返回 ``{"ok": bool, "message": str}``；
    失败诚实降级——主表写入失败不影响 JSON 存档（两者独立，谁成功如实说谁）。
    """
    try:
        if not isinstance(entry, dict) or not str(entry.get("text", "")).strip():
            return {"ok": False, "message": "无有效转写文本，不入主表（不臆造）"}
        engine = _get_signal_engine()
        title = str(entry["text"]).strip()
        if len(title) > 50:
            title = title[:50] + "…"
        _ts = str(entry.get("ts") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        engine.add_event(
            _ts[:10],
            str(entry.get("ticker") or "").strip(),
            title,
            map_sentiment_to_strength(entry.get("sentiment_lean")),
        )
        return {"ok": True, "message": "已写入事件追踪主表（data/events.csv），可在 23 页事件时间轴查看"}
    except Exception as e:  # noqa: BLE001 - 入库失败诚实降级，不抛不臆造
        logger.warning("[voice_event] 写入事件主表失败: %s", e)
        return {"ok": False,
                "message": f"写入主表失败（{type(e).__name__}）；语音事件仍保留在 JSON 存档中"}
