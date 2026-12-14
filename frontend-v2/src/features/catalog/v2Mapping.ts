import type { AppPath } from '@/nav/nav'
import { V1_PAGES, type V1Page } from './v1Pages.generated'

/**
 * v1 功能页 → v2 落地状态（单一真理源，供功能全景页与守卫共用）。
 *
 * 四档**诚实口径**，绝不把未实现的功能标成已完成，也不把 v2 已落地页贬成未迁移：
 *  - native     : v2 有等价页面，直接跳路由；
 *  - data       : v2 无等价页面，但有可查看的关联只读端点（真实数据，非等价功能）；
 *  - v1-only    : v2 尚未迁移、但计划迁移，明确标注并给出 v1 直达链接；
 *  - v1-pinned  : v1 保留（永久不迁 v2）—— 真实交易 / 低频遗留 / 实验性页面，
 *                 v2 明确不做等价实现。
 *
 * 映射按 v1 文件名精确匹配；未登记的页一律回落 v1-only（不臆造对应关系）。
 * 优先级：NATIVE > DATA > PINNED > V1_ONLY 显式登记 > v1-only 回落。
 *
 * 2026-11-16 双向失真纠正（权威对照见 docs/frontend-v2/V1-V2-PARITY.md，回归网见 v2Mapping.test.ts）：
 *  - 纠正「低估」：53 星辰 AI / 52 股吧 v2 已完整实现，由 pinned 升级 native；
 *  - 纠正「高估」：44 智能条件单涉真实下单，由 native 降 pinned（实盘红线）；
 *    63 温度回测与 /backtest 模块错配，先撤下假 native；2026-11-16 parity B 批次
 *    已由 /temperature-backtest 真承接 modules/temperature_backtest.py，升回 native；
 *    61 广度分化亦由 /breadth-divergence 承接分化维度算法，不再只是广度总览。
 *    并为 42/11/14/20/40/41/45/46/95 等只读缩水页补齐诚实 note，杜绝「标 native 却零说明」。
 *
 * 2026-11-19 迁移与诚实校正：
 *  - 59 市场温度计 / 64 投研圆桌此前「标 native 无 note」属台账失真：59 仅部分迁移（8 指标分解/
 *    极端区信号/历史类比/基准窗口未迁），64 的 /predictions 是 prediction_log 而非静态报告，
 *    两者均补 note 明示能力边界；
 *  - 15 市场驱动力由 v1-pinned 升 native → /market-sentiment「市场驱动力」tab（2026-11-22 并入，原 /market-drivers redirect），复用 /api/v2/read/market-sentiment，
 *    归一化/相关/CSV 为派生并如实标注（无上证参考线）。
 */

export type V2Status = 'native' | 'data' | 'v1-only' | 'v1-pinned'

export interface V2Mapping {
  status: V2Status
  to?: AppPath
  dataPath?: string
  dataLabel?: string
  note?: string
}

/** /portfolio 同页承接 v1 40/41/45：持仓视图顶部即「模拟账本写操作」面板
 *  （添加 / 卖出 / 删除），下方才是只读快照与收益归因；本地 CSV 全站共享、非实盘。
 *  2026-12-05 B3 核对：v1 的写操作本来就和持仓同页，v2 未缩水。 */
const SNAPSHOT_READONLY_NOTE =
  '同一页承接 v1：持仓视图顶部即模拟账本写面板（添加/卖出/删除，本地 CSV 全站共享、非实盘），下方为只读快照与收益归因；写操作位置与 v1 同页同视图'

/** 逐只实时行情 + 主力资金流为只读聚合：自选股增删/垃圾股标记/自定义打分由 /watch 写面板承接。
 *  2026-12-05 B2：/watch 端点已聚合实时行情（现价/涨跌额/涨跌幅/振幅/量额/数据日），
 *  页面渲染「自选股涨跌榜」，缺失字段如实「—」，不补 0。 */
const WATCH_READONLY_NOTE =
  '逐只实时行情（现价/涨跌额/涨跌幅/振幅/量额/数据日）与主力资金流均为只读聚合；自选股增删/垃圾股标记/自定义打分由本批 /watch 页写面板承接；行情为加载时点快照，缺失如实显示「—」不补 0'

/** ① v2 已实现的等价页面（与 router.tsx / nav.ts 的真实路由一一对应）。
 *  含「漂移收口」：原来被错标成 data / v1-only 的页，因 v2 实际已有完整页面，
 *  在此统一升级为 native（如行情看板→/quote-board、资金流向→/fund-flow、龙虎榜→
 *  /dragon-tiger 等），使功能全景不再低估 v2 覆盖。 */
const NATIVE: Record<string, { to: AppPath; note?: string }> = {
  // 个股研究簇
  // 2026-12-05 B5 抽检 + 复核纠偏 + 深度分析补全：v2 QuickView 已内置 ScoreZone
  // （技术面评分 + 六维评分雷达 + 五维综合评分异步任务）；本次补齐 v1 的
  // 「信号归因 · 五维加权雷达（含权重表）」「作战计划（价格刻度/A-B 方案/风控清单/风险铁律）」
  // 「数据透视（多周期/价格位置/乖离/52周/量能/筹码）」「新闻情绪明细」「板块分析（行情/定位/领涨与更强个股）」
  // 「情报面 · 利好/利空清单（强度星级）+ 多空逻辑 + 致命风险」「相关视频（四平台搜索 + 白名单 iframe 内联）」；
  // /stock/compare 的 compare-one 透出入场/目标/止损/52 周，/stock/fundamentals 承接财务三表与多期趋势。
  // DeepView 的 56 键异步深度任务已接入（复用 /tasks type=analysis；include_df=false 减包）。
  '20_个股分析.py': {
    to: '/stock/research',
    note: '已迁移（2026-12-05，2026-12-06 DeepView 56 键异步任务已接入）：K线/分时/技术面评分/六维雷达/五维综合评分、五维加权雷达（含权重表）、作战计划、数据透视、新闻情绪明细、板块分析、利好/利空清单与多空逻辑/致命风险、相关视频（B站/百度/YouTube/抖音搜索 + 白名单 iframe 内联，非 http(s) 仅纯文本），compare-one 入场/目标/止损/52周、/stock/fundamentals 财务三表与多期趋势；DeepView 56 键异步深度任务已接入（复用 /tasks type=analysis，生成按钮触发，include_df=false 减包）',
  },
  '21_多股对比.py': { to: '/stock/compare' },
  '22_基本面分析.py': { to: '/stock/fundamentals' },
  '23_事件追踪.py': { to: '/stock-events', note: '个股事件爬取/时间轴/五档好坏判定' },
  '24_个股研究.py': {
    to: '/stock/research',
    note: '已迁移（2026-12-05，2026-12-06 DeepView 56 键异步任务已接入）：v1 24 是 11 快速选取 + 20 深度分析的合并壳；v2 /stock/research 已承接搜索/日期/K线周期/K线+分时/技术面评分/六维雷达/五维综合评分、五维加权雷达、作战计划、数据透视、新闻情绪明细、板块分析、多空归因、相关视频（搜索 + 白名单 iframe），自选/垃圾股/打分在 /watch；DeepView 56 键异步深度任务已接入（复用 /tasks type=analysis，生成按钮触发，include_df=false 减包）',
  },
  // 决策 / 复盘 / 晨报 / 信号
  '36_每日荐股.py': { to: '/recommend' },
  // 2026-12-05 B1 补全：v2 /morning 已承接 v1 晨报主体六块——指数速览、板块 KPI
  // （涨/跌/平/自选数）、领涨领跌 Top5、自选股快照（现价/涨跌/振幅/量额/PE/负债率）、
  // 个股相关新闻（GET /api/v2/read/news）、事件驱动看多榜（P1 EV Top20 + Markdown 导出）。
  // 复盘笔记读写仍由 /review-notes 承接，本页保留只读入口。
  '51_每日晨报.py': { to: '/morning', note: '已迁移（2026-12-05 B1）：晨报主体六块（指数速览 / 板块 KPI / 领涨领跌 / 自选股快照 / 相关新闻 / 事件驱动看多榜 + Markdown 导出）已由 /morning 承接；复盘笔记读写由 /review-notes 承接，本页保留只读入口；缺失字段如实显示「—」，不补 0' },
  '54_今日决策面板.py': { to: '/decision' },
  '55_P1量化信号.py': { to: '/p1' },
  '97_决策回放.py': { to: '/replay' },
  // 量化工具
  '30_策略回测.py': {
    to: '/backtest',
    note: '已迁移：v2 /backtest 承接四策略（多因子/均线交叉/事件驱动/GMMA 双趋势共振）+ 每日选股批量回测（GET /read/backtest-daily-picker，支持 multi_factor/dual_trend，最多 1000 只池）+ 回测历史运行记录（含成本口径，旧记录如实标「未记录」）；无数据如实 available=false',
  },
  '71_因子分析.py': { to: '/factor' },
  '72_六维评分.py': { to: '/stock/six-dim' },
  // 交易 / 持仓
  // parity C：本地模拟账本写已接回（POST/DELETE paper-trades + reset），JWT 用户隔离，绝不触实盘
  // 2026-12-05 B3 核对：v1 42 只有买入/卖出/重置，没有单条成交删除；
  // v2 额外交付单条删除（仅删记录、不回滚现金/持仓），属增量能力而非缩水。
  '42_模拟交易.py': {
    to: '/paper',
    note: 'v2 /paper 承接 v1 模拟账本写（买入/卖出/重置，本地 JSON 原子写、JWT 用户隔离）；额外提供单条成交删除，删除仅删记录、不回滚现金/持仓（v1 无单条删除，不构成缩水）；与 43 实盘交易红线无关',
  },
  // 2026-12-06 老板明确授权：真实下单接入 v2。安全边界仍由后端强制：
  // RealAccount.live_mode 默认 false、sim 不得开 live、execute_order 风控 + real_orders 流水；
  // 前端额外要求 live 下单二次确认。
  '43_实盘交易.py': {
    to: '/real-trading',
    note: '已迁移（2026-12-06 老板明确授权接入真实下单）：/real-trading 承接账户配置（券商通道/实盘开关/单笔上限/亏损停手线/券商参数）、通道自检、手动买卖委托、持仓与订单流水；默认 sim/live_mode=false，sim 不可开实盘，live 下单前端二次确认，后端 execute_order 强制风控并写流水',
  },
  '44_智能条件单.py': {
    to: '/cond-orders',
    note: '已迁移（2026-12-06 老板明确授权接入自动触发）：/cond-orders 承接条件单创建（单股/全市场融资买入额阈值、MA5 上穿/跌破 + 确认幅度）、列表、启停、删除二次确认与手动扫描；触发后按账户当前模式下单（live 时真实资金），扫描/到期判断与风控均在后端',
  },
  '40_仓位管理.py': { to: '/portfolio', note: SNAPSHOT_READONLY_NOTE },
  '41_组合收益.py': { to: '/portfolio', note: SNAPSHOT_READONLY_NOTE },
  '45_持仓中心.py': { to: '/portfolio', note: SNAPSHOT_READONLY_NOTE },
  // 行情 / 板块 / 盯盘
  '10_行情看板.py': { to: '/quote-board' },
  // 2026-12-05 复核纠偏：v1 24 的第一视图就是 11 快速选取，v2 等价落点是 /stock/research
  // （搜索/日期/K线周期/K线+分时/技术面评分/六维+五维评分），不是 /quote-board；
  // 自选股增删/垃圾股标记/自定义打分由 /watch 写面板承接（B2 已聚合实时行情涨跌榜）。
  '11_股票选取.py': {
    to: '/stock/research',
    note: '已拆分迁移（2026-12-05 复核，2026-12-06 补原始指标/均线自定义/事件标注）：参数搜索/日期区间/K线周期/K线+分时/技术面评分/六维+五维评分由 /stock/research 承接；自选股增删/垃圾股标记/自定义打分由 /watch 写面板承接，实时行情见 /watch 涨跌榜；2026-12-06 补齐 RSI(14)/MACD(12,26,9)/KDJ(9,3,3)/BOLL(20,2) 原始指标明细（与 K 线同源，按当前区间日期升序计算，缺失/样本不足显「—」不补 0）、均线自定义叠加（预设 5/10/20/30/60/90/120/200/250 + 自定义正整数，合并去重，非法值提示后忽略）与 K 线事件标注（GET /read/stock-events，利好↑红/利空↓绿，中性跳过，非交易日回落到之前最近一根，事件开关默认开启）；无残留',
  },
  '12_板块轮动.py': { to: '/sector-rotation' },
  '14_智能盯盘.py': { to: '/watch', note: WATCH_READONLY_NOTE },
  '46_自选股监控.py': { to: '/watch', note: WATCH_READONLY_NOTE },
  '35_资金流向.py': { to: '/fund-flow' },
  // 广度·温度簇
  '56_市场状态机.py': { to: '/panorama', note: '2026-11-23 相似页合并：与 57 市场全景同源（同 /market-panorama 端点），并入 /panorama「市场状态机」tab；旧 /regime 路由 redirect' },
  '57_市场全景.py': { to: '/panorama' },
  // 2026-11-20 迁移：59 四块能力已承接。/breadth 现含牧羊人 8 指标热度贡献分解、
  // 极端区信号（sentiment_edge）、历史情境类比与基准窗口切换（近一季/近一年/全历史 2007 起），
  // 实时取数走后端聚合端点 /market-temperature；缺失指标诚实显「—」不补 0。
  '59_市场温度计.py': {
    to: '/breadth',
    note: '已迁移：/breadth 承接 v1 的牧羊人 8 指标热度贡献分解、极端区信号（sentiment_edge）、历史情境类比与基准窗口切换（近一季/近一年/全历史 2007 起），实时取数走后端聚合端点 /market-temperature，缺失指标诚实显「—」不补 0；/market-sentiment 是 50 的等价页，不是 59',
  },
  // 2026-12-05 真迁移：新增 GET /api/v2/read/market-drivers（复用
  // modules.market_drivers.get_market_drivers），返回完整 180 天原始序列 + 上证(参考)收盘线；
  // 前端按各序列首个有效值=100 归一化叠加，日收益率相关热力与原始值 CSV 均基于真实序列，
  // 不再是 /market-sentiment 近 40 点 spark 的派生视图。
  '15_市场驱动力.py': {
    to: '/market-sentiment',
    note: '已迁移（2026-12-05 真迁移）：/market-sentiment「市场驱动力」tab 走 GET /read/market-drivers，完整 180 天原始序列 + 上证(参考)线，归一化叠加（起点=100，派生视图）；日收益率相关热力与原始值 CSV 均基于真实序列；缺失值断线/留空不补 0，SWR 旧值与 SQLite 缓存降级如实提示',
  },
  // 2026-12-06 迁移：v2 新增 /market-strength 等价页，走 GET /read/market-strength
  // （modules.market_strength 复用 v1 的取数与 ±2 信号口径）。
  '13_市场强弱.py': {
    to: '/market-strength',
    note: '已迁移（2026-12-06，2026-12-07 补齐残留）：/market-strength 承接三大指数 + 融资余额 + 北向累计净买额 + 大盘主力累计净流入的归一化多线（区间首值=100）、综合信号灯（±2，强=红/弱=绿/震荡=琥珀，与 A 股价格色一致）、历史分位、30/60/90/180 区间切换、序列多选、明细表与 CSV；均线叠加（MA5/10/20/60，SMA/EMA）与自选股区间归一化均值叠加（GET /read/watchlist-avg，最多 15 只，单只失败跳过）已补齐；缺失值断线/「—」不补 0',
  },
  // 2026-12-06 迁移：v2 新增 /etf-screener，走 GET /read/etf-screener（akshare 实时行情）。
  // 诚实差异：v1 取数失败会降级内置合成 SAMPLE；v2 不合成，取不到即 available=false + reason。
  '33_ETF筛选.py': {
    to: '/etf-screener',
    note: '已迁移（2026-12-06）：/etf-screener 承接 akshare 实时 ETF 行情（代码/名称/最新价/涨跌幅/成交额亿/换手率）+ 关键字、涨跌幅区间、最小成交额筛选 + 排序（成交额/涨跌幅/最新价/换手率）+ 明细表、Top15 涨跌幅柱图与 CSV；诚实差异：v1 网络失败降级内置合成 SAMPLE，v2 绝不合成，取不到即 available=false + reason；残留：直播源无基金类型字段故不做类型分类（不臆造）、v1 的 session 级收藏与相关推荐未迁；缺失字段显「—」不补 0',
  },
  // 2026-12-06 迁移：v2 新增 /rules，读写端点封装 modules.ai_skills（规则由人维护）。
  '83_分析规则库.py': {
    to: '/rules',
    note: '已迁移（2026-12-06）：/rules 承接规则列表、场景预览（compose_prompt 原文）、新增规则、启停开关、删除二次确认、恢复内置默认二次确认；规则存本地 data/ai_skills.json，人维护、模型不自动改写；与 v1 一致不提供在线改写规则内容入口；规则只约束分析方式、不代替输入数据',
  },
  // 2026-12-06 迁移：v2 新增 /quantagent，复用既有后台任务通道（quant_research）
  // 与 GET /read/quantagent-flow 阶段元信息。
  '25_QuantAgent投研.py': {
    to: '/quantagent',
    note: '已迁移（2026-12-06）：/quantagent 承接 ticker + 高级选项（引擎/FinBrowser/FinRAG/人工复核）发起后台 quant_research 任务，轮询进度条/各 Agent 状态/实时日志，成功态渲染最终结论、目标价/止损、多首席辩论、技术/基本面/舆情/风控四报告、FinRAG 记忆、执行轨迹与运行提示；阶段元信息走 GET /read/quantagent-flow（复用 modules.quantagent.progress）；无 LLM Key 时后端走规则引擎，报告字段缺失显「—」不补 0',
  },
  // 2026-12-06 迁移：v2 新增 /voice-events，上传 → ASR → 确定性规则标注 → 用户隔离存档。
  '87_语音事件.py': {
    to: '/voice-events',
    note: '已迁移（2026-12-06）：/voice-events 承接上传音频（移动端可录音）→ ASR 转写 → 事件性质/时间敏感度/情绪倾向确定性标注 → 按登录用户隔离存档；支持附带股票代码写入事件追踪主表、清空历史二次确认；ASR 需支持 whisper 的端点，失败按 no_key/unsupported/error 如实降级且不落盘、不编造',
  },
  // 2026-12-06 迁移：v2 新增 /market-cube，分 tab 走 GET /read/market-cube（复用 modules.market_cube）。
  '17_市场魔方.py': {
    to: '/market-cube',
    note: '已迁移（2026-12-06）：/market-cube 承接全球（经济 8 卡 + 产业 24 卡）/ 日韩（韩综·韩产业·日综·日产业·亚洲·汇率）/ 有色（金银·LME 六金属·战略小金属占位）/ AI（产品+设备 18 卡）四 tab 与涨跌汇总；数据源为东财外盘商品/外汇、新浪全球指数与外汇、中美国债、Concept/行业池、腾讯 VIX；每路独立降级，单源失败显性「暂无数据」，不补 0、不编造；行情为加载时点快照',
  },
  // parity B：/breadth-divergence 已承接分化维度算法（日历热力 + 分化检测 + 双轴趋势）。
  '61_广度分化.py': { to: '/breadth-divergence', note: 'v2 由 /breadth-divergence 承接 modules/breadth_divergence.py 的日历热力、分化检测与趋势（真实离线广度序列）' },
  '58_连板龙头共振.py': { to: '/ladder' },
  // 市场数据
  '75_题材热点.py': { to: '/theme' },
  '76_实时强势榜.py': { to: '/strong' },
  '84_宏观数据.py': { to: '/macro-data' },
  '85_龙虎榜.py': { to: '/dragon-tiger' },
  // 2026-11-19 诚实标注：/predictions 是 prediction_log 校准日志 + 温度时序，
  // 与 v1 的静态投研圆桌交付物（本地 MD 报告 + 内嵌 HTML 仪表盘片段 + MD/HTML 双下载 + KPI 带）
  // 数据源不同。2026-11-21 parity 补批：/predictions 顶部新增「投研圆桌 · 静态报告」卡片，
  // 承接 v1 的 MD 正文 + 内嵌 HTML 仪表盘 + MD/HTML 双预览双下载（GET /api/v2/read/roundtable-report，
  // 白名单目录固定为 deliverables/stock-partner/2026-09-11/，KPI 带同款正则提取）。
  '64_投研圆桌.py': {
    to: '/predictions',
    note: '已承接（2026-11-21 parity 补批）：/predictions 是 prediction_log 校准日志 + 温度时序；v1 静态投研圆桌报告（deliverables/stock-partner/2026-09-11/ 的 MD 正文 + 内嵌 HTML 仪表盘 + MD/HTML 双下载 + KPI 带）由页面顶部静态报告卡承接（GET /api/v2/read/roundtable-report?format=meta|md|html）',
  },
  // 告警 / 系统 / 教学
  '74_告警引擎.py': { to: '/alerts' },
  '82_数据时效性看板.py': { to: '/ops', note: '以数据与运维状态视图承载' },
  '86_网页作品集.py': { to: '/webapps' },
  '93_系统配置.py': { to: '/settings' },
  '90_登录.py': { to: '/login', note: '账号密码登录 + 行情台（上证分时/今日推荐合并组件）+ 开放注册已实现（2026-11-21，POST /api/auth/register，注册成功不自动登录）；验证码登录依赖短信网关，v2 不做假功能' },
  '96_新手教程.py': { to: '/guide', note: '四步上手/模块导览/术语表/FAQ/主线/误区已移植；教学视频与 Streamlit 快捷键不适用未移植' },
  // W4-F · v1-only 收口（路径均已在 router.tsx 真实注册）
  '66_维度领先滞后矩阵.py': { to: '/matrix', note: '以有序对明细表承载（带符号 lag），样本下限比 v1 更严格' },
  // 92 用户管理（管理员专属）：v2 等价实现 /users，三 Tab（列表/创建/日志）+ 角色门控；
  // 与 v1 同源「不能删自己/初始 admin」规则；与交易无关，实盘交易红线不受影响。
  '92_用户管理.py': { to: '/users' },
  // 77 财报猎手：v2 等价实现 /financial-hunter，逐股票三表（income/balance/cash）切换深挖；
  // 非跨股筛选器（v2 暂无跨股财报筛选端点），页面如实说明。
  // 2026-12-05 勘测纠偏：v1 77 本身只有业绩预告扫描（报告期 / 最小变动幅度 / 信号级别），
  // 没有「任意财务字段组合查询」；v2 已完整承接，不再列为缩水页。
  '77_财报猎手.py': { to: '/financial-hunter', note: 'v1 77 本身只有业绩预告扫描（报告期/最小变动幅度/信号级别），v2 已完整承接该跨股筛选（GET /api/v2/read/earnings-hunter，封装 modules.financial_hunter.scan，best-effort，available=false 原文透出）+ 个股一键研报（/stock-report）+ 逐股三表深挖；v1 无任意财务字段组合查询，故不属缺口' },
  '81_自然语言选股.py': { to: '/stock/screener', note: 'v2 已承接语义解析层 + 执行链路（POST /api/v2/nl-screen/execute：候选池三级降级取数 → 条件过滤 → 二道闸排雷，available=false 原文透出）；执行依赖联网取数，离线环境仍只展示解析（能力边界非故障）' },
  // 73 自定义看板：parity B 新增服务端持久化 PUT /api/v2/read/user-dashboard（v2 组件 id，保序），
  // localStorage 仍作即时本地态；深链 ?widgets= 只读覆盖不回写。
  // 2026-12-05 B4：补齐 v1 的市场状态机 / 连板梯队 / 涨停炸板统计，组件数升为 8，
  // 成为 v1 六块的超集（v1 温度/仓位由快照组件承接、中位涨跌由广度组件承接，另加荐股/事件/回测）。
  '73_自定义看板.py': { to: '/dashboard-custom', note: '服务端偏好写已承接（PUT user-dashboard，v2 组件 id）；B4 补齐 v1 的市场状态机/连板梯队/涨停炸板统计，现 8 个组件为 v1 六块超集（温度/仓位由快照承接、中位涨跌由广度承接，另加荐股/事件/回测）' },
  // 95 数据导出：v2 等价实现 /export，仅浏览归档快照并导出原始 JSON（纯前端，无写能力）；
  // v1 的 CSV/Excel/PDF/ZIP/研报多格式导出尚未承接，note 如实声明。
  '95_数据导出.py': { to: '/export', note: 'v2 已承接多格式导出（GET /api/v2/read/export-bundle：7 数据集 best-effort → ZIP(全 CSV)/Excel 多 Sheet/PDF 中文摘要/JSON 预览）与一键研报（GET /api/v2/read/stock-report HTML/MD）；单数据集失败进 skipped 全清单，绝不补零' },
  // —— 以下为「已被现有 native 真实覆盖、此前误报为 data」的页，集中收口为 native（不新建页）——
  // 31/32 形态选股/智能选股：v2 等价实现 /recommend（每日荐股结果，只读展示）。
  // parity C：v1 31 的高级形态识别纯函数已后端化，/pattern-scan 真承接（不是荐股结果代偿）
  '31_形态选股.py': { to: '/pattern-scan', note: 'v2 由 /pattern-scan 承接 v1 的 MACD/均线/KDJ 金叉死叉与顶底背离纯函数算法（POST pattern-scan，单股失败 available=false 原样透出）' },
  // 2026-12-06 迁移：v2 新增 /smart-screener，走 POST /read/screener-run + GET /read/sector-list。
  '32_智能选股.py': {
    to: '/smart-screener',
    note: '已迁移（2026-12-06）：/smart-screener 承接 v1 的 12 策略（ROE/MACD/高股息/低估值/成长/长期低位/放量/趋势/形态/布林带下轨/筹码集中/现金流质量）+ AND/OR/SCORE 组合 + 股票池三选一（自选/板块/全市场前 N）+ 高级阈值；结果渲染前统一二道闸（高危标的不进入结果）；自选股由后端按登录用户读取，不信任客户端传码；缺失/失败如实原因，不补 0',
  },
  // 2026-12-05 B5 抽检后按老板指示降级 v1-only：/recommend 只是每日荐股结果，
  // 不是 v1 32 的 11 策略选股器，不能继续标 native。
  // '32_智能选股.py' 已移入 V1_ONLY。
  // 34 体检扫描：v2 等价实现 /stock/six-dim（六维评分），非新建页。
  // 2026-12-05 B5 整改：v1 34 的批量体检已并入 /watch 的「批量体检（六维评分）」面板，
  // 复用 /stock/six-dim 同一端点，最多扫描 20 只，缺失维如实标注。
  '34_体检扫描.py': {
    to: '/watch',
    note: '已迁移：v1 34 的批量一键体检并入 /watch「批量体检（六维评分）」面板，复用 /api/v2/read/six-dim，最多扫描 20 只；缺失维如实标注，不补 0',
  },
  // 47 价格预警：v2 等价实现 /alerts，四类价格预警 CRUD 已承接。
  // 44 智能条件单涉及自动触发真实下单，属实盘红线，已移入 PINNED，绝不映射到 /alerts 冒充等价。
  '47_价格预警.py': { to: '/alerts', note: '四类价格预警（price/pattern/volume/announcement）创建/启停/删除已承接' },
  // 60 事件对比分析：v2 等价实现 /events（事件因子池只读展示）。
  // 2026-12-05 B5 整改：/events 已补「信号池 × 市场广度」对照（结论/明细/红盘率趋势），
  // 复用 modules.event_compare + breadth_divergence；
  // 2026-12-05 补全：公告速览由 GET /read/announcements 承接（日期/报告类型、类型分布 KPI、
  // 明细前 50 条；公告源失败 available=false，空结果 total=0 属真实数据）。
  '60_事件对比分析.py': {
    to: '/events',
    note: '已迁移：/events 含信号×广度对照（GET /read/event-compare）+ 公告速览（GET /read/announcements，日期/类型/limit，类型分布 KPI + 明细表；公告源失败诚实降级、空结果不报错）',
  },
  // parity B：/temperature-backtest 承接 modules/temperature_backtest.py 五档回测
  // （GET /api/v2/read/temperature-backtest，n<50 标低置信，available=false 透出 reason）。
  '63_温度回测.py': { to: '/temperature-backtest', note: 'v2 由 /temperature-backtest 承接五档温度历史回测（1/5 日红盘率回归）；与 /backtest 策略回测是不同能力' },
  // 94 消息中心：v2 等价实现 /alerts（告警日志只读展示）。
  '94_消息中心.py': { to: '/alerts' },
  // 98 仓位落地：v2 等价实现 /decision（今日决策快照），非新建页。
  '98_仓位落地.py': { to: '/decision' },
  // 16 财报日历：v2 等价实现 /earnings-calendar（新增只读端点，真实 akshare 披露日历）。
  '16_财报日历.py': {
    to: '/earnings-calendar',
    note: '已完整迁移（2026-12-08）：财报弹窗内嵌多期利润趋势（营业总收入/归母净利润/扣非净利润，与 /stock/fundamentals 同源同口径；缺失期不绘图、不补 0）',
  },
  // 91 我的：v2 等价实现 /me（账户+看板偏好），note 如实声明。
  '91_我的.py': { to: '/me', note: 'token 信息 / 登录历史 / 偏好设置持久化 / 头像 / 登出已承接' },
  // 2026-12-06 迁移：v2 新增 /decision-qa，走 GET /read/decision-qa（本地引擎）。
  '99_决策问答.py': {
    to: '/decision-qa',
    note: '已迁移（2026-12-06）：/decision-qa 承接本地决策问答引擎的 6 个快捷问题 + 自由提问，回答只引用归档数据（当日快照/荐股/归档链）并附溯源；无数据如实 unavailable、意图不明给引导，不实时臆算、不依赖 LLM；建议 ≠ 交易',
  },
  // 2026-12-05 B5 抽检后按老板指示降级 v1-only：/review-notes 是复盘笔记，
  // 不是 v1 99 的本地决策问答引擎，不能继续标 native。
  // '99_决策问答.py' 已移入 V1_ONLY。
  // 65/67/68/69 离线可靠广度统计：v2 真页面（共用 /breadth-analytics，68 另按需取 /breadth-zseries）。
  '65_投机情绪周期时钟.py': { to: '/sentiment-clock' },
  '67_历史相似日聚类前向分布.py': { to: '/sentiment-clock', note: '2026-11-23 相似页重组：与 65/68/69 同走 /breadth-analytics，并入 /sentiment-clock「历史相似日」tab；旧路径 redirect' },
  '68_情绪拐点扫描器.py': { to: '/sentiment-clock', note: '2026-11-23 相似页重组：并入 /sentiment-clock「拐点扫描」tab；旧路径 redirect' },
  '69_温度持续期与回归时长.py': { to: '/sentiment-clock', note: '2026-11-23 相似页重组：并入 /sentiment-clock「温度持续期」tab；旧路径 redirect' },
  // 62 动量×广度共振：v2 等价实现 /momentum-resonance（离线广度统计真页面）。
  '62_动量广度共振.py': { to: '/sentiment-clock', note: '2026-11-23 相似页重组：并入 /sentiment-clock「动量共振」tab；旧路径 redirect' },
  // 70 涨停复盘×龙头识别：v2 等价实现 /limit-up-review（实时涨停池，联网不可用诚实降级）。
  '70_涨停复盘.py': { to: '/limit-up-review' },
  // 50 市场情绪·温度计：v2 等价实现 /market-sentiment（实时市场驱动力，单源失败优雅降级）。
  '50_市场情绪.py': { to: '/market-sentiment' },
  // —— 本批双向失真纠正：以下两页 v2 已完整实现，此前被低估为 pinned，纠正为 native ——
  // 53 星辰 AI：多会话 CRUD / 四种回应风格 / 问题分析卡 / 追问 chips / 模型徽标 /
  // Markdown+JSON 导出 / 取消生成已承接；模型分层路由选择器与轮询由 React 等价替代。
  // 2026-12-05 B4 补齐：会话归档分组（7 天内 / 更早）、导出 300s 缓存、
  // 清空当前对话二次确认、多会话 404 回退旧历史并自愈落库。
  '53_星辰AI.py': { to: '/xingchen', note: 'v2 多会话 CRUD / 四种回应风格 / 问题分析卡 / 追问 chips / 模型徽标 / Markdown+JSON 导出 / 取消生成已承接；B4 补齐归档分组（7 天内/更早）、导出 300s 缓存、清空二次确认、多会话 404 自愈落库；模型分层路由与轮询在 v2 由 React 等价替代' },
  // 52 股吧：列表/详情/发帖/评论/点赞/删除/按股票筛选已承接，后端同为 /api/forum；
  // 旧 pinned 注记「社区抓取，低频遗留」失实 —— 52 页明写纯前端聚合走后端 /api/forum，后端为完整 CRUD。
  '52_股吧.py': { to: '/forum', note: 'v2 列表/详情/发帖/评论/点赞/删除/按股票筛选已承接，后端同为 /api/forum；失实更正：旧 PINNED 注记「社区抓取，低频遗留，留 v1」有误，pages/52_股吧.py:6 明写纯前端聚合走后端 /api/forum，backend/api/forum_routes.py 为完整 CRUD，非抓取遗留' },
}

/** ② 无等价页面，但有真实只读端点可查看的关联数据（不是等价功能，页面会明示）。
 *  注：本档仅保留 v2 确无完整页面的页；已有等价 v2 页面的（如 10/35/84/85 等）
 *  已升级到 NATIVE，不再列入此处。 */
const DATA: Record<string, { path: string; label: string }> = {}

/** ③ v1 保留（永久不迁 v2）：2026-12-06 老板明确授权接入真实下单后，本档已清空。
 *  43/44 已迁入 native（/real-trading、/cond-orders）；资金安全边界改由后端强制：
 *  live_mode 默认 false、sim 不得开 live、execute_order 风控 + 订单流水，前端 live 下单二次确认。 */
const PINNED: Record<string, { note: string }> = {
  // 13 市场强弱已于 2026-12-06 迁移至 native /market-strength（见 NATIVE 段），不再 pinned。
  // 15 市场驱动力已于 2026-11-19 迁移至 native（2026-11-22 并入 /market-sentiment tab，见 NATIVE 段），不再 pinned。
  // 33 ETF 筛选已于 2026-12-06 迁移至 native /etf-screener（见 NATIVE 段），不再 pinned。
  // 83 分析规则库已于 2026-12-06 迁移至 native /rules（见 NATIVE 段），不再 pinned。
  // 43/44 已于 2026-12-06 经老板明确授权迁入 native（/real-trading、/cond-orders），PINNED 清空。
}

/** ④ v2 尚未迁移、计划迁移（B5 抽检后按老板指示降级的页）。
 *  2026-12-06 起 32/99 已迁入 native（/smart-screener、/decision-qa），本档暂为空。 */
const V1_ONLY: Record<string, { note: string }> = {}

export function mappingOf(page: V1Page): V2Mapping {
  const n = NATIVE[page.file]
  if (n) return { status: 'native', to: n.to, note: n.note }
  const d = DATA[page.file]
  if (d) {
    return {
      status: 'data',
      dataPath: d.path,
      dataLabel: d.label,
      note: 'v2 暂无等价页面；此处仅查看关联的只读数据，不等同于该功能',
    }
  }
  const p = PINNED[page.file]
  if (p) return { status: 'v1-pinned', note: p.note }
  const v = V1_ONLY[page.file]
  if (v) return { status: 'v1-only', note: v.note }
  return { status: 'v1-only', note: 'v2 尚未迁移，请从 v1 打开' }
}

/** 四档数量由真实清单实时统计（不写死数字，防止清单增删后 UI 说谎）。 */
export function statusCounts(): Record<V2Status, number> {
  const out: Record<V2Status, number> = { native: 0, data: 0, 'v1-only': 0, 'v1-pinned': 0 }
  for (const p of V1_PAGES) out[mappingOf(p).status] += 1
  return out
}

/** 守卫用：所有 native 目标必须是 NAV/路由里真实存在的路径（由调用方校验）。 */
export const NATIVE_TARGETS: readonly AppPath[] = Array.from(
  new Set(Object.values(NATIVE).map((v) => v.to)),
)

/** 守卫用：登记在 NATIVE / PINNED / V1_ONLY 的文件名（校验 key 合法性、无跨档重复）。 */
export const NATIVE_FILES: readonly string[] = Object.keys(NATIVE)
export const PINNED_FILES: readonly string[] = Object.keys(PINNED)
export const V1_ONLY_FILES: readonly string[] = Object.keys(V1_ONLY)
