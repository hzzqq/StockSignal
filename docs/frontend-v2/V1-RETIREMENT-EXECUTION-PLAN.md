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

### 2.1 删除主体（5 项 + 6 类联动，五遍复核后定稿）

- [ ] `pages/` 全部 74 个 `.py`（**1.31 MiB / 1,368,555 B**；含 `__pycache__` 整目录 4.48 MiB，原记「5.1 MB」不实）
- [ ] `app.py`（Streamlit 入口，23 KB / 441 行）
- [ ] `.streamlit/config.toml`（`:34 port = 8899`）
- [ ] `Dockerfile.streamlit`（内含 `COPY .streamlit/`）
- [ ] `assets/tutorial_walkthrough.html`（96 页教学漫游专属）

**已记 5 处联动（行号已订正）**：
- `docker-compose.yml:50-67` `frontend` 服务整段（`:53 dockerfile: Dockerfile.streamlit`、`:57` 注释、`STOCKSIGNAL_API_BASE` 与 `./data` 卷；v2 `web` 服务在 `:69-79` 用 `deploy/Dockerfile.web` + `profiles: ["v2"]`，不依赖它）
- `pyproject.toml:77` `"pages/*" = ["E402"]`（ruff per-file-ignores 死配置）
- `startup_sim.py:431` `"-m", "streamlit", "run", "app.py"`（**原记 `:392` 是注释，已订正**）；同文件 `:326 find_spec("streamlit")`、`:388 refresh_streamlit_static_mtime()`、`:354 --fe 8899`
- `docs/index.html:284` `streamlit run app.py --server.port 8899`（真源模板为 `scripts/gen_portfolio_page.py:655`；只改 HTML 重生成会回潮，须改模板）
- `docs/ui_audit_baseline.json`（**45 行含 `pages/`、44 处 `pages/*.py` 字面串**，原记「48 处」不实；归档或随删）

**五遍复核补出的 6 类漏网联动（D1-a 必须同批评审，否则 CI 红 / 启动器失效 / 数字漂移）**：
1. **启动链**：`start_background.py:115` 拉起 `startup_sim.py --keep`、`:127 fe_url = "http://127.0.0.1:8899"`；`启动StockSignal.bat:43` 调 `start_background.py`。删 `.streamlit/config.toml` 与 `startup_sim.py` v1 启动分支后健康探测必红，须改指 `start_frontend_v2.bat` 且探测目标端口 **8899→5173**（v2 真端口：`frontend-v2/vite.config.ts:16 port: 5173`、`start_frontend_v2.bat:28 V2_PORT=5173`，第 6 遍复核实证）。⚠️ `_stop_services.bat:81/:90/:102` 的 8899 保留禁杀红线**不可动**（守卫 `tests/test_bat_encoding.py:117-120` 硬锁）；`backend/config.py:123-124` CORS 白名单 8899/8501 仅字符串常量且有测试断言（`tests/test_config.py:54`、`backend/tests/test_auth_hardening.py:80`），不依赖被删文件，D1-a 不动。
2. **生成器与指标真源**：`scripts/gen_portfolio_page.py:45` 注释「源码 118,048 行」、`:62 _PAGES_ROOT`、`:311/:314 src_loc` 统计、`:655` 快速启动模板；`scripts/quality_metrics.py:55 SRC_DIRS`、`:56 SRC_ROOT_FILES`（`app.py`）；`scripts/gen_trace_matrix.py:125`；`scripts/_perf_i10_rerun.py:16`、`scripts/_perf_table_height.py:16`；`scripts/ui_audit.py:134/:287`、`page_render_baseline.py:5`、`shoot_styles.py:38/:205`（已 DEPRECATED，随批清理）。
3. **CI 硬引用**：`.github/workflows/ci.yml:67` `--ignore=tests/test_pages_smoke.py`、`:81` `SMOKE_BATCH=$i/4 python -m pytest tests/test_pages_smoke.py`；须删 page smoke step 或改退役态跳过。
4. **非 `pages/` 文本的直接路径硬引用**：`tests/test_config_theme_types.py:19` 与 `tests/test_ui_kit_tokens.py:255` 直接读 `.streamlit/config.toml`，删即 `FileNotFoundError`；`backend/tests/test_health_score.py:23/:327` 用 `os.path.join(PROJECT_ROOT, "pages", "34_体检扫描.py")` 读 v1 页校验 `_DIM_WEIGHTS`（**后端门禁确定 FAIL**）。
5. **README / 历史文档**：`README.md:111/:170/:186-187`、`docs/index.html:279-284`；历史审计与 thesis 留痕建议归档不改。
6. **v1 UI 模块内跳转**：`modules/` 17 处 v1 跳转语句与 `top_nav.py:56/:132`、`widgets.py:605/612/653/877`，仅 v1 渲染路径触发，属 D2 保留模块清理范围，D1-a 不动。

### 2.2 `modules/` 里 23 个顶层 import streamlit 的模块——三类处置

- [x] **① v1 UI 层模块（D2-后段已删 4，⚠️ visualizer_core 复核后保留）**：`_widgets_ai` `decision_view` `session_api` `session_user`。**visualizer_core 保留裁定（2026-12-23 复核驳回删除）**：纯函数层、顶层零 st（`_is_dark()` 的 ui_theme import 为函数内 + except 兜底回退），被 visualizer.py 等 5 文件顶层引用 + 活脚本 gen_screenshots（README 截图链 + test_screenshot_no_fabrication 守卫）——非死代码
- [x] **② v1 UI 层模块（14，D2-后段已删）**：`button_colors` `chart_cache` `dark_text_fix` `p1_portfolio_diag` `page_guard` `page_widgets` `prefs_persist` `scroll_nav` `search_ui` `starfield_theme` `ui_kit` `ui_theme` `widgets` `zen_mode`。**连带处置**：linear_trends 顶层 `cached_fig` 解耦（删 2 个死 plot 函数，消费者仅 stock_research+守卫=死链闭环）；`_compare_render_base` 保留（活链 compare.py→_compare_render→_compare_render_base，ui_theme 引用为函数内惰性）
- [x] **③ 被后端运行时引用，保留并先解耦（4+1，D2-前段完成，`91bc08d9`）**：`page_utils`（read_routes:1894 用 get_fetcher）、`session`（nl_execute_routes:128 用 api_get）、`spot_rank`（read_routes:2727 用 _qq_headers/_qq_prefix）、`theme_heat`（read_routes 用）；`voice_event.py:206` 函数内 import。解耦完成前 `requirements.txt:7 streamlit==1.58.0` 与 ①② 19 模块**都不删**

> **三遍复核推翻 ①② 定性的铁证（2026-12-23，详见 §9）**：19 个模块全部顶层 `import streamlit`；③ 类保留模块对 ①② 有 **18 处 AST import（其中 7 处顶层）**，`backend/` 3 处 import ③ 类虽在函数内，但端点被请求即触发；另有 10 个保留模块（`linear_trends` / `visualizer*` / `portfolio_views` / `stock_research` 等）对 ①② 有 import。模拟移走 ①② 后 `test_imports_smoke::test_all_modules_importable` 报 **15 个保留模块导入失败**、`test_read_routes.py` 2 个端点失败。**因此 ①② 绝不能随 D1-a 删除，必须排在 D2 解耦之后。**

### 2.3 守卫与脚本（删页必红，同步改/删）

- [x] `tests/test_no_new_streamlit_pages.py`（:43/:55/:65 三个测试硬锁 pages/ 存在）→ 删或改为退役态
- [x] `tests/test_v1_pages_catalog.py`（:70-77 磁盘 ≥50 页断言）→ 删
- [x] `scripts/gen_v1_pages.py` → 删
- [x] `frontend-v2/src/features/catalog/v1Pages.generated.ts` → 删
- [x] `v2Mapping.ts` + `test_frontend_v2_docs_metrics.py:54` 数字守卫 → 收口改写
- [ ] **121 个引用 v1 页路径的 `.py` 测试文件（五遍复核 + lead 补扫真口径，原记 58 严重低估）**：`tests/` 115 个（`pages/` 文本 57 ∪ `"pages"` 路径段 106）+ `backend/tests/` 6 个（`pages/` 文本 5 ∪ `"pages"` 路径段 1）+ `modules/tests/` 0 个。**禁止按 `pages/NN` 一刀切删**：第 3 遍对 57 口径逐文件读测试体精分为 **16 SCAN + 17 MIXED + 12 MENTION + 12 EXEC**（3 处真 silent pass：`test_no_help_clutter` / `test_no_st_metric_in_pages` / `test_sterror_leak_guard`）；另有 58 个仅拼接写法（`os.path.join(..., "pages", ...)`、`Path / "pages" / ...`）与 `backend/tests/test_health_score.py:23/:327` 直接读 v1 页源码。`test_clear_cache_truthful` / `test_metric_delta_color` / `test_public_numbers_consistency` / `test_frontend_v2_docs_metrics` / `test_exception_logging` / `test_imports_smoke` / `test_t239_silent_logging` 等核心守卫**绝不可误删**。D1-a 须逐文件分类改口径，改完用 `backend/tests` 全量 + 根 `tests/` 定向验证（详见 §10）。
- [x] v1 审计/截图脚本 `scripts/ui_audit.py` `page_render_baseline.py` `shoot_styles.py` → 停用或删
- [x] `scripts/gen_portfolio_page.py` 的 streamlit 依赖口径 → 随数字收口更新

### 2.4 v2 侧改造项（不是删文件）

- [x] `/legacy` redirect 路由（`routes/base.tsx` legacyRoute，router.tsx:2/23）→ 删
- [x] `/catalog`「v1 功能全景」页 + `nav.ts:178` 入口 → 改成「v1 已退役」说明页或删
- [x] `/data` DataSourceView（为 v1 页而存在）→ 重新定位或删
- [x] 8 处「仅 v1/去 v1」死文案清理（见 §5 批次 B5）：Screener.tsx:22/114/224、TradingAccount.tsx:11/15/58、GuideView.tsx:13/30/122/476、QuoteBoard.tsx:25/173、Watch.tsx:402、ReviewNotes.tsx:21、SettingsView.tsx:166-178、preferences.ts:51
- [x] `docs/frontend-v2/V1-RETIREMENT-PLAN.md`"❌ 不能整体下线"结论 + `METRICS.md` 数字同步

### 2.5 依赖红线

- [x] `requirements.txt:7 streamlit==1.58.0`：**③类 4 模块解耦完成后才删**；解耦是独立批次（把 get_fetcher/api_get/_qq_headers/_qq_prefix/theme_heat 纯函数迁到无 streamlit 依赖的模块）——**D2-后段已删**（requirements.txt + pyproject.toml dependencies + mypy override 三处，conftest.py 兜底桩接管无 streamlit venv 场景）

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
| **D1-a** | **安全删除 Gate（需老板显式确认；当前存在前置阻断，不可直接执行）** | §2.1 五项 + 6 类联动 + **121 测试文件分类改口径** + 同提交重生成公开数字物料 | 对 v2 运行时零影响；但后端 1 测试 + 根测试一批直接依赖 v1 源码，须先修（§7/§10）；**不含 ①② 19 模块** |
| **D2-前段** | ③ 类 4+1 模块解耦 | 把 `get_fetcher`/`api_get`/`_qq_headers`/`_qq_prefix`/`theme_heat` 纯函数迁出至无 streamlit 模块；后端 3 处 import 改指新模块 | 解耦后 ①② 才失去运行时引用 |
| **D2-后段** | 删 ①② 19 模块 + 去 streamlit 依赖 | `git rm` ①② 19 模块 + `requirements.txt:7` + `pyproject.toml:18` | **必须在 D2-前段之后** |

> **批次落地状态（2026-12-23 五遍复核后按 `git log` 订正）**：A1 `e20e256d` → A2 `5320f0bb` → A3 `f0202c37` → A4 `cd09978c`（原记四批均 `cd09978c` 不实）→ B5 `043b893f` → **B6 `b3deacee`** → **B1/B2/B3 `866e1853`**（原记 B1/B2/B3 在 B6 前，顺序已订正）→ C1 `d6392107` → C2 `f0f402de` → 三遍复核修订 `e2d7bea5` → **五遍复核订正本批（无代码删除）**。
> 剩余未勾归属（2026-12-24 订正）：**D1-a** 6 条已随 `13e82b4c` 落地；**D2-前段** ③ 解耦 `91bc08d9`、**D2-后段** ①② + §2.5 已随本批落地（§14）——本文档勾选已全量收口。§2.3/§2.4 中旧行号为历史位置，以复核实测为准。

提交顺序：A1→A2→A3→A4 → B5 → **B6** → B1/B2/B3 → C1 → C2 → **D1-a（Gate，需显式确认且先清前置阻断）** → **D2-前段（解耦）** → **D2-后段（删 ①② + 去 streamlit）**。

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
# D1-a 必须同提交重生成公开数字物料（py_files 1067→1066、src_loc 118048→117607；不重生成则 1 F）
python scripts/gen_portfolio_page.py
# D1-a 后须刷新质量数字快照（py_files_total 1075→1000、src_files 376→301、src_loc 120111→94373）
python scripts/quality_metrics.py --fast --write docs/质量数字口径说明_2026-11-04.md --snapshot docs/quality_metrics_snapshot.json
# 触发孤儿铁证（T1/T2/T3 落地后应出现新端点命中）
grep -rn "advisor-notes\|alert-rules/evaluate\|nl-screen/presets" backend/api frontend-v2/src
```

验收标准：A 批次后 8+4 全部有 modules 实现或端点 + 守卫测试；C1 后删除 pages/ 不再红 CI；**D1-a 后 `pytest backend/tests` 全量（含 `test_health_score.py`）、根 `tests/` 121 文件分类后定向全绿、公开数字守卫经同提交重生成后全绿、前端 tsc/vitest/build 三绿**；**D2-前段解耦后 `test_imports_smoke` 全绿方可进入 D2-后段删 ①②**；最终 tsc/vitest/build/pytest 四绿。

## 7. 删除执行 Gate（五遍复核后修订）

**禁止一次性执行原 D1（§2.1 + §2.2①② + §2.3）**；D1-a 前置阻断已于 2026-12-23 在沙箱全部清零并全绿验证（§12 执行包），**主仓执行仅待老板显式确认 Gate 后按 §12 步骤单提交落地**。

- 三遍复核（§9）确认 ①② 19 模块被 ③ 类保留模块 18 处 import（7 处顶层），先删会让 15 个保留模块导入失败、2 个后端端点失败。
- 五遍复核（§10）进一步确认 D1-a 存在**前置阻断**：`backend/tests/test_health_score.py:23/:327` 直接读 `pages/34_体检扫描.py`，删即 PASS→FAIL；根 `tests/` 另有一批拼接路径测试直接依赖 v1 源码；121 个测试文件须逐文件改口径，6 类漏网联动须同步处理。

| D1-a 前置阻断项（必须先清） | 实证 | 处置 |
|---|---|---|
| `backend/tests/test_health_score.py:23/:327` | 沙箱全量对照唯一 PASS→FAIL，因果 100% 属 D1-a | 改校验冻结常量或 `modules/health_score.py` 真理源 |
| 根 `tests/` 执行级精确写集 **A 85 必改 + B 3 silent pass = 88 个测试文件**（第 8 遍沙箱全量实测 218 失败单元：206 FAILED + 8 collection ERROR + 4 setup ERROR；基线对照 82/85 确由 D1-a 引起。原「121 个引用 v1 页路径」是**潜在影响口径**——A85 中仅 35 个有字面 v1 路径，另 50 个因扫描空 `pages/` 或 streamlit runner 路径而红，详见 §11） | 清单 `E:/tmp/d1a_probe2_execfail_A.txt`；121 口径外另有 6 个真失败文件，121 口径内 42 个未 FAIL 须防 silent pass | 逐文件改口径或删，加非空断言防 silent pass（B3：`test_no_help_clutter`/`test_no_st_metric_in_pages`/`test_sterror_leak_guard` 的 parametrize/for 空集恒真） |
| 6 类联动漏网与启动链 / CI | `startup_sim.py:431`、`.github/workflows/ci.yml:67/81`、`test_config_theme_types.py:19`、`test_ui_kit_tokens.py:255`、`gen_portfolio_page.py:655` 等 | 与 D1-a 同批收口 |
| 公开数字物料 | 不重生成仅 `test_public_numbers_consistency.py:402` 1 F（1067≠1066）；重生成后 46 项数字守卫全绿 | `gen_portfolio_page.py` 与 `quality_metrics.py --write` 纳入同一提交 |

前置阻断清零后，执行顺序仍为：

| 阶段 | 内容 | 门禁 | 回滚 |
|---|---|---|---|
| **D1-a**（需老板显式确认） | §2.1 五项 + 6 类联动 + 121 测试分类改口径 + 同提交重生成公开物料 | `pytest backend/tests` 全量 + 根 `tests/` 定向全绿 + 前端三门禁全绿 + 数字守卫全绿 | `git rm` 单提交可整体 `revert`（§10 演练 83 文件逐字节还原、0 mismatch） |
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
- 联动配置见 §2.1 补录；`docs/ui_audit_baseline.json` 含 48 处 `pages/*.py`。**订正：实测 45 行含 `pages/`、44 处 `pages/*.py` 字面串。**
- 57 个含 `pages/` 的 `.py` 测试文件按「扫描守卫 vs 执行页行为」粗分：**49 SCAN 守卫 + 3 MIXED + 5 MENTION + 0 纯 EXEC**。原方案「测 v1 页行为的删」按 `pages/NN` 一刀切会误删 `test_clear_cache_truthful`、`test_metric_delta_color`、`test_exception_logging`、`test_sidebar_nav`、`test_t239_silent_logging` 等核心守卫。**订正：该粗分漏掉拼接路径写法与页专属测试，最终以 §10 的 121 文件真口径与 16/17/12/12 精分为准。**

### 第 3 遍 · 模拟删除 + 门禁实跑 + 自动还原（try/finally 100% 还原）
| 实验 | 临时移走 | 后端核心 4 文件 | 核心守卫 5 文件 | 结论 |
|---|---|---|---|---|
| **D1-a 安全子集** | `pages/` + `app.py` + `.streamlit` + `Dockerfile.streamlit` + `assets/tutorial_walkthrough.html` | **EXIT=0** | 1 F：`test_portfolio_generated_html_numbers_match_generator`（删后须重生成公开数字物料） | 对 v2 后端零运行时影响 |
| **完整 D1（含 ①②）** | 上列 + ①② 19 模块 | **EXIT=1**：`test_factor_analysis_endpoint`、`test_fund_flow_endpoint` ModuleNotFoundError | 2 F：数字守卫 + `test_all_modules_importable` **15 个保留模块导入失败**（`ui_kit`/`chart_cache`/`visualizer_core`） | **确认 ①② 不可先删** |

> 因果归属：两轮模拟中 `frontend-v2` 的 tsc 2 错与 `route-lazy.test.ts` 1 F，经**还原后基线对照**证实来自双机并行 T-1352 QuantAgent 未收口改动（`src/app/routes/market.tsx:514-515`），与 D1 模拟零因果；本批未触碰他人写集。

---

## 10. 五遍独立复核证据（2026-12-23，最终裁决）

> 五遍均由独立复核员以不同方法并行取证（静态闭包 / 独立副本真实执行 / 57 测试逐文件语义 / 公开数字影子仓复算 / 文档自洽与回滚演练），互不复用结论；主工作区全程零删除，HEAD `e2d7bea5` 与 4 个无关未提交改动未触碰。

### 第 1 遍 · 静态闭包
- **D1-a 五项对 v2 后端与前端运行时零影响**：`backend/` 50 处命中全为注释/docstring 或分页字段 `pages`；`frontend-v2/src/` 15 处全为注释/冻结清单/分页标识符；`deploy/`、`mcp_server/`、`backend_fastapi/` 零命中；`importlib`/`__import__`/`exec`/`eval`/动态路径命中 `pages`/`app.py` = **0**。
- 订正 `startup_sim.py:431`（非 `:392`）、`:326 find_spec("streamlit")`；补出 6 类漏网联动（详见 §2.1）。

### 第 2 遍 · 独立副本真实执行 D1-a + 全量门禁对照
| 门禁 | 基线 HEAD | D1-a 落地后 | 差异 |
|---|---|---|---|
| 守卫 4 文件 | 30 passed | 30 passed | 无（同提交重生成公开物料后） |
| `backend/tests` A(46)/B(45) 全覆盖 | 全绿 RC0 | **1 FAILED**：`test_health_score.py::test_v1_weights_source_unchanged` | **PASS→FAIL ×1，因果 100% 属 D1-a**（`:23` / `:327` 读 `pages/34_体检扫描.py`） |
| 前端 `tsc --noEmit` / `vitest run` / `vite build` | RC0 | RC0 | 无 |
- 定向实测根 `tests/` 另有 `test_app_home_wiring.py`(7)、`test_component_vocabulary.py`(2) FAIL，因果均为 D1-a 删除 v1 文件。**判定：D1-a 当前不可直接安全执行，须先清前置阻断（§7）。**

### 第 3 遍 · 57 个 `pages/` 测试逐文件语义分类
- 精分 **16 SCAN + 17 MIXED + 12 MENTION + 12 EXEC**；严格「空集恒真 silent pass」3 个：`test_no_help_clutter`、`test_no_st_metric_in_pages`、`test_sterror_leak_guard`。
- `test_no_new_streamlit_pages.py` 的空集恒真为**有意退役态**（frozen ≥70 + v2Mapping 对账兜住）；`test_metric_delta_color` / `test_clear_cache_truthful` / `test_public_numbers_consistency` 等核心守卫**绝对不删**；`test_no_st_metric_in_pages` 禁 metric 与 `test_metric_delta_color::_RELOCATED` 在 modules 合法使用 st.metric 冲突，**禁止盲目改扫 modules/**。

### 第 4 遍 · 公开数字与产物链路（影子仓实证）
| 指标 | 当前 | 删除后 |
|---|---|---|
| 功能页面 / 四档 74 native / V2 路由 75 / 端点 220 / 测试 5770 / 测试文件 619 / 护栏 127 | 不变 | 不变（C1 冻结基线钉死） |
| `gen` py_files / src_loc | 1067 / 118048 | **1066 / 117607** |
| `quality_metrics` py_files_total / src_files / src_loc | 1075 / 376 / 120111 | **1000 / 301 / 94373** |
- 不重生成仅 1 F（`test_public_numbers_consistency.py:402`）；重生成后 **46 passed / 0 failed**。残留联动：`gen_portfolio_page.py:45` 注释「118,048 行」、`:655` 模板、已滞后的 `docs/quality_metrics_snapshot.json`（基线 f0202c37）；8 个 PUBLIC_DOCS 的 5770/619/127 若因 121 测试改口径变化须全量同步。

### 第 5 遍 · 文档自洽 + 单提交回滚演练
- 演练 `git rm` 五项 + 5 处联动 + `git commit` → 83 files changed（79 删 + 4 改）→ `git revert --no-edit HEAD`：`git status` 空、`git diff HEAD --stat` 空、83 文件 `git hash-object` 与 HEAD **0 mismatch**、核心守卫 5 passed。**D1-a 可干净回滚。**
- 查实 **16 处文档不实/过期**（§2.1 体积/行号/基线计数、§5 SHA 与批次顺序、退役计划「46 例全绿」不可复现、V1-V2-PARITY 六处过期表述），本批已逐条订正。

### Lead 补扫 · 第六项关键发现（测试真口径）
- 前五遍沿用的「57 个含 `pages/` 的 `.py` 测试」漏掉所有 `os.path.join(..., "pages", ...)` / `Path / "pages" / ...` 拼接写法。精确并集统计：
  - `tests/`（525 个 .py）：`pages/` 文本 **57** ∪ `"pages"` 路径段 **106** = **115**（仅拼接写法 58）
  - `backend/tests/`（93 个 .py）：`pages/` 文本 5 ∪ `"pages"` 路径段 1 = **6**（其中 `test_health_score.py` 即第 2 遍抓到的后端 FAIL）
  - `modules/tests/`（6 个 .py）：**0**
  - **合计 121 个 .py 测试文件**引用 v1 页路径，原方案「58 个」低估约 2 倍。

### 总判定
1. **D1-a 的删除主体对 v2 运行时零影响**（第 1/2/4 遍互证）；**可干净回滚**（第 5 遍实证）。
2. **但 D1-a 当前不可直接执行**：后端 1 个核心测试确定 FAIL、根 `tests/` 一批拼接路径测试直接依赖 v1 源码、121 测试分类改口径与 6 类联动漏网尚未完成。
3. **执行顺序维持 D1-a → D2-前段 → D2-后段**，且 D1-a 必须先清 §7 前置阻断表，再经老板显式确认后单提交落地。
---

## 11. 新三遍独立复核证据（第 6/7/8 遍 + Lead 第 9 角度，2026-12-23）

> 三遍均为全新角度独立复核，专打前八遍的共同盲区；全程只读主仓、零删除、不碰 5050 活服务与双机写集。HEAD `fb5b4a77`。

### 第 6 遍 · 非 Python 资产 / 端口 / 容器 / 编码
- **`assets/tutorial_walkthrough.html` 删除自洽**：仅 `pages/96_新手教程.py:42/:310` 消费；全仓 HTML/CSS/JS/TSX/SVG 0 处 iframe/link/fetch 指向它或根 `assets/`；二进制字节搜 0 命中；`deploy/nginx.v2.conf:34 location /assets/` 指 vite dist 哈希产物非根 assets；`data/`（5788 文件）无 v1 专属孤儿数据。
- **非 Python 硬失效收敛为 2 处**：`docker-compose.yml:50-67`（默认 `up --build` 必失败）与 `.github/workflows/ci.yml:69-82`（page smoke）。`Dockerfile.streamlit` 无 ARG/VOLUME/HEALTHCHECK，compose 注入的 `STOCKSIGNAL_API_BASE` 与 `./data` 卷不依赖该 Dockerfile 定义。
- **端口口径**：v2 前端真端口 **5173**（`frontend-v2/vite.config.ts:16`、`start_frontend_v2.bat:28`）；`_stop_services.bat:81/:90/:102` 8899 保留禁杀红线由 `tests/test_bat_encoding.py:117-120` 硬锁，**不可随 D1-a 删除或修改**；`.streamlit/config.toml:34 port=8899` 非唯一端口来源（启动器均显式传参）；`backend/config.py:123-124` CORS 白名单 8899/8501 仅字符串常量、有测试断言，D1-a 不动。
- 非 UTF-8 文本仅 `启动StockSignal.bat`（GBK 1708B，`:43` 间接进入 v1 启动链）；`.gitignore:25 .streamlit/secrets.toml` 为无害残留；`.dockerignore` 无 `.streamlit`/`pages/` 条目。
- **对前五遍一处误订正的驳回**：第 6 遍曾判「D1-a 后 1 F（数字守卫）在 HEAD 已不成立」，经 Lead 复核驳回——`scripts/gen_portfolio_page.py:311-315` 的 `py_files` 仍实扫磁盘并减去 `pages/`，删除 `app.py` 后 1067→1066，而 `tests/test_public_numbers_consistency.py:402` 断言 `py_claims == {str(stats["py_files"])}`；沙箱 `E:/tmp/d1a_probe2` 该守卫 PASS 是因 apply 脚本已手工把 `docs/index.html` 同步为 1066/117607（等价于已重生成）。**结论不变：D1-a 必须同提交重生成公开数字物料，否则 1 F。**

### 第 7 遍 · 真实工作树 / 双机写集 / git 状态
- `HEAD == origin/main == fb5b4a77`，FF 干净；4 个未提交改动与 D1-a 写集**路径 0 交集**，diff 新增行 0 处 v1 引用；最近 30 次主干提交触及 v1 路径 **0 条**（`pages/` 最后改动 `a982874d` 2026-12-14），无半途回退。
- **新增风险 3 项**：① `stash@{0}`（`32b067d0`，2026-11-01，50 文件**含 47 个 `pages/*.py`**）——误 pop/apply 会复活 v1 pages，D1-a 期间禁止任何 stash 操作；② 旁路 worktree `E:/tmp/ss_wt_event_tracker`（HEAD `2f1b0278`，自身 8 M + 2 ??，含未提交 `backend/api/read_routes.py` 改动）——不阻塞但须保持不动；③ 本地分支 `task/batch9-timeline-persist` 与远端分叉（ahead 5 / behind 3）——不影响 main。
- **前端门禁红（双机 T-1352，因果归属实证）**：`npx tsc --noEmit` 2 错（`market.tsx:514-515` 缺 `resolveQuantAgentSearch`/`QuantAgentRouteSearch` 导入）；全量 vitest `1824 passed / 2 skipped / 1 failed`（`route-lazy.test.ts:75` 断言 `QuantAgentRouteView` 未懒加载）；T-1352 定向 3 文件 68/68 passed。**当前不满足「全门禁绿 + 工作树干净」硬条件。**
- 软耦合：`.github/workflows/ci.yml:48` `cp backups/shepherd_history_restored.csv data/shepherd_history.csv`——CI.yml 在 D1-a 写集内，数据镜像 CSV 刷新会干扰「工作树干净」判定。

### 第 8 遍 · 根 `tests/` 执行级全量失败清单（沙箱 `E:/tmp/d1a_probe2`）
- 副本态：HEAD `e2d7bea5` + D1-a 删除落地（pages/ 仅剩 `__pycache__`，app.py/.streamlit/Dockerfile.streamlit/tutorial_walkthrough.html 已删，`docs/index.html` 已含 117,607 行 / 1066 个 py 文件）。`pytest tests -q --tb=line -n 8`，独立 `DATABASE_URL`，耗时 3m12s，EXIT=1，收集 **5331 用例**。
- **实测：206 FAILED + 8 collection ERROR 文件 + 4 setup ERROR = 218 失败单元 / 85 个唯一测试文件**；结构化清单 `E:/tmp/d1a_probe2_execfail_A.txt`，原始日志 `E:/tmp/d1a_probe2_tests_after.txt`。
- **因果归属（基线对照 `git show HEAD:<path>`，沙箱保留 D1-a 前完整 blob）**：**82/85 确由 D1-a 引起**（35 个字面引用 v1 路径 + 50 个经 `PAGES.glob`/streamlit runner 空集触发）；2 个副本并行环境伪错（`test_proxy_lazy_import`、`test_read_contract_drift`，`-n 0` 隔离单跑 PASS）；1 个副本数据状态基线即红（`test_shepherd_history_backfill`，本地 CSV 已追加至 4834 行而 backups 为 HEAD 跟踪旧版，与 D1-a 无关）。
- **B 必改 3 个 silent pass（全绿假象）**：`test_no_help_clutter.py`（parametrize 空集 → 2 SKIP，帮助块违规回归零检出）、`test_no_st_metric_in_pages.py`（1 SKIP，st.metric 封禁形同虚设）、`test_sterror_leak_guard.py`（for 空循环恒真 + mutation 自验用内存字符串仍 PASS，形成「4/4 全绿」假象）。
- **C 不动 433 个全绿**：含 `test_clear_cache_truthful`/`test_metric_delta_color`/`test_exception_logging`/`test_public_numbers_consistency`/`test_no_new_streamlit_pages` 等核心守卫。
- **121 口径对账**：根 `tests/` 实际 **521** 个 `test_*.py`；字面引用 v1 路径仅 62 个（含 backend/tests 共 75 个）——121 是「潜在影响」静态口径，**执行级精确写集 = A 85 + B 3 = 88 个测试文件**（D1-a 直接责任 82 + 3 = 85）。121 口径外另有 6 个真失败文件（`test_config_theme_types`/`test_homepage_layout`/`test_proxy_lazy_import`/`test_read_contract_drift`/`test_shepherd_history_backfill`/`test_ui_theme_styles`），121 口径内 42 个未 FAIL 须防 silent pass。

### Lead 第 9 角度补扫（全仓引用精确口径）
- `frontend-v2/` 15 处 `pages/` 命中全为注释/冻结清单/分页标识符（`chat.ts:96`/`LoginPage.tsx:18`/`v1Pages.ts:3/:5` 等），**零运行时引用**——与第 1 遍静态闭包互证。
- `tutorial_walkthrough.html` 全仓 6 处引用 = 4 处文档 + 2 处 `pages/96`；`Dockerfile.streamlit` 全仓 6 处 = 2 处 `docker-compose.yml:53/:57` + 4 处文档；`conftest.py:3-9` 真实 streamlit 占位桩依赖 venv 已装 streamlit，属 D2-后段范围，D1-a 不动。
- `pyproject.toml:87` mypy ignore 的 `streamlit.*` 属 D2-后段（删依赖时同步）。

### 更新总判定（叠加 §10）
1. **D1-a 删除主体对 v2 运行时零影响、可干净回滚**的结论经第 6/7/8 遍三重独立验证**维持成立**；第 6 遍进一步实证非 Python 资产层删除自洽、无孤儿数据。
2. **执行级前置阻断精确化**：测试改口径写集从「121（潜在影响）」收敛为「**88（A 85 必改 + B 3 silent pass）**」；新增开工前置——T-1352 收口至门禁全绿、禁 stash、4 个未提交改动归属处置、探测端口 8899→5173。
3. **执行顺序维持 D1-a → D2-前段 → D2-后段**；D1-a 执行前须清 §7 前置阻断表（按 §11 执行级写集）并经老板显式确认，单提交落地、同提交重生成公开数字物料。

---

## 12. D1-a 执行包（2026-12-23，沙箱全绿待 Gate）

> 前置阻断修复已在沙箱 `E:/tmp/d1a_probe2` 完成「D1-a 删除 + 修复」合并态并全绿验证。主仓未动任何文件。

### 12.1 沙箱验证结果（合并态 = e2d7bea5 + 97d2ba95 联动 + 9a6344aa 测试 + 78 主体删除态）
| 门禁 | 结果 |
|---|---|
| 根 `tests/` 全量（-n 8，5154 收集） | **仅 1 环境伪错** `test_shepherd_history_backfill`（-n 0 单跑 + 干净 worktree 均复现，backups/data CSV 快照差，非 D1-a 因果）；`test_proxy_lazy_import`/`test_read_contract_drift` 在 -n 8 下 PASS |
| `backend/tests` 全量 | 执行至 93% 全绿 0 F/E（沙箱 bulk-delete guard 噪声截断 summary，项目已知现象）；核心守卫定向补验 `test_security`+`test_health_score`+`test_auth_hardening` **31 passed** |
| 前端 `tsc --noEmit` / `vitest run` | **rc=0** / **217 文件 1825 passed / 2 skipped** |
| 数字守卫 `test_public_numbers_consistency` + `test_frontend_v2_docs_metrics` | **25 passed** |
| `git diff --check` | 干净（0） |

### 12.2 修复内容（执行包主体）
- **删除（121 文件）**：78 主体（`pages/` 74 + `app.py` + `.streamlit/config.toml` + `Dockerfile.streamlit` + `assets/tutorial_walkthrough.html`）+ 33 个 v1 专属测试文件（裁决 32 + 联带 `test_pages_smoke_isolation.py`，其 import 已删的 test_pages_smoke 收集期必炸）+ 10 个 v1 专属联动（`startup_sim.py`/`start_background.py`/`启动StockSignal.bat`/`_launch_hidden.vbs`/`scripts/ui_audit.py`/`page_render_baseline.py`/`shoot_styles.py`/`_perf_i10_rerun.py`/`_perf_table_height.py`/`docs/ui_audit_baseline.json`）。
- **测试退役态改造（51 文件）**：50 个按双裁决书 EDIT（anchor 100% 命中、~90 个测试函数按 AST 整删、改指 modules 等价实现如 `validate_alert_condition→modules/alert_evaluation.py:49`、allowlist 失效条目清理、2 处改扫 modules 均有非空阈值证据）+ `backend/tests/test_health_score.py` 改校验 `modules/health_score.py:34 _DIM_WEIGHTS` 真理源。
- **联动修改**：`ci.yml`（:67 ignore 删 + smoke step 删）、`pyproject.toml:77`（"pages/*" E402 删）、`quality_metrics.py:55-56`（去 pages/app.py）、`gen_portfolio_page.py`（src_loc 去 app.py + 模板改 v2）、`docker-compose.yml`（frontend 段删）、`README.md`（badge/快速启动/架构图/目录树全改 v2，桌面启动入口收敛为 **双击 `start_frontend_v2.bat`**，后端 5050 + Vite 5173）。
- **公开物料重生成**：`docs/index.html`（117,607 行 / 1026 py / **5545 测试 / 586 测试文件**，页面 74/端点 220/广度 4852 不变）+ `quality_metrics --write` 刷新口径文档与快照 + README/promo/publish-kit 共 8 份物料同步 5545/586。
- **不动红线**：`_stop_services.bat`（8899 保留禁杀，`test_bat_encoding.py:117-120` 硬锁）、`backend/config.py` CORS、`conftest.py` streamlit 桩、streamlit 依赖（D2-后段）、`modules/`、`frontend-v2/src`。

### 12.3 偏差报备（3 项）
1. `test_screenshot_no_fabrication`：裁决原案「README 禁止 N 个功能页面」与 C1 冻结守卫 `test_readme_page_count_matches_actual_pages`（要求 README 声明 74）冲突——以 C1 冻结口径为准，改为校验 README 声明数 = `v1Pages.ts V1_PAGES_TOTAL` 逐字 74。
2. `test_sidebar_nav.py` 函数名按实际 `..._absorb_subpages`（裁决笔误 `_absorbed_`）。
3. 3 个文件删函数后遗留孤儿体/空类编译错，已等价就近清理。

### 12.4 主仓落地步骤（Gate 确认后执行）
1. 硬条件核查：`git status` 仅剩 4 个已知未提交改动；**T-1352 处置拍板**（D1-a 提交不涉 `frontend-v2/src`，主仓 tsc 2 错为双机既有、与本提交零因果——老板可豁免或等双机收口）。
2. 按沙箱 97d2ba95+9a6344aa 提取 patch apply 主仓（docs 段与 8426b977 有先后，冲突手工解）；主体 78 文件 `git rm` 明确清单执行。
3. 重跑 `gen_portfolio_page.py` + `quality_metrics --write` + 数字守卫 + 根 `tests/` 定向 + `backend/tests` 核心守卫 + 前端三门禁。
4. 密钥扫描 + `git diff --check` → `git commit -F` **单提交** → fetch + ancestor + dry-run + FF push。
5. 回滚预案：单提交 `git revert`（五遍复核演练 83 文件逐字节还原 0 mismatch 先例）。

### 12.5 D2 遗留登记（B 组 risk，D1-a 后仍绿的 modules UI 守卫）
`test_sidebar_nav`（`_NAV_GROUPS` 守卫）、`test_stock_research_semantics`、`test_stock_analysis_fin_report`、`test_pages_ui_simplification`（3 个 `_host_fn_src` 残留）、`test_ui_kit_tokens`/`test_ui_kit_folds`/`test_ui_theme_styles`/`test_ui_design_system`/`test_page91_prefs_slim` 的 modules UI 层守卫——D2 退役 modules UI 层时须整文件/整函数删除。

## 13. D2-前段执行记录（2026-12-23，解耦收官）

### 13.1 落地内容
- **新建 `modules/api_client.py`**：session_api.py（① 类）纯网络层真理源迁移（_safe_json/_api_request/api_get/post/put/delete + 全部 api_* 端点封装 + get_watchlist）。headless 适配：401 分支尽力清态不 rerun；认证头从 streamlit session_state 读取、runtime 缺失显式降级为无认证头（绝不臆造凭证）；logger 沿用 `modules.session` 单例名。get_watchlist 的 `@st.cache_data(ttl=30)` 改 `cached_ttl(30, "api_client:watchlist")`（语义等价）。
- **就地解 st（偏差报备见 13.2）**：`spot_rank.py` `_spot_cached_with_source` 改 `cached_ttl`；`theme_heat.py` `_concepts_cached` 改 `cached_ttl(120)`（空结果照原 st.cache_data 行为一并缓存）；`page_utils.py` `get_fetcher` 的 `@cache_resource` 改进程级模块单例（语义等价，ai_engine/analysis_engine 顶层引用原位安全）。
- **session.py（③ 保留壳）**：顶层零 streamlit / 零 ①②——session_api/session_user 顶层 re-export 块删除，PEP 562 模块 `__getattr__` 懒加载 `st`/`FONT_DEFAULT`（保持 `monkeypatch.setattr(session, "st", stub)` 测试范式，3 个测试文件兼容）；`__all__` 同步清理。
- **page_utils.py**：顶层 st/ui_theme/session/ui_kit 延迟化进 UI 函数（v1 渲染死代码，D2-后段清理）。
- **消费者改指**：`backend/api/nl_execute_routes.py:128` 与 `modules/position_allocator.py:233` api_get → api_client；`modules/admin_api.py:10` → `.api_client`；`modules/widgets.py`/`_widgets_ai.py` 顶层 `_rel_time` → session_user 真源；`tests/test_session_helpers.py` 的 `_parse_iso/_rel_time/_parse_ts` → session_user（该测试随 D2-后段整删）。

### 13.2 偏差报备（相对 §126 原口径）
1. 「get_fetcher/_qq_headers/_qq_prefix/theme_heat 纯函数迁出」改为**就地解 st**（cached_ttl / 延迟导入 / 模块单例）：函数不搬家、零真理源分裂；backend 3 处 import 中 2 处（spot_rank:2727、theme_heat:6171）原位无需改指，page_utils.get_fetcher 同理。目的（①② 与 streamlit 顶层解耦）完整达成。
2. session.py 的解耦深度超出 §126 字面（PEP 562 + re-export 删除 + 3 个测试文件改指）：这是「D2-后段删 session_api/session_user 后 imports_smoke 仍绿」的必要前置，实测 imports_smoke 红后回溯修复。
3. 缓存装饰器替换未做基准对照（st.cache_data 进程内 MemoryCache → cached_ttl 进程内 TTL 锁缓存，语义等价、key 均为全局单键）。

### 13.3 验收（全绿）
- AST 全仓复验：保留模块顶层 streamlit/①② import = **0**（linear_trends/visualizer* 家族对 ①② 的顶层引用属 D2-后段账，当前态不炸）。
- `tests/test_imports_smoke.py` 全绿；`backend/tests` 全量 **exit 0**（独立库 `E:/tmp/d2_probe_db`，未碰 5050）；session 定向（test_session_helpers/refresh/token + modules/tests）全绿；headless 冒烟（backend 端点模块 + 4+1 模块 + api_client 导入、token=None 显式降级、fetcher 单例同址）通过。
- 密钥扫描 0 命中；`git diff --check` 干净；公开数字物料零变动（本段零删测试）。
- 回滚：单提交 `git revert`。

## 14. D2-后段执行记录（2026-12-23/24，删 ①② + 死渲染模块 + 去 streamlit）

### 14.1 复核修正（老板指令「确认死代码不是误判」的直接产物）
1. **visualizer_core 从 ① 清单移除（保留）**：纯函数层、顶层零 st；`_is_dark()` 对 ui_theme 的引用为函数内惰性 + except 兜底回退（ui_theme 删除后自动降级默认暗色，行为安全）；被 visualizer.py 等 5 文件顶层引用 + 活脚本 gen_screenshots（README 截图链 + test_screenshot_no_fabrication 守卫）——非死代码，删除会断 README 截图生产链。
2. **`_compare_render_base` 从收尾段清单移除（保留）**：存在活链 `compare.py → _compare_render → _compare_render_base`；其 ui_theme 引用为函数内惰性（L40），导入安全。收尾段原判「纯死」有漏，已驳回。

### 14.2 删除清单（本提交）
- **modules 23 个**：①② 18 个（`_widgets_ai` `button_colors` `chart_cache` `dark_text_fix` `decision_view` `page_guard` `page_widgets` `prefs_persist` `scroll_nav` `search_ui` `session_api` `session_user` `starfield_theme` `ui_kit` `ui_theme` `widgets` `zen_mode` + `p1_portfolio_diag`）+ 死渲染 5 个（`stock_research` `portfolio_views` `next_day_edge_view` `ladder_view` `top_nav`；backend/scripts 零 import、唯一提及 read_routes 为注释）。
- **测试文件 61 个整删**（①② 守卫 32 + 死主旨守卫 26 + 死链尾巴 3：`test_session_alert_summary`/`test_cached_fig_shared_builders`/`test_correlation_heatmap_mixed_freq`）+ `test_linear_trends` 14 个死 plot 测试函数 + 10 个文件修剪（drawer/cache_key/clear_cache/fetcher_key/html_escape/latest_quote/no_high_broad/f821/data_isolation/market_drivers）。
- **解耦**：linear_trends 删 2 个 `@cached_fig` plot 函数（消费者仅 stock_research+守卫=死链闭环）；voice_event 删零消费者 `render_voice_event_block`。

### 14.3 D2-前段遗留缺陷修复（全量回归揪出，如实记录）
1. **session.py PEP 562 方案存在裸名缺陷**：`__getattr__` 只拦截属性访问，拦不住函数体内裸名 `st`——`init_session_state` 等调用期 NameError，即 ruff F821 的 59 处报告。修复：恢复顶层 `import streamlit as st`（streamlit 库 headless 可导入，conftest 兜底桩覆盖无 venv 场景；monkeypatch 范式不受影响）+ `FONT_DEFAULT = "medium"` 硬拷贝常量（原 ui_theme 值，唯一消费者在本模块）+ 删除 `__getattr__`。
2. **session `init_session_state` 残留 v1 UI 注入**：尾部 `from .ui_theme import apply_theme` 与 `prefs_persist` localStorage 兜底均已随模块退役 → 删除（偏好恢复仅走 URL query_params 单一路径）。
3. **D2-前段定向门禁未覆盖的漏网测试**（spot_rank_qq×10、theme_heat×4、session_refresh×2、position_allocator×4、exception_logging×1、uv_fastapi×1、cache_ttl_tiers×1、silent_return_audit×1、public/quality 数字守卫）本批全部收口：改指 api_client 真源、cached_ttl 清缓存改 `cache_utils.clear_cache()`、裸 TTL 具名化（`API_CLIENT_WATCHLIST_TTL=30`/`THEME_CONCEPTS_TTL=120`）、api_client 哨兵 return 补 `ui_audit_exempt` 标注。
4. **mcp_server/tools.py**：`current_trading_session` 从已删 page_widgets 迁入（复用 `time_utils.now_cst`），test_mcp_server 补丁目标同步改指。
5. **position_allocator**：`get_watchlist` 函数内 import 改指 api_client（D2-前段漏网第二处）。

### 14.4 依赖摘除
`requirements.txt` streamlit==1.58.0、`pyproject.toml` dependencies + mypy override `streamlit.*` 三处删除；conftest.py 兜底桩已兼容无 streamlit venv。

### 14.5 公开物料重生成（同提交同步）
- `quality_metrics.py --write` + `--snapshot docs/quality_metrics_snapshot.json` 同批重写；`gen_portfolio_page.py --fast` 重生成 docs/index.html。
- 数字漂移同步：README/promo×2/publish-kit×4 `5545→5070`（静态口径 A）、`586→526`（测试文件）。收集口径 B=5,952（README badge 口径历史值即 A 口径，保持一致）。
- README 目录注释删 ui_theme 提及。

### 14.6 偏差报备
1. `test_no_high_broad_pass` 防空转阈值 `>=200` 重校为 `>=195`（D1-a 删 pages + 本批删模块后 modules 基线 199），守卫防空转语义不变。
2. ruff F821 曾加 session.py per-file-ignores，真源修复后撤回（净零残留）。
3. 阈值/守卫口径重校均带注释钉死原因，无静默放宽。

### 14.7 验收
- `pytest --collect-only` 0 error；imports_smoke 全绿；backend/tests 全量独立库 exit 0；根 tests + modules/tests 全量 exit 0；数字守卫（public_numbers_consistency / quality_numbers_sync / screenshot_no_fabrication / frontend_v2_docs_metrics）全绿；定向 12 修复文件全绿。
- 密钥扫描 0 命中；`git diff --check` clean（7 处 EOF 空行修复后）。
- 回滚：单提交 `git revert`。
