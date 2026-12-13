"""P1 量化信号加载器（StockSignal 接入层）。

从 P1-QuantFactor 导出的 ``signal_*.json`` 读取「未来 N 日超额收益概率」信号，
供 StockSignal 页面展示看多/看空榜单与三信号 A/B 对比。

信号 JSON schema（由 P1 ``scripts/06_export_signal.py`` 产出）：

    {
      "model": "ev" | "gru" | "fusion" | "baseline",
      "latest_date": "2026-08-14",
      "horizon": 10,
      "top_long":  [{"symbol": "sh600869", "pred": 0.0298, "rank": 1.0}, ...],    # 看多（前 N）
      "top_short": [{"symbol": "sh603118", "pred": -0.0545, "rank": 0.0007}, ...], # 看空（后 N）
      "daily":     [{"date": "2026-05-18", "symbol": "sh600000",
                     "score": -0.014, "signal": "中性"}, ...]
    }

文件默认在 P1 仓库，StockSignal 通过可配置目录自动发现（见 ``discover_source_dirs``）。

⚠️ 口径说明（务必随页面展示）：
- 这是「统计意义上的超额收益概率」，**不是**「明天必涨/必跌」的预测。
- 2026 单年口径订正：此前「仍为负」系 rf=15 错配桶（信号 10 日窗口在 15 日持有中衰减）所致；阶段 18/19 改用 rf=10（=horizon，非重叠桶）后 2026 已转正——GRU +8.67%、EV(fusion) +11.56%，多年度（2022–2026）复合正期望不变。
- 信号为市场中性多空（看多/看空各 N 只）；A 股零售场景通常**仅取多头侧**或降权空头。
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date, datetime
from pathlib import Path

# T-1296：共享 loader 的默认 TTL 取自项目档位常量（禁止裸数字）。
# 必须是模块级 import——tests/test_ttl_import_guard.py 会在导入后断言 hasattr(mod, "TTL_TIERS")。
from modules.cache_utils import TTL_TIERS  # noqa: I001

logger = logging.getLogger(__name__)

try:
    import pandas as pd
except Exception:  # pragma: no cover - 页面已自带 pandas
    pd = None

def age_days_from_latest(latest_date, today=None):
    """P1 信号滞后自然日数（T-331 诚实披露，纯函数）。

    - latest_date: "YYYY-MM-DD" 或带时间的 ISO 串（取前 10 位解析）；
    - today 缺省取 date.today()；
    - latest_date 为 None/空/解析失败 → 返回 None（unavailable，绝不编造 0）；
    - 未来日期（时钟偏差）→ 钳 0，不返负数。
    口径说明：自然日非交易日，用于「滞后披露」而非精确交易日计数。
    """
    if not latest_date or not isinstance(latest_date, str):
        return None
    try:
        d = datetime.strptime(latest_date[:10], "%Y-%m-%d").date()
    except ValueError:
        # ui_audit_exempt: 输入类型/取值非法时返回空，防御性契约（非数据缺失）
        return None
    base = today or date.today()
    return max(0, (base - d).days)


# 模型中文名映射（用于 UI 展示）
MODEL_LABELS = {
    "ev": "EV 事件因子",
    "gru": "GRU",
    "fusion": "regime 融合",
    "baseline": "基线 LightGBM",
    # h20 强信号（2026-11-13 部署）：更长持有期(20日) baseline，IC 0.064 vs h10 0.060，
    # 低波动 regime 下信号更强更稳；独立 model key(baseline20) 不覆盖现有 baseline(h10)。
    "baseline20": "基线 LGB·h20(强信号)",
    # 主推候选（2026-11-13 起设为默认/主推；recommend=False，系老板 override 谨慎闸）：
    # v41 估值因子小权重融合，净夏普 +1.490 跑赢现役 A(+1.354)；近期段弱于早期段(P3 未过)。
    "v41blend_w30": "v41 融合(w0.30)·主推",
}


def discover_source_dirs():
    """返回候选信号目录列表（按优先级），自动发现 P1 导出的 ``signal_*.json``。

    优先级：环境变量 ``P1_SIGNAL_DIR`` → StockSignal 自托管目录 ``data/p1_signals``
    → P1-QuantFactor 默认产出目录（本地开发直连，免复制大文件）。
    """
    dirs: list[str] = []
    env = os.environ.get("P1_SIGNAL_DIR")
    if env:
        dirs.append(env)
    # 相对 StockSignal 根目录的 data/p1_signals（自托管首选，放这里可脱离 P1 路径依赖）
    try:
        root = Path(__file__).resolve().parent.parent
        dirs.append(str(root / "data" / "p1_signals"))
    except Exception as e:
        logger.debug(f"[R-01] p1_signal Path.resolve 失败: {e}")
        pass
    # P1-QuantFactor 默认产出目录（本地开发机直连，免复制 55MB 大文件）
    # 锐评修复（R3）：原为硬编码的机器专属绝对路径 `E:/project/sj/...`——
    # 本项目是双机开发 + 有部署场景，该路径在另一台机器/部署环境上根本不存在，
    # 会导致信号目录静默失效（不报错、只是找不到信号），属隐蔽故障。
    # 改为环境变量 `P1_SIGNAL_FALLBACK_DIR` 可覆盖，保留原路径作默认值不影响本机。
    fallback = os.environ.get(
        "P1_SIGNAL_FALLBACK_DIR", r"E:/project/sj/data/P1/processed/signals"
    )
    dirs.append(fallback)
    # 去重保序
    seen: set[str] = set()
    out: list[str] = []
    for d in dirs:
        if d and d not in seen:
            seen.add(d)
            out.append(d)
    return out


def discover_findings_dir() -> list[str]:
    """返回候选「毕设三算法证据」目录列表（按优先级），供 experiment_findings.json 发现。

    优先级：环境变量 ``P1_FINDINGS_DIR`` → P1-QuantFactor 默认 processed 目录
    （本地开发直连，与 ``discover_source_dirs`` 同 pattern）。发现的目录里找
    ``experiment_findings.json``（由 P1 ``scripts/20_export_findings.py`` 产出），
    交由 ``experiment_improvements.load_live_findings(results_dir=...)`` 消费。

    注意：与信号目录不同，这里**没有** StockSignal 自托管副本——证据 JSON 必须
    是 P1 侧真实导出（live=True 的诚实语义），仓库内副本会被误读为离线快照。
    """
    dirs: list[str] = []
    env = os.environ.get("P1_FINDINGS_DIR")
    if env:
        dirs.append(env)
    # P1-QuantFactor 默认 processed 目录（abs 默认值仅允许出现在本单一真理源，
    # 见 test_event_pool_bridge.test_no_module_hardcodes_p1_abs_path）
    fallback = os.environ.get(
        "P1_FINDINGS_FALLBACK_DIR", r"E:/project/sj/data/P1/processed"
    )
    dirs.append(fallback)
    seen: set[str] = set()
    out: list[str] = []
    for d in dirs:
        if d and d not in seen:
            seen.add(d)
            out.append(d)
    return out


def _load_one(path: str):
    with open(path, "r", encoding="utf-8") as f:  # noqa: UP015
        return json.load(f)


def format_rank(rank, as_percent=False):
    """把 P1 信号的 rank 字段格式化为展示字符串（单一真理源）。

    锐评 R8：看多榜 top_long 的 rank 是序数（1,2,3…），看空榜 top_short 的 rank 是
    百分位（0.0007…）。页面曾统一 `rank*100` 渲染，导致看多榜出现 100%/200%/300% 的荒谬值。
    序数直接取整展示，百分位才乘 100 显示为百分比。
    """
    try:
        r = float(rank)
    except (TypeError, ValueError):
        return "—"
    if as_percent:
        return f"{r * 100:.2f}%"
    return f"{r:.0f}"


class P1SignalLoader:
    """懒加载、按 model 缓存的 P1 信号读取器。

    只在首次访问某模型时解析其 JSON（含daily大数组），并缓存解析结果，
    后续访问零成本。适合 ev(11MB)/gru(55MB)/fusion(55MB) 混合场景。
    """

    def __init__(self, source_dirs=None, ttl: int | None = 300):
        self.source_dirs = source_dirs or discover_source_dirs()
        # ttl：秒。None=永不过期。配合文件 mtime 检测，P1 重新导出信号即自动刷新（实时刷新）。
        self.ttl = ttl
        self._cache: dict[str, dict] = {}      # model -> {"path","mtime","ts","data"}
        self._files: dict[str, str] | None = None  # 扫描结果缓存

    # ---- 文件扫描 ----
    def _scan(self) -> dict[str, str]:
        if self._files is not None:
            return self._files
        found: dict[str, str] = {}
        for d in self.source_dirs:
            p = Path(d)
            if not p.exists():
                continue
            for fp in sorted(p.glob("signal_*.json")):
                try:
                    meta = _load_one(str(fp))
                except Exception as e:
                    logger.warning("P1 信号文件解析失败，跳过: %s: %s", fp, e)
                    continue
                model = (meta.get("model")
                         or fp.stem.replace("signal_", "").replace("_h10", ""))
                # 归一化 model key：部分导出把 horizon 写进了 model 字段
                # （如 "baseline_h10"），会被当成与 "baseline" 不同的模型，
                # 导致 UI 出现重复/丑陋的条目。按设计约定 model key 不含
                # horizon，统一剥掉尾部 _h<数字>（h10/h20/...）。
                model = re.sub(r"_h\d+$", "", model)
                if model in found:
                    # 同 model 以文件体积更大者优先（更完整/更晚导出）
                    try:
                        if fp.stat().st_size > Path(found[model]).stat().st_size:
                            found[model] = str(fp)
                    except Exception as e:
                        logger.debug(f"[R-01] p1_signal 文件体积比较失败 fp={fp}: {e}")
                        pass
                else:
                    found[model] = str(fp)
        self._files = found
        return found

    def available_models(self) -> list[str]:
        return sorted(self._scan().keys())

    def load(self, model: str) -> dict:
        """加载某模型信号 JSON；带缓存 + 实时刷新（文件 mtime 变化或超 ttl 即重载）。"""
        files = self._scan()
        if model not in files:
            raise KeyError(
                f"未找到模型 {model} 的信号文件（已搜索：{self.source_dirs}）")
        path = files[model]
        cached = self._cache.get(model)
        if cached is not None and cached.get("path") == path:
            try:
                cur_mtime = os.path.getmtime(path)
            except Exception:
                cur_mtime = None
            # 文件被重新导出（mtime 变化）→ 立即重载；否则在 ttl 内复用
            fresh = (cur_mtime is not None and cached.get("mtime") == cur_mtime)
            if fresh and (self.ttl is None or (time.time() - cached["ts"]) <= self.ttl):
                return cached["data"]
        data = _load_one(path)
        try:
            mtime = os.path.getmtime(path)
        except Exception:
            mtime = None
        self._cache[model] = {"path": path, "mtime": mtime, "ts": time.time(), "data": data}
        return data

    def invalidate(self, model: str | None = None) -> None:
        """手动清除缓存（🔄 刷新按钮用）。model=None 清除全部。"""
        if model is None:
            self._cache.clear()
        else:
            self._cache.pop(model, None)

    # ---- 视图 ----
    def top_long(self, model: str, n: int | None = None) -> list[dict]:
        rows = self.load(model).get("top_long", []) or []
        return rows[:n] if n else rows

    def top_short(self, model: str, n: int | None = None) -> list[dict]:
        rows = self.load(model).get("top_short", []) or []
        return rows[:n] if n else rows

    def latest_date(self, model: str):
        return self.load(model).get("latest_date")

    def signal_age_days(self, model: str):
        """信号滞后自然日数（T-331 诚实披露）：latest 缺失 → None（不编造）。"""
        return age_days_from_latest(self.latest_date(model))

    @staticmethod
    def model_label(model: str) -> str:
        return MODEL_LABELS.get(model, model)

    def daily_df(self, model: str):
        if pd is None:
            return None
        data = self.load(model).get("daily", []) or []
        return pd.DataFrame(data)

    def summary(self) -> dict:
        out: dict = {}
        for m in self.available_models():
            try:
                d = self.load(m)
            except Exception as e:
                logger.warning("P1 模型 %s 摘要加载失败，跳过: %s", m, e)
                continue
            out[m] = {
                "label": self.model_label(m),
                "latest_date": d.get("latest_date"),
                "horizon": d.get("horizon"),
                "n_top_long": len(d.get("top_long", []) or []),
                "n_top_short": len(d.get("top_short", []) or []),
                "n_daily": len(d.get("daily", []) or []),
            }
        return out

    def quality(self, model: str) -> dict | None:
        """返回该模型信号的 quality 体检块（若无则 None）。

        当前仅 gru 独立信号路带此块（status=research_only / usable_for_decision=false /
        反号证据 / 报告路径）。页面据此如实告知用户「禁止用于投资决策」，不静默混入榜单。
        """
        return self.load(model).get("quality")

    # ---- A/B 对比 ----
    def top_overlap(self, model_a: str, model_b: str, n: int = 20):
        """两个模型 top_long（前 n 只）的 Jaccard 重叠度与重叠只数。"""
        a = {r["symbol"] for r in self.top_long(model_a, n)}
        b = {r["symbol"] for r in self.top_long(model_b, n)}
        if not a and not b:
            return 0.0, 0
        inter = len(a & b)
        union = len(a | b)
        return (inter / union if union else 0.0), inter


# ── 进程内共享 loader（T-1296）──
# 背景：``P1SignalLoader`` 的 ttl 缓存是**实例级**的（self._cache / self._files）。
# 调用方每次 ``P1SignalLoader()`` 都等于缓存从未生效——每次都要扫描目录 + 解析
# 11MB 的 signal_*.json，实测单次 1.5~1.8s。同类入口已经出现两处：
#   - backend/api/read_routes.py::event_long_list  → event_driven_long_list
#   - modules/data_health.py::_p1_event_latest_date
# 因此收口到本函数：进程内复用同一 loader；TTL 到期重建一次（既能重新扫描目录、
# 发现 P1 换文件名，又保留 loader 内部按文件 mtime 的实时刷新语义）。
_SHARED_LOADER: dict = {"loader": None, "ts": 0.0}


def get_shared_loader(ttl: int | None = None) -> P1SignalLoader:
    """返回进程内共享的 :class:`P1SignalLoader`（默认 5 分钟档）。

    ⚠️ 新代码不要直接 ``P1SignalLoader()``：实例级缓存会导致每次调用都重新解析
    大文件。需要「立即重读」时用 ``get_shared_loader().invalidate(model)``。

    :param ttl: 缓存秒数；None → ``TTL_TIERS["sentiment"]``（300s）。
        共享实例的 ttl 以**创建时**为准，调用方统一用默认值即可。
    """
    eff_ttl = TTL_TIERS["sentiment"] if ttl is None else ttl
    now = time.time()
    loader = _SHARED_LOADER.get("loader")
    if loader is None or (now - float(_SHARED_LOADER.get("ts") or 0.0)) > eff_ttl:
        loader = P1SignalLoader(ttl=eff_ttl)
        _SHARED_LOADER["loader"] = loader
        _SHARED_LOADER["ts"] = now
    return loader  # type: ignore[return-value]
