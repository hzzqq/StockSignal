/**
 * W4-B · 深链参数归一（纯函数，路由与单测共用）。
 *
 * 这是解决 E2E 范式冲突的关键：validateSearch 与纯函数单测都调这里，
 * 页面纯组件不依赖 RouterProvider 也能被 <Providers> 独立渲染。
 *
 * 真值依据：
 *  - v1 旧页分段值「⚡ 快速选取 / 🔬 深度分析」(pages/24_个股研究.py:37-40) 已随 v1 退役；
 *    现在 view 只接受 'quick' / 'deep' 两个显式值。
 *  - IA-MIGRATION.md §3.2 把「只带 pick_stock」一律映射 deep 属规划态错误，已更正。
 *
 * 诚实红线：view 缺/非法 → 明确常量 'quick'；code 非 6 位 → 不写 code 键，
 * 禁 `?? ''` / `?? 0` 兜底（空串会伪装成合法输入）。
 */
export type ResearchView = 'quick' | 'deep'

/** 归一后的深链结果（view 必有值，code 可缺省）。 */
export type ResearchSearch = {
  view: ResearchView
  code?: string
}

/** 路由 validateSearch 的输出类型：全字段 optional，避免 AppShell 泛化 <Link> 因 search 必填而 tsc 失败。 */
export type ResearchRouteSearch = { view?: ResearchView; code?: string }

const CODE_RE = /^\d{6}$/

function pickCode(raw: unknown): string | undefined {
  return typeof raw === 'string' && CODE_RE.test(raw) ? raw : undefined
}

function withCode(view: ResearchView, code: string | undefined): ResearchSearch {
  return code === undefined ? { view } : { view, code }
}

/** /stock/research?view=...&code=... → 归一。缺/非法 view → quick；code 非 6 位 → 不写键。 */
export function resolveResearchSearch(raw: Record<string, unknown>): ResearchSearch {
  const view: ResearchView = raw.view === 'deep' ? 'deep' : 'quick'
  return withCode(view, pickCode(raw.code))
}

// resolveLegacySearch（/legacy?hub_gyj_view=...&pick_stock=... → 归一）已随 v1 退役
// 与 /legacy 兼容层一并删除（B6）：旧 v1 URL 不再有映射入口。

// ═══════════════════ W4-C · 多股对比深链（/stock/compare）══════════════════
// 与上面同范式：纯函数、路由 validateSearch 与单测共用；codes 逗号字符串在组件内解析，
// 故这里只负责把原始 search 归一成 {codes?: string[]; period?: string}。
// 诚实红线：非 6 位 code 过滤掉（不写进数组）；period 非 daily/weekly/monthly → undefined。

/** /stock/compare 归一后的深链结果（codes 为已过滤的 6 位码数组，可缺省）。 */
export type CompareRouteSearch = { codes?: string[]; period?: string }

const COMPARE_CODE_RE = /^\d{6}$/
const COMPARE_PERIODS = ['daily', 'weekly', 'monthly'] as const

/** ?codes=600519,000001&period=daily → {codes:['600519','000001'], period:'daily'}。 */
export function resolveCompareSearch(raw: Record<string, unknown>): CompareRouteSearch {
  const codesRaw = raw.codes
  let codes: string[] | undefined
  if (typeof codesRaw === 'string') {
    const arr = Array.from(
      new Set(
        codesRaw
          .split(',')
          .map((s) => s.trim())
          .filter((c) => COMPARE_CODE_RE.test(c)),
      ),
    )
    if (arr.length > 0) codes = arr
  }
  const periodRaw = raw.period
  const period =
    typeof periodRaw === 'string' && (COMPARE_PERIODS as readonly string[]).includes(periodRaw)
      ? periodRaw
      : undefined
  const out: CompareRouteSearch = {}
  if (codes) out.codes = codes
  if (period) out.period = period
  return out
}

// ═══════════════════ T-1333 · 出边序列化（把当前视图写回 URL）═══════════════════
// 背景：入边（打开链接还原视图）早就有了，但页面里改完代码 / 视图 / 区间后 URL 不变，
// 用户复制地址发给别人，对方看到的还是旧视图——「可分享」只成立了一半。
// 这里做成与 resolve* 对偶的纯函数：**非法值一律不写键**（不把 `?code=` 这种空壳塞进地址栏）。

/** 组件状态 → /stock/research 的 search。code 非 6 位时不写键（不写空壳）。 */
export function serializeResearchSearch(
  view: ResearchView,
  code?: string,
): ResearchRouteSearch {
  return withCode(view, pickCode(code))
}

/** 组件状态 → /stock/compare 的 search。非 6 位码过滤、去重保序；period 非法不写。 */
export function serializeCompareSearch(
  codes: string[],
  period?: string,
): { codes?: string; period?: string } {
  const arr = Array.from(new Set(codes.filter((c) => COMPARE_CODE_RE.test(c))))
  const out: { codes?: string; period?: string } = {}
  if (arr.length > 0) out.codes = arr.join(',')
  if (period !== undefined && (COMPARE_PERIODS as readonly string[]).includes(period)) {
    out.period = period
  }
  return out
}

// ═══════════════════ 16 财报日历（?market=...&period=...）═══════════════════
// v1 16 页用 session_state 记市场/报告期，会话结束即丢；v2 改成 URL 可分享，
// 且报告期是「年报 + 年份」，格式非法一律不写键，交给页面回落当前披露窗口。

// 市场白名单必须与后端 earnings_calendar 逐值对齐（akshare 披露日历只覆盖沪深京三市）。
// T-1357：此前多放了一个「北交所」——URL 放行、后端静默回落沪深京、页面上又没有这个选项，
// 下拉空白且看的其实是别的市场。非法值现在直接不写键（后端也会 400）。
export const EARNINGS_MARKETS = ['沪深京', '沪市', '深市'] as const
export type EarningsMarket = (typeof EARNINGS_MARKETS)[number]

// T-1340：页面级 ?market=&period= 在 T-1333 已接；这里补弹窗层——
// 行点击打开的「个股财报详情」与三表 tab 原本只活在本机状态，分享不出去。
export const EARNINGS_REPORTS = ['income', 'balance', 'cash'] as const
export type EarningsReport = (typeof EARNINGS_REPORTS)[number]

export type EarningsRouteSearch = {
  market?: EarningsMarket
  period?: string
  /** 弹窗正在看的个股（6 位）；缺省=没开弹窗。 */
  code?: string
  /** 三表 tab；默认 income 不写键，且无 code 时不写（否则地址栏漂着一个孤立的 report）。 */
  report?: Exclude<EarningsReport, 'income'>
}

const PERIOD_RE = /^\d{4}年报$/

/** ?market=沪市&period=2025年报&code=600519&report=balance → 归一；非法值不写键。 */
export function resolveEarningsSearch(raw: Record<string, unknown>): EarningsRouteSearch {
  const out: EarningsRouteSearch = {}
  if (typeof raw.market === 'string' && (EARNINGS_MARKETS as readonly string[]).includes(raw.market)) {
    out.market = raw.market as EarningsMarket
  }
  if (typeof raw.period === 'string' && PERIOD_RE.test(raw.period)) out.period = raw.period
  const code = pickCode(raw.code)
  if (code !== undefined) out.code = code
  if (
    typeof raw.report === 'string' &&
    (EARNINGS_REPORTS as readonly string[]).includes(raw.report) &&
    raw.report !== 'income'
  ) {
    out.report = raw.report as Exclude<EarningsReport, 'income'>
  }
  return out
}

/** 组件状态 → /earnings-calendar 的 search；非法值不写键，report 缺归属个股时也不写。 */
export function serializeEarningsSearch(
  market?: string,
  period?: string,
  code?: string,
  report?: string,
): EarningsRouteSearch {
  const out = resolveEarningsSearch({ market, period, code, report })
  if (out.code === undefined) delete out.report
  return out
}

// ═══════════════════ T-1334 · 50 市场情绪（?days=...）═══════════════════
// v1 50 页用 session_state 记回溯天数；v2 只有组件内 useState，刷新即回默认。
// 合法域以后端为准（days 须为 1~1200 的整数，超界 400）：SENTIMENT_DAYS 只是下拉快捷档位，
// 不是合法域。T-1358 前只认这 6 档，?days=365 这类后端能算的合法天数会被静默丢成 180。
//
// T-1338 · 15 市场驱动力并入本页 tab 后，tab 选择存在 sessionStorage（换人打开链接、
// 换个浏览器都看不到同一视图）→ 加 ?tab=drivers。默认 tab 是情绪温度计，不写键。

export const SENTIMENT_DAYS = [90, 180, 250, 500, 750, 1200] as const
export const SENTIMENT_DAYS_MIN = 1
export const SENTIMENT_DAYS_MAX = 1200

export const SENTIMENT_TABS = ['sentiment', 'drivers'] as const
export type SentimentTab = (typeof SENTIMENT_TABS)[number]

export type SentimentRouteSearch = {
  days?: number
  /** 只有 'drivers' 会被写进 URL：默认的「情绪温度计」不占地址栏。 */
  tab?: Exclude<SentimentTab, 'sentiment'>
}

export function resolveSentimentSearch(raw: Record<string, unknown>): SentimentRouteSearch {
  const out: SentimentRouteSearch = {}
  const v = typeof raw.days === 'string' ? Number(raw.days) : raw.days
  if (
    typeof v === 'number' &&
    Number.isInteger(v) &&
    v >= SENTIMENT_DAYS_MIN &&
    v <= SENTIMENT_DAYS_MAX
  ) {
    out.days = v
  }
  if (
    typeof raw.tab === 'string' &&
    (SENTIMENT_TABS as readonly string[]).includes(raw.tab) &&
    raw.tab !== 'sentiment'
  ) {
    out.tab = raw.tab as Exclude<SentimentTab, 'sentiment'>
  }
  return out
}

export function serializeSentimentSearch(
  days?: number,
  tab?: string,
): SentimentRouteSearch {
  return resolveSentimentSearch({ days, tab })
}

// ═══════════════════ 通用单只标的（?code=...）═══════════════════
// 23 事件追踪等「一次只看一只票」的页面共用；非法码不写键，
// 与 /stock/fundamentals、/financial-hunter 的内联写法同语义（那两处保持原状不动）。

export type CodeRouteSearch = { code?: string }

export function resolveCodeSearch(raw: Record<string, unknown>): CodeRouteSearch {
  const code = pickCode(raw.code)
  return code === undefined ? {} : { code }
}

export function serializeCodeSearch(code?: string): CodeRouteSearch {
  return resolveCodeSearch({ code })
}

// ═══════════════════ T-1335 · 13 市场强弱（?window=...）═══════════════════
// 只暴露「区间」这一个真正影响读图的维度：序列勾选依赖后端当日返回的 series keys，
// 写进 URL 会随数据源变动失效；均线周期/类型属个人看图习惯，默认值即可。
// 区间必须落在页面按钮组真实存在的档位上，其它值不写键（避免地址栏出现后端不认的窗口）。

export const STRENGTH_WINDOWS = [30, 60, 90, 180] as const
export type StrengthWindow = (typeof STRENGTH_WINDOWS)[number]
export type StrengthRouteSearch = { window?: StrengthWindow }

export function resolveStrengthSearch(raw: Record<string, unknown>): StrengthRouteSearch {
  const v = typeof raw.window === 'string' ? Number(raw.window) : raw.window
  return typeof v === 'number' && (STRENGTH_WINDOWS as readonly number[]).includes(v)
    ? { window: v as StrengthWindow }
    : {}
}

export function serializeStrengthSearch(windowSize?: number): StrengthRouteSearch {
  return resolveStrengthSearch({ window: windowSize })
}

// ═══════════════════ T-1336 · 30 策略回测（?ticker=&start=&end=&strategy=）═══════════════════
// 回测是「填表 → 运行」式页面：URL 只表达**已运行出结果的那次参数**（点「运行回测」才回写），
// 不表达表单草稿——否则改个日期就导航一次，且打开链接时地址栏与画面也对不上。
// 诚实红线：日期必须是真实存在的 YYYY-MM-DD（2026-02-30 拒收），策略必须在白名单内，
// 非法值一律不写键。

export const BACKTEST_STRATEGIES = [
  'multi_factor',
  'ma_cross',
  'event_driven',
  'dual_trend',
] as const
export type BacktestStrategy = (typeof BACKTEST_STRATEGIES)[number]

export type BacktestRouteSearch = {
  ticker?: string
  start?: string
  end?: string
  strategy?: BacktestStrategy
}

const DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/

/** 只认日历上真实存在的日期，不做时区换算（输入框本来就是本地日期字符串）。 */
function pickDate(raw: unknown): string | undefined {
  if (typeof raw !== 'string') return undefined
  const m = DATE_RE.exec(raw)
  if (!m) return undefined
  const y = Number(m[1])
  const mo = Number(m[2])
  const d = Number(m[3])
  const dt = new Date(Date.UTC(y, mo - 1, d))
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === mo - 1 && dt.getUTCDate() === d
    ? raw
    : undefined
}

export function resolveBacktestSearch(raw: Record<string, unknown>): BacktestRouteSearch {
  const out: BacktestRouteSearch = {}
  const ticker = pickCode(raw.ticker)
  if (ticker !== undefined) out.ticker = ticker
  const start = pickDate(raw.start)
  if (start !== undefined) out.start = start
  const end = pickDate(raw.end)
  if (end !== undefined) out.end = end
  if (
    typeof raw.strategy === 'string' &&
    (BACKTEST_STRATEGIES as readonly string[]).includes(raw.strategy)
  ) {
    out.strategy = raw.strategy as BacktestStrategy
  }
  return out
}

/** 已运行参数 → /backtest 的 search；缺省/非法字段不写键。 */
export function serializeBacktestSearch(p: {
  ticker?: string
  start?: string
  end?: string
  strategy?: string
}): BacktestRouteSearch {
  return resolveBacktestSearch(p)
}

// ═══════════════════ T-1337 · 14 智能盯盘（?flow=&alert=）═══════════════════
// v1 14 页把「资金方向筛选」「只看预警」放在 session_state，关掉页面就丢；
// v2 迁过来时这两项控件本身也没做（页面只有全量表格），所以本轮先补筛选再接深链。
// 名称筛选是临时找票手段、且自选股本来就只有几十只，不进 URL。

export const WATCH_FLOWS = ['all', 'in', 'out'] as const
export type WatchFlow = (typeof WATCH_FLOWS)[number]

export type WatchRouteSearch = { flow?: Exclude<WatchFlow, 'all'>; alert?: boolean }

/** ?flow=in|out&alert=1 → 归一；flow=all / 非法档位 / alert 非真值一律不写键。 */
export function resolveWatchSearch(raw: Record<string, unknown>): WatchRouteSearch {
  const out: WatchRouteSearch = {}
  if (
    typeof raw.flow === 'string' &&
    (WATCH_FLOWS as readonly string[]).includes(raw.flow) &&
    raw.flow !== 'all'
  ) {
    out.flow = raw.flow as Exclude<WatchFlow, 'all'>
  }
  if (raw.alert === true || raw.alert === 'true' || raw.alert === '1') out.alert = true
  return out
}

export function serializeWatchSearch(flow?: string, onlyAlert?: boolean): WatchRouteSearch {
  return resolveWatchSearch({ flow, alert: onlyAlert })
}

// ═══════════════════ T-1341 · 17 市场魔方（?tab=）═══════════════════
// 五个 tab（全球/日韩/有色/AI/设置）原本只活在本机 useState：把「有色」发给别人，
// 对方落地永远是「全球」。默认 global 不写键，保持地址栏干净。
// 白名单须与 @/api/schemas/read 的 MARKET_CUBE_TABS 一致（deeplink 测试逐值核对，
// 防止后端新增 tab 后深链静默失效）。

export const MARKET_CUBE_TABS = ['global', 'korea', 'metals', 'ai', 'settings'] as const
export type MarketCubeTabKey = (typeof MARKET_CUBE_TABS)[number]

export type MarketCubeRouteSearch = { tab?: Exclude<MarketCubeTabKey, 'global'> }

export function resolveMarketCubeSearch(raw: Record<string, unknown>): MarketCubeRouteSearch {
  return typeof raw.tab === 'string' &&
    (MARKET_CUBE_TABS as readonly string[]).includes(raw.tab) &&
    raw.tab !== 'global'
    ? { tab: raw.tab as Exclude<MarketCubeTabKey, 'global'> }
    : {}
}

export function serializeMarketCubeSearch(tab?: string): MarketCubeRouteSearch {
  return resolveMarketCubeSearch({ tab })
}

// ═══════════════════ T-1342 · 65 广度情绪实验室（?tab=&window=）═══════════════════
// /sentiment-clock 实为 5 tab 聚合页（情绪时钟 / 温度持续期 / 历史相似日 / 拐点扫描 / 动量共振），
// tab 只存 sessionStorage；情绪时钟的时间窗口又直接决定后端取数区间（非法值后端 400）。
// 两处都只活在本机 → 把「拐点扫描」或「近 750 日时钟」发给别人，落地永远回到默认视图。
// 规则：默认 tab=clock 不写键；window 只在 clock 下写（其它视图不读它，避免 ?tab=similar&window=750 废键）。

export const BREADTH_LAB_TABS = ['clock', 'duration', 'similar', 'inflection', 'momentum'] as const
export type BreadthLabTab = (typeof BREADTH_LAB_TABS)[number]

export const SENTIMENT_CLOCK_WINDOWS = [60, 120, 250, 750, 2000] as const
export type SentimentClockWindow = (typeof SENTIMENT_CLOCK_WINDOWS)[number]

export type BreadthLabRouteSearch = {
  tab?: Exclude<BreadthLabTab, 'clock'>
  window?: SentimentClockWindow
}

export function resolveBreadthLabSearch(raw: Record<string, unknown>): BreadthLabRouteSearch {
  const out: BreadthLabRouteSearch = {}
  if (
    typeof raw.tab === 'string' &&
    (BREADTH_LAB_TABS as readonly string[]).includes(raw.tab) &&
    raw.tab !== 'clock'
  ) {
    out.tab = raw.tab as Exclude<BreadthLabTab, 'clock'>
  }
  const w = typeof raw.window === 'string' ? Number(raw.window) : raw.window
  if (typeof w === 'number' && (SENTIMENT_CLOCK_WINDOWS as readonly number[]).includes(w)) {
    out.window = w as SentimentClockWindow
  }
  return out
}

/** 容器状态 → search；window 只在 clock（即不写 tab）时保留，避免与其它视图配出废键。 */
export function serializeBreadthLabSearch(
  tab?: string,
  windowSize?: number,
): BreadthLabRouteSearch {
  const out = resolveBreadthLabSearch({
    tab: tab === 'clock' ? undefined : tab,
    window: windowSize,
  })
  if (out.tab !== undefined) delete out.window
  return out
}

// ═══════════════════ T-1344 · 70 涨停复盘（?date=YYYYMMDD）═══════════════════
// 复盘日期决定取哪一个交易日的涨停池，原本只在本机 useState：把「11-06 的复盘」
// 发给别人，对方落地是「最近交易日」。URL 只表达**已查询**的日期（输入草稿不写）；
// 非 8 位或日历上不存在的日期（如 20260231）一律不写键。

export type LimitUpRouteSearch = { date?: string }

const YMD_RE = /^(\d{4})(\d{2})(\d{2})$/

/** 只认真实存在的 YYYYMMDD，不做时区换算。 */
function pickYmd(raw: unknown): string | undefined {
  if (typeof raw !== 'string') return undefined
  const m = YMD_RE.exec(raw)
  if (!m) return undefined
  const y = Number(m[1])
  const mo = Number(m[2])
  const d = Number(m[3])
  const dt = new Date(Date.UTC(y, mo - 1, d))
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === mo - 1 && dt.getUTCDate() === d
    ? raw
    : undefined
}

export function resolveLimitUpSearch(raw: Record<string, unknown>): LimitUpRouteSearch {
  const d = pickYmd(raw.date)
  return d === undefined ? {} : { date: d }
}

export function serializeLimitUpSearch(date?: string): LimitUpRouteSearch {
  return resolveLimitUpSearch({ date })
}

// ═══════════════════ T-1345 · 20 事件因子池（?ann_date=&ann_type=）═══════════════════
// 页面内「公告速览」的日期与报告类型只在本机 useState：分享「12-01 的财务报告」给别人，
// 对方落地是「服务器当天 + 重大事项」。参数带 ann_ 前缀，避免与其它页的 date/type 混淆。
// 诚实红线：ann_date 必须是真实存在的 YYYY-MM-DD；ann_type 只认后端支持的 7 个真实类型
// （本地兜底的「全部」后端不认，不写进 URL）；默认「重大事项」不写键。

export const ANNOUNCEMENT_TYPES = [
  '重大事项',
  '财务报告',
  '融资公告',
  '风险提示',
  '资产重组',
  '信息变更',
  '持股变动',
] as const
export type AnnouncementType = (typeof ANNOUNCEMENT_TYPES)[number]

export type AnnouncementsRouteSearch = {
  ann_date?: string
  ann_type?: AnnouncementType
}

export function resolveAnnouncementsSearch(
  raw: Record<string, unknown>,
): AnnouncementsRouteSearch {
  const out: AnnouncementsRouteSearch = {}
  const d = pickDate(raw.ann_date)
  if (d !== undefined) out.ann_date = d
  if (
    typeof raw.ann_type === 'string' &&
    (ANNOUNCEMENT_TYPES as readonly string[]).includes(raw.ann_type) &&
    raw.ann_type !== '重大事项'
  ) {
    out.ann_type = raw.ann_type as AnnouncementType
  }
  return out
}

/** 组件状态 → search；非法日期/类型不写键，默认类型不写（地址栏保持干净）。 */
export function serializeAnnouncementsSearch(
  date?: string,
  type?: string,
): AnnouncementsRouteSearch {
  return resolveAnnouncementsSearch({ ann_date: date, ann_type: type })
}

// ═══════════════════ T-1347 · 27 选股框架（?q= 已提交的自然语言条件）═══════════════════
// 本页唯一可分享的状态是自然语言选股条件（选项栏是导航卡，不是页面状态）。
// 与 30 回测同范式：URL 只表达**已提交**（点了「解析」）的那句条件，不表达输入草稿——
// 否则每敲一个字就导航一次，打开链接时地址栏与画面也对不上。
// 诚实红线：后端 nl_screen 只做语义解析、不返回候选标的，所以 URL 里只放这句原话，
// 解析结论每次按后端真实返回重算，绝不存在 URL 里冒充已解析结果。
// 上限 200 字符：贴大段文本进输入框时不写进 URL，避免地址栏失控与分享链路截断。

export const SCREENER_QUERY_MAX = 200

export type ScreenerRouteSearch = { q?: string }

/** ?q= → 归一：trim 后为空 / 超长 / 非字符串一律不写键。 */
export function resolveScreenerSearch(raw: Record<string, unknown>): ScreenerRouteSearch {
  if (typeof raw.q !== 'string') return {}
  const q = raw.q.trim()
  if (q === '' || q.length > SCREENER_QUERY_MAX) return {}
  return { q }
}

export function serializeScreenerSearch(q?: string): ScreenerRouteSearch {
  return resolveScreenerSearch({ q })
}

// ═══════════════════ T-1348 · 28 智能选股（运行配置可分享）═══════════════════
// 本页没有「视图状态」：页面上的一切状态就是那次选股的**运行配置**（来源池 / 策略集合 /
// 组合方式 / 取前 N / 高级阈值），现在全活在本机 useState，把「我的自选 + 趋势∩低位前 30」
// 发给别人，对方落地是默认配置。与 30 回测同范式：URL 只表达**点过「开始选股」**的配置。
// 不同点：本页**不自动复跑**——全市场 + 基本面策略一次能跑几分钟，打开分享链接就扫全市场
// 会把用户机器和后端一起拖住，所以深链只回填表单，等用户自己点按钮。
// 不进 URL 的两类：workers（并发线程数）属本机性能旋钮、不改变命中集合；
// 板块列表/结果数据（每次按后端真实返回重算，URL 里不放冒充结果的字段）。
// 边界与后端 read_routes.screener_run 的 _int_in 同界（top_n 0..500 / limit 20..1500 /
// sector 1~50 字符）：URL 存的是**实际生效值**，不是手输的越界值。

export const SMART_SCREENER_STRATEGIES = [
  'roe',
  'macd',
  'dividend',
  'valuation',
  'growth',
  'low_position',
  'volume_surge',
  'trend',
  'pattern',
  'bollinger',
  'shareholder_concentration',
  'cashflow_quality',
] as const
export type SmartScreenerStrategy = (typeof SMART_SCREENER_STRATEGIES)[number]

/** 页面默认勾选的策略（表单初值与「adv 是否生效」共用这一处，防两处漂移）。 */
export const SMART_SCREENER_DEFAULT_STRATEGIES: readonly SmartScreenerStrategy[] = [
  'trend',
  'low_position',
  'macd',
  'roe',
]

export const SMART_SCREENER_SOURCES = ['watchlist', 'sector', 'market'] as const
export type SmartScreenerSource = (typeof SMART_SCREENER_SOURCES)[number]

export const SMART_SCREENER_MODES = ['and', 'or', 'score'] as const
export type SmartScreenerMode = (typeof SMART_SCREENER_MODES)[number]

/** 高级阈值默认值（与页面表单同源）：只有偏离默认值才写进 URL。 */
export const SMART_SCREENER_ADV_DEFAULTS: Record<string, number> = {
  'roe.roe_threshold': 15,
  'dividend.min_dv_ratio': 3,
  'valuation.max_pe': 25,
  'valuation.max_pb': 3,
  'growth.min_revenue_growth': 20,
  'growth.min_profit_growth': 20,
  'low_position.low_position_pct': 20,
  'volume_surge.volume_surge_ratio': 1.5,
  'trend.adx_min': 20,
}
export const SMART_SCREENER_TOP_N_DEFAULT = 50
export const SMART_SCREENER_LIMIT_DEFAULT = 250

export type SmartScreenerRouteSearch = {
  src?: Exclude<SmartScreenerSource, 'watchlist'>
  sector?: string
  limit?: number
  /** 规范顺序逗号分隔（顺序不随勾选顺序漂移）；空集不写。 */
  st?: string
  mode?: Exclude<SmartScreenerMode, 'and'>
  top?: number
  /** "策略键:值" 逗号分隔，只含偏离默认值的阈值。 */
  adv?: string
}

/** 整数裁剪到后端同界；非数值不写键。 */
function pickInt(raw: unknown, lo: number, hi: number): number | undefined {
  const n = typeof raw === 'string' ? Number(raw) : raw
  if (typeof n !== 'number' || !Number.isFinite(n)) return undefined
  return Math.min(hi, Math.max(lo, Math.trunc(n)))
}

/** 策略集合归一：丢未知键、去重、按白名单规范顺序输出。 */
function pickStrategies(raw: unknown): SmartScreenerStrategy[] {
  const list = Array.isArray(raw) ? raw : typeof raw === 'string' ? raw.split(',') : []
  const kept = new Set<string>()
  for (const item of list) {
    if (typeof item !== 'string') continue
    const key = item.trim()
    if ((SMART_SCREENER_STRATEGIES as readonly string[]).includes(key)) kept.add(key)
  }
  return SMART_SCREENER_STRATEGIES.filter((k) => kept.has(k))
}

/** "k:v,k:v" → 只保留已知阈值键 + 有限数值；其余静默丢弃（不猜、不补默认）。 */
export function parseSmartScreenerAdv(raw: unknown): Record<string, number> {
  const out: Record<string, number> = {}
  if (typeof raw !== 'string') return out
  for (const part of raw.split(',')) {
    const i = part.indexOf(':')
    if (i <= 0) continue
    const key = part.slice(0, i).trim()
    if (!(key in SMART_SCREENER_ADV_DEFAULTS)) continue
    const v = Number(part.slice(i + 1))
    if (!Number.isFinite(v)) continue
    out[key] = v
  }
  return out
}

/**
 * 阈值 → "k:v,k:v"：只写偏离默认值的，且所属策略必须在已选集合里
 * （未选策略的阈值后端直接忽略，写进 URL 就是废键）。
 */
export function formatSmartScreenerAdv(
  adv: Record<string, number> | undefined,
  strategies: readonly string[],
): string | undefined {
  if (!adv) return undefined
  const parts: string[] = []
  for (const [key, def] of Object.entries(SMART_SCREENER_ADV_DEFAULTS)) {
    if (!strategies.includes(key.slice(0, key.indexOf('.')))) continue
    const v = adv[key]
    if (typeof v !== 'number' || !Number.isFinite(v) || v === def) continue
    parts.push(`${key}:${v}`)
  }
  return parts.length > 0 ? parts.join(',') : undefined
}

export function resolveSmartScreenerSearch(
  raw: Record<string, unknown>,
): SmartScreenerRouteSearch {
  const out: SmartScreenerRouteSearch = {}
  if (raw.src === 'sector' || raw.src === 'market') out.src = raw.src
  const st = pickStrategies(raw.st)
  // 与默认集合完全相同（含顺序无关）就不写键：地址栏只留真正偏离默认的部分。
  const defaultSt = pickStrategies(SMART_SCREENER_DEFAULT_STRATEGIES)
  if (st.length > 0 && st.join(',') !== defaultSt.join(',')) out.st = st.join(',')
  if (raw.mode === 'or' || raw.mode === 'score') out.mode = raw.mode
  if (out.src === 'sector') {
    const sector = typeof raw.sector === 'string' ? raw.sector.trim() : ''
    if (sector.length > 0 && sector.length <= 50) out.sector = sector
  }
  if (out.src === 'market') {
    const limit = pickInt(raw.limit, 20, 1500)
    if (limit !== undefined && limit !== SMART_SCREENER_LIMIT_DEFAULT) out.limit = limit
  }
  const top = pickInt(raw.top, 0, 500)
  if (top !== undefined && top !== SMART_SCREENER_TOP_N_DEFAULT) out.top = top
  const adv = formatSmartScreenerAdv(
    parseSmartScreenerAdv(raw.adv),
    st.length > 0 ? st : SMART_SCREENER_DEFAULT_STRATEGIES,
  )
  if (adv !== undefined) out.adv = adv
  return out
}

/** 已运行的配置 → search；默认值/越界/空集一律不写键，地址栏只留真正偏离默认的部分。 */
export function serializeSmartScreenerSearch(cfg: {
  source?: string
  sector?: string
  limit?: number
  strategies?: readonly string[]
  mode?: string
  topN?: number
  adv?: Record<string, number>
}): SmartScreenerRouteSearch {
  const st = pickStrategies(cfg.strategies)
  return resolveSmartScreenerSearch({
    src: cfg.source,
    sector: cfg.sector,
    limit: cfg.limit,
    st: st.join(','),
    mode: cfg.mode,
    top: cfg.topN,
    adv: formatSmartScreenerAdv(cfg.adv, st),
  })
}

// ═══════════════════ T-1349 · 29 因子分析（分析参数可分享）═══════════════════
// 71 页因子分析的结论完全由「标的一篮子 + 哪个因子 + 回看天数 + 分层数 + 持有期」决定，
// 五个参数原先只在本机 useState：把「茅台/平安/宁德 × 5 日反转 × 250 日 × 5 层」发给别人，
// 对方落地是页面默认组合（20 日动量）。
// 与 30 回测同范式（GET 只读计算、成本低）：URL 只表达**点过「运行分析」**的那组参数，
// 并作为首屏参数直接出结果；表单草稿不写 URL。
// 边界与后端 read_routes.factor_analysis 同界：codes 逐个 6 位且 ≤50 只（后端超 50 直接 400）、
// days 20..1000、n_layers 2..10、forward 1..20；默认值（默认三只 / 250 / momentum / 5 / 1）不写键。

export const FACTOR_KEYS = ['momentum', 'reversal', 'volatility', 'turnover'] as const
export type FactorKey = (typeof FACTOR_KEYS)[number]

/** 因子中文名（下拉选项与结果标题共用这一处，防两处漂移）。 */
export const FACTOR_LABELS: Record<FactorKey, string> = {
  momentum: '20 日动量',
  reversal: '5 日反转',
  volatility: '20 日波动率',
  turnover: '20 日平均换手',
}

/** 后端在 codes 缺省时用的演示三只（URL 与表单共用的默认值）。 */
export const FACTOR_DEFAULT_CODES = ['600519', '000001', '300750'] as const
export const FACTOR_DEFAULT_DAYS = 250
export const FACTOR_DEFAULT_LAYERS = 5
export const FACTOR_DEFAULT_FORWARD = 1
export const FACTOR_MAX_CODES = 50

export type FactorRouteSearch = {
  codes?: string
  factor?: Exclude<FactorKey, 'momentum'>
  days?: number
  layers?: number
  forward?: number
}

/** 逗号分隔的 6 位代码：丢非法、去重保序、截到后端上限 50 只。 */
function pickFactorCodes(raw: unknown): string[] {
  const list = Array.isArray(raw) ? raw : typeof raw === 'string' ? raw.split(',') : []
  const out: string[] = []
  for (const item of list) {
    if (typeof item !== 'string') continue
    const code = item.trim()
    if (!CODE_RE.test(code) || out.includes(code)) continue
    out.push(code)
    if (out.length >= FACTOR_MAX_CODES) break
  }
  return out
}

export function resolveFactorSearch(raw: Record<string, unknown>): FactorRouteSearch {
  const out: FactorRouteSearch = {}
  const codes = pickFactorCodes(raw.codes)
  // 与后端缺省的三只完全相同就不写键（地址栏只留真正偏离默认的部分）。
  if (codes.length > 0 && codes.join(',') !== FACTOR_DEFAULT_CODES.join(',')) {
    out.codes = codes.join(',')
  }
  if (raw.factor === 'reversal' || raw.factor === 'volatility' || raw.factor === 'turnover') {
    out.factor = raw.factor
  }
  const days = pickInt(raw.days, 20, 1000)
  if (days !== undefined && days !== FACTOR_DEFAULT_DAYS) out.days = days
  const layers = pickInt(raw.layers, 2, 10)
  if (layers !== undefined && layers !== FACTOR_DEFAULT_LAYERS) out.layers = layers
  const forward = pickInt(raw.forward, 1, 20)
  if (forward !== undefined && forward !== FACTOR_DEFAULT_FORWARD) out.forward = forward
  return out
}

/** 已运行的参数 → search（字段名与 FactorAnalysisParams 对齐，避免调用点再映射一层）。 */
export function serializeFactorSearch(p: {
  codes?: readonly string[]
  factor?: string
  days?: number
  n_layers?: number
  forward?: number
}): FactorRouteSearch {
  return resolveFactorSearch({
    codes: p.codes,
    factor: p.factor,
    days: p.days,
    layers: p.n_layers,
    forward: p.forward,
  })
}

// ═══════════════════ T-1350 · 30 财报猎手（?code=&report=&period=&min_pct=&signals=&scanned=）═══════════════════
// 77 财报猎手有两块互相独立的可分享状态：
// ① 上半部逐股深挖：看哪只票（code）+ 看哪张报表（report）。原先只有 ?code= 入边、且完全不回写，
//    换股票/换报表地址栏都不动——把「茅台的资产负债表」发给别人，对方落地还是利润表。
// ② 下半部业绩预告扫描：报告期 + 最小变动幅度 + 信号级别 + 「是否已扫过」。
//    这块原先完全不在 URL 里，扫出来的跨股清单没法分享。
// 与 30 回测同范式：URL 只表达**已触发**的动作（点「扫描业绩预告」才写 scanned=1），
// 改了幅度还没点扫描的草稿不写 URL，避免每敲一个数字就导航一次。
// 边界与后端 backend/api/earnings_routes.py 同界：period 必须是季末 YYYYMMDD（0131 之类不行）、
// min_pct 越界后端直接 422 而**不是裁剪**（故越界值不写进 URL，免得记录一个从未成功运行的阈值）、
// signals 取值限后端五档。
// 空集特例：signals 全不选 ≠ 默认（后端 `if signals:` 才按信号过滤），空集必须写 signals=all
// 明确表达「不按信号级别过滤」——省略会被读成默认的「利好+偏多」，跑出不同结果。

export const FINANCIAL_REPORTS = ['income', 'balance', 'cash'] as const
export type FinancialReportKey = (typeof FINANCIAL_REPORTS)[number]

/** 与 @/api/schemas/earningsHunter 的 EARNINGS_SIGNAL_ORDER 逐值对齐（测试钉住）。 */
export const HUNTER_SIGNALS = ['利好', '偏多', '中性', '偏空', '利空'] as const
export type HunterSignal = (typeof HUNTER_SIGNALS)[number]
export const HUNTER_DEFAULT_SIGNALS: readonly HunterSignal[] = ['利好', '偏多']
/** 空集标记（= 不按信号级别过滤，与默认「利好+偏多」区分）。 */
export const HUNTER_SIGNALS_ALL = 'all'
export const HUNTER_MIN_PCT_MIN = -200
export const HUNTER_MIN_PCT_MAX = 200

const HUNTER_PERIOD_RE = /^\d{4}(0331|0630|0930|1231)$/

export type FinancialHunterRouteSearch = {
  code?: string
  report?: Exclude<FinancialReportKey, 'income'>
  period?: string
  min_pct?: number
  /** 逗号分隔的信号级别，或 all（空集）。 */
  signals?: string
  scanned?: boolean
}

/** 信号级别归一：默认「利好+偏多」不写；空集写 all；非法值整体丢弃（回落到默认）。 */
function pickHunterSignals(raw: unknown): string | undefined {
  if (raw === HUNTER_SIGNALS_ALL) return HUNTER_SIGNALS_ALL
  const list = Array.isArray(raw) ? raw : typeof raw === 'string' ? raw.split(',') : []
  const kept = new Set<string>()
  for (const item of list) {
    if (typeof item !== 'string') continue
    const s = item.trim()
    if ((HUNTER_SIGNALS as readonly string[]).includes(s)) kept.add(s)
  }
  if (kept.size === 0) return undefined
  const ordered = HUNTER_SIGNALS.filter((s) => kept.has(s))
  return ordered.join(',') === HUNTER_DEFAULT_SIGNALS.join(',') ? undefined : ordered.join(',')
}

export function resolveFinancialHunterSearch(
  raw: Record<string, unknown>,
): FinancialHunterRouteSearch {
  const out: FinancialHunterRouteSearch = {}
  const code = pickCode(raw.code)
  if (code !== undefined) out.code = code
  if (raw.report === 'balance' || raw.report === 'cash') out.report = raw.report
  if (typeof raw.period === 'string' && HUNTER_PERIOD_RE.test(raw.period)) {
    out.period = raw.period
  }
  const pct = typeof raw.min_pct === 'string' ? Number(raw.min_pct) : raw.min_pct
  if (
    typeof pct === 'number' &&
    Number.isFinite(pct) &&
    pct >= HUNTER_MIN_PCT_MIN &&
    pct <= HUNTER_MIN_PCT_MAX &&
    pct !== 0
  ) {
    out.min_pct = pct
  }
  const signals = pickHunterSignals(raw.signals)
  if (signals !== undefined) out.signals = signals
  if (raw.scanned === true || raw.scanned === '1' || raw.scanned === 'true') out.scanned = true
  return out
}

/** 页面状态 → search：与 resolve 同一套归一规则（回写与入边同源，不可能写出读不回的键）。 */
export function serializeFinancialHunterSearch(
  cfg: FinancialHunterRouteSearch,
): FinancialHunterRouteSearch {
  return resolveFinancialHunterSearch(cfg as Record<string, unknown>)
}

// ═══════════════════ T-1352 · 31 QuantAgent（?task= 回看报告 + 发起参数）═══════════════════
// 本页两块状态都只活在本机：① 后台任务 id（决定画面是「进度卡片」还是「完整报告」）
// ② 发起参数（代码 / 编排引擎 / FinBrowser / FinRAG / 强制人工复核）。
// 缺口实证：刷新一下页面，taskId 回到 null，已经跑完的报告直接消失，只能重新发起一次。
// 改法：`?task=<uuid>` 打开即轮询该任务（进行中显示进度、完成显示报告）；
// 发起成功后把「任务 id + 本次参数」一次写全，这样刷新/换设备都能回到同一份视图。
// 诚实红线：task id 由后端 uuid4 生成，只认 UUID 形状（后端不认的 id 不写键，避免制造 404 链接）；
// 任务按进程内存储，服务重启后旧链接会如实显示「任务不存在」，不伪造报告。
// 参数默认值（600519 / auto / 浏览器开 / RAG 开 / 不强制复核）不写键，地址栏只留偏离项。

export const QUANT_ENGINES = ['auto', 'crewai', 'langgraph', 'simple'] as const
export type QuantEngine = (typeof QUANT_ENGINES)[number]
export const QUANT_DEFAULT_TICKER = '600519'

const TASK_ID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export type QuantAgentRouteSearch = {
  task?: string
  ticker?: string
  engine?: Exclude<QuantEngine, 'auto'>
  /** 只在**关闭**时写（默认开启）。 */
  browser?: boolean
  /** 只在**关闭**时写（默认开启）。 */
  rag?: boolean
  /** 只在**开启**时写（默认关闭）。 */
  human?: boolean
}

function isOff(raw: unknown): boolean {
  return raw === false || raw === '0' || raw === 'false'
}

export function resolveQuantAgentSearch(raw: Record<string, unknown>): QuantAgentRouteSearch {
  const out: QuantAgentRouteSearch = {}
  if (typeof raw.task === 'string' && TASK_ID_RE.test(raw.task)) out.task = raw.task
  const ticker = pickCode(raw.ticker)
  if (ticker !== undefined && ticker !== QUANT_DEFAULT_TICKER) out.ticker = ticker
  if (
    typeof raw.engine === 'string' &&
    (QUANT_ENGINES as readonly string[]).includes(raw.engine) &&
    raw.engine !== 'auto'
  ) {
    out.engine = raw.engine as Exclude<QuantEngine, 'auto'>
  }
  if (isOff(raw.browser)) out.browser = false
  if (isOff(raw.rag)) out.rag = false
  if (raw.human === true || raw.human === '1' || raw.human === 'true') out.human = true
  return out
}

/** 页面状态 → search：默认值/非法值一律不写键（回写与入边同一套规则）。 */
export function serializeQuantAgentSearch(cfg: {
  task?: string | null
  ticker?: string
  engine?: string
  browser?: boolean
  rag?: boolean
  human?: boolean
}): QuantAgentRouteSearch {
  return resolveQuantAgentSearch({
    task: cfg.task ?? undefined,
    ticker: cfg.ticker,
    engine: cfg.engine,
    browser: cfg.browser === false ? '0' : undefined,
    rag: cfg.rag === false ? '0' : undefined,
    human: cfg.human === true ? '1' : undefined,
  })
}

// ═══════════════════ T-1353 · 32 决策问答（?q= 已提问的问题）═══════════════════
// 本页只有一处可分享状态：**已经问过**的那句话（question 驱动 useDecisionQa；
// history 只是本机最近 5 条，属浏览痕迹不进 URL）。
// 与 27 选股框架同范式：URL 只表达点过「提问」/点过快问按钮的那句，输入草稿不写。
// 诚实红线：回答由本地引擎按「当日快照 + 归档数据」实时生成，换一天打开同一链接是
// **同一个问题、不同答案**；URL 不承载任何答案内容，不制造「分享即冻结结论」的错觉。
// 上限 200 字符：贴大段文本不写进 URL，避免地址栏失控与分享链路截断。

export const DECISION_QA_QUERY_MAX = 200

export type DecisionQaRouteSearch = { q?: string }

/** ?q= → 归一：trim 后为空 / 超长 / 非字符串一律不写键。 */
export function resolveDecisionQaSearch(raw: Record<string, unknown>): DecisionQaRouteSearch {
  if (typeof raw.q !== 'string') return {}
  const q = raw.q.trim()
  if (q === '' || q.length > DECISION_QA_QUERY_MAX) return {}
  return { q }
}

export function serializeDecisionQaSearch(q?: string): DecisionQaRouteSearch {
  return resolveDecisionQaSearch({ q })
}

// ═══════════════════ T-1354 · 33 持仓中心（?view=&source=）═══════════════════
// 三个分段视图（持仓 / 收益归因 / 决策落地）与落地页的权重来源原本只活在本机 useState：
// 把「收益归因」发给别人，对方落地永远是持仓表；把「等权（明示降级）」的落地页发出去，
// 对方看到的是默认的荐股引擎口径——同一批数字、不同结论口径。
// 规则：默认 view=positions 与 source=recommend 不写键；
// source **只在 landing 下有语义**（其它视图不读它），故非 landing 时连读取都丢弃，
// 既不让 ?view=positions&source=user 变废键，也保证「写进去的 = 读得回的」。
// 加仓/卖出那 12 个表单草稿是笔下动作，不进 URL。

export const PORTFOLIO_VIEWS = ['positions', 'attribution', 'landing'] as const
export type PortfolioViewKey = (typeof PORTFOLIO_VIEWS)[number]
export const PORTFOLIO_SOURCES = ['recommend', 'user', 'equal'] as const
export type PortfolioSourceKey = (typeof PORTFOLIO_SOURCES)[number]

export type PortfolioRouteSearch = {
  view?: Exclude<PortfolioViewKey, 'positions'>
  source?: Exclude<PortfolioSourceKey, 'recommend'>
}

export function resolvePortfolioSearch(raw: Record<string, unknown>): PortfolioRouteSearch {
  const out: PortfolioRouteSearch = {}
  if (
    typeof raw.view === 'string' &&
    (PORTFOLIO_VIEWS as readonly string[]).includes(raw.view) &&
    raw.view !== 'positions'
  ) {
    out.view = raw.view as Exclude<PortfolioViewKey, 'positions'>
  }
  if (
    out.view === 'landing' &&
    typeof raw.source === 'string' &&
    (PORTFOLIO_SOURCES as readonly string[]).includes(raw.source) &&
    raw.source !== 'recommend'
  ) {
    out.source = raw.source as Exclude<PortfolioSourceKey, 'recommend'>
  }
  return out
}

/** 页面状态 → search：与 resolve 同一套规则（非 landing 时 source 自然被丢弃）。 */
export function serializePortfolioSearch(
  view?: string,
  source?: string,
): PortfolioRouteSearch {
  return resolvePortfolioSearch({ view, source })
}
