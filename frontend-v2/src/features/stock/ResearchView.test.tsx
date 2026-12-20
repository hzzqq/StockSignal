// @vitest-environment jsdom
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { http, HttpResponse } from 'msw'
import { handlers } from '@/mocks/handlers'
import { Providers } from '@/app/providers'
import { ResearchView } from './ResearchView'

/**
 * 个股研究页 · quick 子视图「分时数据独立四态」守卫。
 *
 * 契约取证（backend/api/read_routes.py::stock_intraday）：
 *   底层源存在，故**不走 not_found**；整取数失败/空时诚实返回
 *   status=ok + rows=[] + date=null，绝不 500 / 编造。
 * 因此「暂无分时数据」是正常业务态，必须显式告知；而接口失败必须走错误态，
 * 不能伪装成「无数据」（§30 DataExport 同族红线）。
 *
 * MSW 默认夹具对未知 code 返回 notFound，与后端不一致；本文件对两个端点
 * 均显式注入响应，只测前端契约，不依赖夹具差异。
 */
vi.mock('@tanstack/react-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@tanstack/react-router')>()
  return {
    ...actual,
    Link: ({
      children,
      className,
      to,
      search,
    }: {
      children?: ReactNode
      className?: string
      to?: string
      search?: unknown
    }) => (
      <a className={className} data-to={to} data-search={JSON.stringify(search ?? null)}>
        {children}
      </a>
    ),
  }
})

// jsdom 无 canvas；桩掉 EChart，用 testid 计数验证「两张图都在」，并捕获 option 供均线叠加断言。
const chartCapture = vi.hoisted(() => ({ options: [] as unknown[] }))
vi.mock('@/shared/charts/EChart', () => ({
  EChart: (props: { option: unknown }) => {
    chartCapture.options.push(props.option)
    return <div data-testid="echart" />
  },
}))

const server = setupServer(...handlers)

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }))
beforeEach(() => {
  chartCapture.options.length = 0
})
afterEach(() => {
  server.resetHandlers()
  cleanup()
})
afterAll(() => server.close())

// React Query 重试 + MSW 往返可能超过 findBy* 默认 1s；与既有 W4-B E2E 同用 5s。
const FIND = { timeout: 5000 }

const ok = (data: unknown) =>
  HttpResponse.json({ status: 'ok', code: 'ok', message: 'ok', data })

const KLINE_ROWS = [
  { date: '2026-11-05', open: 10, high: 11, low: 9, close: 10.5, volume: 100 },
  { date: '2026-11-06', open: 10.5, high: 11.2, low: 10, close: 11, volume: 120 },
]

type CapturedKlineOption = {
  legend?: { data?: string[] }
  series?: Array<{ name?: string; markPoint?: { data?: unknown[] } }>
}

/** 取最近一次 K 线图 option（以 legend 含「K线」识别，区别于分时图）。 */
function lastKlineOption(): CapturedKlineOption | undefined {
  return [...chartCapture.options]
    .reverse()
    .find((o) => {
      const data = (o as { legend?: { data?: unknown } }).legend?.data
      return Array.isArray(data) && data.includes('K线')
    }) as CapturedKlineOption | undefined
}
const INTRADAY_ROWS = [
  { time: '09:30', close: 10.2, volume: 100, amount: 1020 },
  { time: '09:31', close: 10.5, volume: 120, amount: 1260 },
]

function mockKline(rows: unknown[] = KLINE_ROWS) {
  server.use(
    http.get('/api/v2/read/stock-kline', () =>
      ok({ code: '600519', period: 'daily', rows, date: '2026-11-06', note: 'kline note' }),
    ),
  )
}

function mockIntraday(rows: unknown[], prevClose: number | null = 10) {
  server.use(
    http.get('/api/v2/read/stock-intraday', () =>
      ok({ code: '600519', date: '2026-11-06', rows, prev_close: prevClose, note: 'intraday note' }),
    ),
  )
}

beforeEach(() => {
  mockKline()
})

function renderView() {
  return render(
    <Providers>
      <ResearchView search={{ view: 'quick', code: '600519' }} />
    </Providers>,
  )
}

/** K 线 OHLC 表已改为折叠卡（defaultOpen=false）：断言表内容前先展开。 */
async function expandKlineTable() {
  const region = await screen.findByRole(
    'region',
    { name: 'K 线 OHLC 数据表（daily）' },
    FIND,
  )
  fireEvent.click(within(region).getByRole('button', { name: '展开 ▾' }))
}

describe('ResearchView · 分时数据不得静默省略（诚实红线）', () => {
  it('⚠️ 后端真实「无分时数据」= ok + rows=[] → 显式空态，且 K 线表不受连累', async () => {
    mockIntraday([])
    renderView()

    expect(await screen.findByText('暂无分时数据', {}, FIND)).toBeTruthy()
    expect(screen.getByText('暂无分时数据（未做填充或补零）')).toBeTruthy()
    // 主数据源独立：K 线表照常渲染（折叠卡需先展开）
    await expandKlineTable()
    expect(await screen.findByText('open', {}, FIND)).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('⚠️ 分时接口失败 → 错误态 alert，绝不伪装成「暂无分时数据」', async () => {
    server.use(
      http.get('/api/v2/read/stock-intraday', () =>
        HttpResponse.json(
          { status: 'error', code: 'boom', message: '分时接口 500', data: null },
          { status: 200 },
        ),
      ),
    )
    renderView()

    expect(await screen.findByText('分时接口 500', {}, FIND)).toBeTruthy()
    expect(screen.getByRole('alert')).toBeTruthy()
    expect(screen.queryByText('暂无分时数据')).toBeNull()
  })

  it('分时加载中 → 独立区块显示「加载中…」，不是整块消失', async () => {
    server.use(
      http.get('/api/v2/read/stock-intraday', () => new Promise<never>(() => {})),
    )
    renderView()

    await expandKlineTable()
    await waitFor(() => expect(screen.getByText('open')).toBeTruthy())
    const section = screen.getByTestId('intraday-section')
    expect(within(section).getByText('加载中…')).toBeTruthy()
  })

  it('分时成功 → K 线 + 分时两张图都在，无空/错态', async () => {
    mockIntraday(INTRADAY_ROWS)
    renderView()

    // K 线 + 分时两张图都在（多维度评分区的六维雷达图会再挂一个 EChart，故 >= 2）
    await waitFor(() => expect(screen.getAllByTestId('echart').length).toBeGreaterThanOrEqual(2))
    expect(screen.queryByText('暂无分时数据')).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('K 线 rows 空但分时有数据 → 主数据空态与分时图各自独立，不连带整页空白', async () => {
    mockKline([])
    mockIntraday(INTRADAY_ROWS)
    renderView()

    expect(await screen.findByText('暂无 K 线数据', {}, FIND)).toBeTruthy()
    expect(screen.getAllByTestId('echart').length).toBeGreaterThanOrEqual(1)
    expect(screen.queryByText('暂无分时数据')).toBeNull()
  })

  it('K 线 rows 空且后端给了 note → 空态直出真实原因，不再显示技术黑话', async () => {
    // T-1312：后端 stock-kline 在取数失败 / 该市场无可用源时会给 note（含实测证据），
    // 空态必须优先展示它；旧文案「rows 为空数组，未做填充」对用户等于没说。
    server.use(
      http.get('/api/v2/read/stock-kline', () =>
        ok({
          code: '600519',
          period: 'daily',
          rows: [],
          date: null,
          note: '北交所日线当前没有任何可用数据源（2026-12-14 实测）：新浪=有真实数据但源整体停更，最新只到 2025-04-30。',
          error: 'source_unavailable',
        }),
      ),
    )
    mockIntraday(INTRADAY_ROWS)
    renderView()

    expect(await screen.findByText('暂无 K 线数据', {}, FIND)).toBeTruthy()
    const hits = await screen.findAllByText(/没有任何可用数据源/, {}, FIND)
    expect(hits.length).toBeGreaterThanOrEqual(1)
    expect(screen.queryByText(/rows 为空数组/)).toBeNull()
  }, 15000)

  it('prev_close=null → 分时图仍渲染并如实标注「暂无昨收基准」', async () => {
    mockIntraday(INTRADAY_ROWS, null)
    renderView()

    // IntradayChart 在状态行与「分时明细表」折叠摘要中各有一处诚实标注，故用 findAll。
    const marks = await screen.findAllByText(/暂无昨收基准/, {}, FIND)
    expect(marks.length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByTestId('echart').length).toBeGreaterThanOrEqual(1)
  })
})

// ───────── 红圈名称回显 / 蓝圈 K 线周期 + 起止日期 ─────────
function mockProfile(name: string | null) {
  server.use(
    http.get('/api/v2/read/stock-profile', () =>
      ok({
        code: '600519',
        name,
        industry: null,
        board: null,
        core_business: null,
        price: null,
        market_cap: null,
        date: null,
        note: 'test profile',
      }),
    ),
  )
}

/** 捕获 K 线请求 URL，断言前端真的把 period/start/end 拼进了 query。 */
function spyKlineUrls(urls: string[]) {
  server.use(
    http.get('/api/v2/read/stock-kline', ({ request }) => {
      urls.push(request.url)
      return ok({ code: '600519', period: 'daily', rows: KLINE_ROWS, date: '2026-11-06', note: 'kline note' })
    }),
  )
}

describe('ResearchView · 当前标的名称（红圈）', () => {
  it('深链/默认代码未手动搜索 → 名称来自真实 profile，显示「名称（代码）」', async () => {
    mockProfile('贵州茅台')
    renderView()
    expect(await screen.findByTestId('current-stock-name', {}, FIND)).toBeTruthy()
    await waitFor(() =>
      expect(screen.getByTestId('current-stock-name').textContent).toBe('当前标的：贵州茅台（600519）'),
    )
  })

  it('profile 也取不到名称 → 只显示代码，绝不臆造名称', async () => {
    mockProfile(null)
    renderView()
    await waitFor(() =>
      expect(screen.getByTestId('current-stock-name').textContent).toBe('当前标的：600519'),
    )
  })
})

describe('ResearchView · K 线周期/起止日期（蓝圈）', () => {
  it('默认日 K + 无日期 → 请求不带 period/start/end 之外的臆造参数', async () => {
    const urls: string[] = []
    spyKlineUrls(urls)
    renderView()
    await waitFor(() => expect(urls.length).toBeGreaterThan(0))
    expect(urls[0]).toContain('code=600519')
    expect(urls[0]).toContain('period=daily')
    expect(urls[0]).not.toMatch(/[?&]start=/)
    expect(urls[0]).not.toMatch(/[?&]end=/)
  })

  it('点「年 K」→ 重新取数且 period=yearly，标题同步', async () => {
    const urls: string[] = []
    spyKlineUrls(urls)
    renderView()
    await waitFor(() => expect(urls.length).toBeGreaterThan(0))

    fireEvent.click(screen.getByRole('radio', { name: '年 K' }))
    await waitFor(() => expect(urls.some((u) => u.includes('period=yearly'))).toBe(true))
    expect(screen.getByText('K 线图表（yearly）')).toBeTruthy()
  })

  it('填起止日期 → 请求带真实 start/end（YYYY-MM-DD），区间由后端过滤', async () => {
    const urls: string[] = []
    spyKlineUrls(urls)
    renderView()
    await waitFor(() => expect(urls.length).toBeGreaterThan(0))

    fireEvent.change(screen.getByLabelText('起始'), { target: { value: '2026-01-01' } })
    fireEvent.change(screen.getByLabelText('终止'), { target: { value: '2026-06-30' } })
    await waitFor(() =>
      expect(
        urls.some((u) => u.includes('start=2026-01-01') && u.includes('end=2026-06-30')),
      ).toBe(true),
    )
  })

  it('起始>终止 → 显式提示且不把非法区间拼进请求', async () => {
    const urls: string[] = []
    spyKlineUrls(urls)
    renderView()
    await waitFor(() => expect(urls.length).toBeGreaterThan(0))

    fireEvent.change(screen.getByLabelText('起始'), { target: { value: '2026-07-01' } })
    fireEvent.change(screen.getByLabelText('终止'), { target: { value: '2026-01-01' } })
    expect(await screen.findByText(/日期范围无效/, {}, FIND)).toBeTruthy()
    // 起>止的非法组合绝不整组发给后端；退化为只按周期取数（存在一条不含日期的请求）。
    expect(
      urls.some((u) => u.includes('start=2026-07-01') && u.includes('end=2026-01-01')),
    ).toBe(false)
    await waitFor(() =>
      expect(urls.some((u) => !/[?&]start=/.test(u) && !/[?&]end=/.test(u))).toBe(true),
    )
  })

  it('「清除日期」→ 回到无边界，不再拼 start/end', async () => {
    const urls: string[] = []
    spyKlineUrls(urls)
    renderView()
    await waitFor(() => expect(urls.length).toBeGreaterThan(0))

    fireEvent.change(screen.getByLabelText('起始'), { target: { value: '2026-01-01' } })
    await waitFor(() => expect(urls.some((u) => u.includes('start=2026-01-01'))).toBe(true))
    const countAtClear = urls.length
    fireEvent.click(screen.getByRole('button', { name: '清除日期' }))
    await waitFor(() =>
      expect((screen.getByLabelText('起始') as HTMLInputElement).value).toBe(''),
    )
    // 清除动作之后发出的请求一律不带日期边界（缓存命中则零新请求，同样满足）。
    expect(
      urls.slice(countAtClear).some((u) => /[?&]start=/.test(u) || /[?&]end=/.test(u)),
    ).toBe(false)
  })
})

describe('均线自定义叠加（11 股票选取）', () => {
  it('默认 5/10/20；点选 MA60 后 K 线图 legend 同步出现 MA60', async () => {
    renderView()
    const ma60 = await screen.findByRole('button', { name: 'MA60' }, FIND)
    expect(ma60.getAttribute('aria-pressed')).toBe('false')
    expect(lastKlineOption()?.legend?.data ?? []).not.toContain('MA60')

    fireEvent.click(ma60)
    expect(ma60.getAttribute('aria-pressed')).toBe('true')
    await waitFor(() => {
      expect(lastKlineOption()?.legend?.data ?? []).toContain('MA60')
    }, FIND)
  })

  it('自定义 30,90 合并进图表 legend；无效周期提示且不新增', async () => {
    renderView()
    const input = await screen.findByLabelText('自定义均线', {}, FIND)
    fireEvent.change(input, { target: { value: '30,90' } })
    fireEvent.click(screen.getByRole('button', { name: '添加' }))
    await waitFor(() => {
      const data = lastKlineOption()?.legend?.data ?? []
      expect(data).toContain('MA30')
      expect(data).toContain('MA90')
    }, FIND)

    fireEvent.change(input, { target: { value: 'abc' } })
    fireEvent.click(screen.getByRole('button', { name: '添加' }))
    expect(screen.getByText(/已忽略无效均线周期：abc/)).toBeTruthy()
  })

  it('事件标注默认开启；无可用事件时如实提示', async () => {
    renderView()
    const checkbox = await screen.findByRole('checkbox', { name: /标注事件/ }, FIND)
    expect((checkbox as HTMLInputElement).checked).toBe(true)
    expect(await screen.findByText('暂无可用事件', {}, FIND)).toBeTruthy()
  })

  it('事件接口返回利好/利空时，K 线 markPoint 出现两条标注', async () => {
    server.use(
      http.get('/api/v2/read/stock-events', () =>
        ok({
          code: '600519',
          name: '贵州茅台',
          date: '2026-11-06',
          available: true,
          count: 2,
          events: [
            { date: '2026-11-05', title: '回购利好', source: null, url: null,
              sentiment: '正面', level: '小利好', score: 1, is_major: false },
            { date: '2026-11-06', title: '减持利空', source: null, url: null,
              sentiment: '负面', level: '小利空', score: -1, is_major: false },
          ],
          distribution: { 正面: 1, 负面: 1, 中性: 0 },
          note: '',
        }),
      ),
    )
    renderView()
    await waitFor(() => {
      const candle = lastKlineOption()?.series?.find((s) => s.name === 'K线')
      expect(candle?.markPoint?.data?.length ?? -1).toBeGreaterThanOrEqual(2)
    }, FIND)
  })
})

/**
 * T-1333 · 深链回写：页面内改视图 / 换股要写回 URL，否则复制地址发出去还是旧视图。
 * 这里只测纯组件的回调契约（路由 wrapper 的 navigate 由路由层负责）。
 */
describe('个股研究 · 深链回写（T-1333）', () => {
  it('切到「深度分析」→ 回写 {view: deep, code: 当前合法代码}', async () => {
    const onSearchChange = vi.fn()
    render(
      <Providers>
        <ResearchView search={{ view: 'quick', code: '600519' }} onSearchChange={onSearchChange} />
      </Providers>,
    )
    await screen.findByRole('radiogroup', { name: '研究视图' }, FIND)
    fireEvent.click(screen.getByRole('radio', { name: /深度分析/ }))
    expect(onSearchChange).toHaveBeenCalledWith({ view: 'deep', code: '600519' })
  })

  it('切回「快速选取」同样回写，且不带非法 code', async () => {
    const onSearchChange = vi.fn()
    render(
      <Providers>
        <ResearchView search={{ view: 'deep', code: '600519' }} onSearchChange={onSearchChange} />
      </Providers>,
    )
    await screen.findByRole('radiogroup', { name: '研究视图' }, FIND)
    fireEvent.click(screen.getByRole('radio', { name: /快速选取/ }))
    expect(onSearchChange).toHaveBeenCalledWith({ view: 'quick', code: '600519' })
  })
})

/**
 * 跨页入口（T-1346）：站内原先只有侧栏能进 /stock-events，
 * `?code=` 深链即便能分享也没有任何页面能走到——补一个带当前代码的入口。
 */
describe('ResearchView · 跨页深链入口', () => {
  it('顶部同时提供事件追踪与基本面两个入口，且都带当前代码', async () => {
    renderView()
    await screen.findByRole('radiogroup', { name: '研究视图' }, FIND)

    const events = screen.getByText('看事件追踪（600519）→')
    expect(events.getAttribute('data-to')).toBe('/stock-events')
    expect(events.getAttribute('data-search')).toBe(JSON.stringify({ code: '600519' }))

    const fundamentals = screen.getByText('← 返回基本面分析（600519）')
    expect(fundamentals.getAttribute('data-to')).toBe('/stock/fundamentals')
    expect(fundamentals.getAttribute('data-search')).toBe(JSON.stringify({ code: '600519' }))
  })
})
