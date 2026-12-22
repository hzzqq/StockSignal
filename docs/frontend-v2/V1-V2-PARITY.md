# StockSignal · v1 / v2 功能对标与能力边界（2026-11-16 parity 批次）

> **「完全做到」≠ 改标签。** 本轮以「v2 逐页、逐端点真实源码」为唯一判据，不采信 `v2Mapping.ts` 里的 `native` 标签，不把只读壳当成等价实现，也不把已完整承接的页面继续钉在 v1。
>
> **2026-12-05 更新**：未迁移功能清单见 [`V1-V2-MIGRATION-BACKLOG.md`](./V1-V2-MIGRATION-BACKLOG.md)。`native` 只代表 v2 有路由，不代表功能完整；`51_每日晨报` 的晨报主体已确认未迁移（v2 `/morning` 目前只有日期选择 + 复盘笔记读取）。
>
> 单一真理源：
> - 页面映射：`frontend-v2/src/features/catalog/v2Mapping.ts`（74 页精确匹配，四档状态）
> - 路由 / 导航：`src/app/router.tsx`、`src/nav/nav.ts`
> - 后端真实契约：`backend/api/*.py`、`backend/auth/routes.py`（以 Flask `test_client` 实测为准）
> - 跨语言契约守卫：`tests/unit/contract-drift.test.ts`、`tests/unit/backend-write-coverage.test.ts`

---

## 0. 本批结论（TL;DR）

| 结论 | 证据 |
|---|---|
| v2 此前**整批悬空**后端写端点：写操作全站 `useMutation` 零命中，只有 `admin.ts` / `chat.ts` / `endpoints.ts` 三处各自手写 | F1 双向源码审计 + `backend-write-coverage.test.ts` 新守卫 |
| 本批把 **A 类（后端已有 REST 写端点）全量补齐**：自选股、垃圾股、用户打分、四类价格预警、市场告警、股吧社区、账户设置/头像/注册/登出 | 真 Flask 探针 `E:/tmp/ss_parity_api_probe.log`（probe5 独立库）+ 新增 3 组 API/Query/MSW handler |
| 映射表存在**双向失真**：低报 53 星辰 AI / 52 股吧；高报 11/20/40/41/42/44/46 等只读壳 | 逐页源码取证，见 §2 |
| C 类实盘交易于 2026-12-06 经老板明确授权迁入 v2；默认模拟、实盘显式开启 + 二次确认，后端强制风控与流水 | `RealTrading.tsx` / `CondOrders.tsx`；`backend/api/order_routes.py`；`backend-write-coverage.test.ts` 正向断言 |
| 当前四档实时统计：**74 native + 0 data + 0 v1-only + 0 v1-pinned = 74**（2026-12-06：13/33/83/25/87/17 由 pinned 迁入 native；32/99 由 v1-only 迁入 native `/smart-screener`、`/decision-qa`；经授权后 43/44 迁入 `/real-trading`、`/cond-orders`，pinned/v1-only 均归零） | `statusCounts()` 实测输出（vitest 日志实打印） |

---

## 1. 四分类口径（A / B / C / D）

| 类别 | 定义 | 本批处理 |
|---|---|---|
| **A** | 后端**已有** REST 写端点，v2 只缺 UI + 类型化 API 客户端 | ✅ **本批全量补齐** |
| **B** | 需**新增后端能力 / 算法端点**，v2 无等价实现 | 📋 诚实登记，下一批；页面标注「未承接」，不造假 |
| **C** | 实盘交易：真实券商下单与条件单自动执行 | ✅ **2026-12-06 获老板明确授权后迁入 v2**（默认模拟、实盘显式开启 + 二次确认 + 后端风控/流水） |
| **D** | Streamlit 特有机制（`fragment` / `components.html` iframe / 桌面通知 / 页面级自动刷新） | ♻️ React / TanStack Query / Notification API 等价替代，不作为「v2 做不到」的理由 |

---

## 2. 映射表双向失真纠偏（以源码为准）

| v1 页 | 旧标注 | 真实状态 | 证据 |
|---|---|---|---|
| `53_星辰AI.py` | `v1-pinned`「独立 AI 对话，留 v1」 | **`native` → `/xingchen`** | v2 已有多会话 CRUD、四种回应风格、意图卡、追问 chips、停止生成、MD/JSON 导出、404 旧单回退、1.5s 轮询 |
| `52_股吧.py` | `v1-pinned`「社区抓取，低频遗留」 | **`native` → `/forum`** | v1 页首行即写「纯前端聚合，走后端 `/api/forum`」；后端 `forum_routes.py` 是完整 CRUD，非抓取遗留 |
| `44_智能条件单.py` | `native → /alerts` | **`native` → `/cond-orders`（2026-12-06 授权）** | 条件单创建/列表/启停/删除/手动扫描走 `/api/cond-orders`；触发后按账户当前模式下单，风控与到期判断在后端 |
| `43_实盘交易.py` | `v1-pinned` | **`native` → `/real-trading`（2026-12-06 授权）** | 账户配置（sim/qmt/easytrader）、通道自检、手动委托、持仓与流水；默认 sim，live 下单前端二次确认 + 后端 `execute_order` 风控 |
| `63_温度回测.py` | `native → /backtest`（假）→ `v1-only` | **`native` → `/temperature-backtest`** | B 批新增 `modules/temperature_backtest.py` 端点与页面，五档回测真承接，v1-only 归零 |
| `42_模拟交易.py` | `native`（note 空） | **`native` 真承接（C 批）** | C 批新增 `POST/DELETE /api/v2/paper-trades` 与 `POST /api/v2/paper-trades/reset`，`/paper` → `PaperWritePanels` 本地 JSON 原子写、JWT 用户隔离、删除仅删记录不回滚现金/持仓 |
| `61_广度分化.py` | 压进 `/breadth` 无 note | **`native` → `/breadth-divergence`** | B 批新增 `modules/breadth_divergence.py` 端点，日历热力 / 分化检测 / 双轴趋势真承接 |
| `95_数据导出.py` | 未声明缩水 | **`native` + 诚实 note** | v1 六类产物（CSV / Excel 多 Sheet / PDF / ZIP / 研报 HTML / 研报 MD），v2 `/export` 只有原始 JSON Blob |

防复发守卫：`src/features/catalog/v2Mapping.test.ts` 锁 53/52 为 native、43/44 为 native 且 note 含安全边界、缩水页 note 非空、native 路径必须是真实 `AppPath`、四档之和 = 74；`backend-write-coverage.test.ts` 正向断言 `/trade/orders` 与 `/cond-orders` 已接线，而默认模拟/实盘确认/后端风控由页面与后端测试共同保证。

---

## 3. A 类 · 本批补齐清单（后端已有端点 → v2 已接线）

| 能力簇 | 后端端点（真 Flask 实证） | v2 落点 | 关键契约（实测） |
|---|---|---|---|
| 自选股 | `GET/POST/DELETE /api/watchlist`、`POST/DELETE /batch`（5 规则） | `/watch` → `WatchWritePanels` | 重复项 `200 + data:null + message='已在自选股中'`；非法入参 **422** |
| 垃圾股回避池 | `GET/POST/DELETE /api/junk-stocks`、`DELETE /batch`（4 规则） | `/watch` → `WatchWritePanels` | 批量删除 `{deleted: number[]}` |
| 用户打分 | `GET/GET:code/POST/DELETE /api/user-scores`（4 规则） | `/watch` → `WatchWritePanels` | score 0–100 整数；未存在的单条返回 `200 + data:null` |
| 四类价格预警 | `GET/POST/PUT toggle/DELETE /api/price-alerts`（4 规则） | `/alerts` → `AlertWritePanels` | `params` 是 **JSON 字符串**；非 price 类型 `target_price:0.0`、`condition:'above'`；缺参 **422** |
| 市场异动提醒 | `GET/POST read/read-all/scan`、`GET/POST config`（6 规则） | `/alerts` → `AlertWritePanels` | 非管理员 scan **403 `code:'forbidden'`**，管理员 `200 {inserted:n}`；`MarketAlert.created_at` 带 `Z` |
| 股吧社区 | `GET/POST/DELETE /api/forum/posts`、详情/点赞/评论（6 规则） | 新路由 `/forum` → `ForumView` | 详情自增 views；空标题 **422**；仅作者/管理员可删 |
| 账户 | `GET /me`、`/token-info`、`/logins`；`POST /settings`、`/avatar`、`/logout`、`/register` | `/me` → `AccountPanel` | `settings` 已解析为对象；非 data URL 头像 **422**；注册 `201 + code:'created'` |

**统一写层（本批基础设施）**：
- `src/api/write.ts` → `apiMutate<T>(path, method, body?, schema?)`：所有新增写请求统一走 `apiFetch`（Bearer + 401 单飞刷新 + 信封解包）；无响应体端点显式 `schema=null`，不静默成功。
- `src/lib/mutations.ts` → `useWriteMutation({path, method, body, schema, invalidateKeys})`：成功后统一失效查询，禁止乐观更新。
- `src/mocks/writeEnvelope.ts` → `writeOk` / `writeBadRequest`（**422**）/ `writeForbidden`（403）/ `writeNotFound` / 固定 `MOCK_WRITE_TS`。

**防漏接守卫**：`tests/unit/backend-write-coverage.test.ts` 从后端 Python 真扫 `@bp.post|put|delete` 与 `url_prefix`，断言每个非红线写端点要么在 `src/api/*.ts` 接线、要么进入 `HONEST_PENDING` 白名单（写明 B 类原因）；并断言红线端点绝不出现在 v2 API 层。

---

## 4. B 类 · 需后端新增能力（B/C/D 三批共承接 9 项，延后清零）

### 本批已承接（2026-11-16）

| 页 | 新增后端能力 | v2 落点 |
|---|---|---|
| `61_广度分化` | `GET /api/v2/read/breadth-divergence`（封装 `modules/breadth_divergence.py` 三纯函数） | `/breadth-divergence`：日历热力 + 分化检测 + 双轴趋势；null / available=false 诚实透出 |
| `63_温度回测` | `GET /api/v2/read/temperature-backtest`（封装 `band_backtest`） | `/temperature-backtest`：五档 1/5 日回测，n<50 标低置信，reason 原文透出 |
| `73_自定义看板` | `PUT /api/v2/read/user-dashboard`（v2 组件 id 白名单 5 个，1–5 项保序） | `/dashboard-custom`：localStorage 即时态 + 服务端持久化；深链只读不回写 |
| `51_复盘笔记` | `PUT /api/v2/read/review-notes`（按日期 Markdown 全文覆盖，原子写） | `/review-notes`：编辑区默认空，主动「载入原文」才回填；失败如实报错 |

#### C 批已承接（2026-11-16）

| 页 | 新增后端能力 | v2 落点 |
|---|---|---|
| `31_形态选股` | `POST /api/v2/pattern-scan`（封装 `modules/pattern_scan.py` 的 MACD / 均线 / KDJ 金叉死叉与顶底背离纯函数，1–50 code，仅 K 线取数、零联网） | 新路由 `/pattern-scan`：单股失败 `available=false` + reason 原样透出，不补 0、不伪造形态 |
| `42_模拟交易` | `POST/DELETE /api/v2/paper-trades`、`POST /api/v2/paper-trades/reset`（本地 JSON 原子写；JWT 用户隔离；qty 100 整数倍；删除只删记录不回滚现金/持仓） | `/paper` → `PaperWritePanels`：记一笔 / 删记录（历史无 id 不可删）/ 重置；与 43 实盘红线无关 |

#### D 批已承接（2026-11-16，B 类延后项至此全部清零）

| 页 | 新增后端能力 | v2 落点 |
|---|---|---|
| `77_财报猎手` | `GET /api/v2/read/earnings-hunter`（封装 `modules.financial_hunter.scan`，东财业绩预告 best-effort 30 分钟缓存；period 白名单 5 档 + min_pct + signals） + `GET /api/v2/read/stock-report`（一键研报 HTML/MD，复用 `modules.research_report`，覆盖率 0% 即 available=false） | `/financial-hunter` → `EarningsHunterPanel`（跨股预告扫描）+ `StockReportPanel` |
| `81_自然语言选股` | `POST /api/v2/nl-screen/execute`（候选池三级降级 local_api→akspot→custom → `nl_screen.apply_filters` → 二道闸 `risk_gate.scan_and_gate`；全未理解 / 取数失败 available=false + reason 原文） | `/stock/screener` → `NlExecutePanel`（执行筛选 + 结果表 + 排雷明细） |
| `95_数据导出` | `GET /api/v2/read/export-bundle?format=zip|excel|pdf|json`（7 数据集 best-effort，单失败进 skipped；ZIP 全 CSV + manifest / openpyxl 多 Sheet / reportlab 中文摘要前 25 行 / JSON 预览） | `/export` → `ExportBundlePanel`（apiFetchBlob 文件下载，JSON 档页面预览） |

> 31 / 42 已在 C 批真承接；77 / 81 / 95 已在 D 批真承接——**B 类延后项全部清零**，v2 对 v1 的能力对标至此闭环（C 类实盘交易已于 2026-12-06 授权迁入）。

#### A1 批次新增 · 后端 + UI 已落地（2026-12-22）

执行方案 [`V1-RETIREMENT-EXECUTION-PLAN.md`](./V1-RETIREMENT-EXECUTION-PLAN.md) 的 A1 批次把 v1 两套告警评估并入后端；触发按钮已在 B2 批次（2026-12-22）接线完成（`src/api/alertWrite.ts` 的 `evaluatePriceAlerts` / `evaluateAlertRules`），`HONEST_PENDING` 白名单条目已同步移除：

| 后端写端点 | 后端能力（A1 已落地） | v2 落点（B2 已接线） |
|---|---|---|
| `POST /api/price-alerts/evaluate` | `modules/alert_evaluation.py`：个股预警三态评估（`triggered ∈ {true, false, null}`，null 诚实表示待验证），TTL 缓存 + 有界并发，DB 只回写确定值 | `/alerts` → AlertWritePanels 个股预警「立即评估」按钮（三态 triggered 如实展示，0 条如实报空） |
| `POST /api/alert-rules/evaluate` | `modules/alert_rules.py`：市场规则快照 + AND/OR 三值判定，日志落库与推送回执透传真实 `{sent, channel, reason}` | `/alerts` → AlertWritePanels 市场规则卡「立即评估/可选推送」（触发条数 + 日志写入三态 + 推送失败真实 reason + 缺失指标明细） |

> 后端已由 `tests/test_alert_evaluation.py` 与 `backend/tests/test_alert_routes_evaluate.py` 覆盖（25 例）；前端由 `src/features/alerts/AlertWritePanels.test.tsx` 覆盖（B2 新增 6 例：三值展示、0 条诚实空态、失败不谎报成功、推送回执透传）。

#### A4 批次新增 · 后端写端点 + UI 已落地（2026-12-22）

执行方案 [`V1-RETIREMENT-EXECUTION-PLAN.md`](./V1-RETIREMENT-EXECUTION-PLAN.md) 的 A4 批次把 v1 内联触发链路并入后端；触发 UI 已在 B1/B3 批次（2026-12-22）接线完成（`src/api/advisorNotes.ts` 五封装 + `src/api/nlExecute.ts` presets 三封装），`HONEST_PENDING` 白名单条目已同步移除：

| 后端写端点 | 后端能力（A4 已落地） | v2 落点（B1/B3 已接线） |
|---|---|---|
| `GET/PUT/DELETE /api/v2/read/advisor-notes`、`POST .../backfill`、`GET .../backtest` | `backend/api/advisor_note_routes.py` 复用 `modules/shepherd_note.py`：笔记 CRUD + 从真源 `data/shepherd_history.csv` 后端自构 DataFrame 回填（不接受前端上传，缺失诚实 `available=false`）+ 真机回测 | B1 已落地 → `/decision` AdvisorNotesPanel（保存/按行删除/手动回填/回测查看；saved=False、available=False、幂等 deleted=False 全部如实展示） |
| `GET/POST/DELETE /api/v2/nl-screen/presets` | `backend/api/nl_execute_routes.py` 追加，复用 `modules/nl_screen.py` 三个纯函数：方案保存/读取/清空 | B3 已落地 → `NlExecutePanel.tsx` 保存/列表回填/清空（两步确认；`global: true` 全局共享标注贯穿 UI，saved=false 与 cleared=-1 诚实失败不洗成成功） |

> **全局共享诚实标注**：`nl-screen/presets` 是全局 JSON 存档（非账号隔离），三个端点均显式回传 `global: true` 与 `note: "全局共享，非账号隔离"`，绝不谎称按用户隔离；账号级改造单独立项。
>
> 后端由 `backend/tests/test_advisor_note_routes.py`（46 例）与 `backend/tests/test_nl_presets_routes.py`（34 例）覆盖；前端由 `AdvisorNotesPanel.test.tsx`（14 例）与 `NlExecutePanel.test.tsx`（B3 新增 10 例）覆盖。B1/B3 已接线，白名单条目已移除并在本表标注完成。

---

## 5. C 类 · 实盘交易（2026-12-06 授权迁入 v2）

老板明确授权后，43/44 已迁入 v2。安全边界仍是硬约束，不因迁移而放松：

- `pages/43_实盘交易.py` → `/real-trading`；`pages/44_智能条件单.py` → `/cond-orders`
- 读写端点：`/api/trade/account`、`/api/trade/positions`、`/api/trade/orders`、`/api/cond-orders`、`/api/cond-orders/scan`
- 默认 `broker_type=sim` / `live_mode=false`；`broker_type=sim` 时后端拒绝开启 live
- live 下单前前端必须勾选「我确认这是真实资金下单」
- 后端 `execute_order` 强制交易时段 / 单笔上限 / 当日亏损停手风控，并写 `real_orders` 流水（成功、拒绝、失败均留痕）
- `RealAccount.to_dict` 对密码类字段返回 `******`

> 若未来调整券商通道或风控阈值，必须同时验证后端 `execute_order` 与订单流水；禁止绕过风控或静默启用真实资金。

---

## 6. D 类 · Streamlit 机制的 React 等价替代

| v1 机制 | v2 等价实现 |
|---|---|
| `@st.fragment` 局部刷新 | TanStack Query `refetch` / `invalidateQueries` 精确失效 |
| `components.html` iframe 嵌入 | 原生 React 组件 + ECharts 容器 |
| `st.markdown` 注入桌面通知 script | Web Notification API + 明确用户授权 |
| 页面级定时自动刷新 | `refetchInterval` / 手动「检测」按钮，显式可控 |

不应以「Streamlit 有而 React 没有某控件」为由判定 v2 做不到。

---

## 7. 口径校正记录（以源码实测推翻旧表述）

- `64_投研圆桌.py` **不是**多角色讨论，是读本地 HTML 仪表盘片段 + MD/HTML 双导出；v2 `/predictions` 只有 prediction-log 校准日志。（2026-11-19 收口：`v2Mapping.ts` 已为 64 补 note，明示「数据源不同、静态报告展示与双下载未迁移」；`/predictions` 页面新增同款诚实说明，不再标 native 零说明。）
  - **纠偏（2026-12-07）**：静态报告已承接。`/predictions` 顶部「投研圆桌 · 静态报告（2026-09-11）」卡
    通过 `GET /api/v2/read/roundtable-report?format=meta|md|html` 读取同一交付物，支持 MD/HTML 双预览与双下载；
    上句「未迁移」为 2026-11-19 时点结论，页面内旧「未迁移」说明已删除。
- `59_市场温度计.py` 是牧羊人 8 指标 0–100 + 五档 + 极端区信号 + 历史情境类比 + 侧栏基准窗口；`50_市场情绪.py` 才是 12–15 个 `_*_sig` 信号函数。v2 `/market-sentiment` 对应 50，不是 59。（2026-11-19 收口：`v2Mapping.ts` 已为 59 补 note；`/breadth` 只按 v1 五档阈值从快照温度**派生**当前档位标签，8 指标贡献分解 / 极端区信号 / 历史情境类比 / 基准窗口切换仍未迁移，页面如实标注并给出相关 v2 视角链接。）
- `15_市场驱动力.py`（2026-11-19 由 v1-pinned 升 native）：新页 `/market-drivers` 复用现成端点 `/api/v2/read/market-sentiment` 的 21 指标五维 `dims`；五维归一化叠加、相关性热力、CSV 导出均由端点近 40 点 `spark` **派生**（起点=100 / Pearson / 本地 Blob），页面与映射 note 均显式标注「派生、口径不同」；v1 的上证参考线与全 180 天原始归一化面板端点未提供，未编造。`v2Mapping.test.ts` 新增守卫锁 59/64 note 非空与 15 的 native 派生口径。
- `22↔24` 深链**已闭合**：`/legacy?pick_stock=...` → `lib/deeplink.ts` → `/stock/research?code=...`；出边回 `/stock/fundamentals?code=...`。缺口是 11/20 子页算法能力，不是深链。
- `95` 六类产物、`53` 剩余项（模型选择器 / 归档分组 + TTL=300 导出缓存 / popover、重试、清空二次确认、404 自愈落库）均为真实剩余，不宣称完成。
- `52` 不是「社区抓取遗留」——v1 与 v2 都走同一套后端 `/api/forum` CRUD。

---

## 8. 验证口径

- `npx tsc --noEmit`：0 错。
- `npx vitest run`：全量通过（本批新增 `backend-write-coverage` 5 例、`v2Mapping` 6 例、契约漂移 A 段 23 组夹具配对）。
- 真 Flask `test_client` 探针：独立库 `DATABASE_URL=sqlite:///E:/tmp/ss_probe5/app.db`，测全部非红线写端点；红线端点只查 `url_map` 注册，绝不调用。
- 诚实数据守卫：`honest-data.test.tsx` 扫全 `src`，禁止 `?? 0` / `|| 0` / `new Date()` 冒充数据日。
- 跨语言契约：`contract-drift.test.ts` A 段夹具 ↔ Zod 恒跑；B 段在 `SS_BACKEND_URL` 可用时拉真后端只读端点校验。
- B 批：`backend/tests/test_batch_b_endpoints.py` 真 Flask `test_client` + 独立库 + 写后 GET 回读；`handlersBatchB` 已并入 `handlers.ts`，`batchBFixturePairs` 已入契约漂移 A 段。
- C 批：`backend/tests/test_pattern_scan.py`（26 例，含 1–50 code / 无 id 行 / 单股失败诚实降级）、`backend/tests/test_paper_write_routes.py`（3 类写端点 + JWT 隔离 + 422/401 + 删记录不回滚）；前端 `patternScan/paperWrite` schema + fixture + handler 全接入契约漂移 A 段。
- D 批：`backend/tests/test_earnings_hunter.py`（22 例）+ `test_export_bundle.py`（34 例，zip PK / xlsx 读回 / %PDF magic / NaN→None）+ `test_nl_execute.py`（19 例，全零联网注入假候选池）；前端 `handlersBatchD` + `batchDFixturePairs` 入契约漂移 A 段；文件下载走新增 `apiFetchBlob`（JSON 错误信封识别，绝不把降级说明存成文件）。

> MSW 演示态的时间戳是固定常量 `MOCK_WRITE_TS`，内存态 CRUD 仅为演示交互，不代表真实行情 / 真实账户数据。
