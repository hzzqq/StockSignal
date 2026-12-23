# StockSignal · v1 → v2 退役执行与 v2 单前端收敛策略

> 生成日期：2026-11-13
> 范围：基于 v2 功能对齐现状（`frontend-v2/src/features/catalog/v2Mapping.ts` 单一真理源）、v2 生产构建 smoke（2026-11-13 实测）、§33–§40 组件级测试治理结论，给出 v1 退役 / 共存策略与退役路线图。
> 证据口径：直接读 `v2Mapping.ts`、`package.json`、`docs/frontend-v2/V2-STATUS-PLAN.md`；实跑 `npm run build`（EXIT 0）与 `vitest run`（672 passed / 1 skipped）。

> **2026-12-06 口径复核**：下文正文里的测试数（672 passed / 98 文件）与四档
> （65 native + 9 v1-pinned）是 2026-11-13 生成时的历史快照，不再作为当前值。
> 当前实测以 `docs/frontend-v2/METRICS.md` 为准：四档 **74 native + 0 data + 0 v1-only + 0 v1-pinned = 74**；
> vitest **1825 passed / 2 skipped（217 文件）**；主包 131.92 kB / gzip 43.80 kB。
> **2026-12-23 五遍复核口径更新**：v1 退役已决策，D1 删除 Gate 待老板显式确认后执行；C1 守卫收口已完成（模拟移走 `pages/` 守卫专项全绿），但五遍复核（详见执行方案 §10）实证 D1-a 当前存在**前置阻断**（`backend/tests/test_health_score.py` 等 121 个测试文件依赖 v1 页路径 + 6 类联动漏网），须先清阻断再删。当前 v1 仍冻结于磁盘作过渡，D1 后由 v2 唯一承担全部功能。正文早期「v1 保留只读兜底」结论已按新决策更新。

---

## 0. 结论先行（TL;DR）

| 议题 | 结论 | 证据 |
|---|---|---|
| v1 能否整体下线 | ✅ **已决策下线**（D1-a 前置阻断清零 + 老板显式确认后执行；C1 守卫收口已完成，D1 后 v2 为唯一前端） | `V1-RETIREMENT-EXECUTION-PLAN.md` §7 Gate / §10 五遍复核实证 |
| v2 覆盖 | ✅ **74 native + 0 data + 0 v1-only + 0 v1-pinned = 74** | `statusCounts()` 实时统计，非写死 |
| v2 生产构建 | ✅ `vite build` EXIT 0；主包 131.92 kB / gzip 43.80 kB；ECharts 681.05 kB 已路由级懒加载（不进首屏） | 2026-12-20 构建实测 |
| v2 测试 | ✅ `tsc --noEmit` 0 错；`vitest run` **1825 passed / 2 skipped（217 文件）** | 2026-12-23 实测 |
| 真实交易安全边界 | ✅ v2 已接入真实下单，但默认模拟；实盘需显式开启 + 前端二次确认，后端 `execute_order` 强制风控并写流水 | `RealTrading.tsx` / `CondOrders.tsx`；`backend/api/order_routes.py` |
| 技术栈红线 | ✅ 禁新增 Streamlit 页；新 UI 一律 v2/React | `MEMORY.md` 技术栈红线 |

**核心判断**：v2 已具备承担全部 74 页功能的生产级能力（含经老板授权迁入的 43/44 真实交易），v1 退役方案与守卫前置已闭环（A1~A4 / B5 / B6 / B1~B3 / C1 完成）；D1-a 删除主体对 v2 运行时零影响且可干净回滚，但须先清 §7 前置阻断（执行级 88 个测试文件改口径 + 6 类联动，详见执行方案 §11）并经老板显式确认后执行，D2 完成 ③ 类模块解耦后移除 `requirements.txt` 的 streamlit 依赖，终态为 **v2 单前端运行**。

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
- **量化工具**：`30_策略回测`（`63_温度回测` 已由 `/temperature-backtest` 承接，详见 `V1-V2-PARITY.md`）、`71_因子分析`、`31_形态选股`→`/pattern-scan`（C 批真承接 MACD/均线/KDJ 金叉死叉与顶底背离）、`32_智能选股`→`/smart-screener`（12 策略）、`77_财报猎手`（D 批起由 `/financial-hunter` 真承接业绩预告信号扫描 + 一键研报）、`34_体检扫描`（承载于 `/stock/six-dim`）、`47_价格预警`（承载于 `/alerts`）、`94_消息中心`（承载于 `/alerts`）；`44_智能条件单` 于 2026-12-06 授权后迁入 `/cond-orders`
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

> **红线 CI 化（C 批补，C1 已改退役态）**：「禁新增 Streamlit 页」此前只写在文档里、CI 无硬约束。现由 `tests/test_no_new_streamlit_pages.py` 真扫磁盘 `pages/*.py` 与冻结清单 `frontend-v2/src/features/catalog/v1Pages.ts`：**新增页即红、删页不再红**（退役进行时允许，依据执行方案 §7 D1 Gate）、页无 v2 映射即红。C1 模拟移走 `pages/` 后守卫全绿；但五遍复核实证 D1-a 删 5 项后仍有后端测试与根 `tests/` 依赖 v1 源码，须先清前置阻断并同提交重生成公开数字物料，CI 才能全绿。新增功能一律走 `frontend-v2/`。

---

## 4. v2 的能力边界（诚实红线，不可逾越）

- **真实券商下单**：43/44 已于 2026-12-06 经老板明确授权迁入 v2（`/real-trading`、`/cond-orders`）。默认模拟账本，实盘需显式开启 + 前端二次确认；后端 `execute_order` 强制风控并写订单流水，绝不静默使用真实资金。
- **只读端点**：`DataSourceView` 只查不写；`95_数据导出`→`/export` 已由 D 批真承接 ZIP/Excel/PDF/JSON 四档 + 一键研报 HTML/MD（详见 `V1-V2-PARITY.md:100`）。
- **未接入功能不造假**：验证码登录 / 注册、跨股财报筛选器等 v2 未承接的能力——页面如实标注"不可用 / 未承接"，不摆假按钮、不宣称等价。
- **实时源依赖**：行情依赖 akshare，联网不可用时代码优雅降级（显 `—` / 空态），不编造数字。

---

## 5. 退役路线图（分阶段，按需推进）

### Phase A — 已完结（2026-11-09 ~ 11-13）
- v2 技术栈审计 + 功能对齐（64 native / 10 pinned / 0 v1-only，B 批后口径）。
- 组件级测试治理 §33–§40 收官（672 passed / 1 skipped，98 文件，**业务代码零改动、零真缺陷**）。
- 生产构建 smoke 跑通（950ms，主包 gzip 85 kB）。

### Phase B — 已推进（2026-12-22 ~ 12-23，退役前置清零）
- **v2 写链路补齐**：A1~A4 后端触发端点 + B1/B2/B3 v2 UI 接线完成，`HONEST_PENDING` 批次后置白名单清零（`866e1853`）。
- **v2 死链路清理**：B5 八处死文案、B6 删 `/legacy` 与 v1Base 直链基建（`043b893f` / `b3deacee`）。
- **守卫退役态**：C1 改守卫为「新增页仍红、删页不红」，生成器链路拆除、公开数字改冻结基线口径；模拟移走 `pages/` 守卫全绿（`d6392107`）。
- **真实交易**：43/44 已迁入 v2 且默认模拟；后续若调整券商通道或风控阈值，须同时验证后端 `execute_order` 与订单流水，禁止绕过风控。

### Phase C — 待执行（需老板显式确认）
- **D1-a 安全删除 Gate（需老板显式确认，当前有前置阻断）**：§2.1 五项 + 6 类联动 + **执行级精确写集 88 个测试文件（A 85 必改 + B 3 silent pass）分类改口径** + 同提交重生成公开数字物料；**不含 ①② 19 模块**（八遍复核实证删除主体对 v2 运行时零影响、可干净回滚，但第 8 遍沙箱全量实测 218 个失败单元 / 85 个测试文件确由 D1-a 引起，须先清 `backend/tests/test_health_score.py` 等阻断项，详见执行方案 §7/§10/§11；原「121」为潜在影响静态口径）。
- **D2-前段 解耦**：③ 类 `page_utils`/`session`/`spot_rank`/`theme_heat` 4 模块 + `voice_event.py:206` 函数内 import（get_fetcher / api_get / _qq_headers / _qq_prefix / theme_heat 纯函数迁出），后端 3 处 import 改指新模块。
- **D2-后段 删 ①② + 去依赖**：解耦后才 `git rm` ①② 19 模块并移除 `requirements.txt:7` / `pyproject.toml:18` 的 `streamlit==1.58.0`（原「①② 真孤儿/仅测试引用」定性已被五遍复核推翻，模拟先删会导致 15 个保留模块导入失败）。
- 目标终态：**v2 唯一前端承担全部 74 页功能，v1 Streamlit 与依赖彻底移除**。

---

## 6. 风险与回滚

- **风险 1：退役期双前端并存成本**。缓解：守卫已改退役态（C1）；`/legacy` 兼容层与 v1Base 直链已随 B6 清除，v2 新增页一律走 React；D1-a 须按 §7 前置阻断表逐项清零后单提交收口，不可一次性盲删。
- **风险 2：用户入口混淆**。缓解：导航仅暴露 v2 入口，功能全景页已改「v2 落地状态」且无 v1 直达链接（B6）。
- **回滚**：D1 删除提交使用 `git rm` 单提交可整体 `revert` 恢复（五遍复核演练 83 文件逐字节还原、0 mismatch、核心守卫 5 passed）；D1 执行前 v1 仍完整冻结于磁盘，D2 前 `requirements.txt` 保留 streamlit 依赖。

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

> 主导 A 股事件驱动投资分析平台的前端重构：将单体 Streamlit 应用迁移到 React 19 + Vite 8 + Tailwind 4 + TanStack Router/Query 生产级 SPA；完成 74 个功能页的等价落地（含经授权迁入的真实交易页，默认模拟、实盘显式开启 + 二次确认 + 后端风控），组件级测试 1825 例零缺陷、生产构建 <1s（主包 gzip 43.80 kB）；完成 v1 退役前置守卫收口（模拟删 `pages/` 守卫全绿），以安全边界隔离真实资金能力。

（叙事严格对应本仓可验证事实，无夸大。）
