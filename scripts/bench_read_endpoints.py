"""只读端点性能基线（T-1290）。

为什么需要：v2 前端有 75 个只读端点，此前没有任何耗时记录——某个端点从 30ms
悄悄涨到 800ms，页面上只会表现为「打开变慢」，没人能指出是哪一条、从哪次改坏。

做法：进程内 `app.test_client()` 逐端点真实 GET（不开端口、不影响老板常驻的 5050），
记录 P50 / P95 / 最大值，写进 `docs/backend/READ-PERF-BASELINE.md`（含机器可读块）。

诚实口径：
  - 鉴权失败 / 5xx / 数据缺失的端点**记状态但不编造耗时**（p50/p95 为 null），
    单独列在「不可测端点」，绝不把失败混进平均值把基线拉低；
  - 默认只测「读本地数据为主」的核心端点；`--all` 才遍历全部可自动探测端点
    （含会走网络抓取的个股类端点，慢且可能超时，慎用）。

用法：
    python scripts/bench_read_endpoints.py                    # 生成/刷新基线
    python scripts/bench_read_endpoints.py --all --rounds 3   # 全量端点粗测
    python scripts/bench_read_endpoints.py --check            # 只比对，漂移即 exit 1
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT_MD = ROOT / "docs" / "backend" / "READ-PERF-BASELINE.md"
# 全量体检报告（--all）单独落盘：含联网类端点与首轮冷启动，**不进** --check 的回归判定，
# 否则会把「本身就要联网」的端点当成性能退化，把基线阈值撑到没有意义。
AUDIT_MD = ROOT / "docs" / "backend" / "READ-ENDPOINTS-AUDIT.md"

# 核心端点：只读本地数据、不需要联网，能在任何机器上稳定复现。
# 刻意不含 market-sentiment：它的指标缓存过期时会同步联网抓取（实测单轮 56s），
# 会把基线拉成「几十秒」，让 --check 的阈值失去意义。它属于「带上游刷新的端点」，
# 要测请用 --all 并人工判断。
CORE_ENDPOINTS = [
    "/api/v2/read/diagnostics",
    "/api/v2/read/decision-loop-health",
    "/api/v2/read/daily-snapshot",
    "/api/v2/read/p1-signals",
    "/api/v2/read/backtest-runs",
    "/api/v2/read/data-refresh-state",
    "/api/v2/read/breadth-history",
    # T-1296：事件驱动看多榜（只读本地 P1 信号文件）。此前每次请求都 new 一个
    # P1SignalLoader，实例级缓存从未生效，实测 1.5s；收口到共享 loader 后 ~1ms。
    # 纳入基线正是为了钉住「不许回退到每次重建加载器」。
    "/api/v2/read/event-long-list",
]

# 慢端点判定（用于文档标注，不影响 --check 的判定阈值）
SLOW_MS = 200.0
# 相对退化阈值：实测 P95 超过基线的该倍数，或绝对值多出 ABS_SLACK_MS
DEGRADE_FACTOR = 2.0
ABS_SLACK_MS = 200.0


def _client_and_token():
    """临时库 + 测试用户，拿到可鉴权的 test_client（不碰生产库）。

    必须先关掉 P1 同步调度线程：create_app 默认会拉起它，测量脚本若顺手触发一次
    「同步 + 体检 + 落盘」，等于让「测性能」变成「写生产状态」，副作用不可接受。
    """
    import tempfile

    os.environ.setdefault("STOCKSIGNAL_ENABLE_P1_SYNC_SCHEDULER", "0")

    from backend.app import create_app
    from backend.auth.service import issue_token
    from backend.config import Config
    from backend.extensions import db
    from backend.models import User

    tmpdir = tempfile.mkdtemp(prefix="perfbench_")
    dbfile = os.path.join(tmpdir, "bench.db")

    class _C(Config):
        TESTING = True
        RATE_LIMIT_ENABLED = False
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{dbfile}"

    app = create_app(_C)
    with app.app_context():
        db.create_all()
        u = User(username=f"perf{int(time.time())}", role="user")
        u.set_password("Pass@123")
        db.session.add(u)
        db.session.commit()
        token = issue_token(u)
    return app.test_client(), token


def _auto_paths(client, token) -> list[str]:
    """后端动态枚举出的可自动探测端点（不含需参端点）。"""
    resp = client.get("/api/v2/read/diagnostics", headers={"Authorization": f"Bearer {token}"})
    data = (resp.get_json(silent=True) or {}).get("data") or {}
    return [e["path"] for e in data.get("endpoints") or [] if e.get("probe_path")]


def _measure(client, token, path: str, rounds: int, headers: dict) -> dict:
    """真实 GET 若干次。失败不编耗时，如实记状态码与错误。"""
    times: list[float] = []
    last_status = None
    err = None
    for i in range(rounds + 1):
        started = time.perf_counter()
        try:
            resp = client.get(path, headers=headers)
            elapsed = (time.perf_counter() - started) * 1000.0
            last_status = resp.status_code
            if resp.status_code >= 500:
                err = f"HTTP {resp.status_code}"
                break
        except Exception as e:  # noqa: BLE001
            last_status = None
            err = f"{type(e).__name__}: {e}"[:160]
            break
        # 首次为热身，**不计入**正式样本（旧实现漏了这一步，导致冷启动被算成 P95，
        # 把 /diagnostics 误标成 1.8s 的慢端点——实测稳态只有 50~60ms）。
        if i == 0:
            continue
        times.append(elapsed)

    if not times:
        return {
            "path": path, "status": last_status, "ok": False,
            "p50_ms": None, "p95_ms": None, "max_ms": None,
            "rounds": 0, "slow": False, "error": err or "无有效样本",
        }

    times_sorted = sorted(times)
    p95_idx = min(len(times_sorted) - 1, int(round(0.95 * (len(times_sorted) - 1))))
    p95 = times_sorted[p95_idx]
    return {
        "path": path,
        "status": last_status,
        "ok": last_status is not None and last_status < 500,
        "p50_ms": round(statistics.median(times), 1),
        "p95_ms": round(p95, 1),
        "max_ms": round(max(times), 1),
        "rounds": len(times),
        "slow": p95 >= SLOW_MS,
        "error": err,
    }


def _collect(paths: list[str], rounds: int) -> dict:
    client, token = _client_and_token()
    headers = {"Authorization": f"Bearer {token}"}
    rows = [_measure(client, token, p, rounds, headers) for p in paths]
    measured = [r for r in rows if r["ok"] and r["p95_ms"] is not None]
    failed = [r for r in rows if not (r["ok"] and r["p95_ms"] is not None)]
    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "rounds": rounds,
        "degrade_factor": DEGRADE_FACTOR,
        "abs_slack_ms": ABS_SLACK_MS,
        "slow_ms": SLOW_MS,
        "endpoints": rows,
        "measured": len(measured),
        "failed": [r["path"] for r in failed],
    }


def _render(m: dict, *, audit: bool = False) -> str:
    rows = sorted(m["endpoints"], key=lambda r: (r["p95_ms"] is None, -(r["p95_ms"] or 0)))
    slow = [r for r in rows if r["slow"]]
    title = "只读端点全量体检" if audit else "只读端点性能基线"
    intro = (
        "全量可自动探测端点（含依赖上游抓取的个股/研报类）。"
        "本报告只用于找慢点，**不参与** `--check` 的回归判定——"
        "联网端点的耗时取决于外部源，不能当代码退化。"
        if audit else
        "不含网络与网关开销；失败端点不编造耗时，单列在「不可测端点」。"
    )
    lines = [
        f"# {title}",
        "",
        f"> 生成时间：{m['generated_at']} · 由 `python scripts/bench_read_endpoints.py"
        f"{' --all' if audit else ''}` 进程内实测产出。",
        f"> 口径：每端点热身 1 次 + 正式 {m['rounds']} 次取 P50/P95；`app.test_client()` 进程内调用，",
        f"> {intro}",
        "",
        "| 端点 | 状态 | P50 (ms) | P95 (ms) | 最大 (ms) | 标记 |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        p50 = "—" if r["p50_ms"] is None else f"{r['p50_ms']:.1f}"
        p95 = "—" if r["p95_ms"] is None else f"{r['p95_ms']:.1f}"
        mx = "—" if r["max_ms"] is None else f"{r['max_ms']:.1f}"
        status = "—" if r["status"] is None else str(r["status"])
        mark = "偏慢" if r["slow"] else ("不可测" if r["p95_ms"] is None else "")
        lines.append(f"| `{r['path']}` | {status} | {p50} | {p95} | {mx} | {mark} |")
    lines += [
        "",
        f"- 实测成功 {m['measured']} 个端点；偏慢（P95 ≥ {m['slow_ms']:.0f} ms）{len(slow)} 个。",
        f"- 不可测端点（鉴权/5xx/异常）：{'、'.join('`' + p + '`' for p in m['failed']) or '无'}",
        "",
        "## 首轮冷启动与稳态",
        "",
        "- 表内是**稳态**值：每个端点先热身 1 次再计时，冷启动已剔除。",
        "  首次请求本身仍有一次性的解析开销（P1 信号 11MB、fetcher 预热），属进程启动成本，不是每次都慢。",
        "- 若某端点稳态仍明显偏慢，先排查是否又退回「每次新建 loader」——",
        "  这类缺陷会让实例级 TTL 缓存彻底失效（T-1294 修过 `/diagnostics` 的这一处：1.8s → 约 60ms；",
        "  T-1296 修过同一根因的 `/event-long-list`：1.5s → 约 1ms，现已纳入核心基线守着）。",
        "",
    ]
    if audit:
        lines += [
            "## 怎么读这份报告",
            "",
            "- **60 秒以上**：重计算（如每日选股回测本身有 180 秒硬边界）或联网抓全市场快照，",
            "  先确认是否本该命中缓存，再谈优化；不要直接当代码退化。",
            "- **1~10 秒**：多数是多路取数或重算，对照核心基线（全部 ≤70ms）判断是否重复读了同一份数据。",
            "- **100 毫秒~1 秒**：可接受，但要观察是否随数据量线性增长。",
            "- **100 毫秒以内**：正常，不需要动。",
            "",
            "本报告**不参与**回归判定；防倒退请看 `READ-PERF-BASELINE.md` 的 `--check`。",
            "",
        ]
    else:
        lines += [
            "## 回归判定（`--check`）",
            "",
            f"P95 超过基线 **{m['degrade_factor']} 倍**、且绝对增量 > **{m['abs_slack_ms']:.0f} ms** 判为退化。",
            "两个条件同时满足才算退化：纯毫秒级端点（如 2ms→4ms）不会因为倍数翻倍就误报。",
            "",
        ]
    lines += [
        "## 守卫边界",
        "",
        "- 基线反映的是「同一台机器、同一份数据」的相对变化，不是跨机器绝对值对比；",
        "- 不覆盖写端点、需参端点（缺参会 400，测不出真实耗时）；",
        "- 重新生成后需同步 `doc` 内数字与守卫清单（`tests/test_read_perf_baseline.py`）。",
        "",
        "<!-- perf-json",
        json.dumps(m, ensure_ascii=False, indent=2),
        "-->",
        "",
    ]
    return "\n".join(lines)


def _extract_json(text: str) -> dict:
    match = re.search(r"<!-- perf-json\n(.*?)\n-->", text, re.S)
    if not match:
        raise SystemExit("[perf] 文档缺少 perf-json 块")
    return json.loads(match.group(1))


def _check(fresh: dict) -> int:
    if not OUT_MD.is_file():
        print("[perf] 缺少基线文档，请先不带 --check 跑一次")
        return 1
    old = _extract_json(OUT_MD.read_text(encoding="utf-8"))
    oldby = {r["path"]: r for r in old.get("endpoints") or []}
    problems: list[str] = []
    for r in fresh["endpoints"]:
        o = oldby.get(r["path"])
        if o is None:
            problems.append(f"{r['path']}：基线里没有这条（新增端点需先更新基线）")
            continue
        if r["p95_ms"] is None:
            problems.append(f"{r['path']}：本次不可测（{r['error']}），基线 {o['p95_ms']} ms")
            continue
        if o.get("p95_ms") is None:
            continue
        limit = max(o["p95_ms"] * DEGRADE_FACTOR, o["p95_ms"] + ABS_SLACK_MS)
        if r["p95_ms"] > limit:
            problems.append(
                f"{r['path']}：P95 {o['p95_ms']} → {r['p95_ms']} ms，超过阈值 {limit:.1f} ms"
            )
    if problems:
        print("[perf] 检出性能退化：")
        for p in problems:
            print("  -", p)
        return 1
    print("[perf] 未检出退化")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="只读端点性能基线")
    ap.add_argument("--rounds", type=int, default=5, help="每端点正式测量次数（默认 5）")
    ap.add_argument("--all", action="store_true", help="测全部可自动探测端点（含依赖外网的，慢）")
    ap.add_argument("--check", action="store_true", help="只比对不写文件，退化即 exit 1")
    args = ap.parse_args()
    if args.all and args.check:
        print("[perf] --all 与 --check 不能同用：全量含联网端点，不能作为回归判定依据")
        return 2

    client, token = _client_and_token()
    paths = _auto_paths(client, token) if args.all else list(CORE_ENDPOINTS)
    fresh = _collect(paths, max(1, args.rounds))
    if args.check:
        return _check(fresh)

    target = AUDIT_MD if args.all else OUT_MD
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_render(fresh, audit=args.all), encoding="utf-8")
    slow = [r["path"] for r in fresh["endpoints"] if r["slow"]]
    print(f"[perf] 已写 {target.relative_to(ROOT)}")
    print(f"  实测 {fresh['measured']} 个端点，偏慢 {len(slow)} 个：{', '.join(slow) or '无'}")
    print(f"  不可测：{', '.join(fresh['failed']) or '无'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
