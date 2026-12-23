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

### 2.1 删除主体（5 项）

- [ ] `pages/` 全部 74 个 `.py`（5.1 MB）
- [ ] `app.py`（Streamlit 入口，23 KB）
- [ ] `.streamlit/config.toml`
- [ ] `Dockerfile.streamlit`（内含 `COPY .streamlit/`）
- [ ] `assets/tutorial_walkthrough.html`（96 页教学漫游专属）

### 2.2 `modules/` 里 23 个顶层 import streamlit 的模块——三类处置

- [ ] **① 真孤儿，直接删（5）**：`_widgets_ai` `decision_view` `session_api` `session_user` `visualizer_core`
- [ ] **② 仅测试引用，连测试一起删（14）**：`button_colors` `chart_cache` `dark_text_fix` `p1_portfolio_diag` `page_guard` `page_widgets` `prefs_persist` `scroll_nav` `search_ui` `starfield_theme` `ui_kit` `ui_theme` `widgets` `zen_mode`（对应测试约 20 个文件）
- [ ] **③ 被后端运行时引用，保留并解耦（4+1）**：`page_utils`（read_routes 用 get_fetcher）、`session`（nl_execute_routes 用 api_get）、`spot_rank`（read_routes 用 _qq_headers/_qq_prefix）、`theme_heat`（read_routes 用）；`voice_event.py:206` 函数内 import。解耦完成前 `requirements.txt:7 streamlit==1.58.0` **不删**

### 2.3 守卫与脚本（删页必红，同步改/删）

- [x] `tests/test_no_new_streamlit_pages.py`（:43/:55/:65 三个测试硬锁 pages/ 存在）→ 删或改为退役态
- [x] `tests/test_v1_pages_catalog.py`（:70-77 磁盘 ≥50 页断言）→ 删
- [x] `scripts/gen_v1_pages.py` → 删
- [x] `frontend-v2/src/features/catalog/v1Pages.generated.ts` → 删
- [x] `v2Mapping.ts` + `test_frontend_v2_docs_metrics.py:54` 数字守卫 → 收口改写
- [ ] 58 个引用 `pages/` 路径的测试文件 → 逐个分类：测 v1 页行为的删；守卫类的改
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
| **D1** | **删除 Gate（需老板显式确认）** | §2.1 + §2.2①② + §2.3 + 58 测试分类清理 | 全部门禁绿后执行 |
| **D2** | streamlit 解耦 + 删依赖 | `page_utils`/`session`/`spot_rank`/`theme_heat`/`voice_event` 顶层 import 下沉 + `requirements.txt` 去 streamlit | 可在 D1 后独立做 |

> **批次落地状态（2026-12-23 C2 更新）**：A1 `cd09978c` · A2 `cd09978c` · A3 `cd09978c` · A4 `cd09978c`（T1/T3 端点 + 数字守卫）→ B5 `043b893f` → B1/B2/B3 `866e1853` → B6 `b3deacee` → C1 `d6392107`（守卫退役态，模拟移走 pages/ 全绿）→ C2 本批（文档勾选与结论更新）。
> 剩余 10 条勾选属 **D1**（删除主体 5 项 + 模块 ①/② 2 项 + 58 测试分类 1 项，需老板显式确认）与 **D2**（③类 4+1 模块解耦 + `requirements.txt` 去 streamlit）；提交顺序中的实际执行序为 A1→A2→A3→A4 → B5 → B6 → B1/B2/B3 → C1 → C2 → D1 → D2。

提交顺序：A1→A2→A3→A4 各自独立提交（每批过门禁即提交推送）→ B5 → B1/B2/B3 → B6 → C1 → C2 → **D1（Gate）** → D2。

## 6. 验证与门禁（每批次必跑）

```bash
# 后端（独立库防锁）
DATABASE_URL="sqlite:///E:/tmp/ss_probe/app.db" python -m pytest backend/tests -q
# 前端三门禁
cd frontend-v2 && node node_modules/typescript/bin/tsc --noEmit
node node_modules/vitest/vitest.mjs run
node node_modules/vite/bin/vite.js build --outDir E:/tmp/mig-audit-dist
# 守卫专项
python -m pytest tests/test_no_new_streamlit_pages.py tests/test_v1_pages_catalog.py tests/test_frontend_v2_docs_metrics.py -q
# 触发孤儿铁证（T1/T2/T3 落地后应出现新端点命中）
grep -rn "advisor-notes\|alert-rules/evaluate\|nl-screen/presets" backend/api frontend-v2/src
```

验收标准：A 批次后 8+4 全部有 modules 实现或端点 + 守卫测试；C1 后删除 pages/ 不再红 CI（模拟验证：临时移走 pages/ 跑守卫须全绿，验完还原）；D1 后 tsc/vitest/build/pytest 四绿。

## 7. 删除执行 Gate

D1 批次一次性执行 §2.1 + §2.2①② + §2.3，操作前：git 状态干净、全门禁绿、按老板破坏性操作红线**再次显式确认**。删除提交使用 `git rm`，单提交可整体回滚（revert 即恢复），不引入额外风险。

## 8. 复算命令

```bash
cd E:/project/ks/StockSignal
ls pages/*.py | wc -l                # 应为 74
grep -c "^import streamlit" modules/*.py | grep -v ":0" | wc -l   # 23 个 UI 模块
grep -rn "save_note\|save_rules\|save_query_preset" backend/api | wc -l   # A4 后 >0
grep -n "streamlit" requirements.txt   # D2 后应无
```
