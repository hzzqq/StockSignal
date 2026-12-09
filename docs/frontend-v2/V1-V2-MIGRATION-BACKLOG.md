# StockSignal · v1 → v2 未迁移功能清单（2026-12-05）

> **工作约定（老板 2026-12-05 指示）**：以后前端功能一律改 `frontend-v2`（React）；`pages/`（Streamlit v1）只作对照/参考，不再新增功能。
>
> **本清单的用途**：把 v1 还有、v2 没有或只做了一半的功能逐页拉出来，作为后续迁移 backlog。`v2Mapping.ts` 里的 `native` 只代表「v2 有对应路由」，**不代表功能完整**；本清单以 v1 页面源码 + v2 组件源码为准。

## 0. 结论（TL;DR）

- v1 共 **74 页**：官方映射为 **74 native + 0 data + 0 v1-only + 0 v1-pinned**（2026-12-06 老板明确授权后 43/44 迁入 v2）。
- 但 74 个 native 里，本轮实扫确认：
  - **P0 主体缺失：0 页** —— `51_每日晨报.py` 的晨报主体已于 **2026-12-05 B1 补全**（详见 §1）。
  - **P1 部分迁移：0 页**；**20/24 已迁移**（含 DeepView 56 键异步任务，已接入 `/tasks` type=analysis）；**15 已真迁移**（180 天原始面板 + 上证参考线）；**11 已拆分迁移**（选股/技术面 → `/stock/research`，自选/垃圾股/打分 → `/watch`）；**主功能缺口：0 页**（32 已迁 `/smart-screener`、99 已迁 `/decision-qa`）；30/34/60 已补核心能力。
  - **有意不迁的已知边界：2 页**（短信验证码登录、教学视频/快捷键）。
  - **有完整性备注：见映射表 note**（映射声明已承接，但本轮未逐页复跑 UI）。
  - **其余 native 页：B5 已做源码级对照，未发现缺口；浏览器级回归待第二轮。**
- **0 页 v1-pinned**：2026-12-06 老板明确授权后，43 实盘交易 / 44 智能条件单已迁入 v2；资金安全改由后端 live_mode 默认关闭 + 风控 + 订单流水强制。
- **P0 已清零**；**B2/B3/B4 已收口**；**B5 第一轮抽检完成并整改**：32/99 降级 v1-only，34 并入 `/watch`，60 核心并入 `/events`，30 补齐 GMMA+批量回测；**2026-12-05：11 已拆分迁移（`/stock/research` + `/watch`），15 已真迁移（180 天面板 + 上证参考线），20/24 已迁移（深度分析主体 + 视频内嵌 + DeepView 56 键异步任务）**；B5 第二轮浏览器级回归已完成（2026-12-06，134/134 两主题全绿，见 VISUAL-AUDIT.md）；**13/33/83/25/87/17/32/99 已于 2026-12-06 迁为 native（`/market-strength`、`/etf-screener`、`/rules`、`/quantagent`、`/voice-events`、`/market-cube`、`/smart-screener`、`/decision-qa`）**；**43/44 经老板明确授权迁入 `/real-trading`、`/cond-orders`**；v1-only 与 pinned 均归零。

### 判定口径

| 判定 | 含义 |
|---|---|
| P0 主体缺失 | 页面/路由存在，但 v1 的核心功能块整体没有迁移 |
| P1 部分迁移 | 主体可用，但明确缺少 v1 的能力，或写操作位置/语义变了 |
| 有意不迁 | 依赖外部网关或 Streamlit 专属机制，v2 明确不做假功能 |
| 声明完整（有备注） | `v2Mapping` note 声明已承接；本轮未逐页复跑，仍建议抽检 |
| 待抽检 | 映射标 native 但 note 为空；**不能当作已验证完整** |
| 不迁（pinned） | 产品/红线决定永久留 v1 |

---

## 1. P0 · `51_每日晨报`：晨报主体（**已于 2026-12-05 B1 补全**）

### 1.0 补全结果

- `/morning` 已承接 v1 晨报六块：指数速览、板块 KPI（涨/跌/平/自选数）、领涨领跌 Top5、
  自选股快照（现价/涨跌额/涨跌幅/振幅/成交量/成交额/PE/资产负债率 + 搜索 + 选行）、
  个股相关新闻（选中股票按名称抓取）、事件驱动看多榜（P1 EV Top20 + Markdown 导出）。
- 新增只读端点：`GET /api/v2/read/morning-watchlist?limit=30`、`GET /api/v2/read/news?keyword=&limit=`。
- 复盘笔记读写仍由 `/review-notes` 承接，`/morning` 保留按日期只读入口。
- 缺失字段一律显示「—」，新闻源不可用显示后端 `reason`，不补 0、不编造。
- 守卫：`MorningReport.test.tsx` + `backend/tests/test_morning_endpoints.py` + `contract-drift`（fixtures ↔ Zod）。

### 1.1 补全前证据（留档）

- v1：`pages/51_每日晨报.py` 是「每日晨报 + 复盘笔记」的完整页面，晨报部分包含 6 个功能块。
- v2（补全前）：`frontend-v2/src/features/morning/MorningReport.tsx` 只有日期选择 + 复盘笔记读取。
- 复盘笔记的编辑/保存/图片上传已在 `/review-notes` 承接（`ReviewNotes.tsx`）。

### 1.2 缺口清单（补全前）

| # | v1 功能块 | v1 行为 | v2 现状 | 迁移建议 |
|---|---|---|---|---|
| 1 | 指数速览 | 上证/深成/创业板/上证50/沪深300 等 5 个指数卡片 | 无 | 复用 `GET /api/v2/read/index-quotes` |
| 2 | 板块 KPI | 上涨板块数 / 下跌板块数 / 平盘数 / 自选股数量 | 无 | 复用 `GET /api/v2/read/sector-rotation` + `GET /api/watchlist` |
| 3 | 领涨/领跌板块 | 各 Top5，带涨跌幅 | 无 | 同上（sector-rotation 已有板块涨跌数据） |
| 4 | 自选股快照 | 前 30 只：现价、涨跌额、涨跌幅、振幅、成交量、成交额、PE、资产负债率；支持名称/代码过滤；点行看新闻 | 无 | `GET /api/watchlist` + `GET /api/v2/read/quote-board`；PE/负债率需确认批量字段（可能需新增批量基本面端点） |
| 5 | 相关新闻 | 选中自选股的新闻，最多 12 条，带日期/来源/链接 | 无 | **v2 目前没有新闻端点**；需新增 `GET /api/v2/read/news?keyword=...`（封装 `modules.news.NewsFetcher`） |
| 6 | 事件驱动看多榜 | P1 EV 事件因子 Top20：代码、事件因子分、来源；支持导出 Markdown | 无 | 复用 `GET /api/v2/read/p1-signals` 或 `GET /api/v2/read/event-pool`，先核对 score/source 字段；导出可前端 Blob |
| 7 | 复盘笔记 | 按日期读取/编辑/保存/图片上传 | 已迁移到 `/review-notes` | 无需重复迁移；`/morning` 可保留只读入口或直接链到 `/review-notes` |

### 1.3 验收标准

- `/morning` 默认展示「晨报主体」：指数速览 + 板块 KPI + 领涨/领跌 + 自选股快照 + 相关新闻 + 事件驱动榜。
- 任一数据缺失时如实显示「—/暂无/加载失败」，**不得补 0、不得编造**。
- 自选股为空时给「去添加自选股」引导，不显示空表。
- 新闻端点失败时显式提示，不静默空态。
- 不引入实时行情单例；只读端点 + React Query 轮询/手动刷新。
- 新增/更新 `MorningReport.test.tsx`（四态 + 缺口提示 + 空自选股引导），`tsc` / `vitest` / `build` 全绿。

---

## 2. P1 · 明确部分迁移 / 能力缩水（11 页）

| v1 页 | v2 落点 | 已承接 | 明确缺口 / 差异 |
|---|---|---|---|
| `11_股票选取` | `/stock/research` + `/watch` | 参数搜索/日期/K线周期/K线+分时/技术面评分/六维+五维评分（research）；自选增删/垃圾股/自定义打分（watch）；实时行情涨跌榜（watch，B2）；**RSI/MACD/KDJ/BOLL 原始指标明细、均线自定义叠加、K线事件标注（2026-12-06 补）** | **已完整迁移（2026-12-06）**：原始指标、均线自定义、事件标注均已补齐，无残留 |
| `14_智能盯盘` | `/watch` | 自选股增删、垃圾股标记、自定义打分、逐只主力资金流 + **实时行情（B2 已补）** | 已补：`/watch` 聚合现价/涨跌额/涨跌幅/振幅/量额/数据日，页面新增「自选股涨跌榜」 |
| `46_自选股监控` | `/watch` | 同上 | 同上：已补（B2） |
| `15_市场驱动力` | `/market-sentiment` 的「市场驱动力」tab | 完整 180 天原始序列 + 上证参考线、五维归一化叠加、日收益率相关热力、原始值 CSV（`GET /read/market-drivers`） | **已真迁移（2026-12-05）**：不再是 40 点 spark 派生；缺失值断线/留空不补 0，SWR 旧值与缓存降级如实提示 |
| `40_仓位管理` | `/portfolio` | 持仓快照 + **同页顶部写面板**（添加/卖出/删除） | **已核对（B3）**：写面板就在持仓视图内，与 v1 同页同视图，无位置缺口 |
| `41_组合收益` | `/portfolio` | 收益归因 + 同页写面板 | 已核对（B3）：无缺口 |
| `45_持仓中心` | `/portfolio` | 三 Tab（持仓/收益归因/决策落地）+ 同页写面板 | 已核对（B3）：无缺口 |
| `42_模拟交易` | `/paper` | 买入/卖出/重置 + 额外交付单条删除 | **已核对（B3）**：v1 无单条删除、只有重置；v2 删除属增量能力，仅删记录不回滚现金/持仓，已在文案明示 |
| `53_星辰AI` | `/xingchen` | 多会话 CRUD、四种回应风格、问题分析卡、追问 chips、模型徽标、Markdown/JSON 导出、取消生成 + **B4 补齐归档分组/300s 导出缓存/清空二次确认/404 自愈落库** | **已复核并补齐（B4）**：四项细节均已落地；v1 的 popover 导出由侧栏 MD/JSON 按钮等价承接 |
| `73_自定义看板` | `/dashboard-custom` | 8 个 v2 组件 + 服务端偏好持久化 + localStorage 即时态 | **已补（B4）**：补齐 v1 的市场状态机/连板梯队/涨停炸板统计，现为 v1 六块超集 |
| `77_财报猎手` | `/financial-hunter` | 业绩预告信号扫描（跨股筛选：报告期/最小变动幅度/信号级别）+ 个股一键研报 + 逐股三表 | **已核对（B4）无缺口**：v1 本身只有业绩预告扫描，v2 已完整承接；v1 无任意财务字段组合查询，原 backlog 表述有误 |

> 另有两页属于「有意不迁」：`90_登录` 的短信验证码登录（依赖短信网关，v2 不做假功能）；`96_新手教程` 的教学视频与 Streamlit 快捷键（不适用 React，其余四步上手/模块导览/术语/FAQ/主线/误区已移植）。

---

## 3. P2 · native 抽检（B5，第一轮 2026-12-05）

> 原清单写「34 页」，实际逐页点数 **33 页**（含 20 个股分析备注页）。本轮做的是**源码级功能块对照**（v1 页面/模块 vs v2 组件/端点），未逐页跑 UI；「未发现缺口」不等于浏览器级全量回归。

### 3.1 结论

- **主功能缺口 0 页**：`32 智能选股` 已迁 `/smart-screener`、`99 决策问答` 已迁 `/decision-qa`（2026-12-06）。
- **已补 3 页**：`34 体检扫描` 并入 `/watch` 批量体检；`60 事件对比分析` 核心并入 `/events`；`30 策略回测` 补齐 GMMA + 每日选股批量回测。
- **部分迁移 0 页**：`20 个股分析`、`24 个股研究` 已迁移（深度分析主体 + 视频内嵌 + DeepView 56 键异步任务）；`15 市场驱动力` 已真迁移（180 天原始面板 + 上证参考线）；`11 股票选取` 已拆分迁移到 `/stock/research` + `/watch`；`60` 已迁移（信号×广度 + 公告速览）。
- **其余页未发现源码级缺口**（映射目标、组件、端点一致；细节见下表）。

### 3.2 逐页判定

| # | v1 页 | v2 落点 | 结论 | 证据 / 缺口 |
|---|---|---|---|---|
| 10 | 行情看板 | `/quote-board` | 未发现缺口 | `QuoteBoard.tsx` + `GET /read/quote-board`（指数/板块/市场状态） |
| 12 | 板块轮动 | `/sector-rotation` | 未发现缺口 | `SectorRotation.tsx` + `GET /read/sector-rotation` |
| 16 | 财报日历 | `/earnings-calendar` | 未发现缺口 | `EarningsCalendar.tsx` + 行内 `EarningsFinancialModal`（三表/同比/9 项业绩指标）；多期利润表趋势图在 `/stock/fundamentals` 的 `FinancialTrendChart`，未内嵌日历弹窗 |
| 20 | 个股分析 | `/stock/research` | **已迁移** | 2026-12-05：`QuickView` 含技术面评分/六维雷达/五维综合评分；深度分析主体（五维加权雷达/作战计划/数据透视/新闻情绪/板块分析/多空归因）已补；相关视频已补（四平台搜索 + 白名单 iframe 内联，非 http(s) 纯文本）；`compare-one` 透出入场/目标/止损/52周，财务三表在 `/stock/fundamentals`；DeepView 56 键异步任务已接入（`/tasks` type=analysis） |
| 21 | 多股对比 | `/stock/compare` | 未发现缺口 | `CompareView.tsx` + `compare-one` 端点 |
| 22 | 基本面分析 | `/stock/fundamentals` | 未发现缺口 | `FundamentalsView.tsx` + `fundamentals/financials` |
| 24 | 个股研究 | `/stock/research` | **已迁移** | 2026-12-05：v1 24 = 11 快速选取 + 20 深度分析的合并壳；v2 已承接搜索/日期/K线周期/K线+分时/技术面评分/六维雷达/五维综合评分，并补齐雷达/作战计划/数据透视/新闻情绪/板块分析/多空归因/相关视频，自选/垃圾股/打分在 `/watch`；DeepView 56 键异步任务已接入（`/tasks` type=analysis） |
| 30 | 策略回测 | `/backtest` | **已补（B5 整改）** | 四策略含 GMMA 双趋势；新增每日选股批量回测（`GET /read/backtest-daily-picker`，multi_factor/dual_trend） |
| 32 | 智能选股 | `/smart-screener` | **已补（2026-12-06）** | 12 策略 + AND/OR/SCORE + 自选/板块/全市场池 + 高级阈值 + 二道闸；自选股后端按用户读取 |
| 34 | 体检扫描 | `/watch` 批量体检面板 | **已补（B5 整改）** | `/watch` 新增「批量体检（六维评分）」，复用 `six-dim`，最多 20 只；缺失维如实标注 |
| 35 | 资金流向 | `/fund-flow` | 未发现缺口 | `FundFlow.tsx` + `GET /read/fund-flow` |
| 36 | 每日荐股 | `/recommend` | 未发现缺口 | `Recommendation.tsx` + `daily-recommendation` |
| 50 | 市场情绪 | `/market-sentiment` | 未发现缺口 | `MarketSentiment.tsx` + `market-sentiment` |
| 54 | 今日决策面板 | `/decision` | 未发现缺口 | `DecisionPanel.tsx` + `daily-snapshot/p1-signals` |
| 55 | P1量化信号 | `/p1` | 未发现缺口 | 2026-12-05 已重排布局，`P1Signals.tsx` |
| 57 | 市场全景 | `/panorama` | 未发现缺口 | `MarketPanorama.tsx` + `market-panorama` |
| 58 | 连板龙头共振 | `/ladder` | 未发现缺口 | `Ladder.tsx` + `ladder-detail` |
| 60 | 事件对比分析 | `/events` | **已迁移** | 信号×广度对照（结论/明细/红盘率趋势，`GET /read/event-compare`）+ 公告速览（日期/报告类型、类型分布 KPI、明细前 50 条，`GET /read/announcements`）；失败诚实降级、空结果不报错 |
| 65 | 情绪周期时钟 | `/sentiment-clock` | 未发现缺口 | `SentimentClock.tsx` + `breadth-analytics` |
| 70 | 涨停复盘 | `/limit-up-review` | 未发现缺口 | `LimitUpReview.tsx` + `limit-up-review` |
| 71 | 因子分析 | `/factor` | 未发现缺口 | `FactorAnalysis.tsx` + `factor-analysis` |
| 72 | 六维评分 | `/stock/six-dim` | 未发现缺口 | `SixDimView.tsx` + `six-dim`（v1 也是单股） |
| 74 | 告警引擎 | `/alerts` | 未发现缺口 | `Alerts.tsx` + 规则/日志端点 + 写面板 |
| 75 | 题材热点 | `/theme` | 未发现缺口 | `Theme.tsx` + `theme` |
| 76 | 实时强势榜 | `/strong` | 未发现缺口 | `Strong.tsx` + `strong` |
| 84 | 宏观数据 | `/macro-data` | 未发现缺口 | `MacroData.tsx` + `macro-data` |
| 85 | 龙虎榜 | `/dragon-tiger` | 未发现缺口 | `DragonTiger.tsx` + `dragon-tiger` |
| 92 | 用户管理 | `/users` | 未发现缺口 | `UserManagement.tsx` 三 Tab + 角色门控 |
| 93 | 系统配置 | `/settings` | 未发现缺口 | `SettingsView.tsx` |
| 94 | 消息中心 | `/alerts` | 未发现缺口 | `Alerts.tsx` 告警日志只读 |
| 97 | 决策回放 | `/replay` | 未发现缺口 | `DecisionReplay.tsx` + `snapshot-dates/snapshot/<date>` |
| 98 | 仓位落地 | `/decision` | 未发现缺口 | `position-allocation` + `/decision` |
| 99 | 决策问答 | `/decision-qa` | **已补（2026-12-06）** | 本地决策问答引擎 + 6 快捷问题 + 归档数据溯源；无数据如实 unavailable |

### 3.3 处置（2026-12-05 老板拍板）

- **32/99 已迁入 native（2026-12-06）**：`/smart-screener`（12 策略 + 二道闸）与 `/decision-qa`（本地引擎 + 溯源）；`V1_ONLY` 档归零，`/review-notes` 仍只承担复盘笔记。
- **34 已并入 `/watch`**：新增「批量体检（六维评分）」面板，复用 `GET /read/six-dim`，最多 20 只，缺失维如实标注。
- **60 已并入 `/events`**：新增「信号 × 广度对照」卡（结论/统计/明细/红盘率趋势）+ 公告速览（东方财富公告大全，日期/类型筛选、类型分布 KPI、明细表）。
- 20/24/30 已补部分迁移 note，并加入缩水页守卫。
- 16 的多期利润趋势图已于 **2026-12-08 内嵌财报弹窗**（营业总收入/归母净利润/扣非净利润，复用 `/stock/fundamentals` 同一份 income rows 与 `FinancialTrendChart`，零新端点；缺失期不绘图、不补 0）；其余「未发现缺口」页的浏览器级回归留后续抽检。

---

## 4. P3 · v1-pinned（0 页，已清零）

2026-12-06 已完成全部原 pinned 页迁移，本档当前为空：

| v1 页 | 迁移结果 |
|---|---|
| `13_市场强弱` | → `/market-strength` |
| `17_市场魔方` | → `/market-cube` |
| `25_QuantAgent投研` | → `/quantagent` |
| `33_ETF筛选` | → `/etf-screener` |
| `83_分析规则库` | → `/rules` |
| `87_语音事件` | → `/voice-events` |
| `43_实盘交易` | → `/real-trading`（2026-12-06 老板明确授权；默认模拟、实盘显式开启 + 二次确认 + 后端风控/流水） |
| `44_智能条件单` | → `/cond-orders`（同上授权与安全边界） |

---

## 5. 建议迁移批次

| 批次 | 范围 | 为什么先做 | 验收 |
|---|---|---|---|
| **B1（P0）· 已完成 2026-12-05** | `51_每日晨报` 晨报主体：指数速览、板块 KPI、领涨/领跌、自选股快照、相关新闻、事件驱动榜 | 用户每天开盘前真正会看；补全前 v2 几乎是空页 | §1.3 全绿 + 新闻端点新增 + 缺失数据诚实降级 |
| **B2 · 已完成 2026-12-05** | `11/14/46` 实时现价与涨跌幅 | 自选股/盯盘的核心体验 | `/watch` 端点聚合逐只实时行情 + 页面「自选股涨跌榜」；11 选股入口仍待产品确认 |
| **B3 · 已核对 2026-12-05** | `40/41/45/42` 组合写操作语义 | 原担心写操作位置/删除回滚与 v1 不同 | 勘测结论：40/41/45 写面板本就在持仓视图内；42 v1 无单条删除（仅重置），v2 删除为增量能力。已更正 v2Mapping note，无需改码 |
| **B4 · 已完成 2026-12-05** | `73/77/53` 剩余能力 | 组件映射、跨股财报筛选、星辰 AI 交互细节 | 73 已补（8 组件超集）；77 核对无缺口（v1 只有业绩预告扫描）；53 已补齐归档分组/导出缓存/清空确认/自愈落库 |
| **B5 · 第一轮已完成 2026-12-05** | 33 页 native 抽检（原写 34，实点 33） | 防止「标 native 但实际缩水」继续扩散 | 已出逐页判定表；32/99 已降级 v1-only，34 并入 /watch，60 信号×广度 + 公告速览并入 /events，30 补齐 GMMA+批量回测，20/24 补齐深度分析主体 + 视频内嵌（含 DeepView 56 键异步任务），15 补齐 180 天原始面板 + 上证参考线；剩 0 个部分迁移，11 已拆分迁移（/stock/research + /watch）；第二轮浏览器级回归已完成（2026-12-06，134/134，见 VISUAL-AUDIT.md） |
| **B6** | 13/33/83 pinned 评估 | 需要老板拍板，不是纯技术问题 | 产品确认后再排期 |

---

## 6. 维护规则（防止再次失真）

1. **所有新功能只进 `frontend-v2`**；`pages/` 只读对照，不再新增功能。
2. 每次迁移必须同步更新：
   - `frontend-v2/src/features/catalog/v2Mapping.ts` 的 note/状态；
   - 本清单的判定；
   - 对应 `*.test.tsx` / 契约漂移用例。
3. **禁止把部分迁移标成 native 且 note 为空**；缩水页必须写明缺口。
4. 数据缺失一律如实显示「—/暂无/加载失败」，禁止补 0、禁止用机器当前日期冒充数据日（`honest-data.test.tsx` 守卫）。
5. 验收固定跑：`npm run typecheck`、`npm test`、`npm run lint`、`npm run build`；后端改动另跑契约/写端点测试。

---

## 附：全量 74 页清单

| # | v1 页面 | v2 状态 | v2 落点 | 本轮判定 |
|---|---|---|---|---|
| 10 | 行情看板 | native | /quote-board | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 11 | 股票选取 | native | /stock/research + /watch | 已完整迁移（原始指标/均线自定义/事件标注均已补） |
| 12 | 板块轮动 | native | /sector-rotation | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 13 | 市场强弱 | native | /market-strength | 已迁移（2026-12-06；2026-12-07 补齐均线叠加 MA5/10/20/60 + 自选股区间归一化均值叠加） |
| 14 | 智能盯盘 | native | /watch | 已补（B2 实时行情聚合） |
| 15 | 市场驱动力 | native | /market-sentiment | 已真迁移（180 天原始面板 + 上证参考线） |
| 16 | 财报日历 | native | /earnings-calendar | 完整（三表/同比在弹窗；多期利润趋势已内嵌弹窗，2026-12-08） |
| 17 | 市场魔方 | native | /market-cube | 已迁移（2026-12-06） |
| 20 | 个股分析 | native | /stock/research | 已完整迁移（含 DeepView 56 键异步任务） |
| 21 | 多股对比 | native | /stock/compare | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 22 | 基本面分析 | native | /stock/fundamentals | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 23 | 事件追踪 | native | /stock-events | 声明完整（有备注） |
| 24 | 个股研究 | native | /stock/research | 已完整迁移（含 DeepView 56 键异步任务） |
| 25 | QuantAgent投研 | native | /quantagent | 已迁移（2026-12-06） |
| 30 | 策略回测 | native | /backtest | 已补（四策略含 GMMA + 每日选股批量回测） |
| 31 | 形态选股 | native | /pattern-scan | 声明完整（有备注） |
| 32 | 智能选股 | native | /smart-screener | 已迁移（2026-12-06，12 策略 + 二道闸） |
| 33 | ETF筛选 | native | /etf-screener | 已迁移（2026-12-06） |
| 34 | 体检扫描 | native | /watch | 已补（B5：批量体检面板） |
| 35 | 资金流向 | native | /fund-flow | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 36 | 每日荐股 | native | /recommend | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 40 | 仓位管理 | native | /portfolio | 已核对（B3）无缺口 |
| 41 | 组合收益 | native | /portfolio | 已核对（B3）无缺口 |
| 42 | 模拟交易 | native | /paper | 已核对（B3）无缺口（v2 多单条删除为增量能力） |
| 43 | 实盘交易 | native | /real-trading | 已迁移（2026-12-06 老板明确授权；默认模拟、实盘显式开启 + 二次确认 + 后端风控/流水） |
| 44 | 智能条件单 | native | /cond-orders | 已迁移（2026-12-06 同上授权与安全边界） |
| 45 | 持仓中心 | native | /portfolio | 已核对（B3）三 Tab 无缺口 |
| 46 | 自选股监控 | native | /watch | 已补（B2 实时行情聚合） |
| 47 | 价格预警 | native | /alerts | 声明完整（有备注） |
| 50 | 市场情绪 | native | /market-sentiment | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 51 | 每日晨报 | native | /morning | 已补全（2026-12-05 B1） |
| 52 | 股吧 | native | /forum | 声明完整（有备注） |
| 53 | 星辰AI | native | /xingchen | 已复核并补齐（B4） |
| 54 | 今日决策面板 | native | /decision | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 55 | P1量化信号 | native | /p1 | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 56 | 市场状态机 | native | /panorama | 声明完整（有备注） |
| 57 | 市场全景 | native | /panorama | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 58 | 连板龙头共振 | native | /ladder | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 59 | 市场温度计 | native | /breadth | 声明完整（有备注） |
| 60 | 事件对比分析 | native | /events | 已迁移（信号×广度对照 + 公告速览） |
| 61 | 广度分化 | native | /breadth-divergence | 声明完整（有备注） |
| 62 | 动量广度共振 | native | /sentiment-clock | 声明完整（有备注） |
| 63 | 温度回测 | native | /temperature-backtest | 声明完整（有备注） |
| 64 | 投研圆桌 | native | /predictions | 声明完整（有备注） |
| 65 | 投机情绪周期时钟 | native | /sentiment-clock | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 66 | 维度领先滞后矩阵 | native | /matrix | 声明完整（有备注） |
| 67 | 历史相似日聚类前向分布 | native | /sentiment-clock | 声明完整（有备注） |
| 68 | 情绪拐点扫描器 | native | /sentiment-clock | 声明完整（有备注） |
| 69 | 温度持续期与回归时长 | native | /sentiment-clock | 声明完整（有备注） |
| 70 | 涨停复盘 | native | /limit-up-review | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 71 | 因子分析 | native | /factor | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 72 | 六维评分 | native | /stock/six-dim | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 73 | 自定义看板 | native | /dashboard-custom | 已补（B4）v1 六块超集 |
| 74 | 告警引擎 | native | /alerts | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 75 | 题材热点 | native | /theme | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 76 | 实时强势榜 | native | /strong | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 77 | 财报猎手 | native | /financial-hunter | 已核对（B4）无缺口 |
| 81 | 自然语言选股 | native | /stock/screener | 声明完整（有备注） |
| 82 | 数据时效性看板 | native | /ops | 声明完整（有备注） |
| 83 | 分析规则库 | native | /rules | 已迁移（2026-12-06） |
| 84 | 宏观数据 | native | /macro-data | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 85 | 龙虎榜 | native | /dragon-tiger | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 86 | 网页作品集 | native | /webapps | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 87 | 语音事件 | native | /voice-events | 已迁移（2026-12-06） |
| 90 | 登录 | native | /login | 有意不迁 |
| 91 | 我的 | native | /me | 声明完整（有备注） |
| 92 | 用户管理 | native | /users | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 93 | 系统配置 | native | /settings | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 94 | 消息中心 | native | /alerts | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 95 | 数据导出 | native | /export | 声明完整（有备注） |
| 96 | 新手教程 | native | /guide | 有意不迁 |
| 97 | 决策回放 | native | /replay | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 98 | 仓位落地 | native | /decision | 已抽检（第五次全路由浏览器回归 146/146，2026-12-06；MSW 夹具，数据正确性另由契约/单测守） |
| 99 | 决策问答 | native | /decision-qa | 已迁移（2026-12-06，本地引擎 + 溯源） |

---

## 4. B5 第二轮 · 浏览器级功能回归（2026-12-09）

> 上一轮 B5 只做**源码级**功能块对照（§3），本文件顶部即挂账「浏览器级回归待第二轮」。本轮补齐：真后端 + 真交互，验证「渲染正常但按钮不工作」类缺陷。

**环境**：独立后端 5051（`DATABASE_URL=sqlite:///E:/tmp/ss_regress/app.db`，条件单/荐股/P1同步/异动/数据刷新/研究观察/对账 7 个调度器全关）+ dev 5182（`VITE_ENABLE_MOCKS=false`、代理 5051），Playwright Chromium 1440×900，验后端口全部释放。

| # | 流程 | 结果 |
|---|---|---|
| 1 | 登录：错误密码报错 → 正确登录 | **PASS**（修复后提示「用户名或密码错误」） |
| 2 | 主题三态切换 + 刷新持久化（浅/深各一次） | PASS |
| 3 | 自选股：批量添加 600519 → 列表出现 → 就地确认删除 → 移除 | PASS |
| 4 | 价格预警：选股+目标价创建 → 停用 → 确认删除 | PASS |
| 5 | 预测日志 MD / HTML 双视图切换 | SKIP：独立库无静态交付物 |
| 6 | 财报日历弹窗：打开 → 三表切换 → 关闭 | SKIP：独立库日历无可点 6 位代码行 |
| 7 | 涨停复盘：输入交易日 → 查询 → 渲染数据日 | PASS |
| 8 | 决策面板渲染权威数据日 | PASS |

**发现并修复 1 个真缺陷**：登录密码错误时，前端把 401 统一当「会话过期」，提示「登录已过期，请重新登录」而非后端的「用户名或密码错误」——用户会误以为会话掉线。修复 `src/api/client.ts`：`/auth/login`、`/auth/register` 的 401 直接透传后端信封 message，不再触发 refresh；新增单测并做变异验证（移除修复→新用例红，还原→绿）。

**验证**：vitest 199 文件 1545 passed / 2 skipped、`tsc --noEmit` 0 错、oxlint 0 error、build 绿；文档指标守卫 6 例绿。

**边界（如实标注）**：持仓写面板未纳入（写共享 CSV，非隔离库，避免污染真实账本）；两道 SKIP 是环境无数据而非缺陷；仍未覆盖真机手势/读屏/真人审美，多标签页 refresh 限流已在 T-1260 单测覆盖。
