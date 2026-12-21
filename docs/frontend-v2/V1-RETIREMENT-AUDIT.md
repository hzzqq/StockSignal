# StockSignal · v1 → v2 迁移程度深度检查（丢弃 v1 决策依据）

> ⚠️ **2026-12-21 口径修正**：老板明确「只舍弃 v1 的前端，不舍弃功能」。本文 §2 的"11 页缺口"结论按"功能退役"口径写成；在"前端退役"口径下，能力实现几乎全在 `modules/`/`backend/`/`data/`，真正风险是**触发孤儿化**（4 项）与**内联能力丢失**（8 项），而非功能整体缺失。QuantAgent RAG 记忆也不属于"纯 v1 本地能力"（经 /tasks 任务链路真实读写，订正 §39 类结论）。执行口径以 `V1-RETIREMENT-EXECUTION-PLAN.md` 为准。

> 审计日期：2026-12-20　｜　审计方式：5 路独立只读真扫 + 主理人独立复核（不采信台账标签，逐页逐源码验证）
> 目的：老板已打算永久丢弃 v1（Streamlit），本文给出**能不能丢、丢什么、怎么丢才不出事**的可复算结论。
> 口径：每条结论带 `文件路径:行号` 或可重跑命令；「真缺口」= v1 有、v2 无且后端无落点；「过期文案」= v2 有能力但页面仍写"仅 v1"。

---

## 0. 结论先行（老板先看这段）

**一句话：技术上 v2 能独立跑，但当前仓库还没为"删除 v1"做好准备——直接删会同时丢功能、红 CI、让后端 500。建议按 §5 的三阶段走，不要一次性删目录。**

| 议题 | 结论 | 证据 |
|---|---|---|
| v2 能否独立运行 | ✅ 能（构建/类型/路由均独立） | `tsc --noEmit` 0 错；`vite build --outDir E:/tmp/mig-audit-dist` exit 0，1393 模块；v2 对 v1 零运行时 import |
| 74 native 标签可信吗 | ⚠️ **数量可信、能力不可信** | 实测 `{native:74,...}` 可复算；但 `v2Mapping.test.ts` 只锁字符串不锁组件内容，"改 label 就过关" |
| 丢弃 v1 会丢功能吗 | ❌ **会，11 页真实缺口**（P0×3 / P1×5 / P2×3） | 两路独立审计（v1 源码 + v2 源码）交叉确认，见 §2 |
| 直接删会红 CI 吗 | ❌ **会，4 处守卫硬锁 pages/** | `test_no_new_streamlit_pages.py`（3 测试）+ `test_v1_pages_catalog.py` + `test_frontend_v2_docs_metrics.py`，实测全绿即证明它们依赖 pages/ 存在 |
| 直接删会让后端崩吗 | ❌ **会，若顺手删 streamlit 依赖** | 5 个模块顶层 `import streamlit` 被 v2 后端端点运行时引用，见 §4 |
| 台账现状 | ⚠️ 自相矛盾且滞后 | `V1-RETIREMENT-PLAN.md:19` 写"❌ 不能整体下线"；`METRICS.md` 主包 128.24 kB vs 刚实测 131.31 kB |

**一句话风险分级**：P0 = 删了就丢核心能力或后端 500；P1 = 删了功能缩水/页面断链；P2 = 体验资产或统计口径损失。

---

## 1. 迁移程度 quantified（数字先摆清）

| 维度 | 实测 | 口径 |
|---|---|---|
| v1 页面（冻结清单 / 磁盘 / 映射） | 74 / 74 / 74，三者完全相等 | `_mig_count.py` 实测；四档全 native |
| v2 叶子路由 | 76（`/login` + 74 app 子路由 + `/legacy`），其中 **8 个纯 redirect** | mig-v2 逐路由读码 |
| v2 真实组件页 | 67（app 内）+ 1 login = 68 | 完整 61 / 部分能力 7 / redirect 8 |
| 完整承接（两路交叉） | ≈50 页 | mig-map 逐页源码核验 |
| 保留意见（口径不同/派生/未深验） | ≈13 页 | 如 15 派生、59 档位派生、66 样本更严 |
| **明确仍有缺口** | **11 页（P0×3 / P1×5 / P2×3）** | 见 §2 |
| 页面自述"未迁移/仅 v1/去 v1" | 7 处 | mig-v2 grep，见 §3 |
| 前后端端点对账 | 前端 ~100 调用路径 / 后端 194 条注册路由，**零断链**（前端调用 100% 有后端路由） | `_mig_api_probe.py` 初筛 + mig-api 逐条核对动态段 |
| 后端有写端点但 v2 无入口 | **4 处**（站点配置 CRUD / 荐股生成 / 异步研报触发 / 旧聊天历史保存） | 前 3 处已在 `HONEST_PENDING` 白名单；第 4 处是守卫盲点 |
| 纯 v1 本地能力、无任何后端端点 | **2 项**（NL 历史方案 `nl_presets.json` / QuantAgent RAG 记忆 `quantagent_memory.json`） | mig-api 全仓 grep 确认 |
| 测试 / 构建 | tsc 0 错；vitest 41/41（映射守卫）+ 9/9（Python 守卫）；build exit 0 | 本轮实测 |

> **关键校正**：台账"74 native + 缺口 0"只在"路由数量"层面成立。`native` 的定义是"v2 有等价页面"，但守卫从不验证等价性——`v2Mapping.test.ts` 只断言 status/to/note 正则 + 四档和 = 74 + key 在磁盘存在。把任意页改成 `{status:'native', to:'/任意合法路径', note:'任意非空串'}` 全部守卫通过。

---

## 2. 🔴 丢弃 v1 会真实损失的能力（11 页，按严重级）

> 每项均由 **v1 源码侧（mig-v1）+ v2 源码侧（mig-map）两路独立取证**，主理人再复核关键项。

### P0（3 项，删了就丢核心差异化能力）

| # | v1 页 | v1 真实能力 | v2 现状（复核证据） | 影响 |
|---|---|---|---|---|
| 1 | `54_今日决策面板.py` | 快照**保存/回填/删除**（`save_note@790`/`backfill_actuals@797`/`delete_note@801` → `data/shepherd_notes.json`）+ SHAP 归因（`shap_style_attribution@315`）+ P1 EV 查询 + 周期回测 + 决策闭环告警 | `DecisionPanel.tsx` 全文 **26 行**，仅渲染 `SnapshotView`；全仓 grep `shepherd_note\|save_note\|delete_note\|backfill_actuals` 在 `backend/api`+`frontend-v2/src` **零命中**；后端只有 `review-notes` 写端点（`read_routes.py:7238`），与 shepherd_notes 无关；`data/shepherd_notes.json` 当前不存在 | **StockSignal 最核心的"情绪→仓位→复盘"闭环丢一半** |
| 2 | `50_市场情绪.py` | 牧羊人预判（`shepherd_forecast`）+ **笔记 CRUD + 回填 + 历史回测**（`save_note@1092`/`delete_note@1106`/`backfill_actuals@1099`）+ 连板辅助 + 自定义历史范围自动补算 + 联动规则 | `MarketSentimentTabbed.tsx:63-64` 只有 `sentiment`/`drivers` 两 tab；上述能力在 v2 无 UI、无端点 | 情绪体系的可落盘复盘与联动规则丢失 |
| 3 | `74_告警引擎.py` | 规则**保存**（`save_rules@109` → `data/alert_rules.json`）+ 日志写入（`write_alert_log@147` → `data/alerts.log`）+ **微信桥推送**（`push_channel.push_text@183`） | `Alerts.tsx` 只有 `JSON.stringify(rulesQ.data, null, 2)` 展示，grep 微信/push/保存零命中；写面板只覆盖价格预警/市场异动，非本地规则+推送链路 | 告警从"能推送"退化为"只看 JSON" |

### P1（6 项，删了功能缩水或断链）

| # | v1 页 | v1 真实能力 | v2 现状 | 影响 |
|---|---|---|---|---|
| 4 | `94_消息中心.py` | 五类消息聚合（异动/社区/系统/研究/荐股）+ 搜索 + 标已读/批量 + 收藏/取消收藏 + 跨模块跳转 | `/alerts` 只有市场异动的已读，无统一消息中心、无收藏、无跨模块跳转 | 全局消息入口丢失 |
| 5 | `35_资金流向.py` | 个股主力资金动向 + 三大指数/行业/ETF 归一化走势对比（`pages/35:417/490/507/553/609`） | `FundFlow.tsx` 只有北向/行业/大盘/融资融券四块 | 资金流分析少两个维度 |
| 6 | `11_股票选取.py` / `24_个股研究.py` | 叠加上证基准归一化对比（`modules/stock_research.py:2005`）+ 收藏当前标的 | v2 grep「收藏/上证基准」在这些目录 **0 命中**；映射 note 却写"无残留" | 过度声明，实为缺口 |
| 7 | `10_行情看板.py` | 龙虎榜、热股榜 expander | `QuoteBoard.tsx` 仅指数/行业榜/市场状态；`:173` 仍写"实时价请用个股分时/行情端点或 v1 看板" | 榜单能力丢失 + 死指引 |
| 8 | `34_体检扫描.py` | 全仓风险**排雷扫描** + 待办清单（`pages/34:662-788`） | `/watch` 只有六维批量体检（最多 20 只），无排雷扫描/待办 | 风控扫描能力丢失 |
| 9 | `90_登录.py` | 短信验证码登录 | v2 映射 note 自承"验证码登录依赖短信网关，v2 不做假功能" | 依赖外部网关，**有意不迁**，可接受但需知悉 |

### P2（3 项，体验资产/统计口径）

- `33_ETF筛选.py`：note 自承"v1 的 session 级收藏与相关推荐未迁"；直播源无基金类型字段故不分类（诚实边界）。
- `86_网页作品集.py`：`components.html` 真 iframe 嵌入开关（`pages/86:94-104`）未迁，v2 只有外链。
- `96_新手教程.py`：教学视频 + Streamlit 快捷键未移植（note 自承，属不适用而非缺陷）。

### 补充：后端有端点但 v2 无入口（4 处，mig-api）

| 端点 | 后端位置 | v2 状态 | 风险 |
|---|---|---|---|
| `POST/PUT/DELETE /api/admin/config` | `config_routes.py:77/54/104` | 未接线，已在 `HONEST_PENDING` 白名单登记 | 中 |
| `POST /api/recommendations/generate` | `recommend_routes.py:73` | 未接线，白名单登记 | 中 |
| `POST /api/research-runs/run` | `research_routes.py:56` | 未接线，白名单登记 | 中 |
| `POST /api/chat/history` | `chat_routes.py:57` | 未接线，且守卫漏过（见 §6 盲点） | 低 |

### 补充：纯 v1 本地能力、无任何后端端点（2 项）

| 数据件 | v1 用途 | v2 现状 | 风险 |
|---|---|---|---|
| `data/nl_presets.json` | 自然语言选股历史方案（`pages/81:146` `save_query_preset`） | 全仓无该键、无 preset CRUD 端点 | 中低（仅存查询文本） |
| `data/quantagent_memory.json` | QuantAgent RAG 跨会话记忆（`rag_module.py:206`） | `/read/quantagent-flow` 只返回静态阶段名，不含记忆 | 中（能力未迁移） |

> 另有 `data/sentiment_edge_calibration.json` 无端点，但属算法内部输入（非 UI 数据源），仅备案。

### 另有 3 项框架级 P2（非页面能力，mig-misc）

| 能力 | v1 | v2 | 影响 |
|---|---|---|---|
| 6 套主题风格 | `ui_theme.py:551-995` classic + terminal/swiss/aurora/ink/cyber/finpro 共 7 套 | `theme.ts:6` 仅 dark/light/system | 6 套品牌风格资产丢失（若老板看重则升 P1） |
| 全局回到顶部 | `scroll_nav.py:283` 浮动 ▲ | 全 src 无实现 | 长页面体验损失 |
| 侧栏通知铃铛 | `widgets.py:1093-1110` 未读摘要 | 只有停摆横幅 + 告警页 | 全局未读提示丢失 |

---

## 3. 🟠 过期文案（v2 有能力但页面说"仅 v1"，丢弃后会误导用户）

这些不是能力缺口，但**删 v1 后会变成死指引/自相矛盾**，必须同步清理：

| 文件:行号 | 当前文案 | 真实情况 |
|---|---|---|
| `Screener.tsx:22/114/224` | "筛选执行仍仅 v1" / "v1 的 81/32 页才执行候选池筛选" / "在 v1 打开" | `NlExecutePanel.tsx:53` 已有 `POST /api/v2/nl-screen/execute` 执行链路 |
| `TradingAccount.tsx:11/15/58` | "非实盘交易实现" / "真实交易能力永久留在 v1" / "真实券商下单能力在 v1 实盘交易页" | 43/44 已于 2026-12-06 授权迁入 `/real-trading`、`/cond-orders` |
| `CatalogView.tsx:41/96/152` | "v2 尚未迁移，需从 v1 打开" / "待迁移" / "需 v1 服务正在运行" | v1 删除后所有 v1 直达链接失效，页本身失去服务对象 |
| `GuideView.tsx:13/30/122/476` | "v2 暂无等价页面" / "未移植" | 部分已迁移（如仓位刻度校准），需逐条复核 |
| `DataSourceView.tsx:17` | "v2 暂无等价页面、但有真实只读端点" | 为 v1 页而存在，v1 删后失去服务对象 |
| `SettingsView.tsx:178` | "v1 服务地址…用于『仅 v1』功能的直达链接" | 删 v1 后为死配置 |
| `ReviewNotes.tsx:21` | "99 决策问答已降级 v1-only" | 已过时，`/decision-qa` 已 native |
| `QuoteBoard.tsx:173`、`Watch.tsx:36/402` | 引导用户去 v1 看实时价/添加自选 | 删 v1 后为死指引 |

---

## 4. 🔴 删除操作的硬约束（这几条不遵守，删完 v2 直接崩/红）

### 4.1 四个 CI 守卫硬锁 pages/ 存在

| 守卫 | 锁什么 | 实测 |
|---|---|---|
| `tests/test_no_new_streamlit_pages.py:43` | pages/ 不许新增页 | 绿 |
| `tests/test_no_new_streamlit_pages.py:55` | **V1_PAGES 里的页不许从磁盘消失** | 绿（删页即红） |
| `tests/test_no_new_streamlit_pages.py:65` | 每页必须有 v2 映射 | 绿 |
| `tests/test_v1_pages_catalog.py:70-77` | 磁盘 pages/ ≥50 且清单与磁盘一致 | 绿 |
| `tests/test_frontend_v2_docs_metrics.py:54` | 四档之和 = 74 | 绿 |
| `frontend-v2` 集成测试 | `statusCounts` = `V1_PAGES.length` = 74 | 41/41 绿 |

> 删 v1 必须**同步改**：冻结清单 `v1Pages.generated.ts`（由 `scripts/gen_v1_pages.py` 扫描 pages/ 生成）、`v2Mapping.ts`、公开数字守卫、`/catalog` 页。否则 CI 全红。

### 4.2 五模块顶层 import streamlit，被 v2 后端运行时引用

| 模块:行 | 引用它的 v2 端点 |
|---|---|
| `modules/page_utils.py:27` | `read_routes.py:1894` from modules.page_utils import get_fetcher |
| `modules/session.py:11` | `nl_execute_routes.py:128` from modules.session import api_get |
| `modules/spot_rank.py:16` | `read_routes.py:2727` from modules.spot_rank import _qq_headers, _qq_prefix |
| `modules/theme_heat.py:20` | `read_routes.py:6124` |
| `modules/voice_event.py:206`（函数内） | `read_routes.py:2174` |

**`requirements.txt:7` 有 `streamlit==1.58.0`——若删 v1 时顺手删这个依赖，上述 v2 端点全部 500。**

### 4.3 绝不能跟 v1 一起删的资产

- `modules/` 整个目录：共享业务/数据层，后端大量 import，删了 v2 后端整体崩。
- `data/` 全部：真理源（daily_snapshot / snapshots / p1_signals / paper_*.json / *.db 等）。
- v2 后端直接读取、`v1-only` 误判会出事的：`webapps/`（`read_routes.py:60,652-655`）、`reports/virtual_users_sim.json`（`:495`）、`thesis/素材/ch6_eval/metrics.json`（`:8092`）、`deliverables/stock-partner/2026-09-11/*`（`export_routes.py:45-49`）、`frontend-v2/public/icon-256.png`。

### 4.4 可留不可删（删了 v1 后变孤儿，但留着无害）

`modules/background_tasks.py`、24 个 streamlit-only 模块（`widgets.py`/`scroll_nav.py`/`top_nav.py`/`ui_theme.py`/`zen_mode.py` 等，除 §4.2 的 5 个外无 v2 引用）；v1 独有资产 `assets/tutorial_walkthrough.html`、`assets/icon-*`、` .streamlit/config.toml`、`Dockerfile.streamlit`、`app.py`、`pages/*.py`。

---

## 5. 建议的丢弃路线（不要一次性删目录）

### 阶段 1 — 补 P0（阻断性，建议先做）
把 §2 的 3 项 P0 纳入 backlog 或明确保留 v1 对应能力：
1. **54 决策面板写闭环**：新增 `GET/PUT/DELETE /api/v2/read/advisor-notes` 封装 `modules.shepherd_note` 的 save_note/delete_note/backfill_actuals，前端 `/decision` 加写面板 + SHAP 归因块。
2. **50 市场情绪**：补 shepherd 预判、笔记 CRUD+回填+回测、联动规则的端点与 tab。
3. **74 告警引擎**：补本地规则 CRUD + 告警日志 + 微信桥推送的后端端点（或明确由后端调度器承接推送，前端只做规则编辑）。

### 阶段 2 — 清文案 + 解守卫（工程性，可与阶段 1 并行）
- 按 §3 逐条清理 8 处过期文案，避免删 v1 后死指引。
- 改 4 处 CI 守卫：`test_no_new_streamlit_pages.py` 改为"v1 冻结清单可显式退役"（加退役开关而非直接删测试）、`test_v1_pages_catalog.py` 同步、`v1Pages.generated.ts` 与 `v2Mapping.ts` 收口、公开数字守卫更新。
- `/catalog` 页改写为"v1 已退役"说明页，`/data` 页重新定位，`/settings` 去掉 v1 地址配置。
- **保留 `requirements.txt` 的 streamlit 依赖**，直到 §4.2 的 5 个模块完成 streamlit 解耦（把 `get_fetcher`/`api_get`/`_qq_headers` 等纯函数迁到不依赖 streamlit 的模块）。

### 阶段 3 — 真正删除
- 确认阶段 1/2 完成 + 全量测试绿后，再删 `pages/`、`app.py`、v1-only 资产。
- 保留 `modules/` 与 `data/` 不动。
- 更新 `V1-RETIREMENT-PLAN.md` 的"❌ 不能整体下线"结论为已完成退役，并同步 `METRICS.md` 实测数字。

---

## 6. 复算命令（老板可自行验证）

```bash
cd E:/project/ks/StockSignal
# 冻结清单/磁盘/映射三者计数
python E:/project/ks/_mig_count.py
# CI 守卫（删 v1 会红的那几个）
python -m pytest tests/test_no_new_streamlit_pages.py tests/test_v1_pages_catalog.py tests/test_frontend_v2_docs_metrics.py -q
# 四档数字实测
cd frontend-v2 && node node_modules/vitest/vitest.mjs run src/features/catalog/v2Mapping.test.ts tests/integration/w4e-pages.test.tsx tests/integration/w4f-pages.test.tsx
# 类型 + 构建（构建输出到新目录避开沙箱删除守卫）
node node_modules/typescript/bin/tsc --noEmit
node node_modules/vite/bin/vite.js build --outDir E:/tmp/mig-audit-dist
# P0 缺口铁证（应零命中）
grep -rniE "shepherd_note|save_note|delete_note|backfill_actuals" backend/api frontend-v2/src
# streamlit 误删风险
grep -n "^import streamlit" modules/page_utils.py modules/session.py modules/spot_rank.py modules/theme_heat.py
# 端点对账（前端调用但后端不存在的断链）
python E:/project/ks/_mig_api_probe.py
# 注意两个守卫盲点：
# 1) backend/tests/test_security.py 是 run_all() 独立脚本，pytest 收集 0 条，
#    必须手动 python -m tests.test_security 才真跑（不能只看 pytest 绿）
# 2) backend-write-coverage.test.ts 只比路径字符串不比 HTTP 方法，且不扫 @bp.patch，
#    故 POST /api/chat/history 这类"同路径不同方法"的未接线会漏过
```

### 6.1 守卫可信度分级（删 v1 前必须知道哪些绿灯是真绿）

| 守卫 | pytest/vitest 是否自动收集 | 可信度 | 盲点 |
|---|---|---|---|
| `test_no_new_streamlit_pages.py` | ✅ 自动 | 高（真扫磁盘） | 无；删页必红 |
| `test_v1_pages_catalog.py` | ✅ 自动 | 高 | 无；清单/磁盘不一致必红 |
| `test_frontend_v2_docs_metrics.py` | ✅ 自动 | 高 | 只锁数字一致，不锁功能存在 |
| `v2Mapping.test.ts` + w4e/w4f | ✅ 自动 | **低**（只锁字符串） | 改 label 即过关，不验组件内容 |
| `backend/tests/test_security.py` | ❌ **pytest 收集 0 条** | 需手动触发 | `run_all()` 脚本，自动测试套件里是假绿 |
| `backend-write-coverage.test.ts` | ✅ 自动 | 中 | 只比路径不比方法，不扫 `@bp.patch` |
| `contract-drift.test.ts` A 段 | ✅ 自动 | 高（夹具↔Zod） | B 段需 `SS_BACKEND_URL` 才跑真后端 |
| `honest-data.test.tsx` | ✅ 自动 | 高 | 静态扫描，禁 `??0`/`new Date()` 冒充数据日 |

---

## 7. 最终裁决建议

| 老板的问题 | 我的回答 |
|---|---|
| 迁移做得怎么样？ | **数量上 100%（74/74），能力上约 85%（11 页有缺口）**，另有 8 处过期文案、4 处 CI 硬锁、5 处依赖陷阱 |
| 能不能丢 v1？ | **现在不能"直接删"**；补完 3 个 P0 + 清守卫/文案/依赖后可丢 |
| 最危险的是什么？ | 不是功能没迁，是**删 streamlit 依赖会让 5 个 v2 端点 500**、删 pages/ 会让 4 处 CI 红 |
| 最可惜的是什么？ | 54 决策面板的"情绪→仓位→复盘"写闭环——这是 StockSignal 的差异化核心，v2 只搬了显示层没搬写层 |
| 还有哪些守卫不可信？ | `test_security.py` 是独立脚本（`run_all()`），pytest 收集 **0 条**，需手动跑；`backend-write-coverage.test.ts` 只比路径不比 HTTP 方法，`@bp.patch` 不在扫描范围，故 `POST /chat/history` 漏过。详见 §6.1 |
