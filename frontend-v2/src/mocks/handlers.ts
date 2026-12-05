import { http, HttpResponse } from 'msw'
import * as fixtures from './fixtures'
import { matchStockPool } from '@/lib/stockSearchLogic'
// v1/v2 parity A 类写端点：各 feature 分文件注册，主入口统一接线（避免并发改同一文件）。
import { userCollectionsHandlers, resetUserCollectionsMock } from './handlersUserCollections'
import { alertWriteHandlers, resetAlertWriteMock } from './handlersAlertWrite'
import { communityHandlers, resetCommunityMock } from './handlersCommunity'
// v1/v2 parity B 类端点：广度分化 / 温度回测 / 看板写 / 复盘笔记写
import { batchBHandlers, resetBatchBMock } from './handlersBatchB'
import { batchDHandlers } from './handlersBatchD'

/** 统一成功信封（严格对齐 backend/utils/response.py::_ok_payload）。
 * ⚠️ code 是**字符串业务码**（真后端默认 "ok"），不是数字 0。
 * 历史上此处写 code: 0，导致 MSW 全绿却掩盖了「接真后端时 EnvelopeResponse.parse 全站抛错」。 */
function ok(data: unknown, message = 'ok') {
  return HttpResponse.json({ status: 'ok', code: 'ok', message, data })
}

/** 数据缺失/空：返回 200 + status=error（对齐 read_routes._not_found）。 */
function notFound(label: string) {
  return HttpResponse.json(
    { status: 'error', code: 'not_found', message: `数据文件缺失或为空：${label}`, data: null },
    { status: 200 },
  )
}

/** 缺参 / 参数非法：HTTP 400 + validation_error（对齐 paper-trades / review-notes / snapshot）。 */
function badRequest(message: string) {
  return HttpResponse.json(
    { status: 'error', code: 'validation_error', message, data: null },
    { status: 400 },
  )
}

/** 个股域 code 非法：HTTP 400 + invalid_param（对齐 W4-B/C 端点）。 */
function invalidParam(message: string) {
  return HttpResponse.json(
    { status: 'error', code: 'invalid_param', message, data: null },
    { status: 400 },
  )
}

/** 真实日历校验：2026-13-99 / 2026-02-30 都必须判非法（对齐后端 _valid_date）。 */
/** 与后端 _ANALYTICS_WINDOWS 一致：非法 window 必须 400，不能静默回落。 */
const ANALYTICS_WINDOWS = [60, 120, 250, 750, 2000]

function analyticsWindow(url: URL): number | null {
  const raw = url.searchParams.get('window')
  if (raw === null || raw === '') return 250
  const v = Number(raw)
  return ANALYTICS_WINDOWS.includes(v) ? v : null
}

function validDate(s: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return false
  const d = new Date(`${s}T00:00:00Z`)
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === s
}

/** 管理端 Mock 的可变状态（模块作用域，供 resetAdminMock 在测试间复位，避免跨测试污染）。
 * 必须在 `handlers` 之前声明：handlers 内的 IIFE 在求值阶段即引用本状态。 */
interface AdminMockState {
  users: any[]
  logs: any[]
  nextId: number
  nextLogId: number
}
const adminMockState: AdminMockState = {
  users: fixtures.adminUsers.map((u) => ({ ...u })),
  logs: fixtures.adminLogs.map((l) => ({ ...l })),
  nextId: Math.max(0, ...fixtures.adminUsers.map((u) => u.id)) + 1,
  nextLogId: Math.max(0, ...fixtures.adminLogs.map((l) => l.id)) + 1,
}

/**
 * 管理端 Mock 生成资源的时间戳（确定性常量，非 new Date()）。
 * 守卫 honest-data.test.tsx 禁止 `new Date()` 冒充数据日；Mock 本就是模拟数据，
 * 统一用与夹具一致的固定 ISO 戳，反而比运行时 now 更利于测试断言与可重现。
 */
const MOCK_CREATED_AT = '2026-01-01T08:00:00Z'

export const handlers = [
  // 鉴权（Mock：任意账号通过，签发演示 token）
  // 登录返回 user（role 由账号决定：admin 账号→管理员，其余→普通用户），与真后端契约一致。
  http.post('/api/auth/login', async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as { username?: string }
    const role = body.username === 'admin' ? 'admin' : 'user'
    return ok({
      token: 'mock-access-token',
      token_type: 'Bearer',
      expires_in: 3600,
      user: {
        id: role === 'admin' ? 1 : 2,
        username: body.username ?? 'demo',
        role,
        created_at: '2026-01-01T08:00:00Z',
        is_active: true,
        avatar: null,
        settings: {},
      },
    })
  }),
  http.post('/api/auth/refresh', () =>
    ok({ token: 'mock-access-token', token_type: 'Bearer' }),
  ),
  // 开放注册（2026-11-21 前端接入；对齐真后端 register_user 校验语义）：
  // 用户名重复 -> 409 conflict；密码 <8 位 / 两次不一致 -> 422；成功 -> 201 + to_public（无 token）。
  http.post('/api/auth/register', async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as {
      username?: string
      password?: string
      confirm?: string
      confirm_password?: string
    }
    const username = (body.username ?? '').trim()
    const password = body.password ?? ''
    const confirm = body.confirm ?? body.confirm_password ?? ''
    if (password.length < 8) {
      return HttpResponse.json(
        { status: 'error', code: 'validation_error', message: '密码至少 8 位', data: null },
        { status: 422 },
      )
    }
    if (password !== confirm) {
      return HttpResponse.json(
        { status: 'error', code: 'validation_error', message: '两次输入的密码不一致', data: null },
        { status: 422 },
      )
    }
    if (username === 'admin' || username === 'demo') {
      return HttpResponse.json(
        { status: 'error', code: 'conflict', message: '用户名已存在', data: null },
        { status: 409 },
      )
    }
    return HttpResponse.json(
      {
        status: 'ok',
        code: 'created',
        message: '注册成功',
        data: {
          id: adminMockState.nextId,
          username,
          role: 'user',
          created_at: MOCK_CREATED_AT,
          is_active: true,
          avatar: null,
          settings: {},
        },
      },
      { status: 201 },
    )
  }),
  // 健康检测：显式带 source 标记，前端/测试可据实识别「这不是真实后端」。
  http.get('/api/health', () =>
    ok({ service: 'stock-signal', status: 'alive', source: 'msw-mock', components: { backend: 'ok', database: 'ok' } }),
  ),

  // W1 只读端点
  http.get('/api/v2/read/daily-snapshot', () => ok(fixtures.dailySnapshot)),
  // 登录页公开摘要三端点（无鉴权脱敏，2026-11-21 老板需求）
  http.get('/api/v2/read/public-overview', () => ok(fixtures.publicOverview)),
  http.get('/api/v2/read/public-index-intraday', () => ok(fixtures.publicIndexIntraday)),
  http.get('/api/v2/read/public-picks', () => ok(fixtures.publicPicks)),
  http.get('/api/v2/read/snapshot-dates', () => ok(fixtures.snapshotDates)),
  // 未知归档日期必须诚实 not_found，绝不回退今日快照冒充历史回放。
  http.get('/api/v2/read/snapshot/:date', ({ params }) => {
    const d = String(params.date)
    if (!validDate(d)) return badRequest('日期格式非法（须为真实 YYYY-MM-DD）')
    const snap = fixtures.snapshots[d]
    return snap ? ok(snap) : notFound(`snapshots/${d}.json`)
  }),
  http.get('/api/v2/read/p1-signals', () => ok(fixtures.p1Signals)),
  http.get('/api/v2/read/daily-recommendation', () => ok(fixtures.recommendation)),
  http.get('/api/v2/read/virtual-users-sim', () => ok(fixtures.virtualSim)),
  // 用户隔离（authz 修复）：账本归属当前 JWT 用户，前端不再传 ?user=，
  // mock 直接返回单一账本夹具（演示数值非真实行情）。
  http.get('/api/v2/read/paper-trades', () => ok(fixtures.paperTrades.admin)),
  // 以下数据源在本仓当前缺失 → 返回 not_found（前端诚实渲染「无数据」）；
  // review-notes 缺 date 时按真后端返回 400 validation_error。
  http.get('/api/v2/read/review-notes', ({ request }) => {
    const date = new URL(request.url).searchParams.get('date') ?? ''
    if (!validDate(date)) return badRequest('date 非法（须为真实 YYYY-MM-DD）')
    return notFound(`review_notes_${date}.md`)
  }),
  http.get('/api/v2/read/alert-rules', () => notFound('alert_rules.json')),
  http.get('/api/v2/read/alert-log', () => notFound('alerts.log')),
  http.get('/api/v2/read/user-dashboard', () => ok(fixtures.userDashboard)),
  http.get('/api/v2/read/earnings-calendar', ({ request }) => {
    const url = new URL(request.url)
    const market = url.searchParams.get('market') || '沪深京'
    const period = url.searchParams.get('period') || '2025年报'
    return ok({ ...fixtures.earningsCalendar, market, period })
  }),
  // 离线可靠广度统计（65/67/68/69）：夹具为真实离线序列末 60 日子集，
  // 故按 window 截尾后把 window 如实回显为**实际点数**，绝不假装拿到更长历史。
  http.get('/api/v2/read/breadth-analytics', ({ request }) => {
    const url = new URL(request.url)
    const w = analyticsWindow(url)
    if (w === null) return badRequest('window 仅允许 60/120/250/750/2000')
    const base = fixtures.breadthAnalytics
    const ser = base.sections.phase.series
    const take = Math.min(w, ser.dates.length)
    const sliced: Record<string, (number | null)[]> = {}
    for (const [k, v] of Object.entries(ser.series)) {
      sliced[k] = (v as (number | null)[]).slice(-take)
    }
    return ok({
      ...base,
      window: take,
      sections: {
        ...base.sections,
        phase: {
          ...base.sections.phase,
          series: { ...ser, dates: ser.dates.slice(-take), series: sliced },
        },
      },
    })
  }),
  // 68 页 z-score 轨迹：dim 必须在可靠字段白名单（对齐后端 REAL_FEATURES 校验）。
  http.get('/api/v2/read/breadth-zseries', ({ request }) => {
    const url = new URL(request.url)
    const w = analyticsWindow(url)
    if (w === null) return badRequest('window 仅允许 60/120/250/750/2000')
    const dim = url.searchParams.get('dim') ?? ''
    const dims = fixtures.breadthAnalytics.reliable_dims
    if (!dims.includes(dim)) return badRequest('dim 非法（须为离线可靠广度字段）')
    const base = fixtures.breadthZSeries
    const take = Math.min(w, base.dates.length)
    const start = base.dates.length - take
    const labels = fixtures.breadthAnalytics.reliable_labels as Record<string, string>
    return ok({
      ...base,
      dim,
      label: labels[dim] ?? dim,
      window: take,
      dates: base.dates.slice(start),
      z: base.z.slice(start),
      raw: base.raw.slice(start),
      markers: base.markers.filter((m) => m >= start).map((m) => m - start),
      note: `${base.note}（MSW 演示夹具仅含末 ${base.dates.length} 日）`,
    })
  }),
  http.get('/api/v2/read/webapps', () => ok(fixtures.webapps)),
  // W3 新增只读端点
  http.get('/api/v2/read/breadth-timeseries', () => ok(fixtures.breadthTimeseries)),
  http.get('/api/v2/read/ladder-detail', () => ok(fixtures.ladderDetail)),
  http.get('/api/v2/read/breadth-history', () => ok(fixtures.breadthHistory)),
  // W3 后续簇 · 5 个真实数据源（字段名真扫对齐，数值为演示）
  // p1-sync-status 的 fixture 刻意不含 target_dir，与后端递归脱敏行为一致。
  http.get('/api/v2/read/event-pool', () => ok(fixtures.eventPool)),
  http.get('/api/v2/read/prediction-log', () => ok(fixtures.predictionLog)),
  // 个股事件 / 事件因子（I1-I3）：stock-events 演示态走诚实空态，绝不编造新闻条目。
  http.get('/api/v2/read/stock-events', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code') || ''
    if (!/^\d{6}$/.test(code)) return invalidParam('code 非法（须为 6 位数字股票代码）')
    return ok({ ...fixtures.stockEventsEmpty, code })
  }),
  http.get('/api/v2/read/event-factor', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code') || ''
    if (!/^\d{6}$/.test(code)) return invalidParam('code 非法（须为 6 位数字股票代码）')
    return ok({ ...fixtures.eventFactorSignal, symbol: code })
  }),
  http.get('/api/v2/read/backtest-daily-picker', () => ok(fixtures.dailyPickerBacktest)),
  http.get('/api/v2/read/event-compare', () => ok(fixtures.eventCompare)),
  http.get('/api/v2/read/event-long-list', ({ request }) => {
    const raw = new URL(request.url).searchParams.get('limit')
    if (raw !== null && raw !== '' && ![10, 20, 30, 50].includes(Number(raw))) {
      return invalidParam('limit 非法（仅支持 10/20/30/50）')
    }
    return ok(fixtures.eventLongList)
  }),
  http.get('/api/v2/read/thesis-evidence', () => ok(fixtures.thesisEvidence)),
  // 64 投研圆桌静态交付物：meta + md/html 原文（夹具为演示片段，非真实研报）
  http.get('/api/v2/read/roundtable-report', ({ request }) => {
    const fmt = new URL(request.url).searchParams.get('format') || 'meta'
    if (fmt === 'md' || fmt === 'html') return ok(fixtures.roundtableReportContent[fmt])
    if (fmt === 'meta') return ok(fixtures.roundtableReportMeta)
    return badRequest('format 须为 meta / md / html 之一')
  }),
  http.get('/api/v2/read/p1-sync-status', () => ok(fixtures.p1SyncStatus)),
  http.get('/api/v2/read/backtest-runs', () => ok(fixtures.backtestRuns)),
  http.get('/api/v2/read/data-refresh-state', () => ok(fixtures.dataRefreshState)),
  // 政策事件传导工作台三端点（此前未 mock：dev 下漏到真后端 5050 → 假 token 401 →
  // 全局 401 兜底清登录态并跳 /login，真浏览器目检被连带判红，2026-12-04 补夹具）。
  // 契约对齐 read_routes.py：policy_id 严格 32 位小写 hex，非法 400；
  // sector-map 的 status 可选，仅显式非法值 400；policy-documents 的 limit 白名单 1..100。
  http.get('/api/v2/read/policy-documents', ({ request }) => {
    const raw = new URL(request.url).searchParams.get('limit')
    const limit = raw === null || raw === '' ? 20 : Number(raw)
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
      return invalidParam('limit 非法（须为 1..100 的整数）')
    }
    return ok({ ...fixtures.policyDocuments, items: fixtures.policyDocuments.items.slice(0, limit) })
  }),
  http.get('/api/v2/read/policy-transmission', ({ request }) => {
    const policyId = new URL(request.url).searchParams.get('policy_id') ?? ''
    if (!/^[0-9a-f]{32}$/.test(policyId)) {
      return invalidParam('policy_id 非法（须为 32 位小写十六进制）')
    }
    return ok({
      ...fixtures.policyTransmission,
      policy: { ...fixtures.policyTransmission.policy, policy_id: policyId },
    })
  }),
  http.get('/api/v2/read/sector-map', ({ request }) => {
    const status = new URL(request.url).searchParams.get('status')
    if (status !== null && !['ok', 'failed', 'stale'].includes(status)) {
      return invalidParam('status 非法（仅 ok|failed|stale）')
    }
    const items = status
      ? fixtures.sectorMap.items.filter((s) => s.fetch_status === status)
      : fixtures.sectorMap.items
    return ok({ ...fixtures.sectorMap, items })
  }),
  // W4-E · 50/62/70 三页数据源（62 离线共振 / 70 实时涨停池 / 50 实时情绪温度计）。
  // 结构与真端点一致；演示数值非真实行情。三端点均优雅回落默认值（不缺参 400），
  // 故不登记 _DIAG_REQUIRED_QUERY；MSW 仅按 needs_params:false 列入诊断端点清单。
  http.get('/api/v2/read/momentum-breadth', () => ok(fixtures.momentumBreadth)),
  http.get('/api/v2/read/limit-up-review', ({ request }) => {
    const date = new URL(request.url).searchParams.get('date')
    return ok(date ? { ...fixtures.limitUpReview, date } : fixtures.limitUpReview)
  }),
  http.get('/api/v2/read/market-sentiment', () => ok(fixtures.marketSentiment)),
  // 15 市场驱动力 180 天原始面板（完整序列 + 上证参考线；缺失值 null 不补 0）。
  http.get('/api/v2/read/market-drivers', () => ok(fixtures.marketDriversHistory)),
  // 13 市场强弱一览（原始序列；前端归一化 + 信号灯派生；缺失值 null 不补 0）。
  http.get('/api/v2/read/market-strength', () => ok(fixtures.marketStrength)),
  // 33 ETF 筛选器（实时行情快照；不可用时 available=false，不合成样本）。
  http.get('/api/v2/read/etf-screener', () => ok(fixtures.etfScreener)),
  // 83 分析规则库：读 + 场景预览 + 写端点（演示数据回显，非真实规则库）。
  http.get('/api/v2/read/skills', () => ok(fixtures.skillsResponse)),
  http.get('/api/v2/read/skills-preview', ({ request }) => {
    const scope = new URL(request.url).searchParams.get('scope')
    return ok({ ...fixtures.skillsPreview, scope: scope || fixtures.skillsPreview.scope })
  }),
  http.post('/api/v2/read/skills', () => ok({ skills: fixtures.skillsResponse.skills })),
  http.put('/api/v2/read/skills/:sid', () => ok({ skills: fixtures.skillsResponse.skills })),
  http.delete('/api/v2/read/skills/:sid', () => ok({ skills: fixtures.skillsResponse.skills })),
  http.post('/api/v2/read/skills-reset', () => ok({ skills: fixtures.skillsResponse.skills })),
  // 25 QuantAgent 阶段元信息（静态）
  http.get('/api/v2/read/quantagent-flow', () => ok(fixtures.quantAgentFlow)),
  // 87 语音事件（演示：上传返回固定成功样例，非真实转写）
  http.get('/api/v2/read/voice-events', () => ok(fixtures.voiceEventList)),
  http.post('/api/v2/read/voice-events', () => ok(fixtures.voiceTranscribeOk)),
  http.delete('/api/v2/read/voice-events', () => ok({ cleared: 1 })),
  http.post('/api/v2/read/voice-events/to-events', () => ok({ ok: true, message: '已写入事件追踪主表' })),
  // 17 市场魔方：回显 tab，卡片为演示夹具（非真实行情）
  http.get('/api/v2/read/market-cube', ({ request }) => {
    const tab = new URL(request.url).searchParams.get('tab') || 'global'
    return ok({ ...fixtures.marketCube, tab })
  }),
  // 32 智能选股 / 99 决策问答（演示夹具，非真实选股/归档数据）
  http.get('/api/v2/read/sector-list', () => ok(fixtures.sectorList)),
  http.post('/api/v2/read/screener-run', () => ok(fixtures.screenerRun)),
  http.get('/api/v2/read/decision-qa', ({ request }) => {
    const q = new URL(request.url).searchParams.get('q') || ''
    return ok({ ...fixtures.decisionQa, answer: `针对「${q}」的演示回答（非真实数据）。` })
  }),
  // 43 实盘交易 / 44 智能条件单（演示：默认 sim，不触达真实资金）
  http.get('/api/trade/account', () => ok(fixtures.realAccount)),
  http.put('/api/trade/account', () => ok(fixtures.realAccount)),
  http.post('/api/trade/account/health', () => ok(fixtures.brokerHealth)),
  http.get('/api/trade/positions', () => ok(fixtures.realPositions)),
  http.get('/api/trade/orders', () => ok(fixtures.realOrders)),
  http.post('/api/trade/orders', () => ok(fixtures.realOrders[0])),
  http.get('/api/cond-orders', () => ok(fixtures.condOrders)),
  http.post('/api/cond-orders', () => ok(fixtures.condOrders[0])),
  http.put('/api/cond-orders/:oid', () => ok(fixtures.condOrders[0])),
  http.delete('/api/cond-orders/:oid', () => ok({ deleted: 1 })),
  http.post('/api/cond-orders/scan', () => ok(fixtures.condScanStats)),
  // 60 公告速览：回显 date/type，数据为演示夹具（非真实公告）。
  http.get('/api/v2/read/announcements', ({ request }) => {
    const u = new URL(request.url)
    return ok({
      ...fixtures.announcements,
      date: u.searchParams.get('date') || fixtures.announcements.date,
      symbol: u.searchParams.get('type') || fixtures.announcements.symbol,
    })
  }),
  // 59 市场温度计四块（/breadth 三卡）：hist_days 白名单 60/250/2000（缺省 2000），
  // 非法值 400 validation_error（对齐 breadth-analytics 的 window 校验口径），回显 hist_days。
  http.get('/api/v2/read/market-temperature', ({ request }) => {
    const raw = new URL(request.url).searchParams.get('hist_days')
    const v = raw === null || raw === '' ? 2000 : Number(raw)
    if (![60, 250, 2000].includes(v)) return badRequest('hist_days 仅允许 60/250/2000')
    return ok({ ...fixtures.marketTemperature, hist_days: v })
  }),
  // 因子分析（71 页 V2 化）：结构对齐后端 factor_analysis()；演示数值非真实行情。
  // 回显请求参数（真实后端会回显）；有效标的<3 时诚实返回空序列（insufficient_data）。
  http.get('/api/v2/read/factor-analysis', ({ request }) => {
    const url = new URL(request.url)
    const codesRaw = url.searchParams.get('codes') ?? fixtures.factorAnalysis.codes.join(',')
    const codes = codesRaw.split(',').map((s) => s.trim()).filter((s) => /^\d{6}$/.test(s))
    const factor = url.searchParams.get('factor') ?? fixtures.factorAnalysis.factor
    const days = Number(url.searchParams.get('days') ?? fixtures.factorAnalysis.days)
    const nLayers = Number(url.searchParams.get('n_layers') ?? fixtures.factorAnalysis.n_layers)
    const forward = Number(url.searchParams.get('forward') ?? fixtures.factorAnalysis.forward)
    if (codes.length < 3) {
      return ok({
        ...fixtures.factorAnalysis,
        codes,
        factor,
        days,
        n_layers: nLayers,
        forward,
        ic_series: [],
        layered_cum: [],
        long_short_cum: [],
      })
    }
    return ok({ ...fixtures.factorAnalysis, codes, factor, days, n_layers: nLayers, forward })
  }),
  // 策略回测（30 页 V2 化）：结构对齐后端 backtest()；演示数值非真实行情。
  // 回显请求参数（真实后端会回显 ticker/strategy/start/end），并对哨兵标的 000000 诚实返回空曲线。
  http.get('/api/v2/read/backtest', ({ request }) => {
    const url = new URL(request.url)
    const ticker = url.searchParams.get('ticker') ?? fixtures.backtest.ticker
    const strategy = url.searchParams.get('strategy') ?? fixtures.backtest.strategy
    const start = url.searchParams.get('start') ?? fixtures.backtest.start
    const end = url.searchParams.get('end') ?? fixtures.backtest.end
    if (ticker === '000000') {
      return ok({ ...fixtures.backtest, ticker, strategy, start, end, equity_curve: [], trades: [] })
    }
    return ok({ ...fixtures.backtest, ticker, strategy, start, end })
  }),
  // 事件因子回测（全新页）：结构对齐后端 event_backtest()；演示数值非真实行情。
  // 回显请求参数（真实后端会回显）。
  http.get('/api/v2/read/event-backtest', ({ request }) => {
    const url = new URL(request.url)
    const metric = url.searchParams.get('metric') ?? fixtures.eventBacktest.metric
    const quantile = Number(url.searchParams.get('quantile') ?? fixtures.eventBacktest.tail)
    const direction = url.searchParams.get('direction') ?? fixtures.eventBacktest.direction
    const horizon = Number(url.searchParams.get('horizon') ?? fixtures.eventBacktest.horizon)
    return ok({ ...fixtures.eventBacktest, metric, tail: quantile, direction, horizon })
  }),
  // 市场全景 / 状态机（56/57 页 V2 化）：结构对齐后端 market-panorama()；演示数值非真实行情。
  http.get('/api/v2/read/market-panorama', () => ok(fixtures.marketPanorama)),
  // 持仓中心（45 页 V2 化）：结构对齐后端 portfolio()；演示数值非真实行情。
  http.get('/api/v2/read/portfolio', () => ok(fixtures.portfolio)),
  // 仓位落地（98 页 V2 化）：结构对齐后端 position_allocation()；演示数值非真实行情。
  http.get('/api/v2/read/position-allocation', ({ request }) => {
    const source = new URL(request.url).searchParams.get('source') || 'recommend'
    return ok({ ...fixtures.positionAllocation, source })
  }),
  // 决策闭环健康度（v2 全局停摆告警）：开发态样例，非真实调度状态。
  http.get('/api/v2/read/decision-loop-health', () => ok(fixtures.decisionLoopHealth)),
  // 自然语言选股语义解析（81 页解析层 V2 化）：空 query → invalid_param 信封，不臆造解析结果。
  http.get('/api/v2/read/nl-screen', ({ request }) => {
    const query = new URL(request.url).searchParams.get('query') || ''
    if (!query.trim()) return invalidParam('查询文本为空（不臆造解析结果）')
    return ok({ ...fixtures.nlScreen, query })
  }),
  // 资金流向（35 页 V2 化）：结构对齐后端 fund_flow()；演示数值非真实行情，金额已折算为亿元。
  http.get('/api/v2/read/fund-flow', () => ok(fixtures.fundFlow)),
  // 实盘交易只读概览（43 页 V2 化）：结构对齐后端 trading_account()；演示数值为本地模拟账本，非真实券商。
  http.get('/api/v2/read/trading-account', () => ok(fixtures.tradingAccount)),
  // 宏观数据（84 页 V2 化）：结构对齐后端 macro_data()；演示数值非真实行情，取不到项如实 null。
  http.get('/api/v2/read/macro-data', () => ok(fixtures.macroData)),
  http.get('/api/v2/read/dragon-tiger', () => ok(fixtures.dragonTiger)),
  http.get('/api/v2/read/theme', () => ok(fixtures.theme)),
  http.get('/api/v2/read/theme-transmission', () => ok(fixtures.themeTransmission)),
  http.get('/api/v2/read/strong', () => ok(fixtures.strong)),
  http.get('/api/v2/read/sector-rotation', () => ok(fixtures.sectorRotation)),
  http.get('/api/v2/read/watch', () => ok(fixtures.watch)),
  http.get('/api/v2/read/quote-board', () => ok(fixtures.quoteBoard)),
  // 51 每日晨报：自选股快照 + 相关新闻（关键词必填；limit 白名单与后端一致）。
  http.get('/api/v2/read/morning-watchlist', ({ request }) => {
    const raw = new URL(request.url).searchParams.get('limit')
    if (raw !== null && raw !== '' && ![10, 20, 30, 50].includes(Number(raw))) {
      return invalidParam('limit 非法（仅支持 10/20/30/50）')
    }
    return ok(fixtures.morningWatchlist)
  }),
  http.get('/api/v2/read/news', ({ request }) => {
    const url = new URL(request.url)
    const keyword = (url.searchParams.get('keyword') ?? '').trim()
    if (!keyword) return invalidParam('keyword 不能为空')
    const raw = url.searchParams.get('limit')
    if (raw !== null && raw !== '' && ![10, 15, 20, 30].includes(Number(raw))) {
      return invalidParam('limit 非法（仅支持 10/15/20/30）')
    }
    return ok({ ...fixtures.news, keyword })
  }),
  // W4-A · 个股六维评分：按 code query 分派；非法/缺 code 返回 400 invalid_param 信封。
  http.get('/api/v2/read/six-dim', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code')
    if (!code || !/^\d{6}$/.test(code)) return invalidParam('code 须为 6 位数字')
    return ok(code === '000001' ? fixtures.sixDimPartial : fixtures.sixDimFull)
  }),

  // W4-B · 个股域三端点：一律按 code query 分派 4 形态；非法/缺 code 返回 400 invalid_param 信封。
  http.get('/api/v2/read/fundamentals', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code')
    if (!code || !/^\d{6}$/.test(code)) return invalidParam('code 须为 6 位数字')
    if (code === '000002') return ok(fixtures.fundamentalsNullFields)
    if (code === '000003') return ok(fixtures.fundamentalsPerfNull)
    if (code === '000004') return ok(fixtures.fundamentalsDateNull)
    return ok(fixtures.fundamentalsFull)
  }),
  http.get('/api/v2/read/financials', ({ request }) => {
    const url = new URL(request.url)
    const code = url.searchParams.get('code')
    const report = url.searchParams.get('report') ?? 'income'
    if (!code || !/^\d{6}$/.test(code)) return invalidParam('code 须为 6 位数字')
    if (code === '000002') return ok({ ...fixtures.financialsNullFields, report })
    if (code === '000003') return ok({ ...fixtures.financialsEmptyRows, report })
    if (code === '000004') return ok({ ...fixtures.financialsDateNull, report })
    return ok({ ...fixtures.financialsFull, report })
  }),
  http.get('/api/v2/read/stock-kline', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code')
    if (!code || !/^\d{6}$/.test(code)) return invalidParam('code 须为 6 位数字')
    if (code === '000002') return ok(fixtures.klineNullFields)
    if (code === '000003') return ok(fixtures.klineEmptyRows)
    if (code === '000004') return ok(fixtures.klineDateNull)
    return ok(fixtures.klineFull)
  }),

  // W4-C · 多股对比：单股通用快照（按 code 分派 4 态；非法/缺 code → 400）。
  http.get('/api/v2/read/compare-one', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code')
    if (!code || !/^\d{6}$/.test(code)) return invalidParam('code 须为 6 位数字')
    if (code === '000002') return ok(fixtures.compareOneNullFields)
    if (code === '000003') return ok(fixtures.compareOneEmpty)
    if (code === '000004') return ok(fixtures.compareOneDateNull)
    return ok(fixtures.compareOneFull)
  }),

  // W4-C · 深度分析：真后端恒 deep_analysis_available=false（56 键异步分析未接入），
  // MSW 不得伪造「600519 已接入」；技术字段仍按真后端形态如实给出。
  http.get('/api/v2/read/research-deep', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code')
    if (!code || !/^\d{6}$/.test(code)) return invalidParam('code 须为 6 位数字')
    if (code === '600519') return ok(fixtures.researchDeepFull)
    return ok(fixtures.researchDeepExempt)
  }),

  // v2 个股研究页 · stock-profile：600519 返回名称/简介齐全示例（industry/date 如实 null，
  // 与真后端一致）；其余合法码返回全源降级形态（name 等同构字段为 null），不编造。
  http.get('/api/v2/read/stock-profile', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code')
    if (!code || !/^\d{6}$/.test(code)) return invalidParam('code 须为 6 位数字')
    if (code === '600519') return ok(fixtures.stockProfileFull)
    return ok({ ...fixtures.stockProfileNameless, code })
  }),

  // v2 个股研究页 · technical-score：600519 双块齐全；000002 演示 K 线不可用降级态
  // （technical/periods=null + note 据实注明）；其余合法码同降级形态。
  http.get('/api/v2/read/technical-score', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code')
    if (!code || !/^\d{6}$/.test(code)) return invalidParam('code 须为 6 位数字')
    if (code === '600519') return ok(fixtures.technicalScoreFull)
    return ok({ ...fixtures.technicalScoreNull, code })
  }),

  // W4-C · 分时：600519 有昨收基准（前端画基准虚线）；000002 昨收取不到（prev_close=null，
  // 前端不画基准并如实标注）；其余合法码按后端契约 not_found。
  http.get('/api/v2/read/stock-intraday', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code')
    if (!code || !/^\d{6}$/.test(code)) return invalidParam('code 须为 6 位数字')
    if (code === '600519') return ok(fixtures.stockIntradayFull)
    if (code === '000002') return ok(fixtures.stockIntradayNoPrevClose)
    return notFound(`stock_intraday_${code}`)
  }),

  // W4-D · 数据源 / 接口检测：?probe=1 才返回真实探网样例；?degraded=1 供降级态测试。
  http.get('/api/v2/read/diagnostics', ({ request }) => {
    const q = new URL(request.url).searchParams
    if (q.get('degraded') === '1') return ok(fixtures.diagnosticsDegraded)
    return ok(q.get('probe') === '1' ? fixtures.diagnosticsProbe : fixtures.diagnostics)
  }),

  // 指数行情：index-quotes（外部卡片视角）；index-kline（点击卡片弹 K 线的数据源）。
  http.get('/api/v2/read/index-quotes', () => ok(fixtures.indexQuotes)),
  http.get('/api/v2/read/index-kline', ({ request }) => {
    const code = new URL(request.url).searchParams.get('code')
    if (!code || !/^(sh|sz)\d{6}$/.test(code)) return invalidParam('code 须为 sh/sz + 6 位数字')
    if (code === 'sh000001') return ok(fixtures.indexKlineSh000001)
    return notFound(`index_kline_${code}`)
  }),

  // ───────── 管理端（92 用户管理 V2 化）─────────
  // 内存态可变副本：列表/创建/编辑/删除共享同一份，使「创建后列表出现新用户」可被测。
  // 初始管理员 id=1 / username='admin'，与前端「不能删自己 / 不能删初始 admin」规则同源。
  // 状态提升到模块作用域（供 resetAdminMock 在测试间复位，避免跨测试污染）。
  ...(() => {
    const api = adminMockState
    return [
      http.get('/api/admin/users', ({ request }) => {
        const url = new URL(request.url)
        const page = Number(url.searchParams.get('page') ?? '1') || 1
        const perPage = Math.min(200, Number(url.searchParams.get('per_page') ?? '50') || 50)
        const kw = (url.searchParams.get('keyword') ?? '').toLowerCase()
        const filtered = kw
          ? api.users.filter((u) => u.username.toLowerCase().includes(kw))
          : api.users
        const start = (page - 1) * perPage
        const items = filtered.slice(start, start + perPage)
        const total = filtered.length
        return ok({
          items,
          total,
          page,
          per_page: perPage,
          pages: Math.max(1, Math.ceil(total / perPage)),
        })
      }),
      http.post('/api/admin/users', async ({ request }) => {
        const body = (await request.json().catch(() => ({}))) as {
          username?: string
          password?: string
          role?: string
        }
        const username = (body.username ?? '').trim()
        const password = body.password ?? ''
        const role = body.role === 'admin' ? 'admin' : 'user'
        if (!/^[a-zA-Z0-9_一-龥]{2,32}$/.test(username)) {
          return badRequest('用户名需 2-32 位，仅含字母数字下划线中文')
        }
        if (password.length < 6) return badRequest('密码至少 6 位')
        if (role !== 'admin' && role !== 'user') return badRequest('角色仅限 admin 或 user')
        if (api.users.some((u) => u.username === username)) return badRequest('用户名已存在')
        const user = {
          id: api.nextId++,
          username,
          role,
          created_at: MOCK_CREATED_AT,
          is_active: true,
          avatar: null,
          settings: {},
        }
        api.users.push(user)
        api.logs.unshift(makeLog(api, 'create_user', username, `role=${role}`))
        return ok(user, '创建成功')
      }),
      http.put('/api/admin/users/:id', async ({ request, params }) => {
        const id = Number(params.id)
        const user = api.users.find((u) => u.id === id)
        if (!user) return badRequest('资源不存在')
        const body = (await request.json().catch(() => ({}))) as {
          role?: string
          is_active?: boolean
          password?: string
        }
        const changes: string[] = []
        if (body.role !== undefined) {
          if (body.role !== 'admin' && body.role !== 'user') return badRequest('角色仅限 admin 或 user')
          user.role = body.role
          changes.push(`role=${body.role}`)
        }
        if (body.is_active !== undefined) {
          user.is_active = body.is_active
          changes.push(`is_active=${user.is_active}`)
        }
        if (body.password) {
          if (body.password.length < 6) return badRequest('密码至少 6 位')
          changes.push('password=***')
        }
        api.logs.unshift(makeLog(api, 'update_user', user.username, changes.join(', ')))
        return ok(user, '更新成功')
      }),
      http.delete('/api/admin/users/:id', ({ params }) => {
        const id = Number(params.id)
        const user = api.users.find((u) => u.id === id)
        if (!user) return badRequest('资源不存在')
        if (id === 1) return badRequest('不能删除初始管理员账号')
        api.users = api.users.filter((u) => u.id !== id)
        api.logs.unshift(makeLog(api, 'delete_user', user.username, ''))
        return ok(null, '删除成功')
      }),
      http.get('/api/admin/logs', ({ request }) => {
        const url = new URL(request.url)
        const page = Number(url.searchParams.get('page') ?? '1') || 1
        const perPage = Math.min(200, Number(url.searchParams.get('per_page') ?? '50') || 50)
        const start = (page - 1) * perPage
        const items = api.logs.slice(start, start + perPage)
        const total = api.logs.length
        return ok({
          items,
          total,
          page,
          per_page: perPage,
          pages: Math.max(1, Math.ceil(total / perPage)),
        })
      }),
    ]
  })(),
]

function makeLog(api: AdminMockState, action: string, target: string, detail: string) {
  return {
    id: api.nextLogId++,
    user_id: 1,
    username: 'admin',
    action,
    target,
    detail,
    created_at: MOCK_CREATED_AT,
  }
}

/** 测试间复位管理端 Mock 状态，避免跨测试污染（创建/删除在内存态累积）。 */
export function resetAdminMock(): void {
  adminMockState.users = fixtures.adminUsers.map((u) => ({ ...u }))
  adminMockState.logs = fixtures.adminLogs.map((l) => ({ ...l }))
  adminMockState.nextId = Math.max(0, ...fixtures.adminUsers.map((u) => u.id)) + 1
  adminMockState.nextLogId = Math.max(0, ...fixtures.adminLogs.map((l) => l.id)) + 1
}

// ───────── 星辰 AI（53 页 v2 /xingchen）：ai_consult 任务 + 多会话 ─────────
// 任务态可变副本：POST 创建 → GET 轮询（首次 running、二次 success 带样例结果）→ DELETE 取消。
// 会话态可变副本：列表/创建/读取/保存/删除/导出共享同一份，使「创建后列表出现新会话」可被测。
// ⚠️ 演示数据，非真实行情/真实 LLM；样例结果仅含 {answer, independent}（与后端 ai_answer 真实返回一致）。
interface ChatTask {
  status: 'pending' | 'running' | 'success' | 'error' | 'cancelled'
  pollCount: number
  result: unknown | null
  error: string | null
  /** 任务种类：决定 success 态注入哪份演示 result（ai_consult / analysis / pattern_scan）。 */
  kind: 'ai_consult' | 'analysis' | 'pattern_scan'
}
interface ChatConv {
  id: number
  title: string
  updated_at: string
  messages: Array<{ role: string; content: string; ts?: number; chips?: string[] }>
}
const chatMockState = {
  tasks: new Map<string, ChatTask>(),
  convs: new Map<number, ChatConv>(),
  nextConvId: Math.max(0, ...fixtures.chatConversations.map((c) => c.id)) + 1,
}
for (const c of fixtures.chatConversations) {
  chatMockState.convs.set(c.id, {
    id: c.id,
    title: c.title,
    updated_at: c.updated_at,
    messages: fixtures.chatMessages[c.id] ?? [],
  })
}
const CHAT_MOCK_NOW = '2026-11-13T10:05:00Z'

// 把 chatMockState 注入到 handlers（模块作用域，供 resetChatMock 在测试间复位）
void (() => {
  const handlersChat = [
    // ai_consult / analysis / pattern_scan 后台任务：POST /api/tasks/ → 返回 {task_id}（data 层）。
    // analysis 供个股研究页「五维综合评分」异步任务演示（契约见 scoreTask.ts）。
    http.post('/api/tasks/', async ({ request }) => {
      const body = (await request.json().catch(() => ({}))) as { type?: string; payload?: unknown }
      if (body.type !== 'ai_consult' && body.type !== 'analysis' && body.type !== 'pattern_scan') {
        return badRequest('仅支持 ai_consult / analysis / pattern_scan 类型（演示 Mock）')
      }
      // 前缀按类型区分（chat-api.test 锁定 mock-ai-consult- 前缀）
      const prefix =
        body.type === 'ai_consult'
          ? 'mock-ai-consult-'
          : body.type === 'analysis'
            ? 'mock-analysis-'
            : 'mock-pattern-scan-'
      const taskId = `${prefix}${Date.now()}-${Math.floor(Math.random() * 1e6)}`
      chatMockState.tasks.set(taskId, {
        status: 'running',
        pollCount: 0,
        result: null,
        error: null,
        kind: body.type,
      })
      return ok({ task_id: taskId, status: 'pending' })
    }),
    // POST /api/v2/pattern-scan/tasks —— 异步形态扫描专用提交端点（与后端 pattern_routes 对齐）。
    // 校验同后端：codes 须为 1~50 项 6 位数字；非法 400 validation_error（诚实拒绝，不静默兜底）。
    http.post('/api/v2/pattern-scan/tasks', async ({ request }) => {
      const body = (await request.json().catch(() => ({}))) as {
        codes?: unknown
        window_days?: unknown
      }
      const codes = Array.isArray(body.codes)
        ? body.codes.map((c) => String(c ?? '').trim()).filter(Boolean)
        : []
      if (codes.length < 1 || codes.length > 50 || codes.some((c) => !/^\d{6}$/.test(c))) {
        return badRequest('codes 须为 1~50 个 6 位数字股票代码')
      }
      const taskId = `mock-pattern-scan-${Date.now()}-${Math.floor(Math.random() * 1e6)}`
      chatMockState.tasks.set(taskId, {
        status: 'running',
        pollCount: 0,
        result: null,
        error: null,
        kind: 'pattern_scan',
      })
      return ok({ task_id: taskId, status: 'pending' }, 'pattern-scan 任务已提交')
    }),
    // GET /api/tasks/<id> → 轮询态；首次 running、二次 success 带样例结果（演示，无真实 LLM/评分/行情）
    http.get('/api/tasks/:id', ({ params }) => {
      const id = String(params.id)
      const t = chatMockState.tasks.get(id)
      if (!t) return notFound(`tasks/${id}`)
      t.pollCount += 1
      if (t.pollCount >= 2) {
        t.status = 'success'
        if (t.kind === 'analysis') t.result = fixtures.analysisTaskResult
        else if (t.kind === 'pattern_scan') t.result = fixtures.patternScanTaskResult
        else t.result = fixtures.chatSampleResult
      }
      // pattern_scan 进度由 pollCount 显式决定（mock 后端态，无"缺失"语义，不用 ?? 兜底）。
      // 非 pattern 任务给固定 0.5 演示进度——这是 mock 产出的真实值，不是缺数补零。
      const progress =
        t.status === 'success'
          ? 1
          : t.kind === 'pattern_scan'
            ? Math.min(90, t.pollCount * 30) / 100
            : 0.5
      return ok({
        task_id: id,
        task_type: t.kind,
        status: t.status,
        progress,
        stage: t.status === 'success' ? 'done' : t.kind === 'pattern_scan' ? 'scan' : 'analyzing',
        logs: [
          {
            stage: t.status === 'success' ? 'done' : t.kind === 'pattern_scan' ? 'scan' : 'analyzing',
            message: t.kind === 'pattern_scan' ? `[${t.pollCount}] 逐股扫描进行中` : '演示任务进度',
            ts: 1763023200,
          },
        ],
        result: t.result,
        error: t.error,
        created_at: 1763023200,
        updated_at: 1763023260,
      })
    }),
    // DELETE /api/tasks/<id> → 取消（演示：标记移除，文案由前端如实「已停止等待」）
    http.delete('/api/tasks/:id', ({ params }) => {
      chatMockState.tasks.delete(String(params.id))
      return ok(null)
    }),

    // 会话列表（404 由前端回退旧单记录模式；演示 Mock 始终返回 200 + conversations）
    http.get('/api/chat/conversations', () => {
      const list = [...chatMockState.convs.values()].map((c) => ({
        id: c.id,
        title: c.title,
        updated_at: c.updated_at,
        message_count: c.messages.length,
      }))
      return ok({ conversations: list })
    }),
    // 新建会话
    http.post('/api/chat/conversations', async ({ request }) => {
      const body = (await request.json().catch(() => ({}))) as { title?: string }
      const id = chatMockState.nextConvId++
      const title = (body.title ?? '').trim() || '新对话'
      chatMockState.convs.set(id, { id, title, updated_at: CHAT_MOCK_NOW, messages: [] })
      return ok({ id, title })
    }),
    // 读取会话消息
    http.get('/api/chat/conversations/:id', ({ params }) => {
      const id = Number(params.id)
      const c = chatMockState.convs.get(id)
      if (!c) return notFound(`chat/conversations/${id}`)
      return ok({ id: c.id, title: c.title, messages: c.messages })
    }),
    // 保存会话消息（落库归一化：仅 user/assistant；其余前端态不落库）
    http.post('/api/chat/conversations/:id', async ({ request, params }) => {
      const id = Number(params.id)
      const c = chatMockState.convs.get(id)
      if (!c) return notFound(`chat/conversations/${id}`)
      const body = (await request.json().catch(() => ({}))) as { messages?: unknown[] }
      const clean = (body.messages ?? []).filter(
        (m): m is { role: string; content: string } =>
          !!m && (m as any).role != null && (m as any).content != null,
      )
      c.messages = clean
        .filter((m) => m.role === 'user' || m.role === 'assistant')
        .map((m) => ({ role: m.role, content: String(m.content) }))
      c.updated_at = CHAT_MOCK_NOW
      return ok(null)
    }),
    // 删除会话
    http.delete('/api/chat/conversations/:id', ({ params }) => {
      chatMockState.convs.delete(Number(params.id))
      return ok(null)
    }),
    // 旧单记录模式兜底（GET /api/chat/history，供 404 回退路径测试）
    http.get('/api/chat/history', () => ok({ messages: fixtures.chatHistory })),
    // 导出：json = 信封 data；markdown = 原始文本（非 JSON 信封，后端返回 text/markdown 字节）
    http.get('/api/chat/conversations/:id/export', ({ params, request }) => {
      const id = Number(params.id)
      const c = chatMockState.convs.get(id)
      if (!c) {
        return HttpResponse.json(
          { status: 'error', code: 'not_found', message: `会话不存在：${id}`, data: null },
          { status: 404 },
        )
      }
      const fmt = new URL(request.url).searchParams.get('format') ?? 'markdown'
      if (fmt === 'json') {
        return ok({ id: c.id, title: c.title, messages: c.messages })
      }
      const md = `# ${c.title}\n\n` +
        c.messages
          .map((m) =>
            m.role === 'user'
              ? `## 🙋 你问\n\n${m.content}\n\n---\n\n`
              : `## 🤖 星辰 AI\n\n${m.content}\n\n---\n\n`,
          )
          .join('')
      return HttpResponse.text(md, { headers: { 'Content-Type': 'text/markdown; charset=utf-8' } })
    }),
  ]
  // 合并进主 handlers 列表
  handlers.push(...handlersChat)
})()

/** 测试间复位星辰 AI Mock 状态，避免跨测试污染（任务/会话在内存态累积）。 */
export function resetChatMock(): void {
  chatMockState.tasks.clear()
  chatMockState.convs.clear()
  chatMockState.nextConvId = Math.max(0, ...fixtures.chatConversations.map((c) => c.id)) + 1
  for (const c of fixtures.chatConversations) {
    chatMockState.convs.set(c.id, {
      id: c.id,
      title: c.title,
      updated_at: c.updated_at,
      messages: fixtures.chatMessages[c.id] ?? [],
    })
  }
}

/** 股票搜索（v2 全站通用输入）：与后端同口径从演示池召回，空查询返回诚实空数组。 */
handlers.push(
  http.get('/api/stocks/search', ({ request }) => {
    const u = new URL(request.url)
    const q = (u.searchParams.get('q') ?? '').trim()
    const raw = Number(u.searchParams.get('limit') ?? '10')
    const limit = Number.isFinite(raw) && raw > 0 ? Math.min(50, Math.trunc(raw)) : 10
    return ok(matchStockPool(fixtures.stockSearchPool, q, limit))
  }),
)

/**
 * v1/v2 parity 批次 A 类写端点统一接线（2026-11-16）。
 *
 * 后端早已注册 /api/watchlist、/api/junk-stocks、/api/user-scores、
 * /api/price-alerts、/api/market-alerts、/api/forum/posts、/api/auth/* 等写端点，
 * 但 v2 此前整批悬空。三组 handler 与既有只读 handler 合并进同一数组，
 * 供 MSW node/browser 两个入口共用，杜绝「页面调得到、演示态没注册」的漂移。
 *
 * ⚠️ 实盘红线（条件单 / 真实券商下单）不在此注册，v2 明确不提供。
 */
handlers.push(...userCollectionsHandlers, ...alertWriteHandlers, ...communityHandlers)
handlers.push(...batchBHandlers)
handlers.push(...batchDHandlers)

/** 三组写端点内存态复位（测试间调用，与 resetAdminMock / resetChatMock 同范式）。 */
export { resetUserCollectionsMock, resetAlertWriteMock, resetCommunityMock, resetBatchBMock }

/** 一次性复位全部演示态写状态，供全局 setup 使用。 */
export function resetAllWriteMocks(): void {
  resetUserCollectionsMock()
  resetAlertWriteMock()
  resetCommunityMock()
  resetBatchBMock()
}
