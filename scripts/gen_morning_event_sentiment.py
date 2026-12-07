# -*- coding: utf-8 -*-
"""生成「牧羊人情绪 × 事件因子」共振早报（盘前）。

诚实口径红线：
- 取数只用真实本地数据；缺失即写「缺」，绝不合成/示例填充。
- 事件因子陈旧（滞后>N 天）必须显式说明降权多少，不得照常给出满仓建议。
- 数据源时效逐源摊开 as_of / lag_days，lag>4 标「已降权」，detect_stall 判停更标「停更」。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, date

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, ROOT)
DATA_DIR = os.path.join(ROOT, "data")

TODAY = date.today().isoformat()


def _age_days(d: str | None) -> int | None:
    if not d:
        return None
    try:
        return (date.today() - date.fromisoformat(str(d)[:10])).days
    except Exception:
        return None  # ui_audit_exempt(T-239R2): except 内优雅降级哨兵-已审


def _freshness_cap_note(freshness_status: str, eff_pct: int, raw_pct: int, ctx: str) -> str:
    """整体数据新鲜度对仓位的「实际约束」说明（诚实口径，三分支）。

    必须区分「封顶真的压低了仓位」与「推导本身已低于阈值」：
    - 封顶真实生效：原始推导 > 阈值且展示仓位恰为阈值 → 写「触发封顶」；
    - 有封顶阈值但未约束：展示仓位本就低于阈值 → 明确「封顶未实际约束」，
      防御来自推导本身，绝不能把低仓位误归因为「陈旧封顶」；
    - 源本就新鲜（无封顶阈值）→ 不得出现「陈旧封顶」「None%」之类措辞。

    封顶阈值取 modules.decision.FRESHNESS_CAPS（单一真理源，勿在此硬编码）。
    """
    from modules.decision import FRESHNESS_CAPS
    cap = FRESHNESS_CAPS.get(freshness_status)
    if cap is not None and raw_pct > cap and eff_pct == cap:
        return (f"**整体数据陈旧（{freshness_status}）触发封顶 {eff_pct}%**"
                f"（原始推导 {raw_pct}% 被压到封顶阈值），并非基于当日新鲜信号的高仓位")
    if cap is not None:
        return (f"**输入源整体{freshness_status}（封顶阈值 {cap:.0f}%）已显式告警，"
                f"但当日推导仓位 {eff_pct}% 本就低于该阈值，封顶未实际约束**；"
                f"仓位由当日推导本身决定（{ctx}），并非因陈旧封顶")
    if freshness_status == "ok":
        return (f"输入源整体新鲜（ok），未触发任何新鲜度降级；"
                f"仓位由当日推导本身决定（{ctx}）")
    return (f"输入源新鲜度未知（{freshness_status}），未施加封顶（不臆造新鲜度）；"
            f"仓位由当日推导本身决定（{ctx}）")


def _overall_freshness_status(sources: dict) -> tuple[str, dict]:
    """整体新鲜度判定的唯一入口：返回 (freshness_status, fresh 明细)。

    freshness_status 取值 ok / warn / stale / unknown；assess_freshness 契约上必返
    status，此处仍容错取值——缺失时按 unknown 处理（不臆造新鲜度，也就不施加封顶）。
    main() 经此 helper 绑定 freshness_status，「定义」是具名函数的输出而非内联
    局部变量，AST 守卫 test_morning_report_freshness_status_bound_before_use 据此钉接线。
    """
    from modules.decision import assess_freshness
    fresh = assess_freshness(sources)
    return str(fresh.get("status") or "unknown"), fresh


def latest_snapshot_file() -> str:
    """data/snapshots/ 下日期最大的 JSON；无则回退 daily_snapshot.json。"""
    arch = os.path.join(DATA_DIR, "snapshots")
    best = None
    if os.path.isdir(arch):
        for n in os.listdir(arch):
            if n.endswith(".json") and len(n) >= 10:
                d = n[:10]
                if best is None or d > best:
                    best = d
    if best:
        return os.path.join(arch, f"{best}.json")
    return os.path.join(DATA_DIR, "daily_snapshot.json")


def read_signal_meta_cheap(path: str) -> dict:
    """只读取文件头部取 latest_date / model（避免加载 55MB 大文件）。"""
    out = {"latest_date": None, "model": None}
    try:
        with open(path, "r", encoding="utf-8") as f:
            head = f.read(400)
        m = re.search(r'"latest_date"\s*:\s*"([^"]+)"', head)
        if m:
            out["latest_date"] = m.group(1)
        m = re.search(r'"model"\s*:\s*"([^"]+)"', head)
        if m:
            out["model"] = m.group(1)
    except Exception as e:
        print(f'[R-01] 晨报 JSON latest_date/model 解析失败: {e}')
        pass
    return out


def read_signal_quality_cheap(path: str) -> "dict | None":
    """从文件尾部读取 quality 体检块（避免加载 55MB 大文件）。

    quality 位于信号 JSON 末尾、体积小（~600 字符），故只读尾部 8KB 即可截取，
    再做括号匹配提取对象后 json.loads。读取失败 / 无 quality 块 → 返回 None（不编造）。
    当前仅 gru 一路带此块（status=research_only / usable_for_decision=false）。
    """
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            sz = f.tell()
            f.seek(max(0, sz - 8192))
            tail = f.read().decode("utf-8", errors="ignore")
        idx = tail.find('"quality"')
        if idx < 0:
            return None
        start = tail.find("{", idx)
        if start < 0:
            return None
        depth = 0
        for i in range(start, len(tail)):
            c = tail[i]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return json.loads(tail[start:i + 1])
        return None
    except Exception as e:  # noqa: BLE001
        # ui_audit_exempt: 已知静默降级 — 取数或转换失败返回空值，上层按空态处理，不伪造结果
        print(f"[R-01] 晨报 quality 解析失败: {e}")
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="预览不落盘")
    args = ap.parse_args()

    from modules.decision import derive_position
    from modules.data_health import health_rows_enriched

    # ── 1) 最新每日快照 ──
    snap_path = latest_snapshot_file()
    with open(snap_path, "r", encoding="utf-8") as f:
        snap = json.load(f)
    snap_date = snap.get("date")
    temp = snap.get("temperature")
    fc = snap.get("signals")
    bias = snap.get("bias")
    cycle = snap.get("cycle")
    score = snap.get("score")
    promo_overall = snap.get("promo_overall")

    # ── 2) 事件因子信号（EV 事件因子，决策主源）──
    ev_path = os.path.join(DATA_DIR, "p1_signals", "signal_ev_h10.json")
    ev_meta = read_signal_meta_cheap(ev_path)
    ev_long_count = None
    ev_short_count = None
    ev_mean_pred = None
    ev_adj_nominal = None
    ev_available = False
    if os.path.exists(ev_path):
        try:
            with open(ev_path, "r", encoding="utf-8") as f:
                ev = json.load(f)
            top_long = ev.get("top_long") or []
            top_short = ev.get("top_short") or []
            ev_long_count = len(top_long)
            ev_short_count = len(top_short)
            ev_mean_pred = (sum(float(r.get("pred", 0.0) or 0.0) for r in top_long[:20]) / min(20, len(top_long))) if top_long else None
            n = min(50, ev_long_count)
            ev_adj_nominal = min(5, n // 10) if ev_long_count else None
            ev_available = ev_long_count > 0
        except Exception as e:
            ev_meta["error"] = str(e)
    ev_as_of = ev_meta.get("latest_date")
    ev_lag = _age_days(ev_as_of)

    # 跨模型 latest_date（cheap head 读取），展示各模型同样陈旧的现实
    cross_models = []
    for fn in ["signal_ev_h10.json", "signal_gru_h10.json", "signal_fusion_h10.json", "signal_baseline_h10.json", "signal_ens_v39gru_w025_h10.json"]:
        p = os.path.join(DATA_DIR, "p1_signals", fn)
        if os.path.exists(p):
            m = read_signal_meta_cheap(p)
            cross_models.append({"file": fn, "model": m.get("model") or fn.replace("signal_", "").replace("_h10.json", ""),
                                 "latest_date": m.get("latest_date"), "lag": _age_days(m.get("latest_date")),
                                 "quality": read_signal_quality_cheap(p)})
    # fusion 模型离群检测（动态，替代硬编码「仍停滞 2026-08-14」——该脚注曾长期失真）：
    # 取跨模型清单中 fusion 的真实 latest_date/lag，若明显落后于其它模型则标注离群，否则标注已同步。
    _fusion_cm = next((c for c in cross_models if c["file"] == "signal_fusion_h10.json"), None)
    if _fusion_cm and _fusion_cm.get("latest_date"):
        _f_lag = _fusion_cm.get("lag")
        _others_lag = [c["lag"] for c in cross_models
                       if c["file"] != "signal_fusion_h10.json" and c.get("lag") is not None]
        # 离群 = fusion 比其它模型**显著更旧**（滞后更大）。注意方向：fusion 滞后 - 其它最小滞后 ≥ 7 才判离群。
        _outlier = bool(_f_lag is not None and _others_lag and (_f_lag - min(_others_lag)) >= 7)
        _fusion_note = (f"（注：fusion 模型滞后 {_f_lag} 天、明显落后于其它模型，已列于第四节跨模型清单）"
                        if _outlier
                        else f"（注：fusion 模型已刷新至 {_fusion_cm['latest_date']}，与其它模型同步）")
    else:
        _fusion_note = "（注：无 fusion 信号文件）"

    # ── 3) 数据源时效（data_health.health_rows_enriched，唯一权威口径）──
    # 必须先落盘一次「当前真实观测」，否则 detect_stall 会拿过期的观测历史（本仓上次
    # 写表停在 2026-09-17）去判停更，把 mtime 实际新鲜的源（连板晋级率/市场温度/快照）
    # 误标「停更」——那是另一种不诚实。落盘当前观测后：
    #   · 真冻结源（牧羊人 09-04、P1 08-14）as_of 未推进 → last_advance 不更新 → 仍判停更（正确）
    #   · 新鲜源（mtime 今/昨）as_of 推进 → last_advance=今日 → frozen=0 → 不判停更（正确）
    try:
        from modules.data_health import record_health_observation
        record_health_observation()
    except Exception as e:  # noqa: BLE001
        print(f"[warn] 写入健康观测失败（不影响时效判定）: {e}")
    rows = health_rows_enriched()
    _hrow = {r["name"]: r for r in rows}
    # 决策输入源的「真实数据截止日」一律取自 health_rows_enriched()（不以快照内部
    # data_freshness 为准，避免快照把牧羊人标成 09-15 而 CSV 末行实际是 09-10 的口径漂移）。
    _decision_sources = {
        "牧羊人情绪": _hrow.get("牧羊人情绪", {}).get("as_of"),
        "事件因子": ev_as_of,
        "连板晋级率": _hrow.get("连板晋级率", {}).get("as_of"),
        "市场温度缓存": _hrow.get("市场温度缓存", {}).get("as_of"),
    }
    # freshness_status：后续仓位封顶与晨报文案的唯一依据。经模块级 helper
    # _overall_freshness_status 具名产出（容错取 status，缺失按 unknown 处理，
    # 不臆造新鲜度）；main 内不内联实现，AST 守卫钉住该接线形态。
    freshness_status, fresh = _overall_freshness_status(_decision_sources)

    # ── 4) 仓位建议（走 derive_position 口径）──
    # 含事件因子名义催化(+2pt，来自陈旧信号)
    pos_with_event = derive_position(temp, score, bias, cycle, promo_overall,
                                     event_adj=ev_adj_nominal, freshness_status=freshness_status)
    # 诚实对照：事件因子陈旧 → 视为降权至 0 时不施加催化（event_adj=0，不写「信号不可用」，
    # 信号其实可用只是陈旧；下文 诚实口径 段会显式说明剔除原因）
    pos_no_event = derive_position(temp, score, bias, cycle, promo_overall,
                                   event_adj=0, freshness_status=freshness_status)
    # 若事件因子不可用（缺），derive_position 也会走 event_adj=None 路径
    if not ev_available:
        pos_with_event = pos_no_event

    from modules.decision import FRESH_STALE_DAYS, FRESH_WARN_DAYS
    ev_stale = bool(ev_available and ev_lag is not None and ev_lag >= FRESH_STALE_DAYS)
    # 红线强化：事件因子「已降权(lag>4)」或「被 detect_stall 判停更」→ 同样视为不可信、
    # 不参与当日共振，不得据此宣称「真实背离/新鲜」。这与第四节 data_health 的
    # 已降权/停更 标注必须一致（否则同一源既标「停更」又在第三节称「新鲜」自相矛盾）。
    _ev_down = bool(ev_available and ev_lag is not None and ev_lag > FRESH_WARN_DAYS)
    _p1_stalled = bool(_hrow.get("P1 事件因子", {}).get("stalled"))
    ev_failed = bool(ev_stale or _ev_down or _p1_stalled)
    # 诚实口径：事件因子陈旧（滞后≥陈旧阈值）或已降权(lag>4)或停更或缺失 → 当日不施加其催化，
    # 以「剔除陈旧/缺位催化」后的仓位作为对外展示的「建议仓位」。
    eff_pos = pos_no_event if (ev_failed or not ev_available) else pos_with_event

    # ── 诚实口径精度修正（红线相关）──
    # 必须区分「整体数据陈旧封顶」与「推导本身已极低仓位」：
    #   · eff_pos 已带 freshness_status（stale/warn 封顶）。再算一次不带新鲜度封顶的
    #     原始仓位 pos_raw，交由 _freshness_cap_note 判定「封顶是否真的约束了仓位」。
    #   · 若推导本身已低于封顶阈值，绝不能写「整体数据陈旧触发封顶 X%」——那是把推导结果误归因为封顶。
    _eff_adj = 0 if (ev_failed or not ev_available) else ev_adj_nominal
    pos_raw = derive_position(temp, score, bias, cycle, promo_overall,
                              event_adj=_eff_adj, freshness_status=None)

    # ── 5) 共振判断 ──
    # 牧羊人方向
    shepherd_dir = bias  # 偏多/偏空/中性
    # 事件因子方向：多头池 pred>0 即偏多
    ev_dir = "偏多" if (ev_available and ev_mean_pred is not None and ev_mean_pred > 0) else ("缺" if not ev_available else "中性")

    if not ev_available:
        resonance = "事件因子缺位"
    elif ev_failed:
        # 事件因子已陈旧（滞后≥陈旧阈值）：方向不可信、不参与当日共振。
        # 诚实口径：仅当**双方都有明确相反方向**（偏多 vs 偏空）才标「背离」；
        # 若任一方为「中性/缺位」则不算背离，标「陈旧失效」——避免把"中性 vs 偏多"
        # 这种无方向信号误标成背离（那是另一种不诚实）。
        if shepherd_dir in ("偏多", "偏空") and ev_dir in ("偏多", "偏空") and shepherd_dir != ev_dir:
            resonance = "背离 + 事件因子陈旧失效（陈旧信号不参与当日决策）"
        else:
            resonance = "事件因子陈旧失效（不参与当日共振）"
    elif shepherd_dir in (None, "中性") or ev_dir in (None, "中性", "缺"):
        resonance = "一方缺位/中性"
    elif shepherd_dir == ev_dir:
        resonance = "同向共振"
    else:
        resonance = "背离"

    # ── 6) 渲染 Markdown ──
    def fmt(v, missing="缺"):
        return missing if v in (None, "", "缺") else v

    lines = []
    lines.append(f"# 牧羊人情绪 × 事件因子 共振早报（盘前）")
    lines.append("")
    lines.append(f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ｜ 报告基准日（今日）：**{TODAY}**")
    lines.append(f"> 数据快照：`{os.path.basename(snap_path)}`（快照数据日 {fmt(snap_date)}）")
    lines.append(f"> 口径：仓位建议严格走 `modules/decision.derive_position`；数据源时效走 `modules/data_health.health_rows_enriched()`。")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 一、当日仓位建议
    lines.append("## 一、当日仓位建议（derive_position 口径）")
    lines.append("")
    p = eff_pos
    lines.append(f"**建议仓位：{p['pct']}% ｜ 档位：{p['band']}** （配色 {p['color']}）")
    lines.append("")
    lines.append("推导明细（逐因子留痕）：")
    for r in p["reasons"]:
        lines.append(f"- {r}")
    lines.append("")
    if not ev_available:
        lines.append("> ⚠️ **诚实口径**：事件因子信号缺失（无可用 P1 信号文件/多头池为空），`derive_position` 走 `event_adj=None` 路径——**未施加任何事件催化，不臆造**。")
    else:
        if ev_stale:
            down_pct = (pos_with_event["pct"] - pos_no_event["pct"])
            # 诚实口径：档位/归因必须动态。历史文案硬编码「防御结论」「防御完全由牧羊人驱动」，
            # 但牧羊人偏多日 raw 推导本就激进（如 72%/偏多），对外中性仓位实为 stale 封顶压出，
            # 硬编码「防御」会失真。按「封顶是否实际约束」动态归因（与第五节 _freshness_cap_note 同口径）。
            from modules.decision import FRESHNESS_CAPS as _CAPS_ev
            _cap_ev = _CAPS_ev.get(freshness_status)
            _cap_bound_ev = bool(_cap_ev is not None and pos_raw["pct"] > _cap_ev and eff_pos["pct"] == _cap_ev)
            if _cap_bound_ev:
                _ev_attrib = (f"**{eff_pos['band']} {eff_pos['pct']}% 结论不变**；对外仓位由整体数据陈旧封顶决定"
                              f"（原始推导 {pos_raw['pct']}% 被压到 {int(_cap_ev)}%），"
                              f"陈旧催化剔除与否的 {down_pct}pt 差值已被封顶压平，未因过期催化抬高仓位")
            else:
                _ev_attrib = (f"**{eff_pos['band']} {eff_pos['pct']}% 结论不变**；对外仓位由当日推导本身决定"
                              f"（剔除陈旧催化后 raw {pos_raw['pct']}%），未因过期催化抬高仓位")
            lines.append(f"> ⚠️ **诚实口径（事件因子降权）**：事件因子截至 **{ev_as_of}**（滞后 **{ev_lag}** 天，{'超过' if ev_lag > FRESH_STALE_DAYS else '已达'} {FRESH_STALE_DAYS} 天陈旧阈值），"
                         f"其名义 +{ev_adj_nominal}pt 催化基于过期数据。本早报将其**视为降权至≈失效（贡献≈0）**。"
                         f"对照：施加陈旧催化仓位={pos_with_event['pct']}%，剔除后={pos_no_event['pct']}%，"
                         f"差值 {down_pct}pt——{_ev_attrib}。")
        elif ev_failed:
            # 事件因子已降权(lag>4) 或 被 detect_stall 判停更，但 lag 尚未达 8 天陈旧阈值：
            # 仍属「不可信/已降权」区间，按失效处理，不计入共振、不施加其催化（红线一致口径）。
            down_pct = (pos_with_event["pct"] - pos_no_event["pct"])
            _down_tags = []
            if _ev_down:
                _down_tags.append(f"滞后 {ev_lag} 天（>4，已降权）")
            if _p1_stalled:
                _down_tags.append("被 detect_stall 判停更")
            lines.append(f"> ⚠️ **诚实口径（事件因子降权）**：事件因子截至 **{ev_as_of}**（{('、'.join(_down_tags))}），"
                         f"虽滞后未达 {FRESH_STALE_DAYS} 天陈旧阈值，但已落入「已降权/停更」区间，方向信号当日不可信。"
                         f"本早报将其**视为降权至≈失效（贡献≈0）**，不计入共振、亦不施加其名义 +{ev_adj_nominal}pt 催化。"
                         f"对照：施加催化仓位={pos_with_event['pct']}%，剔除后={pos_no_event['pct']}%，"
                         f"差值 {down_pct}pt——**防御结论（{pos_no_event['band']} {pos_no_event['pct']}%）不变**。"
                         f"与第四节 data_health 的「已降权/停更」标注口径一致。")
        else:
            lines.append(f"> 事件因子滞后 {ev_lag} 天（未达降权阈值且未判停更），名义 +{ev_adj_nominal}pt 催化按正常口径计入。")
    lines.append("")

    # 二、牧羊人情绪 & 事件因子
    def _score_st(a):
        try:
            a = float(a)
        except Exception:
            return "缺"
        if a < 40:
            return "偏冷（<40）"
        if a < 60:
            return "中性偏暖（40-60）"
        if a <= 75:
            return "偏热（60-75）"
        return "过热（>75）"

    def _temp_st(t):
        try:
            t = float(t)
        except Exception:
            return "缺"
        if t < 20:
            return "极低温（<20，触发极端风控封顶）"
        if t < 40:
            return "低温（20-40）"
        if t < 60:
            return "中性（40-60）"
        if t < 80:
            return "偏暖（60-80）"
        return "高温（≥80）"

    _CYCLE_DESC = {
        "主升高潮": "趋势最一致、容错最高", "修复确认": "右侧拐点确认、顺势加",
        "修复试探": "方向未明、仅观测", "高潮分化": "一致预期末端、分歧加大",
        "退潮": "亏钱效应扩散、最该防守", "冰点": "情绪杀至极致、超卖试探",
    }

    def _cycle_st(c):
        if not c:
            return "缺"
        core = str(c).split("（")[0].strip()
        return _CYCLE_DESC.get(core, "其他阶段")

    lines.append("## 二、牧羊人情绪分 × 状态　与　事件因子强度")
    lines.append("")
    lines.append("| 维度 | 数值 | 状态（按真实值动态判定，非模板填充） |")
    lines.append("| --- | --- | --- |")
    lines.append(f"| 牧羊人情绪分（score） | **{fmt(score)}** | {_score_st(score)} |")
    lines.append(f"| 次日方向（bias） | **{fmt(bias)}** | {fmt(bias, '缺')} |")
    lines.append(f"| 情绪周期（cycle） | **{fmt(cycle)}** | {_cycle_st(cycle)} |")
    lines.append(f"| 市场温度 | **{fmt(temp)}** | {_temp_st(temp)} |")
    lines.append(f"| 晋级率（promo_overall） | {fmt(promo_overall)} | {('样本不足/缺，不调节' if promo_overall is None else '正常')} |")
    lines.append(f"| 事件因子 latest_date | **{fmt(ev_as_of)}** | 滞后 {fmt(ev_lag)} 天 |")
    lines.append(f"| 事件因子 多头池广度 | **{fmt(ev_long_count)}** 只 | 名义催化 +{fmt(ev_adj_nominal)}pt |")
    lines.append(f"| 事件因子 信号量级（top_long 均值 pred） | **{fmt(round(ev_mean_pred,5) if ev_mean_pred is not None else None)}** | 统计超额收益概率（非涨跌预测） |")
    lines.append(f"| 事件因子 空头池广度 | **{fmt(ev_short_count)}** 只 | 多空对称 |")
    lines.append("")
    if ev_failed:
        # 陈旧 / 已降权 / 停更 → 方向不可信，按失效处理（与第四节标注一致）
        # stale(≥8) 已蕴含 已降权(>4)，为避免"滞后 X 天"重复赘余，stale 成立时不再重复加 已降权 标签。
        _why = []
        if ev_stale:
            _why.append(f"滞后 {fmt(ev_lag)} 天（≥8，陈旧）")
        elif _ev_down:
            _why.append(f"滞后 {fmt(ev_lag)} 天（>4，已降权）")
        if _p1_stalled:
            _why.append("被 detect_stall 判停更")
        ev_dir_note = (f"> 事件因子方向判定：**偏多**（多头池 pred 均值为正）。"
                       f"但因其数据{fmt('、'.join(_why))}（见第四节），方向信号当日不可信，"
                       f"参与共振时按「失效」处理。")
    else:
        ev_dir_note = (f"> 事件因子方向判定：**偏多**（多头池 pred 均值为正），"
                       f"数据截至 {fmt(ev_as_of)}（滞后 {fmt(ev_lag)} 天，新鲜），"
                       f"方向信号可信、参与当日共振。")
    lines.append(ev_dir_note)
    lines.append("")
    _sh_asof = _hrow.get("牧羊人情绪", {}).get("as_of")
    _sh_lag = _hrow.get("牧羊人情绪", {}).get("lag_days")
    _sh_st = _hrow.get("牧羊人情绪", {}).get("status")
    _sh_down = (_sh_lag is not None and _sh_lag > 4)
    _sh_down_tag = "已降权" if _sh_down else "新鲜（未降权）"
    _snap_asof = _hrow.get("今日快照", {}).get("as_of")
    _snap_lag = _hrow.get("今日快照", {}).get("lag_days")
    _snap_st = _hrow.get("今日快照", {}).get("status")
    _snap_stalled = _hrow.get("今日快照", {}).get("stalled")
    if _snap_stalled:
        _snap_tag = "已停更"
    elif _snap_st == "stale":
        _snap_tag = "已降权（陈旧）"
    elif _snap_st == "warn":
        _snap_tag = "偏旧（warn，未达降权阈值）"
    else:
        _snap_tag = "新鲜（ok）"
    # 本早报喂进 derive_position 的 score/bias/cycle/temp 取自最新每日快照（data/snapshots 最大日期），
    # 而 health 口径的「牧羊人情绪 as_of」来自底层 shepherd_history.csv，两者日期可能不同。
    # 如实标注，避免把「底层 CSV 已刷新」误当成「决策读数已刷新」（反之亦然）。
    lines.append(f"> 📌 **牧羊人底层数据（health 口径）**：`shepherd_history.csv` 末行 = **{fmt(_sh_asof)}**（滞后 {fmt(_sh_lag)} 天，状态 {fmt(_sh_st)}，{_sh_down_tag}）。")
    # 如实描述「快照 vs 底层 CSV」的关系：谁新谁旧取决于实际数据，不预置方向。
    _snap_newer = (_sh_lag is not None and _snap_lag is not None and _sh_lag > _snap_lag)
    if _snap_newer:
        _gap = _sh_lag - _snap_lag
        # 封顶措辞须按「封顶是否实际约束仓位」动态判定（与第五节 _freshness_cap_note 同口径），
        # 不可仅按 freshness_status in (warn,stale) 硬编码「已触发陈旧封顶」——
        # 当推导仓位本就低于封顶阈值时（如 warn 阈值60% vs 推导9%），封顶并未约束，
        # 硬编码会与第五节「封顶未实际约束」自相矛盾（11-12 同类 bug 残留）。
        from modules.decision import FRESHNESS_CAPS as _CAPS
        _cap_val = _CAPS.get(freshness_status)
        if _cap_val is not None and pos_raw["pct"] > _cap_val and eff_pos["pct"] == _cap_val:
            _fresh_cap_inline = f"已据此触发陈旧封顶 {eff_pos['pct']}%"
        elif _cap_val is not None:
            _fresh_cap_inline = (f"封顶阈值 {_cap_val:.0f}% 已显式告警但未实际约束"
                                 f"（当日推导仓位 {eff_pos['pct']}% 低于该阈值）")
        else:
            _fresh_cap_inline = "未触发陈旧封顶"
        lines.append(f"> ⚠️ **注意（决策读数来源 vs 底层历史）**：本早报喂进 `derive_position` 的 score/bias/cycle/temp 取自"
                     f"**最新每日快照 `{os.path.basename(snap_path)}`（快照数据日 {fmt(snap_date)}，当日实时抓取）**；"
                     f"而 health 口径的「牧羊人情绪」源 `shepherd_history.csv` 末行仅到 **{fmt(_sh_asof)}**（滞后 {fmt(_sh_lag)} 天，{_sh_down_tag}）——"
                     f"**快照的牧羊人读数（{fmt(snap_date)}）比底层广度历史 CSV（{fmt(_sh_asof)}）新 {_gap} 天**。这意味着 "
                     f"`derive_position` 内由 `compute_dual_factor_inputs()` 计算的 regime/herd 拥挤因子基于落后的广度历史（{fmt(_sh_asof)}）；"
                     f"当前整体新鲜度判定为 **{freshness_status}**（决策输入源最大滞后 {fmt(fresh.get('max_lag_days'))} 天），"
                     f"{_fresh_cap_inline}；"
                     f"regime/herd 因子本身基于落后 {fmt(_sh_lag)} 天的广度已如实标注，未误用过期广度抬高建议。")
    else:
        lines.append(f"> ⚠️ **注意（决策读数来源 vs 底层历史）**：本早报喂进 `derive_position` 的 score/bias/cycle/temp 取自"
                     f"**最新每日快照 `{os.path.basename(snap_path)}`（快照数据日 {fmt(snap_date)}）**；"
                     f"health 口径的「牧羊人情绪」源 `shepherd_history.csv` 末行 = **{fmt(_sh_asof)}**（滞后 {fmt(_sh_lag)} 天，{_sh_down_tag}）。"
                     f"两者一致/底层更新时，决策读数已反映最新广度；不一致时以 health 口径为准逐源摊开滞后。")
    lines.append("")

    # 三、共振
    lines.append("## 三、两者是否共振")
    lines.append("")
    lines.append(f"**判定：{resonance}**")
    lines.append("")
    lines.append(f"- 牧羊人情绪方向：**{fmt(shepherd_dir)}**（bias={fmt(bias)} + cycle={fmt(cycle)}）")
    _ev_dir_lag_note = (f"数据截至 {fmt(ev_as_of)}，滞后 {fmt(ev_lag)} 天，已失效" if ev_failed
                        else f"数据截至 {fmt(ev_as_of)}，滞后 {fmt(ev_lag)} 天，新鲜")
    lines.append(f"- 事件因子方向：**{fmt(ev_dir)}**（{_ev_dir_lag_note}）")
    lines.append("")
    if resonance.startswith("同向"):
        # 红线：同向分支不得硬编码「60%/86%/warn」——那是 10-27 旧场景残留，
        # 任何非该数值的组合（stale 封顶40%、raw 其它值）都会失真。改为动态引用当日真实仓位/封顶状态。
        _same_cap = _freshness_cap_note(
            freshness_status, eff_pos["pct"], pos_raw["pct"],
            f"bias={fmt(bias)}、cycle={fmt(cycle)}、温度={fmt(temp)}")
        lines.append(f"**可执行解读**：牧羊人情绪（{fmt(shepherd_dir)}）与事件因子（{fmt(ev_dir)}）同向，可互为印证；"
                     f"当日仓位 {eff_pos['pct']}% / {eff_pos['band']}，{_same_cap}。"
                     f"同向仅提升方向置信度，仍需按上述时效口径执行，不盲目加仓。")
    elif resonance.startswith("背离"):
        if ev_failed:
            # 事件因子陈旧/降权/停更：背离由「新鲜牧羊人 vs 过期事件」构成，过期信号不可信
            # → 当日决策以牧羊人单一有效信号为准，事件因子不参与共振。
            # 红线：失效原因按真实分类动态拼（_why 已在第二节构造：滞后≥8陈旧 / 滞后>4已降权 / 被判停更），
            # 不得硬编码"滞后≥8天或已降权/停更"这种泛化串——今日 P1 仅陈旧+已降权非停更，泛化串会误导。
            _why_fail = "、".join(_why) if _why else "已降权"
            lines.append(f"**可执行解读**：牧羊人情绪与事件因子方向相反（背离），且事件因子已陈旧失效（{_why_fail}），"
                         "**今日决策以牧羊人情绪为唯一有效信号**。事件因子的陈旧信号不参与当日共振，"
                         "避免用过期催化抬高仓位。")
        else:
            # 真实背离：双方信号均新鲜，方向相反——不是陈旧误判。
            # 红线：牧羊人负向因子、事件催化幅度、档位一律取自当日真实推导
            # （p["reasons"] / ev_adj_nominal / eff_pos），不得硬编码 -8/-5/-6/-19pt/+1pt/中性
            # —— 那些是 10-29 高潮分化场景残留，退潮/梯队偏薄日全对不上（11-18 实测失真）。
            _neg_reasons = [r for r in p["reasons"] if "减仓" in r]
            _neg_desc = "、".join(_neg_reasons) if _neg_reasons else "牧羊人负向因子"
            lines.append(f"**可执行解读**：牧羊人情绪（{fmt(shepherd_dir)}）与事件因子（{fmt(ev_dir)}）方向相反，"
                         f"且**双方信号均新鲜**——这是**真实背离**，不是陈旧误判。"
                         f"当前仓位由牧羊人推导主导（{_neg_desc}），事件因子 +{fmt(ev_adj_nominal)}pt 仅小幅对冲、"
                         f"未改变 {eff_pos['band']} 档位的方向。"
                         f"背离提示「消息面催化与盘面情绪打架」，应降低对任一单一信号的置信度、不盲目跟随任一方；"
                         f"建议维持 {eff_pos['band']} 仓位、等待方向收敛。")
    elif resonance == "事件因子缺位":
        lines.append("**可执行解读**：事件因子缺位，仓位完全由牧羊人情绪驱动；未施加任何事件催化（不臆造）。")
    elif resonance.startswith("事件因子陈旧失效"):
        # 失效原因必须与第一节/第四节同口径：真陈旧(≥8) / 已降权(>4) / 判停更，
        # 不得硬编码「≥8天」——lag=6 被 detect_stall 判停更时同样进本分支，硬编码会自相矛盾。
        _fail_why = []
        if ev_stale:
            _fail_why.append(f"滞后 {fmt(ev_lag)} 天（≥{FRESH_STALE_DAYS}，陈旧）")
        elif _ev_down:
            _fail_why.append(f"滞后 {fmt(ev_lag)} 天（>{FRESH_WARN_DAYS}，已降权）")
        if _p1_stalled:
            _fail_why.append("被 detect_stall 判停更")
        if not _fail_why:
            _fail_why.append(f"lag={fmt(ev_lag)}（失效判定见第四节）")
        lines.append("**可执行解读**：事件因子" + '、'.join(_fail_why) +
                     f"（as_of {fmt(ev_as_of)}），方向信号当日不可信，**不参与当日共振**，"
                     "其名义 +2pt 催化已显式剔除（见第一节诚实口径）。")
        if _snap_lag is not None and _snap_lag > 4:
            lines.append(f"今日牧羊人决策读数取自**已停更的快照**（数据日 {fmt(snap_date)}，滞后 {fmt(_snap_lag)} 天）；"
                         f"底层 `shepherd_history.csv` 仅到 {fmt(_sh_asof)}，需重跑 `daily_snapshot.py` 刷新。")
        else:
            lines.append(f"今日牧羊人决策读数取自**{'当日新鲜' if _snap_lag == 0 else '较新'}快照**（数据日 {fmt(snap_date)}，"
                         f"滞后 {fmt(_snap_lag)} 天，ok）；但 health 口径的底层广度历史 `shepherd_history.csv` 仅到 "
                         f"{fmt(_sh_asof)}（滞后 {fmt(_sh_lag)} 天，{_sh_down_tag}），regime/herd 双因子可能基于落后 "
                         f"{fmt(_sh_lag)} 天的广度历史。仓位已据整体陈旧封顶。")
    else:
        lines.append("**可执行解读**：一方缺位/中性，决策以有效信号为准，不强行合成共振。")
    lines.append("")

    # 四、数据源时效（红线）
    lines.append("## 四、各数据源时效（诚实口径红线）")
    lines.append("")
    lines.append("> 规则：`lag>4 天` → 标注 **已降权**；`detect_stall` 判为停更 → 标注 **停更**。")
    lines.append("")
    lines.append("| 数据源 | as_of（真实数据截止日） | 滞后天数 | 状态 | 备注 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for r in rows:
        asof = fmt(r.get("as_of"), "缺")
        lag = r.get("lag_days")
        lag_s = "缺" if lag is None else f"{lag} 天"
        status = r.get("status", "unknown")
        stalled = r.get("stalled")
        notes = []
        if lag is not None and lag > 4:
            notes.append("**已降权**")
        if stalled:
            notes.append("**停更**")
        if status == "stale":
            notes.append("陈旧")
        elif status == "warn":
            notes.append("偏旧")
        elif status == "unknown":
            notes.append("未知")
        note = "；".join(notes) if notes else "新鲜"
        lines.append(f"| {r.get('name')} | {asof} | {lag_s} | {status} | {note} |")
    lines.append("")
    lines.append("**跨模型事件信号 latest_date（逐模型核对；主源新鲜度见第二节，离群模型单独标注）：**")
    for cm in cross_models:
        _q = cm.get("quality")
        _q_tag = ""
        if _q is not None and not _q.get("usable_for_decision", True):
            _q_tag = "　·　⚠️ **research_only，禁止用于投资决策**"
        lines.append(f"- `{cm['file']}`（{cm['model']}）：latest_date **{fmt(cm['latest_date'])}**，滞后 **{fmt(cm['lag'])}** 天{_q_tag}")
    lines.append("")
    # 诚实口径：市场温度缓存 as_of 现取自 market_cache.db 的 market_indicator_cache 表**内容最大日期**
    # （内容日期；T-214 起由 mtime 改内容日期——mtime 会被健康观测表等无关写入刷新，属假新鲜，已废弃）。
    # 本早报实际喂进 derive_position 的温度仍来自 {snap_date} 快照，以快照数据日为准更稳。
    _mt_row = _hrow.get("市场温度缓存", {})
    lines.append(f"> ⚠️ **诚实口径（市场温度缓存 as_of 取内容日期）**：该源 `as_of={fmt(_mt_row.get('as_of'))}` "
                 f"取 `market_cache.db` 的 `market_indicator_cache` 表**内容最大日期**（T-214 起改用内容日期；"
                 f"旧口径取文件 mtime 会被健康观测表等无关写入刷新、属假新鲜，已废弃）。"
                 f"本早报实际喂入决策的市场温度 **{fmt(temp)}** 取自 `{os.path.basename(snap_path)}`"
                 f"（快照数据日 {fmt(snap_date)}，滞后 {fmt(_hrow.get('今日快照', {}).get('lag_days'))} 天），"
                 f"以「温度来自 {fmt(snap_date)} 快照、滞后 {fmt(_hrow.get('今日快照', {}).get('lag_days'))} 天」为准。")
    lines.append("")

    # 五、核心结论
    lines.append("## 五、核心结论")
    lines.append("")
    _p1_stalled = _hrow.get("P1 事件因子", {}).get("stalled")
    if ev_available and ev_failed:
        _sh_ev_note = "叠加事件因子已降权" + ("+停更" if _p1_stalled else "")
    elif ev_available:
        _sh_ev_note = f"事件因子新鲜（lag{fmt(ev_lag)}，+{fmt(ev_adj_nominal)}pt 催化已计入）"
    else:
        _sh_ev_note = "事件因子缺位"
    _sh_down_tag5 = "已降权" if _sh_down else "新鲜"
    # 事件催化是否计入当日对外展示仓位的诚实表述（红线相关，必须随 ev_failed 动态）：
    #   · 事件因子陈旧/降权/停更/缺位 → 显式写「已剔除/未计入」；
    #   · 事件因子新鲜 → 写「已正常计入」，并说明 +Npt 已纳入。
    if ev_available and not ev_failed:
        _event_included_note = (f"事件因子（新鲜 lag{fmt(ev_lag)}）催化 +{fmt(ev_adj_nominal)}pt 已计入")
    elif ev_failed:
        # 红线：必须按真实 stall 状态动态拼「停更」，不得像旧版硬编码"已降权/停更"
        # ——此前 23 次 P1 恰真停更，巧合掩盖;今日 P1 仅陈旧+已降权但导出仍在跑(非停更)，
        # 硬编码会误报停更、夸大故障。仅当 detect_stall 确判停更才加"+停更"。
        _ev_dw = "已降权" + ("+停更" if _p1_stalled else "")
        _event_included_note = f"事件因子{_ev_dw}，催化已剔除"
    else:
        _event_included_note = "事件因子缺位未计入"
    _gap = (_sh_lag - _snap_lag) if (_sh_lag is not None and _snap_lag is not None) else None
    _cap_phrase = _freshness_cap_note(
        freshness_status, eff_pos["pct"], pos_raw["pct"],
        f"bias={fmt(bias)}、cycle={fmt(cycle)}、温度={fmt(temp)}、连板晋级率={fmt(promo_overall)}")
    lines.append(f"1. **仓位**：{eff_pos['pct']}% / {eff_pos['band']}——"
                 f"{_event_included_note}；牧羊人情绪快照读数 bias={fmt(bias)}、cycle={fmt(cycle)}，"
                 f"决策所用快照数据日 {fmt(snap_date)}（滞后 {fmt(_snap_lag)} 天，{_snap_tag}）；"
                 f"底层牧羊人 CSV 截至 {fmt(_sh_asof)}（滞后 {fmt(_sh_lag)} 天，{_sh_down_tag5}），{_sh_ev_note}，"
                 f"{_cap_phrase}。")
    lines.append(f"2. **牧羊人情绪**：score={fmt(score)}、bias={fmt(bias)}、cycle={fmt(cycle)}，{_cycle_st(cycle)}。"
                 f"（注：该 score/bias/cycle 取自最新快照 `{os.path.basename(snap_path)}` 数据日 {fmt(snap_date)}，"
                 f"滞后 {fmt(_snap_lag)} 天、{_snap_tag}；health 口径的底层广度历史 `shepherd_history.csv` 仅到"
                 f" {fmt(_sh_asof)}（滞后 {fmt(_sh_lag)} 天，{_sh_down_tag5}），"
                 f"{('快照较 CSV 新 ' + str(_gap) + ' 天，regime/herd 双因子或基于落后广度' if _gap and _gap > 0 else '两者一致/CSV 更新')}）")
    if ev_available:
        if ev_failed:
            # 红线：同 _event_included_note，按真实 stall 状态动态拼「停更」，不硬编码。
            _ev_dw2 = "已降权" + ("+停更" if _p1_stalled else "")
            _ev3 = (f"**因{_ev_dw2}（滞后 {fmt(ev_lag)} 天）已降权至≈失效，未计入当日共振，亦未抬高仓位**"
                    f"{_fusion_note}。")
        else:
            _ev3 = (f"**数据新鲜（滞后 {fmt(ev_lag)} 天），+{fmt(ev_adj_nominal)}pt 催化已正常计入当日仓位与共振**"
                    f"{_fusion_note}。")
        lines.append(f"3. **事件因子**：latest_date={fmt(ev_as_of)}（滞后 {fmt(ev_lag)} 天），多头池 {fmt(ev_long_count)} 只、名义催化 +{fmt(ev_adj_nominal)}pt；{_ev3}")
    else:
        lines.append(f"3. **事件因子**：缺（无可用信号），未施加催化。")
    if resonance.startswith("同向") or resonance.startswith("背离"):
        if ev_failed:
            # 红线：按真实 stall 状态动态拼「停更」，不硬编码。
            _ev_dw3 = "已降权" + ("+停更" if _p1_stalled else "")
            _res4 = f"事件因子{_ev_dw3}，不参与当日决策，今日以牧羊人单一有效信号防守。"
        elif resonance.startswith("同向"):
            _res4 = "事件因子新鲜催化已计入当日共振，与牧羊人互为印证。"
        else:
            # 真实背离（双方均新鲜）：事件因子新鲜但其方向与牧羊人相反，+1pt 已计入当日仓位，
            # 未改变由牧羊人推导主导的中性偏防守方向；不强行合成共振。
            _res4 = ("事件因子新鲜（lag%d）但其方向与牧羊人相反，构成**真实背离**；"
                     "其 +%spt 催化已计入当日仓位，未改变由牧羊人推导主导的%s方向。"
                     % (ev_lag, ev_adj_nominal, eff_pos["band"]))
    elif resonance == "事件因子缺位":
        _res4 = "事件因子缺位，仓位完全由牧羊人情绪驱动，未施加任何事件催化（不臆造）。"
    elif resonance.startswith("事件因子陈旧失效"):
        # 红线：不得硬编码「防守」——今日档位为「中性」，防守说法失真；改按真实档位动态表述。
        _res4 = (f"事件因子陈旧不参与当日决策，今日以牧羊人单一有效信号为准，"
                 f"档位 {eff_pos['band']}（{eff_pos['pct']}%）。")
    else:
        _res4 = "一方缺位/中性，决策以有效信号为准，不强行合成共振。"
    lines.append(f"4. **共振**：{resonance}——{_res4}")
    _downgraded_src = [r.get("name") for r in rows
                       if (r.get("lag_days") is not None and r["lag_days"] > 4) or r.get("stalled")]
    _honest5 = (f"已降权/停更源（{'、'.join(_downgraded_src)}）逐项标注" if _downgraded_src
                else "本次各源 lag 均≤4 且无源被判停更，无源需降权")
    lines.append(f"5. **诚实提示**：事件因子、各源时效已逐源摊开；{_honest5}，未用合成/示例数据填充。")
    lines.append("")

    md = "\n".join(lines)

    out_path = os.path.join(DATA_DIR, "reports", f"morning_event_sentiment_{TODAY}.md")
    if args.dry_run:
        print(f"[dry-run] 将写出 {out_path}")
        return 0
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(md)

    # 也打印核心结论到 stdout（automation 日志可读）
    print("=" * 60)
    print(f"早报已生成：{out_path}")
    print(f"快照数据日：{snap_date} ｜ 今日：{TODAY}")
    print(f"建议仓位（对外展示，{'已剔除陈旧/降权事件催化' if (ev_failed or not ev_available) else '含事件催化'}）：{eff_pos['pct']}% / {eff_pos['band']}")
    if ev_available and not ev_failed:
        print(f"   → 含事件催化口径：{pos_with_event['pct']}% / {pos_with_event['band']}")
    print(f"牧羊人：score={score} bias={bias} cycle={cycle} temp={temp}")
    print(f"事件因子：as_of={ev_as_of} lag={ev_lag} 多头池={ev_long_count} 名义催化=+{ev_adj_nominal}pt")
    print(f"整体新鲜度：{freshness_status}（max_lag={fresh['max_lag_days']}）")
    print(f"共振：{resonance}")
    print("=" * 60)
    # 数据源时效摘要
    for r in rows:
        tag = []
        if r.get("lag_days") is not None and r["lag_days"] > 4:
            tag.append("已降权")
        if r.get("stalled"):
            tag.append("停更")
        print(f"  · {r['name']}: as_of={r.get('as_of')} lag={r.get('lag_days')} status={r.get('status')} {(' '.join(tag) if tag else '')}")


if __name__ == "__main__":
    main()
