# StockSignal · v1 前端退役执行方案（只卸 UI 皮，功能全留）

> 生成日期：2026-12-21 ｜ 口径：**退役 v1 Streamlit 前端，不是退役功能**
> 与 `V1-RETIREMENT-AUDIT.md`（2026-12-20，按"丢弃 v1 整体"口径写成）的关系：审计的事实取证全部有效，但结论口径已由老板修正为「只删前端」。本文是该口径下的**执行 manifest + 实施方案**。
> 约束：破坏性删除放在最后 Gate，需老板显式确认；全程 FF push、scoped add、密钥扫描。

---

## 0. 口径修正（一句话）

v1 的能力实现几乎全在 `modules/` + `backend/` + `data/`，`pages/*.py` 只是展示壳。删 UI 不会删实现，但会做两件坏事：
1. **触发孤儿化**——函数还在 modules，但只有页面按钮在调它，删页后没人能触发；
2. **内联能力物理丢失**——少数真实业务逻辑直接写在页面里，删页即丢。

所以退役 = 先补触发路径 + 抽走内联逻辑，再删 UI 层。

## 1. 能力可达性四档（两路独立审计复核后的最终分桶）

| 桶 | 定义 | 项目 | 证据 |
|---|---|---|---|
| **A 安全** | modules 能力 + 非 UI 触发路径已存在 | `shap_style_attribution`（read_routes.py:8130 已包成 /thesis-evidence，v2 caller ThesisEvidence.tsx:64）；`push_text` 自动推送（recommend_scheduler.py:112/125/177/179 + p1_sync_health.py:197/206，由调度器常驻触发） | 删 UI 零影响 |
| **B 能力可达但缺独立管理口** | 经 v2 任务链路真实读写，但无查看/清空端点 | QuantAgent RAG 记忆（rag_module.py:206 MemoryStore → v2 QuantAgent.tsx:118 use_rag → POST /tasks → worker.py:523 → orchestrator.py:101/116 读写 quantagent_memory.json） | **订正旧审计**：它不是"纯 v1 本地能力"，不应列为删除损失；显式管理端点为可选项 |
| **C 触发孤儿，需先建端点** | modules 函数在，但唯一调用者是页面按钮 | 牧羊人笔记 save_note/delete_note/backfill_actuals（shepherd_note.py:90/135/184，仅 pages/50:1092/1099/1106 + pages/54:790/797/801 调用，backend/api 零命中）；告警规则 save_rules/write_alert_log（alert_rules.py:70/127，仅 pages/74:109/147）；NL 方案 save_query_preset/clear_query_presets（nl_screen.py:447/467，仅 pages/81:163/178）；页面手动推送告警（pages/74:119/172/183 的 evaluate_all + push_text ad-hoc，backend 无 push 路由） | 见 §4 |
| **D 内联能力，删页即物理丢失** | 逻辑直接写在 pages/app.py | 8 项，见 §3 | 见 §3 |

另确认（删了不亏）：`pages/94` 消息中心已读/收藏是 `session_state` 纯前端态（:224-229 自述"不接后端"），`pages/52` 收藏同理——不是持久化能力，无需迁移。

## 2. 退役 Manifest（可勾选）

### 2.1 删除主体（5 项 + 5 处联动配置/产物）

- [ ] `pages/` 全部 74 个 `.py`（5.1 MB）
- [ ] `app.py`（Streamlit 入口，23 KB）
- [ ] `.streamlit/config.toml`
- [ ] `Dockerfile.streamlit`（内含 `COPY .streamlit/`）
- [ ] `assets/tutorial_walkthrough.html`（96 页教学漫游专属）

**第 2 遍真扫补出的联动项（随 D1-a 同步处理，否则留死配置/失真文案）**：
- `docker-compose.yml:53` `frontend` 服务 `dockerfile: Dockerfile.streamlit`（`:57` 注释同改；v2 `web` 服务在 `:69-79` 用 `deploy/Dockerfile.web` + `profiles: ["v2"]`，不依赖它）
- `pyproject.toml:77` `"pages/*" = ["E402"]`（ruff per-file-ignores 死配置）
- `startup_sim.py:392` `"-m", "streamlit", "run", "app.py"`（启动仿真脚本）
- `docs/index.html:284` `streamlit run app.py --server.port 8899`（公开首页快速启动行，随 D1-a 重生成时同步）
- `docs/ui_audit_baseline.json`（48 处 `pages/*.py` 历史审计基线，归档或随删）

### 2.2 `modules/` 里 23 个顶层 import streamlit 的模块——三类处置

- [ ] **① v1 UI 层模块（5，⚠️ 原「真孤儿」定性已推翻，须 D2 解耦后才删）**：`_widgets_ai` `decision_view` `session_api` `session_user` `visualizer_core`
- [ ] **② v1 UI 层模块（14，⚠️ 原「仅测试引用」定性已推翻，须 D2 解耦后才删）**：`button_colors` `chart_cache` `dark_text_fix` `p1_portfolio_diag` `page_guard` `page_widgets` `prefs_persist` `scroll_nav` `search_ui` `starfield_theme` `ui_kit` `ui_theme` `widgets` `zen_mode`
- [ ] **③ 被后端运行时引用，保留并先解耦（4+1）**：`page_utils`（read_routes:1894 用 get_fetcher）、`session`（nl_execute_routes:128 用 api_get）、`spot_rank`（read_routes:2727 用 _qq_headers/_qq_prefix）、`theme_heat`（read_routes 用）；`voice_event.py:206` 函数内 import。解耦完成前 `requirements.txt:7 streamlit==1.58.0` 与 ①② 19 模块**都不删**

> **三遍复核推翻 ①② 定性的铁证（2026-12-23，详见 §9）**：19 个模块全部顶层 `import streamlit`；③ 类保留模块对 ①② 有 **18 处 AST import（其中 7 处顶层）**，`backend/` 3 处 import ③ 类虽在函数内，但端点被请求即触发；另有 10 个保留模块（`linear_trends` / `visualizer*` / `portfolio_views` / `stock_research` 等）对 ①② 有 import。模拟移走 ①② 后 `test_imports_smoke::test_all_modules_importable` 报 **15 个保留模块导入失败**、`test_read_routes.py` 2 个端点失败。**因此 ①② 绝不能随 D1-a 删除，必须排在 D2 解耦之后。**

### 2.3 守卫与脚本（删页必红，同步改/删）

- [x] `tests/test_no_new_streamlit_pages.py`（:43/:55/:65 三个测试硬锁 pages/ 存在）→ 删或改为退役态
- [x] `tests/test_v1_pages_catalog.py`（:70-77 磁盘 ≥50 页断言）→ 删
- [x] `scripts/gen_v1_pages.py` → 删
- [x] `frontend-v2/src/features/catalog/v1Pages.generated.ts` → 删
- [x] `v2Mapping.ts` + `test_frontend_v2_docs_metrics.py:54` 数字守卫 → 收口改写
- [ ] 57 个引用 `pages/` 路径的 `.py` 测试文件（原记 58，精确口径见 §9）→ **禁止按 `pages/NN` 一刀切删**：第 2 遍逐文件分类为 **49 个 SCAN 源码守卫（需改扫描范围）+ 3 个 MIXED（需人工）+ 5 个 MENTION（仅提及）+ 0 个纯 EXEC 页行为测试**。含 `test_clear_cache_truthful` / `test_metric_delta_color` / `test_exception_logging` / `test_sidebar_nav` / `test_t239_silent_logging` 等核心守卫；D1-a 内须逐文件改口径或保留 `modules/` 扫描面，防空集恒真。
- [x] v1 审计/截图脚本 `scripts/ui_audit.py` `page_render_baseline.py` `shoot_styles.py` → 停用或删
- [x] `scripts/gen_portfolio_page.py` 的 streamlit 依赖口径 → 随数字收口更新

### 2.4 v2 侧改造项（不是删文件）

- [x] `/legacy` redirect 路由（`routes/base.tsx` legacyRoute，router.tsx:2/23）→ 删
- [x] `/catalog`「v1 功能全景」页 + `nav.ts:178` 入口 → 改成「v1 已退役」说明页或删
- [x] `/data` DataSourceView（为 v1 页而存在）→ 重新定位或删
- [x] 8 处「仅 v1/去 v1」死文案清理（见 §5 批次 B5）：Screener.tsx:22/114/224、TradingAccount.tsx:11/15/58、GuideView.tsx:13/30/122/476、QuoteBoard.tsx:25/173、Watch.tsx:402、ReviewNotes.tsx:21、SettingsView.tsx:166-178、preferences.ts:51
- [x] `docs/frontend-v2/V1-RETIREMENT-PLAN.md`"❌ 不能整体下线"结论 + `METRICS.md` 数字同步

### 2.5 依赖红线

- [ ] `requirements.txt:7 streamlit==1.58.0`：**③类 4 模块解耦完成后才删**；解耦是独立批次（把 get_fetcher/api_get/_qq_headers/_qq_prefix/theme_heat 纯函数迁到无 streamlit 依赖的模块）

## 3. 删除前置 —— 8 项内联能力抽取规格

每项格式：现状（file:line）→ 抽到哪 → 端点 → 测试。

| # | 能力 | 现状 | 抽取目标 | 端点/接线 |
|---|---|---|---|---|
| E1 | **四类预警实时触发判定**（形态扫描/量比 MA5/公告关键词/实时比价 + 2 分钟缓存 + 有界并发） | `pages/47_价格预警.py:123 _eval_pattern / :160 _eval_volume / :201 _eval_announcement / :218 _eval_alert / :263 _eval_alert_parallel`；backend/api/alert_routes.py:22-127 只有 CRUD，创建时 triggered=False(:97)，v2 /alerts 只显示 DB triggered 字段（恒 false） | 新建 `modules/alert_evaluation.py`（纯函数 + 并发壳） | `POST /api/v2/alerts/evaluate`（评估全部/单条规则并回写 triggered）+ v2 Alerts 页接触发按钮 |
| E2 | **模拟盘净值 equity 快照**（每笔成交后按分钟去重，500 上限） | `pages/42_模拟交易.py:48 _snapshot`；`backend/api/paper_write_routes.py:17` 明言"equity 仍由 v1 页面生成，本模块不写假净值点"；v2 PaperTrades 无净值渲染 | 逻辑并入 `backend/api/paper_write_routes.py` 的 add_paper_trade(:130)（同一真理源文件） | 成交写端点顺带写 equity 点；GET /paper-trades 已返回账本，v2 可选渲染净值线 |
| E3 | **四维健康评分**（技术30/资金25/财务25/估值20 + HIGH/WATCH/ATTENTION 分类） | `pages/34_体检扫描.py:95 _tech_score / :110 _valuation_score / :129 _finance_score / :146 _fund_score / :169 _composite / :180 classify / :346 run_scan`；v2 /watch 走 modules/six_dim.py 六维等权（算法不同） | 新建 `modules/health_score.py` | `GET /api/v2/read/health-scan?codes=`（批量，异步任务可选）；v2 接线后置 |
| E4 | **同行业 PE 中位数** | `pages/22_基本面分析.py:143 _industry_pe_sample / :187 _industry_pe_median / :200 fragment_industry_pe` | 并入 `modules/valuation.py` | `GET /api/v2/read/industry-pe?industry=` |
| E5 | **估值分位深钻装配**（PE/PB Band、行业相对、杜邦、同业矩阵） | `pages/22:221 _val_series / :230 _collect_valuation`；纯函数已在 modules/valuation.py:91/128/136/170/221，只缺装配层 | 装配函数放 `modules/valuation.py` | `GET /api/v2/read/valuation-drill?code=` |
| E6 | **龙虎榜双源兜底 + 热股榜热度** | `pages/10_行情看板.py:202 _load_lhb`（东财+新浪 + 7 日回看；modules/lhb.py:75 fetch_lhb 仅单日 EM 无备源）；:248 fragment_lhb 热度公式 `_anorm+0.3*chg` | 扩展 `modules/lhb.py`（加新浪备源 + heat） | 扩展现有龙虎榜端点 data 字段（加 source/heat） |
| E7 | **个股概念/行业兜底** | `pages/10:50 _get_stock_concept`（ak.stock_individual_info_em），全仓无等价 | 并入 `modules/` 个股工具（或 stock_research） | 并入 `GET /api/v2/read/stock-profile`（已有端点，加 concept 字段） |
| E8 | **首页离线估算兜底载荷** | `app.py:62 _build_estimate_payload` | **备案不迁移**：v2 登录走独立公开端点（public-picks/public-index-intraday），此为 v1 首页专用降级件，诚实记录后随 app.py 消失 | 无 |

## 4. 删除前置 —— 4 项触发端点规格（C 桶）

| # | 端点 | 包装的 modules 函数 | 数据件 | v2 接线 |
|---|---|---|---|---|
| T1 | `GET/PUT/DELETE /api/v2/read/advisor-notes`（+ `POST .../backfill`） | shepherd_note.py save_note(:90)/delete_note(:135)/backfill_actuals(:184)/backtest_real(:371) | `data/shepherd_notes.json`（当前不存在，首次写自动建） | `/decision` 加写面板（保存/回填/删除 + 历史回测） |
| T2 | `PUT /api/v2/alert-rules` + `POST /api/v2/alert-rules/evaluate`（评估 + write_alert_log + 可选 push_text） | alert_rules.py save_rules(:70)/write_alert_log(:127)/evaluate_all、push_channel.push_text(:153) | `data/alert_rules.json`（已存在 916B）+ `data/alerts.log` | `Alerts.tsx` 从 JSON 展示升级为规则编辑 + 触发/推送按钮 |
| T3 | `GET/POST/DELETE /api/v2/nl-screen/presets` | nl_screen.py save_query_preset(:447)/clear_query_presets(:467) | `data/nl_presets.json`（当前不存在） | `NlExecutePanel.tsx` 加方案保存/清空 |
| T4 | QuantAgent 记忆显式管理（可选） | rag_module.py MemoryStore | `data/quantagent_memory.json`（已存在 4.4KB） | 可后置：GET /api/v2/read/quantagent-memory 只读查看 |

> T2 的 ad-hoc 推送承接 `pages/74:183` 的手动推送；自动推送链路（调度器）不受退役影响。

## 5. 实施批次（写集互斥，可并行）

| 批次 | 范围 | 写集 | 说明 |
|---|---|---|---|
| **A1** | E1 预警触发 | `modules/alert_evaluation.py`(新) + `backend/api/alert_routes.py`(追加) + 新测试 | 独立文件，无冲突 |
| **A2** | E2 净值快照 | `backend/api/paper_write_routes.py` + 测试 | 独立文件 |
| **A3** | E3~E7 全部只读端点 + 模块 | `modules/health_score.py`(新)、`modules/valuation.py`、`modules/lhb.py`、`backend/api/read_routes.py`(末尾追加 3 端点 + stock-profile 加 concept) + 测试 | **read_routes.py 只许本批次动**（热点文件防竞态） |
| **A4** | T1/T2/T3 写端点 | `backend/api/advisor_note_routes.py`(新 blueprint)、`backend/api/alert_routes.py`?——改：T2 追加进 alert_routes 与 A1 同文件 → **T2 并入 A1 批次**；T3 并入 `backend/api/nl_execute_routes.py` + T1 新文件 | A1 吸收 T2；A4 = T1 新文件 + T3 |
| **B1** | v2 决策写面板 | `features/decision/*` + api/schema/hook + 测试 | 依赖 T1 |
| **B2** | v2 告警编辑/触发 UI | `features/alerts/Alerts.tsx` 等 + 测试 | 依赖 T2 |
| **B3** | v2 方案保存 UI | `features/screener/NlExecutePanel.tsx` + 测试 | 依赖 T3 |
| **B5** | 8 处死文案清理 | 上列 8+ 个 v2 文件 | 可先行，不依赖端点 |
| **B6** | /catalog /legacy /data 改造 | router/nav/catalog/data 相关 | 与守卫批次 C1 协同 |
| **C1** | 守卫收口 | §2.3 全部 + v2Mapping 收口 + 数字守卫 | 删除 Gate 前的最后代码批次 |
| **C2** | 文档 | 本文档勾选 + `V1-RETIREMENT-PLAN.md` + `METRICS.md` | 收尾 |
| **D1-a** | **安全删除 Gate（需老板显式确认）** | §2.1 五项 + 5 处联动配置 + 57 测试分类改口径 + 重生成公开数字物料 | 实证对 v2 后端零影响；**不含 ①② 19 模块** |
| **D2-前段** | ③ 类 4+1 模块解耦 | 把 `get_fetcher`/`api_get`/`_qq_headers`/`_qq_prefix`/`theme_heat` 纯函数迁出至无 streamlit 模块；后端 3 处 import 改指新模块 | 解耦后 ①② 才失去运行时引用 |
| **D2-后段** | 删 ①② 19 模块 + 去 streamlit 依赖 | `git rm` ①② 19 模块 + `requirements.txt:7` + `pyproject.toml:18` | **必须在 D2-前段之后** |

> **批次落地状态（2026-12-23 三遍复核后修订）**：A1 `cd09978c` · A2 `cd09978c` · A3 `cd09978c` · A4 `cd09978c` → B5 `043b893f` → B1/B2/B3 `866e1853` → B6 `b3deacee` → C1 `d6392107` → C2 `f0f402de`（文档勾选与结论更新）→ **三遍复核修订本批（D1 拆为 D1-a / D2-前段 / D2-后段，无代码删除）**。
> 剩余 10 条未勾重新归属：**D1-a** 6 条（§2.1 删除主体 5 项 + §2.3 57 测试分类改口径 1 项）+ **D2-后段** 2 条（§2.2 ①② 两项，移至解耦之后）+ **D2-前段/后段** 2 条（§2.2 ③ 解耦 + §2.5 去 streamlit 依赖）。

提交顺序：A1→A2→A3→A4 → B5 → B1/B2/B3 → B6 → C1 → C2 → **D1-a（Gate，需显式确认）** → **D2-前段（解耦）** → **D2-后段（删 ①② + 去 streamlit）**。

## 6. 验证与门禁（每批次必跑）

```bash
# 后端（独立库防锁）
DATABASE_URL="sqlite:///E:/tmp/ss_probe/app.db" python -m pytest backend/tests -q
# 前端三门禁
cd frontend-v2 && node node_modules/typescript/bin/tsc --noEmit
node node_modules/vitest/vitest.mjs run
node node_modules/vite/bin/vite.js build --outDir E:/tmp/mig-audit-dist
# 守卫专项（test_v1_pages_catalog.py 已随 C1 删除）
python -m pytest tests/test_no_new_streamlit_pages.py tests/test_frontend_v2_docs_metrics.py tests/test_public_numbers_consistency.py tests/test_imports_smoke.py -q
# D1-a 后必须重生成公开数字物料（py_files / 测试数 / 源码行数随删除变化）
python scripts/gen_portfolio_page.py
# 触发孤儿铁证（T1/T2/T3 落地后应出现新端点命中）
grep -rn "advisor-notes\|alert-rules/evaluate\|nl-screen/presets" backend/api frontend-v2/src
```

验收标准：A 批次后 8+4 全部有 modules 实现或端点 + 守卫测试；C1 后删除 pages/ 不再红 CI；**D1-a 后后端核心测试与 `test_imports_smoke` 全绿、公开数字守卫经重生成后全绿**；**D2-前段解耦后 `test_imports_smoke` 全绿方可进入 D2-后段删 ①②**；最终 tsc/vitest/build/pytest 四绿。

## 7. 删除执行 Gate（三遍复核后修订）

**禁止一次性执行原 D1（§2.1 + §2.2①② + §2.3）**。三遍复核（证据见 §9）确认 ①② 19 模块被 ③ 类保留模块 18 处 import（7 处顶层），先删会让 15 个保留模块导入失败、2 个后端端点失败。执行顺序必须拆为：

| 阶段 | 内容 | 门禁 | 回滚 |
|---|---|---|---|
| **D1-a**（需老板显式确认） | §2.1 五项 + 5 处联动配置 + 57 测试分类改口径 + 重生成公开物料 | `test_imports_smoke` 与后端核心 4 文件全绿；公开数字守卫全绿 | `git rm` 单提交可整体 `revert` |
| **D2-前段** | ③ 类 4+1 纯函数迁出 + 后端 3 处 import 改指 | `test_imports_smoke` 全绿、后端全量绿 | 独立提交可 revert |
| **D2-后段** | `git rm` ①② 19 模块 + `requirements.txt:7` + `pyproject.toml:18` | 后端全量 + 前端三门禁全绿 | `git rm` 单提交可整体 `revert` |

操作前硬条件：git 状态干净（排除双机并行写集与数据镜像）、全门禁绿、按老板破坏性操作红线**再次显式确认**。每阶段独立提交、独立可 revert，不做跨阶段混合提交。

## 8. 复算命令

```bash
cd E:/project/ks/StockSignal
ls pages/*.py | wc -l                # 应为 74
grep -c "^import streamlit" modules/*.py | grep -v ":0" | wc -l   # 23 个 UI 模块
grep -rn "save_note\|save_rules\|save_query_preset" backend/api | wc -l   # A4 后 >0
grep -n "streamlit" requirements.txt   # D2 后应无
```

---

## 9. 三遍复核证据（2026-12-23，D1 防误删）

### 第 1 遍 · AST 级 import 依赖闭包
- ①② 19 模块内部依赖全部指向集合内（自洽），但 19 个模块**全部顶层 `import streamlit`**。
- ③ 类保留模块对 ①② 共 **18 处 AST import，7 处顶层**：`page_utils.py:2 ui_kit`、`:30 ui_theme`、`session.py:17 ui_kit`、`:19 page_guard`、`:20 ui_theme`、`:23 session_api`、`:44 session_user`；其余 11 处为函数内缩进 import（`page_utils.py:64 zen_mode`、`:111 page_widgets`、`session.py:93/:161/:179/:503/:564/:786/:801/:811`、`voice_event.py:209 ui_kit`）。
- `backend/` 生产代码对 ①② **零直接 import**，但 3 处函数内 import ③ 类：`read_routes.py:1894 page_utils.get_fetcher`、`read_routes.py:2727 spot_rank._qq_headers/_qq_prefix`、`nl_execute_routes.py:128 session.api_get`（`spot_rank` 对 ①② 零依赖，安全）。
- 另有 10 个保留模块对 ①② 有 import（共 42 处）：`linear_trends.py:31`（顶层 `chart_cache`）、`visualizer.py`（2 处）/ `visualizer_charts.py` / `visualizer_curves.py` / `visualizer_events.py` / `visualizer_kline.py`（均顶层 `visualizer_core`）、`_compare_render_base.py:40` / `next_day_edge_view.py:75` / `portfolio_views.py`（16 处）/ `stock_research.py`（17 处）。

### 第 2 遍 · 字符串路径 / 配置 / 测试逐文件分类
- `frontend-v2/` 对 `pages/`、`app.py`、`.streamlit`、`tutorial_walkthrough.html` **零运行时引用**（仅 15 处注释/文档提及）；`backend/` 仅注释与 docstring 提及，零路径依赖；**动态导入 `importlib`/`__import__` 命中 ①② 模块名 = 0 处**。
- 联动配置见 §2.1 补录；`docs/ui_audit_baseline.json` 含 48 处 `pages/*.py`。
- 57 个含 `pages/` 的 `.py` 测试文件按「扫描守卫 vs 执行页行为」分类：**49 SCAN 守卫 + 3 MIXED + 5 MENTION + 0 纯 EXEC**。原方案「测 v1 页行为的删」按 `pages/NN` 一刀切会误删 `test_clear_cache_truthful`、`test_metric_delta_color`、`test_exception_logging`、`test_sidebar_nav`、`test_t239_silent_logging` 等核心守卫。

### 第 3 遍 · 模拟删除 + 门禁实跑 + 自动还原（try/finally 100% 还原）
| 实验 | 临时移走 | 后端核心 4 文件 | 核心守卫 5 文件 | 结论 |
|---|---|---|---|---|
| **D1-a 安全子集** | `pages/` + `app.py` + `.streamlit` + `Dockerfile.streamlit` + `assets/tutorial_walkthrough.html` | **EXIT=0** | 1 F：`test_portfolio_generated_html_numbers_match_generator`（删后须重生成公开数字物料） | 对 v2 后端零运行时影响 |
| **完整 D1（含 ①②）** | 上列 + ①② 19 模块 | **EXIT=1**：`test_factor_analysis_endpoint`、`test_fund_flow_endpoint` ModuleNotFoundError | 2 F：数字守卫 + `test_all_modules_importable` **15 个保留模块导入失败**（`ui_kit`/`chart_cache`/`visualizer_core`） | **确认 ①② 不可先删** |

> 因果归属：两轮模拟中 `frontend-v2` 的 tsc 2 错与 `route-lazy.test.ts` 1 F，经**还原后基线对照**证实来自双机并行 T-1352 QuantAgent 未收口改动（`src/app/routes/market.tsx:514-515`），与 D1 模拟零因果；本批未触碰他人写集。
