import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { SystemStatusView } from './SystemStatusView'
import type { P1SyncStatus, BacktestRuns, DataRefreshState } from '@/api/schemas/read'

vi.mock('@/api/read', () => ({
  getP1SyncStatus: vi.fn(),
  getBacktestRuns: vi.fn(),
  getDataRefreshState: vi.fn(),
}))
// T-1288：/ops 新增「各数据源时效」区块（数据来自 /diagnostics 的 freshness），
// 必须一并 mock，否则测试会真的发请求。
vi.mock('@/api/diagnostics', () => ({
  getDiagnostics: vi.fn(),
  probeEndpoints: vi.fn(),
  mocksEnabled: vi.fn(() => false),
}))
import { getP1SyncStatus, getBacktestRuns, getDataRefreshState } from '@/api/read'
import { getDiagnostics } from '@/api/diagnostics'
const syncMock = vi.mocked(getP1SyncStatus)
const runsMock = vi.mocked(getBacktestRuns)
const refreshMock = vi.mocked(getDataRefreshState)
const diagMock = vi.mocked(getDiagnostics)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const syncOk = {
  run_at: '2026-03-01 08:00',
  ok: true,
  mode: 'daily',
  interval_minutes: 60,
  counts: { copy: 2, unchanged: 3 },
  health: {
    status: 'ok',
    message: '全部模型信号新鲜',
    age_days: 1,
    rows: [
      {
        file: 'signal_h10.json', model_key: 'h10', latest_date: '2026-10-16',
        age_days: 1, structural_ok: true, freshness_ok: true,
      },
    ],
  },
  // 真实文件含绝对路径；后端已剔除，前端 catchall 收到也绝不渲染
  target_dir: 'E:/project/sj/data/P1/processed/signals',
} as unknown as P1SyncStatus

const runsOk = {
  runs: [{
    run_id: 'r1', created_at: '2026-03-01', status: 'done',
    summary: {
      ticker: '600000', strategy: 'momentum',
      total_return_pct: -12.5, max_drawdown_pct: -8.25, sharpe_ratio: -0.85,
      trade_count: 12,
    },
  }],
} as BacktestRuns

const refreshOk = {
  attempts_today: 2, last_run_date: '2026-03-01', last_result: 'ok',
  finished_at: '2026-03-01 15:30', last_csv_date: '2026-02-28', detail: 'refresh ok',
} as DataRefreshState

/** /diagnostics 只用到 freshness 区块；其余字段给出最小合法值，避免 schema 解析失败。 */
const diagOk = {
  sources: { available: true, summary: '4/4 可用', checked_at: '2026-03-01 08:00', items: [], reason: null },
  freshness: {
    available: true,
    rows: [
      { key: 'p1', name: 'P1 信号', as_of: '2026-10-16', lag_days: 2, status: 'ok' },
      { key: 'breadth', name: '广度', as_of: '2026-09-01', lag_days: 10, status: 'stale' },
      { key: 'warn_src', name: '偏旧源', as_of: '2026-10-10', lag_days: 5, status: 'warn' },
      { key: 'x', name: '未知源', as_of: null, lag_days: null, status: 'unknown' },
    ],
    reason: null,
  },
  refresh_plan: [
    {
      cmd_id: 'daily_snapshot',
      cmd: 'python scripts/daily_snapshot.py',
      mode: 'live',
      desc: '抓今日牧羊人指标+连板梯队+推导仓位并落盘（一条命令覆盖 3 源）',
      covers: ['牧羊人情绪', '连板晋级率', '今日快照'],
      stale_sources: ['今日快照'],
    },
  ],
  endpoints: [],
  probe: null,
  note: '检测结论仅代表当前时刻连通性',
}

beforeEach(() => {
  syncMock.mockReset().mockResolvedValue(syncOk)
  runsMock.mockReset().mockResolvedValue(runsOk)
  refreshMock.mockReset().mockResolvedValue(refreshOk)
  diagMock.mockReset().mockResolvedValue(diagOk as unknown as Awaited<ReturnType<typeof getDiagnostics>>)
})

describe('SystemStatusView · 数据与运维状态 · 四源独立 + 负收益口径', () => {
  it('四源成功 → 各自独立渲染（同步/时效/回测/刷新）', async () => {
    renderWithClient(<SystemStatusView />)
    // 标题常驻，必须 await 仅数据态才出现的元素作为加载完成信号
    expect(await screen.findByText('2026-03-01 08:00')).toBeTruthy()
    expect(screen.getByText('P1 信号同步')).toBeTruthy()
    expect(screen.getByText('600000')).toBeTruthy()
    expect(screen.getByText('refresh ok')).toBeTruthy()
    expect(screen.getByText('数据源时效')).toBeTruthy()
  })

  it('任一源失败不影响另几块（不连带整页空白）', async () => {
    syncMock.mockRejectedValue(new Error('同步状态挂了'))
    diagMock.mockRejectedValue(new Error('时效接口挂了'))
    renderWithClient(<SystemStatusView />)
    await expect(screen.findByText('同步状态挂了')).resolves.toBeTruthy()
    await expect(screen.findByText('时效接口挂了')).resolves.toBeTruthy()
    // 另两块照常渲染
    expect(screen.getByText('600000')).toBeTruthy()
    expect(screen.getByText('refresh ok')).toBeTruthy()
  })

  it('负收益 / 负回撤 / 负 Sharpe 原样带符号，不取绝对值、不包装成领先', async () => {
    renderWithClient(<SystemStatusView />)
    expect(await screen.findByText('-12.50')).toBeTruthy()
    expect(screen.getByText('-8.25')).toBeTruthy()
    expect(screen.getByText('-0.85')).toBeTruthy()
    expect(screen.queryByText('+12.50')).toBeNull()
    expect(screen.queryByText('12.50')).toBeNull()
    expect(screen.getByText(/负收益与负 Sharpe 如实保留、未取绝对值/)).toBeTruthy()
  })

  it('字段缺失 → 一律「—」，不补零', async () => {
    runsMock.mockResolvedValue({
      runs: [{ run_id: 'r2', summary: {} }],
    } as BacktestRuns)
    refreshMock.mockResolvedValue({} as DataRefreshState)
    renderWithClient(<SystemStatusView />)
    expect(await screen.findByText('原始文件未提供明细')).toBeTruthy()
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(4)
    expect(screen.queryByText('0.00')).toBeNull()
  })

  it('绝对路径类字段绝不展示（后端脱敏 + 前端只渲染 schema 显式字段）', async () => {
    renderWithClient(<SystemStatusView />)
    expect(await screen.findByText('全部模型信号新鲜')).toBeTruthy()
    expect(screen.queryByText(/E:\/project/)).toBeNull()
    expect(screen.queryByText(/processed\/signals/)).toBeNull()
    expect(screen.getByText(/绝对路径类字段已由后端递归脱敏，本页不展示/)).toBeTruthy()
  })

  it('健康检查逐模型明细：达标 / 超 SLA / 结构校验如实区分', async () => {
    syncMock.mockResolvedValue({
      ...syncOk,
      health: {
        status: 'warn', message: '部分信号超 SLA', age_days: 10,
        rows: [
          { file: 'a.json', model_key: 'h10', latest_date: '2026-10-16', age_days: 1, structural_ok: true, freshness_ok: true },
          { file: 'b.json', model_key: 'h5', latest_date: '2026-08-01', age_days: 10, structural_ok: false, freshness_ok: false },
        ],
      },
    } as unknown as P1SyncStatus)
    renderWithClient(<SystemStatusView />)
    expect(await screen.findByText('达标')).toBeTruthy()
    expect(screen.getByText('超 SLA')).toBeTruthy()
    expect(screen.getByText('未通过')).toBeTruthy()
  })

  it('四源全空 → 4 个独立诚实空态，不互相掩盖', async () => {
    syncMock.mockResolvedValue(null as unknown as P1SyncStatus)
    runsMock.mockResolvedValue({ runs: [] } as BacktestRuns)
    refreshMock.mockResolvedValue(null as unknown as DataRefreshState)
    diagMock.mockResolvedValue(null as unknown as Awaited<ReturnType<typeof getDiagnostics>>)
    renderWithClient(<SystemStatusView />)
    await expect(screen.findByText('无同步状态记录')).resolves.toBeTruthy()
    expect(screen.getByText('无回测运行记录')).toBeTruthy()
    expect(screen.getByText('无刷新状态记录')).toBeTruthy()
    expect(screen.getByText('无数据源时效记录')).toBeTruthy()
  })

  it('重点排版：主标题 h1=brand-2 左条；四处带 id 的分节 h2 保持原样；免责短语=brand-1 strong（文案逐字不变）', async () => {
    const { container } = renderWithClient(<SystemStatusView />)
    await screen.findByText('2026-03-01 08:00')
    // 页面主标题（无 id，安全）：SectionTitle as=h1
    const h1 = container.querySelector('h1')!
    expect(h1.textContent).toBe('数据与运维状态')
    expect(h1.style.borderColor).toContain('var(--color-brand-2)')
    expect(h1.className).toContain('border-l-[3px]')
    expect(h1.className).not.toContain('text-lg')
    // 四处带 id 的分节标题（h1 之下的一级分区）= h2，id/className/aria 锚点不变，无品牌色
    const ids = ['ops-sync-title', 'ops-fresh-title', 'ops-runs-title', 'ops-refresh-title']
    const texts = ['P1 信号同步', '数据源时效', '回测运行记录', '数据刷新状态']
    ids.forEach((id, i) => {
      const h = container.querySelector(`#${id}`)!
      expect(h.tagName).toBe('H2')
      expect(h.textContent).toBe(texts[i])
      expect(h.className).toBe('text-title font-medium text-sf-ink-2')
      expect((h as HTMLElement).style.borderColor).toBe('')
      expect(h.parentElement!.getAttribute('aria-labelledby')).toBe(id)
    })
    // 底部 p 整句 textContent 逐字一致；原有 :94 真实性断言继续命中
    const note = screen.getByText(/负收益与负 Sharpe/)
    expect(note.textContent).toBe(
      '负收益与负 Sharpe 如实保留、未取绝对值；红涨绿跌沿用交易屏价格域语义。 回测结果不代表未来收益。数据来自 data/backtest_runs.json。',
    )
    const lead = screen.getByText('回测结果不代表未来收益')
    expect(lead.tagName).toBe('STRONG')
    expect(lead.className).toContain('font-bold')
    expect((lead as HTMLElement).style.color).toContain('var(--color-brand-ink)')
  })
})

describe('SystemStatusView · 各数据源时效（T-1288 从 /diagnostics 迁入）', () => {
  const freshnessTable = () => screen.getByRole('table', { name: '各数据源真实数据截止日、滞后天数与状态' })

  it('四档严重度如实区分：ok→正常 / warn→偏旧 / stale→陈旧 / unknown→未知', async () => {
    renderWithClient(<SystemStatusView />)
    expect(await screen.findByText('各数据源时效')).toBeTruthy()
    // 「正常」在 P1 同步块也有，必须限定在时效表内取值，避免跨区块误判
    const t = within(freshnessTable())
    expect(t.getByText('正常')).toBeTruthy()
    expect(t.getByText('偏旧')).toBeTruthy()
    expect(t.getByText('陈旧')).toBeTruthy()
    expect(t.getByText('未知')).toBeTruthy()
    // 真实数据截止日原样显示，缺失显「—」不补 0
    expect(t.getByText('2026-10-16')).toBeTruthy()
    expect(t.getAllByText('—').length).toBeGreaterThanOrEqual(2)
    // 旧实现把 warn/stale 压成同词同色；严重度必须能从颜色区分
    expect(t.getByText('陈旧').className).toContain('text-sf-danger')
    expect(t.getByText('偏旧').className).toContain('text-sf-warn')
    expect(t.getByText('正常').className).toContain('text-sf-ok')
  })

  it('freshness.available=false → 独立报 reason，绝不包装成「全部正常」', async () => {
    diagMock.mockResolvedValue({
      ...diagOk,
      freshness: { available: false, rows: [], reason: 'health_rows 异常' },
    } as unknown as Awaited<ReturnType<typeof getDiagnostics>>)
    renderWithClient(<SystemStatusView />)
    await expect(screen.findByText('检测不可用：health_rows 异常')).resolves.toBeTruthy()
    expect(screen.queryByRole('table', { name: '各数据源真实数据截止日、滞后天数与状态' })).toBeNull()
    // 其余三块照常
    expect(screen.getByText('600000')).toBeTruthy()
    expect(screen.getByText('refresh ok')).toBeTruthy()
  })

  it('时效明细为空 → 诚实空态，不伪造行', async () => {
    diagMock.mockResolvedValue({
      ...diagOk,
      freshness: { available: true, rows: [], reason: null },
    } as unknown as Awaited<ReturnType<typeof getDiagnostics>>)
    renderWithClient(<SystemStatusView />)
    await expect(screen.findByText('原始文件未提供逐源时效明细。')).resolves.toBeTruthy()
    expect(screen.queryByRole('table', { name: '各数据源真实数据截止日、滞后天数与状态' })).toBeNull()
  })
})

describe('SystemStatusView · 陈旧了怎么修（T-1289）', () => {
  const card = () => within(screen.getByRole('region', { name: /陈旧了怎么修/ }))

  it('有陈旧源 → 逐条给命令、模式、覆盖源与需刷新源；只展示不代跑', async () => {
    renderWithClient(<SystemStatusView />)
    await screen.findByText('各数据源时效')
    const c = card()
    expect(c.getByText(/需刷新：今日快照/)).toBeTruthy()
    expect(c.getByText(/覆盖：牧羊人情绪、连板晋级率、今日快照/)).toBeTruthy()
    expect(c.getByText('需联网')).toBeTruthy()
    expect(c.getByText('python scripts/daily_snapshot.py')).toBeTruthy()
    // 只读红线：页面不提供任何执行按钮
    expect(c.queryByRole('button')).toBeNull()
    expect(c.getByText(/只给命令，不自动执行/)).toBeTruthy()
  })

  it('跨仓数据 → 标注「跨仓数据」而不是「需联网」，不误导成本仓可单独跑通', async () => {
    diagMock.mockResolvedValue({
      ...diagOk,
      refresh_plan: [{
        cmd_id: 'p1_event', cmd: 'python scripts/p1_sync_daily.py --once', mode: 'external',
        desc: '事件因子信号由独立仓库生成；本仓经 p1_sync 同步拉取副本',
        covers: ['P1 事件因子'], stale_sources: ['P1 事件因子'],
      }],
    } as unknown as Awaited<ReturnType<typeof getDiagnostics>>)
    renderWithClient(<SystemStatusView />)
    await screen.findByText('各数据源时效')
    const c = card()
    expect(c.getByText('跨仓数据')).toBeTruthy()
    expect(c.queryByText('需联网')).toBeNull()
  })

  it('★ 计划为空 [] → 「无需刷新」；计划为 null → 「不可得」，两者文案必须不同', async () => {
    diagMock.mockResolvedValue({
      ...diagOk, refresh_plan: [],
    } as unknown as Awaited<ReturnType<typeof getDiagnostics>>)
    const r1 = renderWithClient(<SystemStatusView />)
    await expect(
      screen.findByText(/当前没有陈旧或停更的源，无需刷新/),
    ).resolves.toBeTruthy()
    expect(screen.queryByText(/刷新计划生成失败/)).toBeNull()
    r1.unmount()

    diagMock.mockResolvedValue({
      ...diagOk, refresh_plan: null,
    } as unknown as Awaited<ReturnType<typeof getDiagnostics>>)
    renderWithClient(<SystemStatusView />)
    await expect(screen.findByText(/刷新计划生成失败（读不到健康数据）/)).resolves.toBeTruthy()
    expect(screen.getByText(/这不等于「无需刷新」/)).toBeTruthy()
    expect(screen.queryByText(/无需刷新。/)).toBeNull()
  })

  it('旧后端没有该字段 → 显「未提供」，不冒充「无需刷新」', async () => {
    const noPlan = { ...diagOk }
    delete (noPlan as { refresh_plan?: unknown }).refresh_plan
    diagMock.mockResolvedValue(noPlan as unknown as Awaited<ReturnType<typeof getDiagnostics>>)
    renderWithClient(<SystemStatusView />)
    await expect(screen.findByText(/后端未提供刷新计划/)).resolves.toBeTruthy()
    expect(screen.queryByText(/当前没有陈旧或停更的源，无需刷新/)).toBeNull()
  })
})
