<div align="center">

<img src="docs/art/readme_banner.jpg" width="100%" alt="StockSignal · A股事件驱动投资分析平台（插画：K线城市与牧羊人，AI 生成）">

# 📈 StockSignal · A股事件驱动投资分析平台

**开源 · 免费 · 多数据源自动降级 · 开箱即用**

[![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python&logoColor=white)](https://www.python.org/)
[![React](https://img.shields.io/badge/React-19-blue?logo=react&logoColor=white)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-6-purple?logo=vite&logoColor=white)](https://vite.dev/)
[![Flask](https://img.shields.io/badge/Flask-3.0+-black?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![AKShare](https://img.shields.io/badge/Data-AKShare%20%2F%20BaoStock%20%2F%20Sina%20%2F%20Eastmoney-orange)](https://akshare.akfamily.xyz/)
[![Tests](https://img.shields.io/badge/Tests-5545%20passed-brightgreen)](https://github.com/hzzqq/StockSignal)
[![License](https://img.shields.io/badge/License-学习研究-lightgrey)]()

> **把「事件 → 主线 → 回测 → 交易」串成一个工作台的 A 股分析平台。**
> 不依赖任何券商接口，聚合 4 大免费数据源 + 本地 SQLite 缓存，
> 开箱即用——从行情看板到事件追踪，从策略回测到模拟交易（v1 Streamlit pages 已退役，能力由 v2 前端承接）。

⭐ **如果你觉得有用，点个 Star，或者直接提 Issue —— 每一条反馈都是这个项目活下去的氧气。** ⭐

📄 **[项目作品集展示页](https://hzzqq.github.io/StockSignal/)** —— 一页看完亮点 / 规模数据 / 实证结果 / 工程护栏，
全部由 [`scripts/gen_portfolio_page.py`](scripts/gen_portfolio_page.py) 从仓库真实数据实时生成；
源文件 [`docs/index.html`](docs/index.html) 为单文件自包含（图片已内联），可直接离线打开或转发。



<table align="center">
<tr><td colspan="8" align="center"><b>🎨 功能版图 · 16 模块图标</b>（<a href="docs/icon-gallery/icon-gallery.html">图标系统画廊</a>）</td></tr>
<tr>
<td align="center">![](docs/icons/market_dash.svg)<br>行情看板</td>
<td align="center">![](docs/icons/decision.svg)<br>今日决策</td>
<td align="center">![](docs/icons/recommend.svg)<br>荐股引擎</td>
<td align="center">![](docs/icons/stock_research.svg)<br>个股研究</td>
<td align="center">![](docs/icons/fundamentals.svg)<br>基本面</td>
<td align="center">![](docs/icons/sentiment.svg)<br>市场情绪</td>
<td align="center">![](docs/icons/event_factor.svg)<br>事件因子</td>
<td align="center">![](docs/icons/shepherd.svg)<br>牧羊人广度</td>
</tr>
<tr>
<td align="center">![](docs/icons/backtest.svg)<br>回测中心</td>
<td align="center">![](docs/icons/valuation.svg)<br>估值分析</td>
<td align="center">![](docs/icons/risk_mine.svg)<br>风险排雷</td>
<td align="center">![](docs/icons/price_alert.svg)<br>价格预警</td>
<td align="center">![](docs/icons/watchlist.svg)<br>自选股</td>
<td align="center">![](docs/icons/health_scan.svg)<br>体检扫描</td>
<td align="center">![](docs/icons/star_ai.svg)<br>星辰AI</td>
<td align="center">![](docs/icons/data_center.svg)<br>数据中心</td>
</tr>
</table>

</div>

---

## ✨ 为什么值得你花 2 分钟

| 你关心的 | StockSignal 给的 |
|---|---|
| 🧭 **数据源会不会挂** | AKShare → BaoStock → 新浪 → 东方财富 → 本地缓存，**4 级自动降级**，单点故障不崩、断网也能看历史 |
| 📊 **功能全不全** | **74 个功能页面**（v1 冻结清单口径，能力已由 v2 React 前端承接）：行情看板 / 个股分析 / 多股对比 / 事件追踪 / 策略回测 / 智能选股 / 资金流向 / 市场情绪 / 模拟交易 / 智能条件单…… |
| 🧪 **靠不靠谱** | **5545 个自动化测试**（含数据正确性断言、前后端契约守卫、后端安全回归），每个功能都有测试兜底 |
| 🎨 **好不好用** | 暗夜 / 白天双主题，A 股红涨绿跌，K 线支持日/周/月切换 + 十字光标 + 双击弹分时 |
| 🚀 **跑起来难不难** | Windows 双击 `.bat` 一键启动；Docker Compose 一条命令；手动启动 5 行命令 |

---

## 📸 界面一览

| 模块 | 预览 | 模块 | 预览 |
|---|---|---|---|
| 🪐 **登录页**<br/>深色 + 紫蓝渐变 | ![登录](screenshots/00_login.png) | 📈 **行情看板**<br/>茅台日K + 4 均线 + 量能（亮色） | ![K线亮色](screenshots/01-kline-light.png) |
| 🌙 **暗夜主题**<br/>沪深300 日K（starfield_dark） | ![K线暗夜](screenshots/02-kline-dark.png) | 🔥 **板块热力图**<br/>行业涨跌分布 | ![板块热力](screenshots/03-sector-heatmap.png) |
| 📊 **多股对比**<br/>5 只蓝筹归一化收益 | ![多股对比](screenshots/04-multi-stock-compare.png) | 📉 **回测引擎**<br/>成本模型 A/B 对照（摩擦成本 3.99pp） | ![回测曲线](screenshots/05-backtest-curve.png) |

> 截图均由 `scripts/gen_screenshots.py` 从 SQLite 缓存真实数据 + 真实 visualizer 代码导出（与页面渲染 1:1 等价）。本地跑 `python scripts/gen_screenshots.py` 即可重生。

---

## 🚀 快速开始（复制即跑）

### 方式 A：Windows 一键启动 ⭐ 推荐

```bash
# 1) 克隆
git clone https://github.com/hzzqq/StockSignal.git
cd StockSignal

# 2) 双击 start_frontend_v2.bat
#    脚本自动：检查 Python → 初始化数据库 → 启动后端(5050) → 启动 Vite 前端(5173) → 打开浏览器
```

### 方式 B：手动分步（macOS / Linux / Windows 通用）

```bash
# 1) 创建虚拟环境
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 2) 安装依赖（前端 + 后端两处都要装！）
pip install -r requirements.txt
pip install -r backend/requirements.txt

# 3) 初始化数据库（建表 + admin/demo 种子账号）
python -m backend.scripts.init_db

# 4) 终端 1：启动 Flask 后端（端口 5050）
python -m flask --app backend.app:app run --host 127.0.0.1 --port 5050

# 5) 终端 2：启动 v2 React 前端（端口 5173；或直接双击 start_frontend_v2.bat）
cd frontend-v2 && npm install && npm run dev
```

浏览器打开 **http://localhost:5173** 🎉

### 方式 C：Docker

```bash
docker compose -f docker-compose.yml up --build
# 后端 http://localhost:5050（v1 Streamlit frontend 服务已退役移除）
# 前端：--profile v2 启用 React SPA 站点 http://localhost:8080；本地开发为 http://localhost:5173
```

### 👤 默认账号（仅本地开发）

| 用户名 | 密码 | 角色 |
|---|---|---|
| `demo` | `Demo@123` | 普通用户（体验全部功能） |
| `admin` | `Admin@123` | 管理员（用户管理 / 系统配置 / 操作日志） |

---

## 🧭 功能地图（74 个页面）

### 📊 行情与分析
- **行情看板** — K 线（日/周/月切换、十字光标、双击弹分时、区域缩放）+ 技术面四大维度（趋势/动量/量能/形态）+ 板块涨跌榜
- **个股分析** — 个股全维度拆解（K 线、技术面、财务、资金、新闻情绪）
- **多股对比** — 一次对比 ≥5 只标的的走势 / 收益 / 相关性
- **智能选股 / 形态选股** — 多策略筛选 + K 线形态扫描
- **ETF 筛选** — 场内 ETF 多维筛选

### 📰 事件驱动（项目核心）
- **事件追踪** — 政策 / 并购 / 涨价 / 公告等催化事件聚合，利好利空标注（利空标 K 线下方）
- **每日晨报** — 一键生成当日市场简报
- **市场驱动力 / 板块轮动** — 找主线、看轮动节奏
- **股吧热帖** — 舆情与情绪面

### 💰 资金与情绪
- **资金流向** — 主力 / 北向 / 板块资金
- **市场情绪 / 市场强弱** — 情绪指标（ADL / ADR / PE / 股息率 / 涨停数）+ 市场温度
- **财报日历 / 基本面分析** — 业绩披露日历 + 财务三表

### 🧪 策略与交易
- **策略回测** — Backtrader 引擎，含佣金万三 / 印花税千一 / 滑点成本（对强势上涨股也覆盖）
- **模拟交易** — 无风险练手，虚拟资金跟单体验
- **智能条件单 / 价格预警 / 智能盯盘** — 价格、异动、自定义策略盯盘
- **实盘交易** — 手动记录真实持仓与盈亏

### 🤖 AI 与辅助
- **星辰 AI · 多市场智能股票分析师** — 全局侧边栏 AI 咨询，持续对话
- **QuantAgent 投研** — 量化研究助手
- **新手教程 / 数据导出 / 用户管理 / 系统配置**

---

## 🏗 系统架构

```
┌──────────────────────────────┐         ┌───────────────────────────────┐
│   React SPA 前端 (5173)       │  HTTP   │   Flask 后端 API (5050)        │
│   frontend-v2/ + modules/     │ ──────▶ │  auth / stocks / admin / config│
│   双主题 · 契约漂移守卫        │   JWT   └───────────────┬───────────────┘
└──────────────┬───────────────┘                         │ SQLAlchemy
               │                                         ▼
               │                    ┌────────────────────────────────────┐
               │                    │  SQLite · backend/data/app.db       │
               ▼                    │  (用户 / 股票 / 配置 / 日志)          │
  数据源降级链（前端取数）          └────────────────────────────────────┘
  AKShare → BaoStock → 新浪 → 东方财富 → 本地缓存
  （行情/K线/指数/板块/宏观/商品/财务，均落 SQLite 缓存）
```

**目录速览**

```
StockSignal/
├── modules/              # 业务模块（fetcher/cleaner/technical/backtest/
│                         #   market_drivers/visualizer/ui_theme…）
├── backend/              # Flask 后端（JWT 鉴权 / REST API / 管理界面）
├── frontend-v2/          # v2 React SPA 前端（Vite，dev 端口 5173）
├── data/                 # 前端运行数据（cache.db / portfolio.csv / news.db）
├── tests/ + backend/tests/  # 586 个测试文件 / 5545 测试
└── start_frontend_v2.bat     # Windows 一键启动（后端 5050 + Vite 前端 5173；macOS/Linux 见方式 B 手动 / 方式 C Docker）
```

---

## 🛡 工程与质量（认真写的代码）

- **测试 5545 passed**：数据正确性断言（OHLC 自洽 / 日期单调 / 股息率反推区间）、前后端契约守卫（MSW ↔ Zod 契约漂移拦截）、后端安全回归 12/12
- **统一 JSON 响应 + 全局 errorhandler**：绝不泄露 HTML / traceback
- **安全基线**：JWT + 限流 + 默认 TLS 校验 + 登录持久化
- **架构治理**：God Module 持续拆分（`_feed_io` / `_market_data_io` / `_search_utils` 叶子模块）、共享有界线程池、超时分层
- **CI**：`.github/workflows/ci.yml` 自动跑测试

---

## 📌 数据来源

| 数据类型 | 来源 | 费用 |
|---|---|---|
| A 股行情 / 指数 / 板块 / 宏观 / 商品 | [AKShare](https://akshare.akfamily.xyz/) | 免费 |
| 日线兜底 | BaoStock | 免费 |
| 实时行情兜底 | 新浪财经 | 免费 |
| 板块 / 分钟线兜底 | 东方财富 | 免费 |
| 财务 | Tushare（可选 Token） | 免费 |

> 所有数据走「多源降级 + 本地缓存」，任何单一数据源不可用时自动切换，不中断使用。

### 数据时效口径（不靠猜）

每个决策数据源单独取**内容里的最新一天**（CSV 末行 / JSON 日期字段 / 库内最大日期），
滞后天数 = 今天 − 截止日（自然日）；不看文件修改时间——同一个缓存库被别的表高频写入时，
修改时间几乎天天是今天，直接拿来判定会造出「假新鲜」。

| 状态 | 判据 | 对建议仓位的影响 |
|---|---|---|
| 正常 | 滞后 < 4 天 | 不封顶，规则算出多少就是多少 |
| 偏旧 | 4 ≤ 滞后 < 8 天 | 最多 60% |
| 陈旧 | 滞后 ≥ 8 天 | 最多 40%，并在建议旁显式告警 |
| 未知 | 读不到截止日 | 不参与封顶，也绝不并入「正常」 |

- 门槛为什么是 4 和 8：周五收盘到周一查看是 3 个自然日，属正常周末间隔；到 8 天等于跨了整周还没更新。
- 另有**停更**判据：同一截止日连续 5 个自然日没往前推进，会早于「陈旧」进入刷新计划。
- 多个源同屏时整体取**最差**一档，不取平均；全部源都读不到日期时整体是「未知」。
- 刷新后多久生效：时效表点「重新检测」立即重算（后端每次实时读文件）；决策面板受缓存影响，最长 5 分钟。
- 运维页按源给出刷新命令，**只展示、不自动执行**（这些命令会联网抓数或写盘）。

> 细节与可执行排查步骤见应用内「新手教程」页的「数据时效」几张卡片。

---

## 💬 我需要你的反馈（重要！）

这是一个学生做的开源项目，**反馈比 star 更值钱**。如果你用了它：

- 🐛 **遇到 Bug** → 提 [Issue](https://github.com/hzzqq/StockSignal/issues)，模板里填上「复现步骤 + 报错信息」即可
- 💡 **有功能想法** → 提 Feature Request Issue，我会认真评估并排期
- 🤔 **不知道怎么用 / 数据不对** → 提使用问题 Issue，我逐条回复
- 🛠 **想直接改** → Fork + PR，欢迎任何改进（README 有贡献指引见 [CONTRIBUTING.md](CONTRIBUTING.md)）
- ⭐ 顺手点个 star，让更多人看到它

**每条 issue 都是这个项目的 roadmap。你的反馈会直接进入下一个迭代。**

💬 **想聊天 / 分享策略 / 讨论风控** → 进 [Discussions 社区](https://github.com/hzzqq/StockSignal/discussions)（已开张，有社区公约：不荐股、拒绝"圣杯"、实盘风险自负）

---

## 📜 免责声明

本项目为**软件工程实训课程设计**，仅用于学习与研究，**不构成任何投资建议**。股市有风险，决策需谨慎。

---

<div align="center">

Made with ❤️ by [hzzqq](https://github.com/hzzqq) · 一个 A 股事件驱动的业余项目

---

## 🏗️ 架构

```mermaid
flowchart TB
    U[用户 / 浏览器] --> FE[React 前端 :5173<br/>SPA（frontend-v2）]
    subgraph 前端模块
      FE --> M1[行情看板 / 板块详情]
      FE --> M2[事件追踪 / 个股·多股分析]
      FE --> M3[策略回测 Backtrader]
      FE --> M4[持仓管理 UI]
      FE --> M5[牧羊人市场情绪 · 8 项指标]
    end
    FE -->|HTTP / JSON| BE[Flask 后端 :5050]
    subgraph 数据层
      BE --> GW[数据网关 · 4 源自动降级]
      GW --> A1[akshare]
      GW --> A2[baostock]
      GW --> A3[tushare]
      GW --> A4[westock-mcp · 腾讯自选股]
      GW --> CACHE[(SQLite 本地缓存)]
    end
    BE --> SIG[信号计算 / 牧羊人指标体系]
    SIG --> CACHE
```

> 设计要点：**前后端分离**（React 5173 + Flask 5050），数据层做多源 fallback + SQLite 本地缓存，任意单源失效不拖垮全站；牧羊人指标体系统一收敛市场情绪。

</div>
