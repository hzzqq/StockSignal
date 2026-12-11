# frontend-v2 暗/亮主题 · 真实浏览器目检报告

- **日期**：2026-11-07
- **执行**：team-lead，本机 Google Chrome（headless）+ Chrome DevTools Protocol
- **工具**：`scripts/shoot_frontend_v2.py`（本轮新增）、`npm run inspect:visual`
- **产物**：`artifacts/shots/frontend-v2/<dark|light>/*.png` + `report.json`
  （本地目检产物，存 `artifacts/`，**未提交仓库**）
- **本文含六次实跑**：首次 **14/14**（W3 收口，见正文）；第二次 **18/18**（W4-A 六维评分增量，见「增量目检」）；
  第三次 **134/134**（B5 第二轮全量回归，2026-12-06）；第四次 **12/12**（新迁移 6 页双主题冒烟，2026-12-06）；
  第五次 **146/146**（全路由双主题 + Zen 回归，2026-12-06）；第六次 **4/4**（32/99 双主题冒烟，2026-12-06，见文末）。
  三次都是已发生的真实目检记录，不是持续守护。
- **最新结论（2026-12-09，第十五/十六次实跑）**：亮色 / 暗色两主题各 **1024×768 + 414×896 × 69 路由**（真登录、独立后端 5051 + dev 5182）自动巡检，两主题**文本对比度不达标均为 0**、横向溢出 0、零未捕获 JS；暗色专项（修复前 8 路由 18 条、复扫 0）见文末「第十六次实跑」，亮色（修复前 517 条、复扫 0）见「第十五次实跑」。
- **最新结论（2026-12-11，第十七次实跑 · 键盘）**：全 **69 路由 × Tab 遍历 + 模态焦点陷阱**实测，**无「焦点落到不可交互元素」**；真缺陷 3 处（两处 `sr-only` file input 占 Tab 位、skip link DOM 顺序排在侧栏之后）已修并补 3 个守卫，复检 0 发现。详见文末「第十七次实跑」。
- **最新结论（2026-12-11，第十八次实跑 · 读屏语义）**：69 路由可访问名称/表格命名扫描，修复后 **unnamed=0、unlabeled=0、无 alt 图片=0、重复 id=0**；首轮 71 个无名称元素（顶栏搜索 68 路由 + 2 个页面输入 + 33 张表）已修，仅剩 5 张 Markdown 报告正文表格未命名（刻意保留）。详见文末「第十八次实跑」。
- **最新结论（2026-12-11，第十九次实跑 · 标题层级）**：**69/69 路由各恰好 1 个 h1、跳级 0**；页面标题升 h1、Card/CollapsibleCard 标题 h2、卡片内 h4 子节升 h3、Markdown 报告标题整体降一级。详见文末「第十九次实跑」。
- **最新结论（2026-12-11，第二十次实跑 · 跨浏览器）**：**Firefox 157 + WebKit 27.2 各 69 路由**实测，渲染 / 路径 / 零 pageerror / 零横向溢出 / 主题令牌 / 每页 1 个 h1 全通过；发现并修复 2 个真问题（Firefox 下 React 重复 key `看跌吞没`、WebKit 下 `/theme` h1→h3 跳级），复验 0 发现。详见文末「第二十次实跑」。
- **最新结论（2026-12-11，第二十一次实跑 · 读屏偏差收口）**：把人工清单 §5 的 4 条已知偏差全部过了一遍——`PageTabs` 补齐 WAI-ARIA Tabs（方向键 / `Home`/`End` / roving tabindex / tabpanel 关联）、Markdown 报告表格按前置标题生成 caption、图表追加 sr-only 逐点数据表（超 30 点截断并注明）、窄屏分组总开关补 `aria-label`。浏览器实测 4 项均已生效，新增 11 例守卫；全量 **202 文件 1582 passed / 2 skipped**。详见文末「第二十一次实跑」。
- 下文「结论」与首次 14/14 表格是 2026-11-07 的历史目检记录，**保留原文但不再代表当前全量范围**；当前口径以本节与文末各次实跑为准。

## 结论

**通过。** dark / light 两套主题 × 7 个路由共 **14/14 页**全部成功渲染并截图，退出码 0；
两条设计红线在**真实浏览器计算样式**层面 PASS。此前"仅单测 / vite build / dist CSS 真扫"
证明不了的「主题在浏览器里到底有没有真的生效」，至此闭环。

> ⚠️ 本报告是「headless 自动截图 + 计算样式采样 + 逐张目视核对」，
> **不是**多设备、多分辨率、读屏、键盘遍历或真人可用性测试；页面数据来自 MSW dev fixtures，
> 不是真实行情。见文末「未覆盖」。

## 为什么需要这一步

| 既有证据 | 能证明 | 不能证明 |
|---|---|---|
| `vitest run`（95 passed） | 源码字符串、Zod 契约、WCAG 数值实算 | 浏览器实际渲染 |
| `vite build` + dist CSS 真扫 | 亮色令牌编译进产物 | 运行时是否被正确应用 |
| **本目检** | `getComputedStyle` 实测值、canvas 图表实际配色、页面是否白屏 | — |

## 复现

```bash
cd E:/project/ks/StockSignal
npm --prefix frontend-v2 run inspect:visual
# 等价：python scripts/shoot_frontend_v2.py --start-app
```

脚本自行 headless 启动 Vite（`127.0.0.1:5180`）与 Chrome（CDP `9222`），
注入 `localStorage['ss_theme']` / `['ss_token']`（登录判据见 `src/app/guards.tsx`），
逐页导航 → 采样真实计算样式 → 截图 → 结束自动关闭两个进程。
**零 npm 依赖**（仅需 Python `websocket-client`），无需真后端、无需真账号、**未改动产品代码**。

端口选 5180 而非 5173，原因见下文「发现 1」。

## 自动断言（真实计算样式，非源码字符串匹配）

| 断言 | dark | light | 结果 |
|---|---|---|---|
| `--color-sf-bg` 两主题必须不同 | `#0f0f23` | `#f0f3f9` | **PASS** |
| `--color-ss-up` | `#ff4d4f` | `#ff4d4f` | 恒等 |
| `--color-ss-down` | `#00d486` | `#00d486` | 恒等 |
| `--color-doc-up` | `#009e60` | `#009e60` | 恒等 |
| `--color-doc-down` | `#ff4d4f` | `#ff4d4f` | 恒等 |

→ **A 股 4 个价格变量两主题恒等（light 块绝不覆盖）PASS**。

逐页另校验：`data-theme` / `color-scheme`、React 根节点非空、截图 >1KB、9 个令牌非空。
亮色实采 `--color-sf-ink #20284a`、`--color-sf-surface #ffffff`、
`--color-sf-ok #376f54`、`--color-sf-line-strong #7d8496`，与权威定案值逐项一致。

## 逐页结果（14/14）

| 路由 | dark | light | 截图字节 dark / light |
|---|---|---|---|
| `/login` | ✓ | ✓ | 13,368 / 13,420 |
| `/` 概览 | ✓ | ✓ | 84,677 / 85,193 |
| `/breadth` | ✓ | ✓ | 72,907 / 72,950 |
| `/ladder` | ✓ | ✓ | 74,293 / 74,543 |
| `/events` | ✓ | ✓ | 73,693 / 74,135 |
| `/predictions` | ✓ | ✓ | 83,554 / 83,580 |
| `/ops` | ✓ | ✓ | 100,177 / 99,831 |

## 人工目视核对（逐张看图）

- **login（暗/亮）**：登录卡片、两个输入框、按钮齐全；亮色白卡 + 深蓝文字对比清晰，无深色残留。
- **dashboard（暗/亮）**：导航 4 组、顶栏三态主题控件（深色｜浅色｜跟随系统，选中态细边框）、
  Mock 提示条、KPI 卡、仓位建议环形图、情景概率条全部正常。
  **关键发现**：亮色版图表颜色由暗色高饱和值切换为深派生值
  （红 `#ff4d4f` → `#bf3a3b`、绿 `#00d486` → `#00754a`），
  证明 `ss-theme-change` → `remapChartColors` → `setOption(notMerge)` 链路在真实浏览器生效
  ——**这一条单测与构建产物都证明不了**。
- **light/events**：免责口径「统计意义上的超额收益概率排序，非买卖指令」原样展示；
  评分分布条形图在浅底清晰、文字可读。
- **light/ops**：三个独立数据源区块齐全；负收益 `-1.88` / `-4.66` 显绿、正收益 `+4.23` 显红
  （A 股红涨绿跌语义正确）；页脚如实写明「负值与负 Sharpe 未取绝对值、回测不代表未来收益」；
  「绝对路径字段已由后端递归剔除，本页不展示」的脱敏说明也在。

轻微观察（非缺陷，不改）：`/events` 顶部「来源」KPI 卡的长文本 `P1-QuantFactor EV 事件因子`
在 1440px 视口换成两行，卡片等高未错位。

## 过程中发现并修复的问题（不掩盖）

1. **5173 的 502 根因**：本机 `Get-NetTCPConnection -LocalPort 5173` 显示**无任何监听进程**，
   响应 `upstream connect failed ... (os error 10061)` 来自沙箱外层端口代理；
   Vite 压根没启动，不是 Vite 坏了。目检改用 5180 直连绕开代理。
2. **5050 的 `data-theme="dark"` 是巧合**：Flask 自己的「后端管理」页也用了同名属性，
   并非 frontend-v2 页面；`/api/health` 正常返回 `status: ok`。
3. **脚本 `textLen < 20` 误报**：登录页文案天然只有 17 字，被误判「空壳」。
   改为组合判据「文本短 **且** 可交互元素 < 2」才判空壳，真白屏仍会 FAIL；修后 14/14。
4. **Git Bash MSYS 路径转换**：`--routes /login,/` 被转换成
   `E:/WorkBuddy/resources/vendor/PortableGit/login,/`，导致选页失效。
   `--routes` 改收**页面名**（`login,dashboard,events`），从根上避开。
5. **Chrome profile 不进仓库**：改用系统临时目录，避免浏览器缓存写入 `artifacts/`。

## 与旧脚本的分工（勿混用）

| 脚本 | 目标 | 端口 | 主题机制 | 驱动 |
|---|---|---|---|---|
| `scripts/shoot_styles.py` | 旧 Streamlit 六风格 | 8899 | `prefs=` query + `--card` | Playwright |
| `scripts/shoot_frontend_v2.py` | 新 React SPA 两主题 | 5180 | `localStorage.ss_theme` | CDP + 本机 Chrome |

旧前端仍在 8899 运行，故**保留旧脚本不改造**；两者 URL 构造、就绪判据、登录方式、输出结构全不同。

## 未覆盖 / 诚实标注

- 数据来自 MSW dev fixtures，**不经 5050 真后端**（CORS 仍不允许浏览器从 5173 直连 5050，
  `vite.config.ts` 的 `/api` proxy 是唯一正确路径）。
- headless Chrome 单视口 1440×900；未测窄屏图标栏、hover、键盘遍历、读屏、打印、Safari/Firefox。
- 图表 `aria-label` 仍是静态文本描述、不含实时数值（数值在同页指标卡与脚注）。
- 截图与 `report.json` 存 `artifacts/`，未提交；Chrome profile 存系统临时目录。
- 本报告是**已发生的一次真实目检**记录，不是持续守护；主题代码变更后须重跑
  `npm run inspect:visual` 并更新本报告。

---

## 增量目检（W4-A 六维评分，2026-11-07 第二次实跑）

新页 `/stock/six-dim` 加入 `scripts/shoot_frontend_v2.py` 的 `ROUTES`，并新增专项硬红线
`capture_sixdim_partial()`：在真实浏览器里把股票代码输入框由 `600519` 改为 `000001`
（React 受控输入用原型 setter + `input` 事件驱动），MSW 返回缺维 fixture，验收「`null` 不补 0」。

**为什么必须补这一步**：`tests/integration/w4-six-dim.test.tsx` 把 `EChart` mock 成占位，
只能证明代码把 `null` 放进 `value` 数组，证明不了**真实 ECharts 渲染**下缺失维没被画成 0 分点；
且没有用例真正导航到 `/stock/six-dim`。

### 结果

**18/18 通过，退出码 0，4 条红线全 PASS**（16 张常规页截图 + 2 张缺维专项截图）。

| 红线 | 结果 |
|---|---|
| 两主题表面色必须不同（`--color-sf-bg`） | PASS（dark `#0f0f23` / light `#f0f3f9`） |
| A 股 4 个价格变量两主题恒等 | PASS（4/4 相等） |
| W4-A 缺维不补 0 + 真实 ECharts canvas（dark） | PASS |
| W4-A 缺维不补 0 + 真实 ECharts canvas（light） | PASS |

专项断言两主题均 True：输入框值为 `000001`、`data-theme` 正确、
`资金` / `成长` 明细为「缺失」而非数值、`技术` 维有值、`仅 4/6 维有效` 降权条可见、
`暂无权威数据日` 可见（无兜底日期）、口径 `note` 原文可见、
**真实 canvas 尺寸 `1126×300`**（非 mock 占位）、截图 >1KB。

### 人工逐张看图（不只看脚本 PASS）

- **full（600519，暗 / 亮）**：标题、代码输入、数据日「权威数据日：2026-11-07」、
  4 张 KPI（综合分 60.40 / 有效维度 6/6 / 最新数据日 / 股票代码）、六边形雷达图、六维明细齐全；
  暗色深底浅字、亮色白卡浅灰底，均无暗色残留、无白底白字、扁平细边框可见。
- **partial（000001，暗 / 亮）**：数据日如实用状态色显示「暂无权威数据日」，
  降权条「仅 4/6 维有效，缺失维未取到数据」，综合分 43.90（仅 4 维平均）、最新数据日 `—`；
  **雷达图呈「缺角」不规则多边形，资金 / 成长方向没有塌陷到圆心的 0 分点**
  —— 这是 `null` 不补 0 在真实 ECharts 下的直接视觉证据。
- 截图为 `1440×900` 视口、`captureBeyondViewport=false`，六维明细下半与「口径说明」卡片裁在视口外；
  DOM 采样已验证其内容存在（含 `note` 原文与两个「缺失」明细），属**截图边界**，不是页面缺陷。
- 顶部「演示数据（Mock，非真实行情，仅用于前端联调）」是 MSW dev 的诚实标注，保留。

### 本次增量未覆盖（如实标注）

- 仍**未走 5050 真后端**：six-dim 端点已由后端单测 21 passed 覆盖，但浏览器侧只打 MSW dev fixtures；
  真后端响应（尤其 `raw.state` 为非空字符串时）未在浏览器里联调。
- 雷达图「缺失维不补 0」由「真实 canvas 渲染 + DOM 明细为『缺失』 + 人工看图」共同佐证，
  **未直接读取 ECharts 实例的 `option.series[0].data[0].value` 数组**，不作超出证据的断言。
- 键盘遍历、读屏、窄屏、Safari / Firefox 仍未测。


## 增量目检（W4-B 个股域 + 深链，2026-11-07 第三次实跑）

`ROUTES` 扩到 **10 条**（新增 `/stock/research`、`/stock/fundamentals`），新增 `DEEPLINK_CASES` **5 条**专项用例与 `capture_deeplink_case()`；专项走 `Page.navigate` 后轮询 16s 读**最终** `location.search`，逐条断言目标路径、必须 / 禁止出现的 search 字面量、主题令牌与真实截图。单页 `--routes` 冒烟不跑专项，避免误测。

### 结果

**32/32 通过、退出码 0、全部红线 PASS**：10 常规路由 × 2 主题 = 20，sixdim partial × 2 = 2，5 深链专项 × 2 = 10。

| 红线 | 结果 |
|---|---|
| 两主题表面色必须不同（`--color-sf-bg`） | PASS（dark `#0f0f23` / light `#f0f3f9`） |
| A 股 4 个价格变量两主题恒等 | PASS（4/4 相等） |
| W4-A 缺维不补 0 + 真实 ECharts canvas（dark / light） | PASS（canvas `1126×300`） |
| 防伪码 `pick_stock=000001` 透传且 URL 不含 `600519`（dark / light） | PASS |
| 深链直达 `view=deep&code=600519`（dark / light） | PASS |
| 旧链接中文 `hub_gyj_view` 映射 deep + `code=600519`（dark / light） | PASS |
| 只传 `pick_stock` 落 quick + `code=600519`（dark / light） | PASS |
| 非法 code 不进入最终 search（dark / light） | PASS |

### 过程中发现并修复的真缺陷（不掩盖）

第一次 W4-B 全量目检为 **26/30、exit 3**：`legacy_zh_deep` 与 `legacy_pick_only` 暗 / 亮各 FAIL，实际 URL 为 `?view=deep` / `?view=quick`，合法 `code` 丢失；`deeplink_deep` 与 `legacy_bad_code` 反而 PASS。
`view` 全对、`code` 全丢 → 排除纯函数与目标 `validateSearch`；真读 `@tanstack/router-core@1.170.46` 后定位为默认 `parseSearchWith(JSON.parse)` 把纯数字代码解析成 number，被 `typeof === 'string'` 拒收。修复为全站 `URLSearchParams` 字符串序列化（见 `IA-MIGRATION.md` W4-B 豁免 §5），并补 8 例运行时集成测试。修复后重跑即 **32/32**。
**防伪用例的局限（如实标注）**：`000001` 因前导零绕过 `JSON.parse`，本身**并不能抓到该缺陷**；真正抓到的是 `600519` 那两条。故防伪用例只用于堵「硬编码默认代码蒙混」，不能替代纯数字 code 回归。

### 人工逐张看图（不只看脚本 PASS）

- **`/stock/research`（暗 / 亮）**：标题「个股研究」、数据源 `stock-kline`、代码 `600519`、「⚡ 快速选取」选中、权威数据日 `2026-11-06`、OHLC 表 3 行（`date/open/high/low/close/volume`）、note 原文「逐字段独立取数、独立降级；缺失为 null 且不补 0」；暗色深底浅字、亮色白卡浅灰底，均无暗色残留、无白底白字、扁平细边框无阴影。
- **`/stock/fundamentals`（暗 / 亮）**：6 张 KPI（贵州茅台 / 白酒 / 1523.50 / PE 28.10 / 总市值 19138.20 / `priceDomain market`）+ 9 项业绩指标 +「多期财报（三表合并）」2 行；数据日、行情快照日、K 线数据日**分行**展示，无「今日」措辞；营收 / 净利标签为「较上一报告期 %」，未写成「同比」；两条出边链接可见；无补 0 假数值。
- **`legacy_zh_deep`（暗）**：代码 `600519` 保留，主体显示「深度分析子视图待 W4-C 迁移，当前仅完成深链预选」+「已预选 code：600519」，**不造假数据、不画空图**。
- **截图像素级重复是真实状态相同，不是复制充数**：`legacy_pick_only` 与 `research`、`legacy_zh_deep` 与 `deeplink_deep` 分别 md5 相同（同一最终状态同一渲染）；`code=000001` 的 `legacy_pick_custom` md5 独立，反证截图随状态变化。32 张截图 md5 分布已真扫核对。
- 顶部「演示数据（Mock，非真实行情，仅用于前端联调）」是 MSW dev 的诚实标注，保留。
- `artifacts/shots/frontend-v2/_chrome_profile/` 为 **16:55 的历史遗留**（本轮 report 23:30），脚本现用 `tempfile.gettempdir()`，本轮未往仓库写浏览器缓存；该目录 gitignored。

### 本次增量未覆盖（如实标注）

- 仍**未走 5050 真后端**：3 个新端点由 `backend/tests/test_read_routes.py` 39 例 + OpenAPI / API 契约守卫覆盖，浏览器侧只打 MSW dev fixtures；`CORS_ORIGINS` 默认不含 5173，真后端浏览器联调需走 Vite `/api` proxy 另开一轮。
- 24 deep 完整内容、21 多股对比、ECharts K 线图属 W4-C，本波**未实现**，占位文案已如实标注。
- 截图为 1440×900 单视口、`captureBeyondViewport=false`，口径说明卡片等下半内容裁在视口外；DOM 采样已验证存在，属**截图边界**非页面缺陷。
- 键盘遍历、读屏、窄屏、Safari / Firefox 仍未测。

## 增量目检（W4-C 个股对比 / 深度 / 真后端联调，2026-11-07）

`ROUTES` 扩到 12 条（新增 `/stock/compare`、`/stock/compare?codes=600519,000001`）+ `DEEPLINK_CASES` +1（`/stock/research?view=deep`）；并**首次走隔离 5051 真后端 + 关 MSW** 联调（非 MSW fixtures）。

### 隔离联调环境（未触碰老板 5050 活服务）
- 5051 独立端口 + 独立 `DATABASE_URL=sqlite:///E:/tmp/ss_probe/w4c_int.db` + 独立 `STOCKSIGNAL_SECRET`；6 个调度器开关全 =0（COND / DATA_REFRESH / ALERT / RECOMMEND / P1_SYNC / RESEARCH_WATCH），日志确认全部「跳过」。
- `vite.config.ts` 2 行 env 覆盖（`VITE_PROXY_TARGET ?? 5050`），`VITE_ENABLE_MOCKS=false` 关 MSW；前端 dev 5173 起、经代理打 5051。

### 结果（17 张 PNG，暗 13 + 亮 4，输出仓库外 `E:/tmp/ss_probe/w4c_shots/`）
- **16/17 通过硬判定**（>1KB、React 挂载、主题令牌齐全）；`light_login` 因注入 JWT 后 `/login` 被守卫重定向到 dashboard、data-theme 仍 dark（截图仍生成，非验证失败）。
- **MockBanner 消失（PASS）**：17 张页均无「演示数据（Mock）」横幅 → MSW 确已关闭、走真后端。
- **message 指纹（关键防伪，PASS）**：admin 真实 JWT 直连 5051，`/compare-one`→`message='compare-one'`、`/research-deep`→`message='research-deep'`，**非 MSW 默认 `'ok'`** → 确证真后端而非 MSW。
- **真实数据 + 诚实 null 降级并存**：`/stock/compare?codes=600519,000001` 中 600519 渲染真实值（current_price 1453、support 1228.10、resistance 1480.60、ma5v 62361.20、vol_now 42848 等），000001 多字段诚实 `—`（null，未补 0）；`/stock/research?view=deep&code=600519` 渲染真实 code 并诚实展示豁免卡「56 键深度分析（旧版 analysis_engine 异步任务）V2 暂未接入，可走 /legacy 查看旧版」，与后端 `deep_analysis_available=false` 完全一致，无造假。

### 红线（同前）
两主题表面色不同、A 股 4 个价格变量两主题恒等 等均 PASS（沿用既有判定脚本）。

### 本次增量未覆盖（如实标注）
- 数据源在本环境取到「部分真实 + 部分 null」：实时联网依赖外网，未做独立「浏览器 Network 抓包确认打 5051」—— 经代理 curl 一致 + 页面渲染值与直连 5051 的 curl 响应逐项吻合，间接但确凿证明命中 5051。
- 窄屏 / 键盘 / 读屏 / Safari / Firefox 仍未测；截图单视口 1440×900、`captureBeyondViewport=false`，下半内容可能裁出视口（DOM 采样已验证存在）。

---

## 全路由增量目检（2026-11-10，Tier 1 + Tier 2 收官后）

**起因**：`tests/test_frontend_v2_route_coverage.py` 报红 —— `scripts/shoot_frontend_v2.py` 的
`ROUTES` 停在 26 条，而 `nav.ts` 的 `AppPath` 已有 39 条，Tier1/Tier2 新增的 14 页
（factor / backtest / panorama / regime / portfolio / fund-flow / trading-account / macro-data /
dragon-tiger / theme / strong / sector-rotation / watch / quote-board）**从未进过真浏览器**，
脚本注释还写着「覆盖全部 25 条」。`ROUTES` 补齐到 **40 条**（39 AppPath + `/stock/compare?codes=...` 变体），
守卫里另加「dev 代理不得劫持 SPA 路由」硬断言。

### 第一次实跑：92/94、exit 3（不掩盖）

dark/light × 40 路由 + sixdim partial × 2 + 深链专项 × 12 共 **94 条记录**，
92 通过、2 失败：`/webapps` 暗/亮两主题都「页面未在 25s 内挂载 React 根节点」。

**根因（实测，非推测）**：直连 Vite 5180 发 `GET /webapps` → **502**；`GET /` → 200 SPA HTML。
`vite.config.ts` 的前缀代理 `'/webapps'` 把**裸 SPA 路由的整页导航**也转发到 5050，
后端未启动时直接 502，页面永远挂不上根节点。后端 `app.py` 只有 `/webapps/<path:filename>`
（带子路径）静态托管，没有 SPA catch-all —— 这是 dev 代理配置缺陷，不是 React 组件 bug。

**修复**：代理 key 收窄为正则 `'^/webapps/.+'`。修后实测：`/webapps`、`/webapps/` → 200 SPA HTML；
`/webapps/foo/bar.html` → 502（仍代理到 5050，静态资源链路未被破坏）。`/webapps` 页双主题重跑 2/2 通过。

### 顺带修掉的第二个真缺陷（诚实判定）

定点复现 `--routes webapps --themes dark,light` 时页面已 2/2 通过，脚本却仍 exit 3：
`cross_theme_checks()` 缺首页 `/` 采样时把「没测」判成 **FAIL**，而脚本 docstring 明确承诺
「没测如实标注，不伪装成通过」。改为返回 `evaluated=false / pass=true / NOT_EVALUATED`，并让
`summary.cross_theme_evaluated` 由实际评估状态决定（不再仅看主题数量）。修后定点复现 exit 0，
报告如实写 `cross_theme_evaluated=false`。

### 第二次实跑（修复后）：94/94、exit 0

| 项 | 结果 |
|---|---|
| 记录总数 | **94**（暗 47 / 亮 47） |
| 常规页 | 40 路由 × 2 = 80 |
| 专项 | sixdim partial × 2 + 深链 6 例 × 2 = 14 |
| 失败 | **0**；`all_checks_pass=true`、`cross_theme_evaluated=true` |
| 红线 | **16/16 PASS**（两主题表面色不同 / A 股 4 价格变量恒等 / sixdim 缺维不补 0 + 真实 canvas / 6 条深链规则 × 2） |
| 截图 | 94 张 PNG，最小 45,905 B，共 7.5 MB；`/webapps` 暗 58,792 B / 亮 58,774 B |

本轮产物在仓库外 `E:/tmp/ss_v2e2e_shots_final/`（worktree 隔离，不污染仓库；报告与 PNG **未提交**），
两次实跑日志在 `E:/tmp/ss_v2e2e_shots/{run,final}.log`。

### 本次仍未覆盖（如实标注）

- 数据全部来自 **MSW dev fixtures**，未走 5050 真后端；静态资源 `/webapps/<dir>/<entry>` 在 5050 未启动时仍 502（设计如此，非回归）。
- headless Chrome 单视口 1440×900、`captureBeyondViewport=false`；未测窄屏、hover、键盘遍历、读屏、打印、Safari/Firefox。
- 这是**自动截图 + 计算样式采样 + 专项 DOM 断言**，不是人工审美结论，也不是覆盖表单 / 交互链路的真人交互 E2E。
- 跨主题红线只在首页 `/` 采样比对；其余页逐页只校验主题 / 渲染 / 截图 / 令牌。

---

## 真后端浏览器联调（2026-11-10，隔离 5051 + 关 MSW）

**目标**：补上 MSW 目检证明不了的一环 —— 前端在真实浏览器里**真的连得上 Flask**、拿的是真 JWT、数据不是 fixtures。

### 探针（`scripts/probe_frontend_v2_realbackend.py`）

| 隔离项 | 做法 |
|---|---|
| 端口 | 后端 5051 / 前端 5181 / CDP 9223，启动前逐个检查空闲；**不碰老板 5050 / 5173** |
| 数据 | 独立 `DATABASE_URL=sqlite:///<temp>/ss_probe/realbackend_<ts>.db`（新库，种子账号由 `backend.run` 幂等建） |
| 密钥 | 独立 `STOCKSIGNAL_SECRET=secrets.token_hex(24)`，明文不写报告 |
| 调度器 | 6 个开关全 `=0`（COND / DATA_REFRESH / ALERT / RECOMMEND / P1_SYNC / RESEARCH_WATCH） |
| 登录 | `POST /api/auth/login` 拿**真实 JWT** 注入 `ss_token`；报告只记 `sha256[:12]` 指纹 |
| MSW | `VITE_ENABLE_MOCKS=false`，`VITE_PROXY_TARGET=http://127.0.0.1:5051` |
| 防伪 | 浏览器内 `fetch('/api/v2/read/webapps')` 的 `message` 必须等于直连 5051 的值且不等于 MSW 默认 `'ok'`；`演示数据（Mock）` 横幅必须消失 |
| 兜底 | 每页后打 `/api/health` 复核后端存活，崩了如实定位到具体路由并中止 |

### 结果（7/7，exit 0）

`/webapps` / `/guide` / `/settings` × dark/light = 6 页，加 1 条静态资源证据，共 **7 条记录全通过**：
浏览器内指纹 `status=200, message='webapps/'`（与直连一致；MSW 应为 `'ok'`）、`dataKeys=3`；
`data-theme` 暗 `#0f0f23` / 亮 `#f0f3f9`，4 个价格令牌齐全、截图均 >65 KB；
`/webapps/emotion-cycle-clock/index.html` 经 Vite 代理打到 Flask 静态托管返回 200 + 真 HTML；
`backend_lost_after=null`（后端全程存活）。产物 `E:/tmp/ss_realbackend_shots_final/`（仓库外，未提交）。

### 过程中抓到的真缺陷（不掩盖，本轮未修）

两次失败实跑留下确凿证据：

1. 首跑直连 `/api/v2/read/quote-board` → `RemoteDisconnected`，`backend.log` 出现
   `[FATAL:partition_address_space.cc(243)] Check failed: !IsConfigurablePoolInitialized().`
   + `py_mini_racer\mini_racer.dll` 栈 —— **V8 native 崩溃直接杀死整个 Flask 进程**。
2. 换本地指纹端点后，Dashboard `/` 仍顺带请求 `/api/v2/read/index-quotes`；日志显示
   `p1-signals / daily-snapshot / webapps / index-quotes` 并发返回后即刻同一 FATAL，
   Vite 随后全线 `ECONNREFUSED 127.0.0.1:5051`。

**根因**：`read_routes._w4x_index_daily` 在 Flask 进程内直调 `akshare.stock_zh_index_daily`，
而 `index_quotes()` 用 `fetch_many`（默认并发 6）、`quote_board()` 显式 `max_workers=5`；
新浪日线解码会实例化 V8，**多线程并发共享同一进程内 V8 会崩溃** —— 项目
`modules/shepherd_reconstruct.py` 早已写明，解法是「多进程让每个 worker 各自持有独立 V8」。

**影响面**：这不是联调环境特有 —— 任何真实浏览器打开 V2 首页都可能打挂 5050 后端；
上轮 94/94 全绿是因为 MSW 接管了 `/api`，后端单测又 monkeypatch 了 `_w4x_index_quote`，两边都看不见它。

**为什么本轮没修**：`fetch_many(timeout=CALL_TIMEOUT_CAP=12)` 是整批边界，把并发改 1 只会让
5 个指数在 12s 内被打空（修了崩溃、废了功能）。正解是**单子进程批量取数**（spawn + Queue +
25s 超时 + `exitcode` 检查，崩了诚实降级为 null），属独立的产品级改造，需要专属后端回归轮次。
已列为下一轮首要真缺陷。

### 本轮未覆盖（如实标注）

- 实时源端点（`quote-board` / `index-quotes` / `index-kline`）与 Dashboard 首页**未联调**，原因见上；
  探针把它们写进 `EXCLUDED_ENDPOINTS`，报告 `known_limitations` 逐条列出，绝不假装已验证。
- 隔离新库的数据仍是离线确定性样例 / 诚实 null 降级，**不等于真实行情**。
- 仍是 headless 自动截图 + 计算样式采样 + DOM 断言；未做真人交互 E2E、键盘 / 读屏 / 窄屏 / 多浏览器。


---

## V8 子进程隔离修复 + 全量真后端联调（2026-11-10，承接上节未修缺陷）

> 上节把「V8 native 崩溃」列为**未修**并列为下一轮首要；本节是它的收口，上节
> 「本轮未覆盖」清单里的「实时源端点 / Dashboard 未联调」一项已由本节覆盖。
> 在隔离工作树 `task/v8-index-isolation`（HEAD `5b38ead`）执行，未触碰 43 实盘交易页。

### 修复方案（不改技术栈、不引入依赖）

| 决策 | 做法与理由 |
|---|---|
| 不用 `ProcessPoolExecutor` | 项目 `tests/test_refresh_main_guard.py` 已明确：Windows 以 spawn 启动子进程会重导入 `__main__`，触发进程池的入口必须自带 `if __name__ == "__main__"`；Flask 入口不满足，且有 pickle 边界风险 |
| 改独立解释器 | 新增 `backend/api/_index_daily_worker.py`，父进程 `subprocess.run([sys.executable, worker, symbols])`；零 pickle、零 `__main__` 重导入，native 崩溃被进程边界物理隔离 |
| NDJSON 逐只 flush | worker 每完成一只指数输出一行 `{"symbol":..., "rows":[...]}`；即使第 N 只触发 FATAL，前 N-1 只结果仍可被父进程诚实使用，不必整批作废 |
| 单飞 + 短 TTL | `_w4x_index_daily` 用 `threading.Lock` + 60s 缓存：`fetch_many` 的 5 个并发线程只触发**一次**子进程，其余等锁后命中，避免起 5 个解释器把 12s 整批预算打空。简单改 `max_workers=1` 串行化不是正解 |
| 超时对齐 | `_INDEX_WORKER_TIMEOUT = CALL_TIMEOUT_CAP - 2 = 10s`，严格早于 `fetch_many` 整批 12s；`rc!=0` / `TimeoutExpired` / stdout 坏行一律只让对应指数降级为 `None`，绝不补 0 |
| 契约不变 | `_w4x_index_quote(symbol, name)` 签名与输出不变；三个只读端点结构不变，既有 monkeypatch 测试桩（54 例）不打红 |

### 顺带修的诚实性缺陷

子进程整体失败 → 5 张指数卡全是「暂无数据」，但 `quote-board` 的 `unavailable` 仍是 `[]`，
等于**静默故障**。现在 `index_available == 0` 时追加 `index_quotes_unavailable`；
前端 `QuoteBoard.tsx` 已有该列表的渲染（第 150–152 行），不改 UI 即闭环。
同时修正 `index_quotes()` 失真的 docstring（原文写「全失败返回 items=[]」，实际是 5 项保留、字段全 null）。

### 实跑证据（14/14，exit 0）

产物 `E:/tmp/ss_realbackend_shots_v8fix/`（仓库外，未提交）。

| 项 | 结果 |
|---|---|
| 页面 | `/`、`/quote-board`、`/webapps`、`/guide`、`/settings` × dark/light = **10/10**；暗 `#0f0f23` / 亮 `#f0f3f9`，浏览器内指纹 `message='webapps/'` 与直连一致，MockBanner 消失 |
| 实时源端点直连 | `index-quotes` / `index-kline?code=sh000001` / `quote-board` **3/3**：200 + ok 信封 + 每打完一个 `/api/health` 仍 200 |
| 静态资源 | `/webapps/emotion-cycle-clock/index.html` 经 Vite 代理 200 + 真 HTML |
| 后端存活 | `backend_lost_after=null`；`backend.log` 中 `FATAL=0` / `partition_address_space=0` / `py_mini_racer=0`；15 次 health 全 200 |
| 诚实降级 | `available=0`、`rows=0, date=None`、`unavailable=['index_quotes_unavailable']`，不补 0、不用 `now()` 冒充数据日 |
| 截图 | 10 张 PNG，54,819 ~ 121,808 B |

### 回归

| 套件 | 结果 |
|---|---|
| `backend/tests/test_read_routes.py` | **55/55**（原 54 + 新增 `test_index_daily_v8_isolation`） |
| `python -m backend.tests.test_security` | **12/12** |
| 前端基础设施 + 公开数字 + diagnostics 守卫 | **78/78**（含新增防回潮 AST 断言） |
| 公开数字 | Python 文件 910→911、测试函数 4611→4612；`gen_portfolio_page.py --fast` + 8 份物料同步 |

新增守卫 `test_index_daily_v8_isolation` 真实抓回潮：AST 断言 `_w4x_index_daily` /
`_w4x_index_daily_batch` 函数体内不得出现 `import akshare` 或 `stock_zh_index_daily(`；
模拟 `rc=-1073741819`（Windows access violation）与 `TimeoutExpired`，验证父进程只做
诚实降级、不抛异常穿透；另锁 worker 的 NDJSON 中文列 / `YYYY-MM-DD` 日期口径。

### 诚实边界（不吹成「实测崩溃被隔离」）

⚠️ **本轮沙箱在 akshare 网络层就取数失败，未复现 native 崩溃**：worker 独立执行
1.44s、`rc=0`、逐只输出 `rows=[]`（网络请求在 V8 解码之前就失败）。所以本轮证明的是
「结构性隔离已就位 + 端点 200 + 后端存活 + 诚实降级」，**不是**「V8 真崩时父进程存活」的实测。
后者由进程边界这一物理事实 + 单测模拟 `rc!=0` / 超时路径共同保证；报告
`known_limitations.v8_crash_reproduced_this_run=false` 如实标注。
若要真复现，需在能连到新浪日线且能触发 V8 解码的环境下重跑探针。

其余未覆盖项不变：真人交互 E2E、多视口 / 多浏览器、真行情数据联调、v1 下线时机评估。

### 顺带收口的 2 个既有后端守卫红灯

全量 `backend/tests/` 首跑暴露 2 个红灯，AST 对比 `HEAD 5b38ead` 证实**改动前就存在**
（原 2752 / 2776 行；本轮插入约 94 行后行号前移），与本轮 V8 改动无关：

1. `theme` 端点 `except Exception: pass` 静默吞异常 → 改为
   `logging.getLogger(__name__).warning(...)` 留痕（项目既有风格）。
2. `theme_transmission` 用 `_fa_int(request.args.get("limit"), 60, 1, 200)` 裸解析分页
   → 改走 `parse_limit_param("limit", default=60, hi=200)`（语义等价，lo=1 / hi=200 不变）。

收口后 `backend/tests/` 全量（排除独立脚本 `test_security.py`）+ 3 个守卫文件 **389/389 全绿**。
不修的话全量回归会一直留在红状态，后续任何改动都无法归因。这两处不计入 V8 修复本身。


---

## B5 第二轮浏览器级回归（2026-12-06，第三次实跑）

### 范围与方法

- 命令：`python scripts/shoot_frontend_v2.py --start-app --zen`
- 环境：脚本自起 Vite（`127.0.0.1:5180`）+ 本机 headless Chrome（CDP 9222），数据来自 MSW dev fixtures，不经 5050 真后端。
- 覆盖：`ROUTES` 全量 61 条路由 × dark/light 2 主题，加 6 条深链专项、六维缺维专项、Zen 模式专项，共 **134 条记录**。
- 本轮重点复跑刚迁移/补全的页面：`/backtest`（GMMA + 每日选股批量回测）、`/market-sentiment`（180 天原始面板 + 上证参考线）、`/events`（信号×广度 + 公告速览）、`/stock/research`（深度分析主体 + 相关视频）。

### 结果

| 指标 | 结果 |
|---|---|
| 页面记录 | **134/134 成功，0 失败** |
| 主题分布 | dark 67 / light 67 |
| 两主题表面色 | PASS（dark `#0f0f23` / light `#f0f3f9`） |
| A 股 4 个价格变量两主题恒等 | PASS（`ss-up`/`ss-down`/`doc-up`/`doc-down`） |
| 六维缺维不补 0（真实 ECharts canvas） | PASS（dark / light 各一次） |
| 6 条深链专项 | PASS（dark / light 各 6 条） |
| Zen 模式侧栏/顶栏真实收起 + 浮动开关 | PASS（dark / light 各一次） |
| 退出码 | **0** |

产物：`artifacts/shots/frontend-v2/<dark|light>/*.png` + `report.json`（本地产物，未提交；`report.json.summary = {total:134, ok:134, failed:0, all_checks_pass:true}`）。

### 诚实边界

- 仍是 headless Chrome 单视口 1440×900；未测窄屏图标栏、hover、键盘遍历、读屏、打印、Safari/Firefox。
- 数据为 MSW fixtures，不是真实行情；本报告证明的是「页面渲染 / 主题 / 诚实降级 / 交互态」在浏览器里可用，不是数据正确性。
- 截图只做自动断言（计算样式、非空根节点、截图像素）；未逐张人工目视 134 张，若需人工细看可从 `artifacts/` 取图。
- 报告是一次真实回归记录，不是持续守护；前端改动后仍需重跑。

---

## 第四次实跑 · 新迁移 6 页双主题冒烟（2026-12-06）

- **命令**：`python scripts/shoot_frontend_v2.py --start-app --routes market_strength,etf_screener,rules,quantagent,voice_events,market_cube`
- **结果**：12/12 成功（6 路由 × dark/light），失败 0，退出码 0。
- **路由**：`/market-strength`、`/etf-screener`、`/rules`、`/quantagent`、`/voice-events`、`/market-cube`。
- **两主题采样**：dark 背景 `#0f0f23`、light 背景 `#f0f3f9`，6 页均正确切换；因仅跑路由子集，脚本的跨主题红线断言记为 NOT_EVALUATED（非失败）。
- **逐张目视**：无白屏、无卡片/表格溢出、无图表空白。
  - 市场强弱：信号灯/历史分位/归一化多线/明细表正常，缺失值断线。
  - ETF 筛选：筛选控件、涨跌红绿、Top15 柱图正常；涨跌幅缺失行按 v1 口径不进入结果。
  - 分析规则库：预览、规则列表、启停/删除/新增表单正常。
  - QuantAgent：表单与发起按钮正常，无任务时不伪造进度/报告。
  - 语音事件：文件上传控件、历史卡、清空按钮正常；演示数据为 MSW 夹具。
  - 市场魔方：四 tab 与涨跌汇总正常，unavailable 卡显「暂无数据」。
- **边界**：MSW 演示数据、单视口（1024×640）、非真人可用性/读屏测试；本报告只证明真实浏览器渲染与主题切换，不代表真实行情正确性。

---

## 第五次实跑 · 全路由双主题 + Zen 回归（2026-12-06）

- **命令**：`python scripts/shoot_frontend_v2.py --start-app --zen`
- **结果**：**146/146 成功**（67 路由 × dark/light + 6 条深链 + Zen 专项），失败 0，退出码 0。
- **覆盖**：含本批新迁移的 `/market-strength`、`/etf-screener`、`/rules`、`/quantagent`、`/voice-events`、`/market-cube`。
- **自动红线全部 PASS**：
  - 两主题表面色不同：dark `#0f0f23` / light `#f0f3f9`；
  - A 股 4 个价格变量两主题恒等（`ss-up/ss-down/doc-up/doc-down`）；
  - 六维缺维不补 0 + 真实 ECharts canvas；
  - 6 条深链（`view=deep` / 中文旧链接 / `pick_stock` / 非法 code）重定向与预选正确；
  - Zen 模式侧栏/顶栏真实收起、浮动开关可退出（两主题）。
- **目视结论**：无白屏、无布局溢出、无图表空白；新页与旧页共用导航/主题体系无回归。
- **边界**：MSW 演示数据、单视口（1024×640）、非真人可用性/读屏测试；截图产物在 `artifacts/` 本地，不提交仓库。

---

## 第六次实跑 · 32/99 双主题冒烟（2026-12-06）

- **命令**：`python scripts/shoot_frontend_v2.py --start-app --routes smart_screener,decision_qa`
- **结果**：**4/4 成功**（2 路由 × dark/light），失败 0，退出码 0。
- **两主题采样**：dark `#0f0f23` / light `#f0f3f9`；子集模式跨主题红线断言记 NOT_EVALUATED（非失败）。
- **逐张目视**：智能选股（股票池/12 策略勾选/组合参数/开始选股）与决策问答（提问框/6 快捷问题/说明）均无白屏、无溢出。
- **边界**：MSW 演示数据、单视口（1024×640）、非真人可用性测试。

---

## 第七次实跑 · 43/44 双主题冒烟（2026-12-06）

- **命令**：`python scripts/shoot_frontend_v2.py --start-app --themes dark,light --routes real_trading,cond_orders`
- **结果**：**4/4 成功**（2 路由 × dark/light），失败 0，退出码 0；报告 `E:/tmp/ss_shot_real_trade/report.json`。
- **两主题采样**：dark `#0f0f23` / light `#f0f3f9`；子集模式跨主题红线断言记 NOT_EVALUATED（非失败）。
- **逐张目视**：
  - `/real-trading`（实盘交易）：资金安全提示、账户 KPI（模拟账本/可用资金/总资产/亏损停手线）、账户配置、手动下单、当前持仓与订单流水均正常渲染；默认「模拟账本」且「开启实盘模式」在 sim 通道下禁用。
  - `/cond-orders`（智能条件单）：实盘警告、条件单创建表单、列表、立即扫描/启停/删除均正常；页面明示「当前为模拟账本，仅虚拟撮合」。
- **边界**：MSW 演示数据、单视口（1024×640）、非真人可用性测试；未接入真实券商做端到端下单验证（真实通道需本机 QMT/同花顺环境，且默认关闭）。

---

## 第八次实跑 · 个股研究均线自定义叠加冒烟（2026-12-06）

- **命令**：`python scripts/shoot_frontend_v2.py --start-app --themes dark,light --routes research`
- **结果**：**2/2 成功**（dark/light），失败 0，退出码 0；报告 `E:/tmp/ss_shot_ma_overlay/report.json`。
- **目视结论**：K 线控件区出现「均线」预设按钮（5/10/20/30/60/90/120/200/250，默认 5/10/20 高亮）、自定义输入框与「添加」按钮；图例同步显示 K线/MA5/MA10/MA20/成交量/DIF/DEA/MACD，无布局溢出。
- **边界**：MSW 演示数据（3 根 K 线）、单视口、非真人可用性测试；均线周期与自定义解析的边界值由 `MaWindowControls.test.tsx` / `KLineChart.test.tsx` 覆盖。

---

## 第九次实跑 · 个股研究事件标注冒烟（2026-12-06）

- **命令**：`python scripts/shoot_frontend_v2.py --start-app --themes dark,light --routes research`
- **结果**：**2/2 成功**（dark/light），失败 0，退出码 0；报告 `E:/tmp/ss_shot_event_marks/report.json`。
- **目视结论**：K 线控件区出现「标注事件（利好↑ / 利空↓）」复选框，默认勾选；MSW 事件夹具为空时旁边如实显示「暂无可用事件」，未编造事件标注；均线控件与图表布局无回归。
- **边界**：MSW 演示数据、单视口、非真人可用性测试；利好/利空箭头、非交易日回落与 markPoint 结构由 `KLineChart.test.tsx` / `ResearchView.test.tsx` 覆盖。

---

## 第十次实跑 · 全路由双主题 + DeepView 深链（2026-12-06）

- **命令**：`python scripts/shoot_frontend_v2.py --start-app --out E:/tmp/ss_shot_full_deep`
- **结果**：**152/152 成功**，失败 0，退出码 0；`summary` = `{"total":152,"ok":152,"failed":0,"all_checks_pass":true,"cross_theme_evaluated":true}`。
- **重点覆盖**：`/stock/research?view=deep&code=600519` 深链（W4-C 真实深度内容）双主题 PASS；同步技术快照 + 异步深度分析 CTA 正常渲染；全站两主题表面色不同、A 股 4 个价格变量两主题恒等。
- **边界**：MSW 演示数据、单视口、非真人可用性测试；异步任务提交/轮询/失败态由 `DeepView.test.tsx` 与 `backend/tests/test_analysis_task_payload.py` 覆盖（截图不触发真实任务）。


---

## 第十一次实跑 · 移动端 390px 全路由巡检（2026-12-09）

- **方式**：Playwright（Chromium headless）视口 **390×844**、deviceScaleFactor=2、真登录；为避免 refresh 限流干扰，使用独立后端 5051（独立 SQLite、`STOCKSIGNAL_RATE_LIMIT_ENABLED=0`）+ 独立 dev 5182，结束后全部释放。
- **结果**：**69/69 路由通过**——`documentElement.scrollWidth == innerWidth`（零横向溢出）、零未捕获 JS 错误、无页面被踢回 /login；关键 8 页（dashboard/decision/watch/market-strength/earnings-calendar/portfolio/xingchen/login）截图抽检。
- **发现并修复**：① 顶栏在 390px 三枚主题按钮与副标题挤成多行 → 副标题 `<md` 隐藏、主题改窄屏单按钮循环（桌面仍三态 radiogroup）；② 星辰 AI 两栏未堆叠，`w-64` 左栏把聊天区压到几十像素、右侧被裁切 → 窄屏 `flex-col`（列表限高 38vh 可滚动），桌面维持两栏；③ Composer 的「快速/深度研究」被样式选择器挤压成竖排 → 窄屏纵向排；④ 会话操作行（MD/JSON/🗑）仅 hover 显示，触屏不可发现 → 窄屏常显，触控目标提到 ≥28px。
- **边界**：headless 单视口（未覆盖 320/414/平板）、非真人触控手势测试、真实网络抖动与字体/系统渲染差异不在覆盖内；数值型断言只证明「无横向溢出 / 无 JS 异常」，不等于审美验收。

---

## 第十二次实跑 · 320px 小屏 + 平板 768/1024 全路由巡检（2026-12-09）

- **方式**：Playwright（Chromium headless）三视口 **320×568 / 768×1024 / 1024×768**、deviceScaleFactor=2、`has_touch`、真登录；同一套独立后端 5051（独立 SQLite、限流关）+ dev 5182，结束后释放。
- **结果**：**三视口各 69/69 通过**——`documentElement.scrollWidth == innerWidth`（零横向溢出）、零未捕获 JS 错误、无页面被踢回 /login。
- **越界元素归因**（额外探测越过视口右边界的元素及其祖先）：w768/w1024 为 0；w320 的 78 个越界节点中，**表格类全部位于 `overflow-x:auto` 容器内**（breadth-divergence/thesis/ops/market-sentiment/predictions/events/fund-flow），属宽表横向滚动设计，可滚动可达；其余是真缺陷，已修：
  - ① **今日决策面板 / 决策回放**：`grid-cols-2 md:grid-cols-4` 在 320 每卡内容宽仅 ~90px、768 四列仅 ~110px，「中位涨跌幅」「连板高度 / 总数」逐字换行 → 改 `grid-cols-1 sm:grid-cols-2 lg:grid-cols-4`（手机单列、平板 2×2、宽屏四列）。
  - ② **768 顶栏拥挤**：三态主题按钮把「深色/浅色/跟随系统/退出登录」挤成竖排，副标题折两行 → 主题切换断点 `md→lg`（平板竖屏用单按钮循环）、副标题与退出登录 `lg:inline` + `whitespace-nowrap`。
  - ③ **320 页面级横向滚动**：9 处股票搜索框固定 `w-72`（288px）超过 320 内容宽（forum/compare/fundamentals/research/backtest/financial-hunter/factor/six-dim/pattern-scan）→ `w-full sm:w-72`；决策问答输入框 `min-w-72` → `min-w-0`。
- **复验**：上述 7 个代表用例（320 决策/股吧/对比/决策问答、768 决策/仪表盘、1024 决策）越界元素均降为 **0**，截图逐张目视无挤压。
- **边界**：`full_page` 截图对 `main` 内部滚动容器只截到首屏（空白下半屏是截图方式伪影，非空内容）；未覆盖 414/横屏手机；未做真人触控与读屏测试；表格横向滚动属刻意设计，未纳入缺陷。

---

## 第十三次实跑 · 414px 大屏手机 + 横屏手机巡检（2026-12-09）

- **方式**：Playwright（Chromium headless）三视口 **414×896 / 896×414 / 844×390**、deviceScaleFactor=2、`has_touch`、真登录；复用同一套独立后端 5051 + dev 5182，结束后释放。
- **结果**：**三视口各 69/69 通过**——`documentElement.scrollWidth == innerWidth`、零未捕获 JS 错误、无页面被踢回 /login。
- **越界元素**：横屏 896/844 为 0；414 仅 5 个路由有越界节点——login 的装饰层 1 个，其余 4 个（breadth-divergence / ops / fund-flow / thesis）均为 `overflow-x:auto` 宽表横向滚动，可滚动可达，非缺陷。
- **发现并修复（星辰 AI）**：
  - ① **414×896「发送」被「专注」浮动开关压住**：Composer 贴底且 FAB 固定右下 → 窄屏 / 平板给 Composer 容器加 `pb-14`（≥1024 恢复 `pb-3`，桌面实测不重叠）；390/414 竖屏复验 `send.bottom=811/759 < fab.top=850/798`，无重叠。
  - ② **横屏手机（844×390 / 896×414）输入区在首屏外**：视口高仅 390，聊天列 + 240px 最小消息区把 Composer 顶出视口 → 保留整页滚动（`main` 可滚动到底），滚到底后发送按钮完整可见且与 FAB 留 23px 间距；不做压缩消息区（压到十几像素反而不可用）。
  - ③ **平板 / 横屏两栏下「快速 / 深度研究」被压成竖排单字**：md 两栏时聊天列仅 240~370px → Composer 控件横排断点 `md→lg`（≥1024 才横排），768/844 复验按钮恢复单行可读。
- **复验**：xingchen 在 414×896 / 844×390 / 896×414 / 768×1024 均 `docSW==vw`、越界 0、零 JS 错误；截图逐张目视。
- **最新代码复扫（2026-12-09，d1895385 + 3cc3f455 之后）**：414×896 / 896×414 / 844×390 三视口全量重跑，仍**各 69/69、0 横向溢出、0 未捕获 JS**；越界分布不变（414 仅 login 装饰层 + 4 个宽表滚动容器，横屏 2 个视口均 0）。xingchen 滚到底 `send.bottom=321 < fab.top=344`（844×390）、`345 < 368`（896×414），输入区无遮挡；横屏仍需滚动约一屏（`main` 342/366 可视 vs 614 内容），结论与上方一致。
- **结论 · 已知限制（接受，暂不修）**：**横屏手机（视口高 <560px）的星辰 AI 输入区需向下滚动约一屏才可达**。实测 844×390：`main` 可视高 342px、内容高 617px（需滚 275px），滚到底后 Composer 完整可见、发送按钮距「专注」FAB 23px；896×414 同理（滚 214px）。原因：顶部工具栏 + 40px 聊天头 + 240px 最小消息区 + ~200px Composer 超过 390~414px 视口高。取舍：保留整页滚动，不把消息区压到十几像素（那样聊天气泡不可读），也不在横屏隐藏会话侧栏/样式选择器（属功能删减，需老板拍板）。若后续要求「横屏免滚动直达输入」，可选方案＝消息区高度改为可折叠、或横屏收起样式选择器，二者都改交互设计，不在本轮视觉修复范围。
- **边界**：900×400 级超宽矮横屏（折叠屏展开 / 小窗）未覆盖；`has_touch` 仅证明布局与可点击性，未做真机手势 / 软键盘弹起 / 读屏测试。

---

## 第十四次实跑 · 移动端触控目标 + iOS 输入字号（320/414，2026-12-09）

- **方式**：Playwright 320×568 / 414×896 全 69 路由，真登录 + 独立后端 5051 + dev 5182（验后释放）。触控目标口径＝可见且启用的 `button` / `[role=button]` / `[role=radio]` / `input` / `select` / `textarea`；checkbox/radio 以所在 `<label>` 的有效命中区计；`sr-only` 触发控件（头像/复盘图片上传）排除。
- **修复前**：**68/69 路由存在 <24×24 目标**（共 186 条记录）：①顶栏「退出登录」48×18.6px（68 路由 ×2 视口 = 136 条）；②checkbox/radio 默认 13~16px（44 条，均在 label 内）；③星辰会话标题「新对话」166×20px（2 条）。
- **修复**：①「退出登录」改 `inline-flex min-h-7 items-center`（命中高 28px，外观不变）；②会话标题按钮加 `py-1`（28px）；③`<768px` 时 `input/textarea/select` 字号统一 16px（iOS Safari 聚焦 <16px 输入框会强制放大页面），checkbox/radio 放大到 18px、承载 label `min-h 28px`；④设计语言守卫新增 2 例（16px 规则 + checkbox/label 规则），**变异验证**：注入 12px / 20px → 2 红，还原 → 19 例全绿。
- **修复后**：320 / 414 各 **69/69**，`ROUTES_WITH_TGT_LT24=0`、`smallTotal=0`、横向溢出 0、零未捕获 JS；有输入控件的页面计算字号统一 **16px**。
- **告警档（不强制）**：24~43px 的目标 320 共 **1003** 个、414 共 **1034** 个（单页 1~33），已达到 WCAG 2.2 AA 的 24×24；低于 Apple HIG 的 44×44 建议，属密集表格/文字按钮的取舍，未逐页放大。
- **边界**：headless 只能验证 CSS 计算字号与元素盒尺寸，未接真机验证 iOS 实际不再缩放；44×44 建议档未处理；原生 file 输入（由 label 触发）未计入目标统计。

---

## 第十五次实跑 · 亮色主题全路由实扫 + 文本对比度 AA（1024/414，2026-12-09）

- **方式**：Playwright（Chromium headless）在 localStorage 置 `ss_theme=light` 后真登录，1024×768 与 414×896 各 69 路由；每页遍历可见文本节点，按最近不透明祖先背景（含 `color-mix` 计算值 `color(srgb …)`）合成后算 WCAG 2.1 对比度；正文阈值 4.5:1、大字（≥24px 或 ≥18.66px 粗体）3:1；跳过渐变背景/渐变文字/禁用控件/`sr-only`/`aria-hidden`。独立后端 5051 + dev 5182，验后释放。
- **修复前**：**1024 有 38 个、414 有 39 个路由存在不达标文本，共 517 条记录**。主因四类：①涨跌语义色当文字（`#ff4d4f` 红 / `#00d486` 绿，亮底仅 1.8~3.3:1，291 条）；②品牌色 `#667eea` 当文字（3.3~3.7:1，含 Markdown `strong` 与 LeadText，200 条）；③主按钮 `bg-sf-accent + text-sf-ink`（2.36:1）与白字铺浅蓝/青绿底（3.4~3.7:1）；④后端/组件固定色（档位色、生命周期色、`dir_color`）直接当文字（2.2~3.8:1）。
- **修复**：①新增 `--color-brand-ink`（亮色 `#4553c0`，5.8:1）与主按钮令牌对 `--color-btn-bg/--color-btn-ink`（暗 `#4f46e5`、亮 `#4657c8`，白字 6.1~6.3:1），替换 Markdown `strong`、LeadText、首页 Hero、主操作按钮、主题选择器选中态；②新增 `DOM_COLOR`（`var(--ss-up-ink)` 等）并把 Backtest/FundFlow/MacroData/MorningReport/Watch/Theme/SectorRotation/DragonTiger/EventPoolView/QuoteBoard/EventFactorBacktest/ConstructionDiagnostics 等 13 个组件的 **DOM 文本色**从 `CHART.*` 暗色画布常量切到 CSS 令牌（ECharts option 仍用 `CHART.*`，由 `remapChartColors` 换亮色 hex）；③色块/档位改为「色点 + 墨字」（TemperatureBacktest、Theme 生命周期与传导方向、PolicyTransmission 方向）；④热力格上限从 0.80 降到 0.55 并统一墨字；⑤情绪温度圆环底色压到 45% + 黑，白字最差也 ≥4.5:1；⑥`DashboardCustom` 的硬编码 hex 改令牌。
- **结果（复扫）**：**1024 / 414 各 69/69，`ROUTES_WITH_CONTRAST_FAIL=0`，横向溢出 0、零未捕获 JS**；同时确认暗色主题未回退（`--ss-up-ink` 在暗色等价原色，`DOM_COLOR` 仅走变量）。
- **边界**：headless 计算对比度不等于真人审美验收（渐变、阴影、图片底仍跳过）；图表 canvas 内文字由 `CHART_LIGHT` 映射，不在本 DOM 扫描范围（已有 `theme-contrast.test.ts` 守卫）；41~43px 的告警档沿用第十四次结论。`full_page` 内部滚动截图伪影同前。

---

## 第十六次实跑 · 暗色主题全路由实扫 + 文本对比度 AA（1024/414，2026-12-09）

- **方式**：同第十五次的文本对比度扫描，localStorage 置 `ss_theme=dark`；1024×768 与 414×896 各 69 路由，真登录 + 独立后端 5051 + dev 5182（验后释放）。
- **修复前**：**1024 / 414 各有 8 个路由不达标，共 18 条记录**（两视口同集）：①白字铺 `bg-sf-accent`（#9aa6e8）2.33:1——预测日志 MD/HTML 切换、龙虎榜/涨停复盘「查询」、题材「生成传导图谱」、强势「仅看上涨」、板块轮动「热力图」共 6 处；②`bg-brand-1` 品牌色当文字 3.81:1——首页能力标签「历史验证」；③白字铺纯红 #ff4d4f 徽章 3.27:1——决策「偏向 偏多」。
- **修复**：①6 处 `bg-sf-accent text-white` 改主按钮令牌对（暗 `#4f46e5` + 白字 6.29:1）；②`--color-brand-ink` 暗色值从 `brand-1` 改为 `#9aa6e8`（深色面上 5.5~6.9:1，亮色仍 `#4553c0`）；③`HeadValue` 徽章底色统一 `color-mix(… 78%, black)`（暗色红底白字 4.8:1，品牌渐变徽章同步压深）。
- **结果（复扫）**：**1024 / 414 各 69/69，`ROUTES_WITH_CONTRAST_FAIL=0`，横向溢出 0、零未捕获 JS**；同步重跑亮色第十五次口径确认**两主题均 0 不达标**，无主题回退。
- **边界**：与亮色扫描一致——headless 自动对比度≠真人审美，渐变/图片底/阴影仍跳过；canvas 文字走 `CHART`↔`CHART_LIGHT` 映射，不在 DOM 扫描内。

---

## 第十七次实跑 · 全站键盘可访问性（Tab 可达 / 焦点可见 / 模态焦点陷阱，2026-12-11）

- **方式**：Playwright（Chromium headless）1440×900，真登录 demo，**常驻后端 5050 + dev 5182**（验后释放）。遍历 `scripts/shoot_frontend_v2.py::ROUTES` 全 **69 路由**，每页按 Tab 14 次，逐停点采样 `document.activeElement`：标签 / 可交互判定 / 盒尺寸与视口相交 / `:focus`、`:focus-visible` 命中 / outline 与 box-shadow 计算值。模态用 `/morning` 指数卡打开 `KLineModal`（`role=dialog` + `aria-modal`），Tab 20 次判逃逸，再按 Esc 验关闭。
- **判据**：①焦点须落在 `a/button/input/select/textarea/summary`、带 `tabindex` 或可编辑元素；②聚焦元素须有尺寸且在视口内；③键盘焦点须有可见指示（全局 `:focus-visible` 2px 环或组件 ring）；④模态内 Tab 不得逃逸。
- **结果（69/69 均有 Tab 停点，无「焦点落到不可交互元素」）**：
  - 首轮报出的 6 处 `input[type=date]`「无焦点环」，定点实测全部是 **Chromium 原生日期控件的内部子字段**（宿主 `:focus` / `:focus-visible` 均为 false，UA 自绘段高亮）→ **非缺陷**；
  - `overflow` 滚动容器（宽表 / 长文本 `pre`）被浏览器自动纳入 Tab 序列属 Chromium 无障碍特性 → **非缺陷**。
- **真缺陷 3 处（已修）**：
  1. **`/me` 头像**与 **`/review-notes` 复盘图片**的 `sr-only` file input 占用 Tab 位 → 键盘焦点停在看不见的控件上。修：两处加 `tabIndex={-1}`，可见按钮仍是唯一键盘入口，`input.click()` 上传链路与业务逻辑不变。
  2. **skip link 失效**：原先写在 `<header>` 内，DOM 顺序排在 `<aside>` 侧栏之后 —— 键盘用户要先 Tab 过整条侧栏（约 22 个停点）才能碰到「跳到主内容」。修：移到外壳根节点**第一个子元素**；实测聚焦时可见（96×33 @ 8,8）并带焦点环，Shift+Tab 可回溯到。
- **复验**：`/portfolio` `/fund-flow` `/trading-account` `/macro-data` `/dragon-tiger` `/theme` `/strong` `/sector-rotation` `/watch` `/me` `/review-notes` **11 条定向复检全部 OK**（0 发现）；模态 Tab 20 次 **0 逃逸**（dialog 内唯一可聚焦项＝关闭按钮，刻意为之），Esc 关闭且焦点归还触发元素。
- **守卫**：新增 3 例单测（skip link 的 DOM 顺序先于侧栏且是容器内首个可聚焦元素 / 两处 file input `tabIndex=-1` + 可见按钮仍触发 click）。**变异验证**：skip link 移回 `<header>` → 1 红；去掉 `tabIndex={-1}` → 2 红；还原后 24 例全绿（`vitest` 全量 1562 passed / 2 skipped）。
- **边界**：未接读屏（NVDA / VoiceOver），未测 Safari / Firefox；Chromium 下「路由切换后焦点移入 `<main>`」（F3 批次设计）会让首屏 Tab 直接进内容区，因此 skip link 主要服务 Shift+Tab 回溯与无跳转直载两种场景，而非每次加载的首个停点。
- **方法学提醒**：整页 `goto` 每页会触发一次 `/api/auth/refresh`，后端限流 30 次/60s；首轮 9 个路由因间隔过密（~1.5s/页）被限流踢回 `/login`，属巡检脚本伪影，加 2.5s 页间隔后复检全部正常。看板/巡检脚本复用同一账号时需注意此限流。

---

## 第十八次实跑 · 可访问名称与语义结构（读屏视角，2026-12-11）

- **方式**：Playwright（Chromium headless）1440×900、真登录 demo、常驻后端 5050 + dev 5182（验后释放），遍历 69 路由后在真实 DOM 上采样：①可交互元素的可访问名称（`aria-labelledby` → `aria-label` → `label[for]` → 包裹 label → 文本 → `img[alt]` → `title` → `placeholder`）；②表单控件的 label 关联；③表格名称（`caption` / `aria-label`）；④`img` 是否有 alt；⑤重复 id；⑥landmark 数量与 nav 命名。
- **首轮（修复前）**：
  - **68/69 路由顶栏股票搜索框无名称**：`StockSearchInput` 被顶栏用 `label=""` 隐藏了可见 label，输入框只剩 `role=combobox`，读屏只会念「组合框」，不知道搜什么。
  - `/voice-events` 音频 file input、`/decision-qa` 提问输入框各 1 个无名称。
  - **33 张表格无名称**：`/p1` 14（每张模型卡的多空两表）、`/market-sentiment` 5、`/predictions` 3、`/macro-data` 2、`/breadth-divergence` 2、`/xingchen` 2，其余 morning/events/theme/temperature-backtest/event-backtest/fund-flow 各 1~3。
  - `img` 缺 alt **0**、重复 id **0**、nav 命名 0（全站仅 1 个 `nav`，不构成混淆）。
- **修复**：
  1. `StockSearchInput`：`label` 为空时自动补 `aria-label="搜索股票代码或名称"`（有可见 label 时不重复加，交给 label 关联）→ 一次修掉 68 路由。
  2. `DecisionQa` 输入框加 `aria-label="决策问答提问"`；`VoiceEvents` 音频输入加 `aria-label="上传或录制音频文件"`。
  3. 表格命名统一走 `sr-only` `<caption>`：`P1Signals` 复用「多头 TOP / 空头 TOP」、`TemperatureBacktest`、`BreadthDivergence`×2、`MacroData`（复用分组 title）、`Theme`×2、`MarketSentiment`（复用维度名）、`EventFactorBacktest`、`MorningReport`、`EventPoolView`。
  4. 两套共享表格基元补能力：`DataTable` 新增 `caption?` 属性（融资明细 / 龙虎榜明细 / 涨停池 / 龙头评分榜四处传入）；`CollapsibleRankTable` 直接用已有 `title` 作 caption，调用点零改动。
- **结果（复扫 69 路由）**：**unnamed=0、unlabeled=0、只有符号/emoji 的名称=0、`img` 无 alt=0、重复 id=0**；`/fund-flow` 的三张表全部有名称。
- **刻意保留（诚实标注）**：
  - **5 张 Markdown 报告表格**（`/predictions` 3、`/xingchen` 2）仍无 caption。它们是模型报告正文里的表格，紧邻的小标题就是上下文，硬加「报告表格」这种无信息量的名称反而更差；要做得更好需在 Markdown 渲染层跟踪最近标题，成本与收益不匹配。
  - **页面缺 h1**（66 个路由 h1=0，页面主标题是 h2）。不是 WCAG 失败项（标题层级未跳级、读屏可按标题导航），但不符合「每页一个 h1」的最佳实践；把 h2 提为 h1 会连动其下 h3→h2，属跨 40+ 文件的层级收敛，**建议单独立一轮**再动。
- **守卫**：+5 例单测（`StockSearchInput` 2 例：`label=""` 时有名称、有 label 时不重复加；`DataTable` 1 例：caption → `getByRole('table', { name })`；`CollapsibleRankTable` 1 例：title → 表格名；`VoiceEvents` 1 例），另在 `P1Signals`、`MacroData` 既有用例里加了 caption 断言。**变异验证**：抽掉 `aria-label` 与三处 `caption` → 4 文件 4 例红，还原后 43 例全绿（全量 199 文件 **1567 passed / 2 skipped**）。
- **边界**：ARIA/名称扫描 ≠ 读屏实测（NVDA / VoiceOver 未接），只能证明「有名字」，不评估名字是否足够具体；未测 Safari / Firefox 的辅助技术差异。

---

## 第十九次实跑 · 标题层级收敛（2026-12-11）

- **背景**：第十八次巡检的遗留项——66 个路由 `h1=0`（页面主标题是 h2）。这不是 WCAG 失败项（层级未跳级），但不符合「每页一个 h1」的最佳实践，也削弱读屏「按标题跳转」的第一落点。
- **改法（一次整体上移一级，保证层级连续）**：
  1. 页面主标题 → **h1**：48 处 `SectionTitle as="h2"` 改 `as="h1"`（`SectionTitle` 新增 `'h1'` 档，字号仍 1.08rem，**视觉零变化**）；22 处裸 `<h2 className="text-lg font-semibold">` 改 `<h1>`，共 71 处。
  2. 卡片标题 → **h2**：`Card`、`CollapsibleCard` 的标题由 h3 改 h2（各 1 处，全站卡片一次性生效）。
  3. 卡片内 h4 子节 → **h3**：research 的 8 个 section 组件 + 股吧共 14 处（避免 h2→h4 跳级）。
  4. 页内一级分区 → **h2**：`SystemStatusView` 三处带 id 的 section 标题、`DiagnosticsView` 两处（原 h3 直挂页面 h1）。
  5. **Markdown 报告正文整体降一级**：`#`→h2、`##`→h3、`###`→h4（渲染 class 不变），保证 /predictions、/xingchen 报告里不再出现第二个 h1。
  6. 例外保持：`/` 首页保留 hero 的 h1（「概览」仍 h2）；`RouteFallbacks` 错误卡保持 h2（临时态，无页面级 h1）。
- **不改的**：不调整字号/间距/颜色，任何页面视觉与改动前逐像素一致（只换语义标签）。
- **复扫（69/69 路由，Playwright 1440×900，真登录 + dev 5182 + 常驻 5050）**：**每页 h1 恰好 1 个、跳级 0、孤立 h3（直挂 h1）0**。抽样结构：decision = h1 今日决策面板 → h2 仓位建议 / 市场温度 …；p1 = h1 P1 量化信号 → h2 三维引导 / 各信号模型卡；predictions = h1 预测校准日志 → h2 投研圆桌 → h3 一、市场快照 → h4 ① 广度温度官；breadth = h1 市场广度·温度总览 → h2 各分区。
- **守卫**：`EmphasisText.test.tsx` 新增 `as="h1"` 用例；`design-language.test.tsx` 新增「Card / CollapsibleCard 标题必须是 h2」用例（渲染 DOM 断言）。**变异验证**：把 Card 改回 h3、把 `as="h1"` 渲染成 h2 → 2 例红，还原后 31 例全绿（全量 199 文件 **1569 passed / 2 skipped**）。
- **边界**：headless 只能验证 DOM 标签层级，不等于读屏实际朗读顺序（NVDA/VoiceOver 仍未接）；未覆盖打印样式与 Safari/Firefox。

---

## 第二十次实跑 · 跨浏览器（Firefox / WebKit，2026-12-11）

- **方式**：本机新装 Playwright **Firefox 157.0**（firefox-1555）与 **WebKit 27.2**（webkit-2370），`python -m playwright install firefox webkit`。两浏览器各跑 **69 路由**，1440×900、真登录 demo、常驻后端 5050 + dev 5182（验后释放）。每页判据：路径不漂（未被踢回 /login）、React 根非空且正文够长、**零未捕获 JS（pageerror）+ 零 console.error**、无横向溢出、主题令牌生效且 A 股涨跌色恒等（`--color-ss-up #ff4d4f` / `--color-ss-down #00d486`）、**恰好 1 个 h1 且无跳级**。页间隔 2.5s（每页整页加载会触发一次 `/api/auth/refresh`，限流 30 次/60s）。
- **Firefox 结果**：**69 路由中 67 条全绿**，2 条命中 `console.error`：
  - `/stock/research`、`/stock/fundamentals`：`Encountered two children with the same key, '看跌吞没'` —— `TechnicalScoreSection` 用**形态名当 React key**，而后端可能同时返回两条同名形态（不同周期）。这不是浏览器特有，只是本轮才开始采集 console.error 才暴露。
  - **修复**：`key={`${pat}-${i}`}`（名字 + 索引）；补 `TechnicalScoreSection.test.tsx`（同名形态不触发重复 key 警告 + 两条都渲染），**变异验证**：改回 `key={pat}` → 红，还原绿。
- **WebKit 结果**：**69 路由中 68 条全绿**，1 条命中标题跳级：
  - `/theme`：`h1 → h3`。真因是「事件传导图谱」写成 `SectionTitle as="h3"`，而它上面三张卡片在数据为空时不渲染 —— 数据缺失时结构就退化成 h1→h3（同一页面在 Firefox/Chromium 有数据时看不出问题）。
  - **修复**：该标题改 `as="h2"`（页内一级分区），并补注释说明「卡片可缺席，分区标题不能跟着降级」；同步更新 `Theme.test.tsx` 断言（题材热点 h1 / 事件传导图谱 h2）。
- **三浏览器共性与复验**：Firefox / WebKit 均**零 pageerror、零横向溢出、令牌与 A 股红涨绿跌恒等、每页 1 个 h1**；修复后定向复跑 Firefox `research` + `fundamentals`、WebKit `theme` → **0 发现**；`/theme` 标题序列在 chromium / firefox / webkit 三端完全一致（h1 题材热点 → h2 热力图 / 生命周期 / 热度榜 / 事件传导图谱）。
- **边界**：Playwright WebKit 是 Linux/Windows 构建，**不等于 macOS 真机 Safari**；未覆盖 iOS Safari、真机滚动回弹与日期选择器 UI、读屏、打印样式。
- **读屏怎么办**：读屏只能人听，已另出人工清单 [`A11Y-MANUAL-CHECKLIST.md`](./A11Y-MANUAL-CHECKLIST.md)（11 项检查 + NVDA/VoiceOver 命令卡 + 记录表），本文件不重复其内容。

---

## 第二十一次实跑 · 读屏偏差收口（2026-12-11）

- **背景**：上一轮交付的人工清单 `A11Y-MANUAL-CHECKLIST.md` §5 列了 4 条「已知偏差、本轮不修」。本轮逐条收口，全部做到「能实测、有守卫、变异能变红」。
- **1. `PageTabs` 补 WAI-ARIA Tabs**（`shared/ui/PageTabs.tsx`）
  - 原状：一排 `role="tab"` 按钮，全部在 Tab 序列里，没有方向键、没有 tabpanel、面板与选项无关联。
  - 改法：`useId` 生成前缀；每个 tab 带 `id` + `aria-controls`；新增 `children` 渲染 `role="tabpanel"`（`aria-labelledby` 指回选中 tab）；roving tabindex（选中 0、其余 -1）；`onKeyDown` 支持 `←`/`→` 循环与 `Home`/`End`，切换后焦点跟到新 tab。
  - 消费方 4 处（`P1Tabbed` / `MarketSentimentTabbed` / `MarketPanoramaTabbed` / `BreadthLabTabbed`）改为把内容作为 `children` 传入，去掉外层 `<div>`。
  - **浏览器实测** `/p1`：初始 `tabindex=['0','-1']`、`selected=['true','false']`、panel 存在；按 `→` 后 `selected=['false','true']`，焦点落到「组合构建诊断」，面板正文同步切换。
  - **守卫**：`PageTabs.test.tsx` 5 例（roving tabindex、`aria-controls` → tabpanel、方向键循环、`Home`/`End`、点击切换）。
- **2. Markdown 报告表格 caption**（`features/xingchen/Markdown.tsx`）
  - 原状：`/predictions`、`/xingchen` 的报告正文表格无 caption（第十八次实跑标注「刻意保留」）。重新评估后认为成本可控：react-markdown 的 table 节点带 `position.start.line`，可精确回溯最近标题。
  - 改法：`tableCaptions(src)` 扫行，遇到标题记下、遇到表格起始行（当前行含 `|` 且下一行是分隔行）登记 `标题 · 表格`；无前置标题用中性名「报告表格」，**不编造语义**。`components` 改为 `useMemo` 依赖 `src`，table 渲染 `<caption className="sr-only">`。
  - **浏览器实测** `/predictions`：三张表分别念到「一、市场快照（真实数据） · 表格」「三、共识与分歧 · 表格」「五、逆向视角（contrarian-investor） · 表格」。
  - **守卫**：`Markdown.test.tsx` +2 例（有前置标题 → 取标题名；无标题 → 「报告表格」）。
- **3. 图表内部逐点数据读屏替代**（新增 `shared/charts/a11y.ts`，改 `EChart.tsx`）
  - 原状：只有一句 sr-only 替代文本，逐点数据对读屏不可达。
  - 改法：`buildChartTable(option)` 只处理 `line` / `bar` / `scatter` 且 `xAxis.type === 'category'` 且有 series 的图；生成 `{head, rows, totalPoints, truncated}`。缺失值输出 `—`（**不补 0**），数字保留 6 位以内小数，对象 `{value}` 取 value。超过 **30 点**只取最近 30 点并置 `truncated: true`——控制朗读时长，caption 明写「仅列最近 N 点」，不假装全量。
  - `EChart` 有表时在 `role="img"` 之后追加 `<div className="sr-only"><table><caption>…</caption>`；无表保留原一句替代文本（`design-language` 守卫仍匹配）。
  - **浏览器实测**：`/predictions` 读到「预测校准日志的市场温度与建议仓位逐日时序图 · 数据表（共 53 点，仅列最近 30 点）」→ 截断与 caption 均生效。
  - **守卫**：`shared/charts/a11y.test.ts` 4 例（多系列 + 缺失值、截断 30 点、`{value}` 与非有限数、pie / 无类目轴 / 空 series → `null`）。
  - 坑：测试里写 `{ type: 'pie' }` 字面量会被 `tests/unit/echarts-setup.test.ts` 的全站扫描器当成真实用图，要求注册 `PieChart`。改用变量 `const pie = 'pie'` 表达「不支持的类型」，守卫语义不变。
- **4. 窄屏图标栏名称**（`app/AppShell.tsx`）
  - 原状：<768px 侧栏收成图标栏，分组总开关只剩「+ / −」，读屏念成符号。
  - 改法：按钮补 `aria-label={allOpen ? '折叠全部' : '展开全部'}`（`title` 保留，鼠标悬停仍可看）。
  - **浏览器实测** 390×844：修复前名称为「+」，修复后 `/decision`、`/p1`、`/me` 三页均为「展开全部」。
  - **守卫**：`AppShell.test.tsx` +1 例（按名称 `展开全部` 取到按钮，且 `aria-expanded="false"`）。
- **回归**：全量 `npm --prefix frontend-v2 run test` → **202 文件 1582 passed / 2 skipped / 0 failed**；`typecheck` 0 错；`lint` 13 warnings / 0 error（`PageTabs` 的 tablist `interactive-supports-focus` 属误报，已加抑制注释并写明理由：焦点由内部 `role="tab"` 承担，tablist 自身不该进焦点序列）。
- **边界（不吹）**：
  - **读屏仍只能人听**：以上全部是 DOM/ARIA 层面的实测，除 caption 与数据表文本可由 headless 抓到之外，「NVDA/VoiceOver 实际怎么念」仍要照 `A11Y-MANUAL-CHECKLIST.md` 人工跑一遍。
  - **移动端真机读屏仍未覆盖**：390px 只验证了 DOM 名称，TalkBack / iOS VoiceOver 未实测。
  - **饼图 / 雷达图 / 无类目轴图仍无逐点替代**：这类图没有「x 轴类目」，强行转表会失真，保留替代文本 + 同页等价表格。
  - **30 点截断是取舍**：不是全量数据，caption 已如实写明。
