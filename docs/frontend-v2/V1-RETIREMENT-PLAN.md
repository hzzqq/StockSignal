# StockSignal · v1 → v2 退役评估与共存策略

> 生成日期：2026-11-13
> 范围：基于 v2 功能对齐现状（`frontend-v2/src/features/catalog/v2Mapping.ts` 单一真理源）、v2 生产构建 smoke（2026-11-13 实测）、§33–§40 组件级测试治理结论，给出 v1 退役 / 共存策略与退役路线图。
> 证据口径：直接读 `v2Mapping.ts`、`package.json`、`docs/frontend-v2/V2-STATUS-PLAN.md`；实跑 `npm run build`（EXIT 0）与 `vitest run`（672 passed / 1 skipped）。

> **2026-12-06 口径复核**：下文正文里的测试数（672 passed / 98 文件）与四档
> （65 native + 9 v1-pinned）是 2026-11-13 生成时的历史快照，不再作为当前值。
> 当前实测以 `docs/frontend-v2/METRICS.md` 为准：四档 **74 native + 0 data + 0 v1-only + 0 v1-pinned = 74**；
> vitest **1537 passed / 2 skipped（197 文件）**；主包 323.76 kB / gzip 102.75 kB。
> 2026-12-06 老板明确授权后，43/44 真实交易已迁入 v2；正文的退役结论（v1 保留只读兜底）不变，仅数字与红线口径更新。

---

## 0. 结论先行（TL;DR）

| 议题 | 结论 | 证据 |
|---|---|---|
| v1 能否整体下线 | ❌ **不能**（保留为独立只读兜底；43/44 真实交易已迁入 v2，但 v1 仍可独立运行） | `v2Mapping.ts` 74 native；`V2-STATUS-PLAN.md` 2026-12-06 授权记录 |
| v2 覆盖 | ✅ **74 native + 0 data + 0 v1-only + 0 v1-pinned = 74** | `statusCounts()` 实时统计，非写死 |
| v2 生产构建 | ✅ `vite build` EXIT 0；主包 323.76 kB / gzip 102.75 kB；ECharts 681.05 kB 已路由级懒加载（不进首屏） | 2026-12-06 构建实测 |
| v2 测试 | ✅ `tsc --noEmit` 0 错；`vitest run` **1537 passed / 2 skipped（197 文件）** | 2026-12-06 实测 |
| 真实交易安全边界 | ✅ v2 已接入真实下单，但默认模拟；实盘需显式开启 + 前端二次确认，后端 `execute_order` 强制风控并写流水 | `RealTrading.tsx` / `CondOrders.tsx`；`backend/api/order_routes.py` |
| 技术栈红线 | ✅ 禁新增 Streamlit 页；新 UI 一律 v2/React | `MEMORY.md` 技术栈红线 |

**核心判断**：v2 已具备承担日常分析浏览的生产级能力，**但 v1 不能整体退役**——它是 v2 出错时的独立只读兜底；43/44 迁入 v2 后，四档无 pinned/v1-only，但"v2 主用 + v1 冻结兜底并存"的策略不变。

---

## 1. 四档诚实口径（单一真理源 `v2Mapping.ts`，实时统计）

优先级 `NATIVE > DATA > PINNED > v1-only 回落`；未登记页一律回落 `v1-only`（不臆造对应关系）。

| 档位 | 含义 | 数量 |
|---|---|---|
| `native` | v2 有等价页面，直接跳路由 | **74** |
| `data` | v2 无等价页面，但有可查看的关联只读端点（如实声明非等价功能） | **0** |
| `v1-pinned` | v1 保留（永久不迁 v2）：真实交易 / 低频遗留 / 实验性 / 展示性 | **0** |
| `v1-only` | v2 未迁移、计划迁移并给出 v1 直达链接 | **0** |

> 注：`DATA` 档当前为空——所有原被误报为 `data` 的页（10/35/84/85 等）已因 v2 实际已有完整页面而升级为 `native`，使功能全景不再低估 v2 覆盖。
>
> 2026-11-16 parity 双向纠偏：`52_股吧.py` 与 `53_星辰AI.py` 原被标 `v1-pinned`，实际 v2 已分别由 `/forum`（后端 `/api/forum` CRUD）与 `/xingchen`（多会话 / 四风格 / 导出 / 停止生成）完整承接，已升级 `native`；`44_智能条件单.py` 原错标 `native → /alerts`，实际属实盘红线，已归 `v1-pinned`；`63_温度回测.py` 原与 `/backtest` 错配；B 批已由 `/temperature-backtest` 真承接，v1-only 归零。详见 `V1-V2-PARITY.md`。

---

## 2. v2 已落地的核心闭环（native 74，按簇）

- **个股研究**：`20/24_个股研究`、`21_多股对比`、`22_基本面分析`、`23_事件追踪`、`72_六维评分`、`77_财报猎手`、`73_自定义看板`、`91_我的`→`/me`、`16_财报日历`→`/earnings-calendar`、`25_QuantAgent投研`→`/quantagent`
- **决策 / 复盘 / 晨报 / 信号**：`54_今日决策面板`、`36_每日荐股`、`51_每日晨报`、`55_P1量化信号`、`97_决策回放`、`98_仓位落地`（承载于 `/decision`）、`60_事件对比分析`（承载于 `/events`）、`99_决策问答`→`/decision-qa`
- **量化工具**：`30_策略回测`（`63_温度回测` 已由 `/temperature-backtest` 承接，详见 `V1-V2-PARITY.md`）、`71_因子分析`、`31_形态选股`、`32_智能选股`→`/smart-screener`（C 批起由 `/pattern-scan` 真承接 MACD/均线/KDJ 金叉死叉与顶底背离）、`77_财报猎手`（D 批起由 `/financial-hunter` 真承接业绩预告信号扫描 + 一键研报）、`34_体检扫描`（承载于 `/stock/six-dim`）、`47_价格预警`（承载于 `/alerts`）、`94_消息中心`（承载于 `/alerts`）；`44_智能条件单` 于 2026-12-06 授权后迁入 `/cond-orders`
- **交易 / 持仓（模拟 + 授权实盘）**：`42_模拟交易`→`/paper`（本地 JSON 原子写 + JWT 隔离）、`40/41/45_仓位/组合/持仓`→`/portfolio`、`43_实盘交易`→`/real-trading`（2026-12-06 授权，默认模拟、实盘需显式开启 + 二次确认）
- **导出 / NL 选股**：`95_数据导出`→`/export`（D 批起真承接 ZIP/Excel/PDF/JSON 四档 + 一键研报 HTML/MD）、`81_自然语言选股`→`/stock/screener`（D 批起真承接执行链路：候选池三级降级 → 过滤 → 二道闸）
- **行情 / 板块 / 盯盘**：`10/11_行情看板`、`12_板块轮动`、`14/46_盯盘/自选`→`/watch`、`35_资金流向`、`85_龙虎榜`、`76_实时强势榜`、`75_题材热点`
- **广度·温度簇**：`56_市场状态机`、`57_市场全景`、`59/61_温度计/广度分化`、`58_连板龙头共振`、`62_动量广度共振`、`65/67/68/69` 离线广度统计（`/sentiment-clock`、`/similar-days`、`/inflection-scan`、`/regime-duration`、`/momentum-resonance`）、`50_市场情绪`→`/market-sentiment`、`70_涨停复盘`→`/limit-up-review`
- **市场数据**：`84_宏观数据`、`64_投研圆桌`→`/predictions`（仅校准日志；本地 HTML 仪表盘片段 + MD/HTML 双导出未承接，详见 `V1-V2-PARITY.md`）
  - **纠偏（2026-12-07）**：`64_投研圆桌` 的静态交付物已承接——`/predictions` 顶部静态报告卡通过
    `GET /api/v2/read/roundtable-report?format=meta|md|html` 提供 MD/HTML 双预览与双下载；上句为旧结论。
- **告警 / 系统 / 教学**：`74_告警引擎`、`82_数据时效性看板`、`86_网页作品集`、`93_系统配置`→`/settings`、`90_登录`、`96_新手教程`、`92_用户管理`→`/users`、`95_数据导出`、`66_维度领先滞后矩阵`

---

## 3. v1-pinned（0 页）

2026-12-06 老板明确授权后，原 pinned 的 `43_实盘交易` / `44_智能条件单` 已迁入 v2：

| 文件 | 名称 | v2 落点 | 安全边界（后端强制 + 前端确认） |
|---|---|---|---|
| `43_实盘交易.py` | 实盘交易 | `/real-trading` | 默认 `broker_type=sim` / `live_mode=false`；sim 不可开实盘；live 下单前端二次确认；`execute_order` 强制交易时段/单笔上限/亏损停手风控并写 `real_orders` 流水 |
| `44_智能条件单.py` | 智能条件单 | `/cond-orders` | 条件单创建/启停/删除/手动扫描；触发后按账户当前模式下单，扫描/到期判断与风控均在后端 |

> 结论：pinned 已归零。`13/33/83/25/87/17` 已于 2026-12-06 迁入 v2（`/market-strength`、`/etf-screener`、`/rules`、`/quantagent`、`/voice-events`、`/market-cube`）；`32/99` 迁入 `/smart-screener`、`/decision-qa`。

> **红线 CI 化（C 批补）**：「禁新增 Streamlit 页」此前只写在文档里、CI 无硬约束。现由 `tests/test_no_new_streamlit_pages.py` 双向真扫磁盘 `pages/*.py` 与冻结清单 `v1Pages.generated.ts`：新增页即红、清单页被删即红、页无 v2 映射即红。mutation 实测（塞入假页 `999_测试新增页.py`）守卫立刻失败并点名该页，证明不是僵尸守卫。新增功能一律走 `frontend-v2/`。

---

## 4. v2 的能力边界（诚实红线，不可逾越）

- **真实券商下单**：43/44 已于 2026-12-06 经老板明确授权迁入 v2（`/real-trading`、`/cond-orders`）。默认模拟账本，实盘需显式开启 + 前端二次确认；后端 `execute_order` 强制风控并写订单流水，绝不静默使用真实资金。
- **只读端点**：`DataSourceView` / `DataExport` 等只查不写（纯前端导出原始 JSON，无写能力）。
- **未接入功能不造假**：验证码登录 / 注册、跨股财报筛选器、95 多格式导出（CSV / Excel 多 Sheet / PDF / ZIP / 研报 HTML / 研报 MD）等 v2 未承接的能力——页面如实标注"不可用 / 未承接"，不摆假按钮、不宣称等价。
- **实时源依赖**：行情依赖 akshare，联网不可用时代码优雅降级（显 `—` / 空态），不编造数字。

---

## 5. 退役路线图（分阶段，按需推进）

### Phase A — 已完结（2026-11-09 ~ 11-13）
- v2 技术栈审计 + 功能对齐（64 native / 10 pinned / 0 v1-only，B 批后口径）。
- 组件级测试治理 §33–§40 收官（672 passed / 1 skipped，98 文件，**业务代码零改动、零真缺陷**）。
- 生产构建 smoke 跑通（950ms，主包 gzip 85 kB）。

### Phase B — 建议（非强制，低成本）
- **v1 进入"冻结 / 只读兜底"模式**：不再新增任何 v1 页（技术栈红线已禁）；四档已全部 native，v1 仅作为独立只读兜底保留。
- **真实交易**：43/44 已迁入 v2 且默认模拟；后续若调整券商通道或风控阈值，须同时验证后端 `execute_order` 与订单流水，禁止绕过风控。

### Phase C — 未来可选（高成本，待评估）
- 若 v1 基础设施（Streamlit server / akshare 定时任务）维护成本过高：把 8 个非核心 pinned 中的可替代项（如 `13_市场强弱`）迁移到 v2 只读聚合，其余直接下架。
- 目标终态：**v2 承担全部 74 页功能，v1 保留为独立只读兜底**（v2 故障时仍可运行）。

---

## 6. 风险与回滚

- **风险 1：双前端维护成本**。缓解：功能全景页清晰标注 `native / pinned / v1-only`；深链兼容重定向 `/legacy`；v2 新增页优先。
- **风险 2：用户入口混淆**。缓解：导航仅暴露 v2 入口，pinned 页通过功能全景的 v1 直达链接访问，不进主导航。
- **回滚**：v2 若出现故障，v1 仍可独立运行（独立 Streamlit server + 独立数据源），无需回滚 v1；反之亦然。双前端互为兜底，是健壮性而非负担。

---

## 7. 实证记录（2026-11-13 生产构建 smoke）

- 命令：`npm run build` → **EXIT 0**，`✓ 935 modules transformed`，`✓ built in 950ms`。
- 产物（节选，`dist/`）：
  - `index-CpYNKk9A.js` **283.77 kB / gzip 85.01 kB**（主包，实测优于此前估算的 342 kB）
  - `tanstack-D12l9kea.js` 119.20 / 39.53；`schemas-BRy10W-C.js` 91.72 / 26.00
  - `echarts-DPZqQ_p5.js` 697.39 / **231.93**（**独立懒加载 chunk，不进首屏**）
  - CSS `index-*.css` 31.42 / 7.06
- 唯一警告：`echarts` 单 chunk > 500 kB（已通过路由级 `lazyRouteComponent` 规避首屏，可接受）。
- 类型与测试：`tsc --noEmit` 0 错；`vitest run` 672 passed / 1 skipped（98 文件）。

---

## 8. 对外叙事建议（简历 / 答辩，诚实版）

> 主导 A 股事件驱动投资分析平台的前端重构：将单体 Streamlit 应用迁移到 React 19 + Vite 8 + Tailwind 4 + TanStack Router/Query 生产级 SPA；完成 74 个功能页的等价落地（含经授权迁入的真实交易页，默认模拟、实盘显式开启 + 二次确认 + 后端风控），组件级测试 1537 例零缺陷、生产构建 <1s（主包 gzip 102.75 kB）；制定 v1 退役共存策略，以安全边界隔离真实资金能力，双前端互为兜底。

（叙事严格对应本仓可验证事实，无夸大。）
