import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { DiagnosticsView } from './DiagnosticsView'
import type { Diagnostics } from '@/api/schemas/diagnostics'
import { sourceProbeKind } from '@/api/schemas/diagnostics'

vi.mock('@/api/diagnostics', () => ({
  getDiagnostics: vi.fn(),
  probeEndpoints: vi.fn(),
  mocksEnabled: vi.fn(() => false),
}))
import { getDiagnostics, probeEndpoints, mocksEnabled } from '@/api/diagnostics'
const diagMock = vi.mocked(getDiagnostics)
const probeMock = vi.mocked(probeEndpoints)
const mocksMock = vi.mocked(mocksEnabled)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

function makeDiag(overrides: Record<string, unknown> = {}): Diagnostics {
  return {
    sources: {
      available: true, summary: '4/4 可用', checked_at: '2026-03-01 08:00',
      items: [{ key: 'akshare', label: 'akshare', ok: true, detail: 'installed', tables: { daily: 5000 } }],
      reason: null,
    },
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
    endpoints: [
      {
        path: '/api/v2/read/daily-snapshot', needs_params: false,
        probe_path: '/api/v2/read/daily-snapshot', required_query: [], sample_query: null,
      },
    ],
    probe: null,
    note: '检测结论仅代表当前时刻连通性',
    ...overrides,
  } as unknown as Diagnostics
}

beforeEach(() => {
  diagMock.mockReset().mockResolvedValue(makeDiag())
  probeMock.mockReset().mockResolvedValue([])
  mocksMock.mockReset().mockReturnValue(false)
})

describe('DiagnosticsView · 数据源与接口检测 · 零网络 + 诚实降级', () => {
  it('默认零网络：probe=false 查询，不发任何端点探测，probe=null 显「尚未探测」', async () => {
    renderWithClient(<DiagnosticsView />)
    expect(await screen.findByText('数据源与接口检测')).toBeTruthy()
    expect(await screen.findByText('尚未探测（默认零网络）。')).toBeTruthy()
    expect(diagMock).toHaveBeenCalledWith(false)
    expect(probeMock).not.toHaveBeenCalled()
    expect(screen.getByText('开始真实网络探测')).toBeTruthy()
  })

  it('loading / error / 空数据 四态', async () => {
    const { unmount } = renderWithClient(<DiagnosticsView />)
    expect(screen.getByText('加载中…')).toBeTruthy()
    unmount()

    diagMock.mockRejectedValue(new Error('诊断数据加载失败'))
    const r2 = renderWithClient(<DiagnosticsView />)
    await expect(screen.findByText('诊断数据加载失败')).resolves.toBeTruthy()
    r2.unmount()

    diagMock.mockResolvedValue(null as unknown as Diagnostics)
    renderWithClient(<DiagnosticsView />)
    await expect(screen.findByText('无检测数据')).resolves.toBeTruthy()
  })

  it('MSW 环境 → 显式警示「全部检测结果均为模拟数据」，不冒充真实连通性', async () => {
    mocksMock.mockReturnValue(true)
    renderWithClient(<DiagnosticsView />)
    expect(await screen.findByText(/全部检测结果（含四源网络探测与接口检测）均为模拟数据/)).toBeTruthy()
    expect(screen.getByText(/既不代表真实后端连通性，也不代表数据源通断/)).toBeTruthy()
    // 警示横幅常驻（在 QueryState 外），必须 await 数据态 Card 标题作为加载完成信号
    expect(await screen.findByText('四源网络探测（模拟数据）')).toBeTruthy()
  })

  it('未探测时「接口连通」显「未检测」，绝不补 0 冒充「0 个成功」', async () => {
    renderWithClient(<DiagnosticsView />)
    expect(await screen.findByText('未检测')).toBeTruthy()
    expect(screen.queryByText('0/0')).toBeNull()
    expect(screen.getByText('尚未检测。点击「开始检测」对 1 个端点发起真实请求。')).toBeTruthy()
  })

  it('probe.available=false → 独立显示 reason，绝不包装成「全部正常」', async () => {
    diagMock.mockResolvedValue(makeDiag({
      probe: { available: false, levels: [], reason: '四源探测脚本不可用' },
    }))
    renderWithClient(<DiagnosticsView />)
    await expect(screen.findByText('探测不可用：四源探测脚本不可用')).resolves.toBeTruthy()
    expect(screen.queryByText('通')).toBeNull()
  })

  it('probe.levels 为空 → 「探测未返回任何结果。」，不伪造四源状态', async () => {
    diagMock.mockResolvedValue(makeDiag({ probe: { available: true, levels: [], reason: null } }))
    renderWithClient(<DiagnosticsView />)
    await expect(screen.findByText('探测未返回任何结果。')).resolves.toBeTruthy()
  })

  it('sources / freshness 各自 available=false → 分区独立降级，其余分区照常', async () => {
    diagMock.mockResolvedValue(makeDiag({
      sources: { available: false, summary: null, checked_at: null, items: [], reason: '依赖模块缺失' },
      freshness: { available: false, rows: [], reason: 'health_rows 异常' },
    }))
    renderWithClient(<DiagnosticsView />)
    await expect(screen.findByText('检测不可用：依赖模块缺失')).resolves.toBeTruthy()
    expect(screen.getByText('检测不可用：health_rows 异常')).toBeTruthy()
    // 接口检测分区仍照常渲染
    expect(screen.getByText('只读端点连通性')).toBeTruthy()
  })

  it('freshness 严重度如实：ok→正常 / warn→偏旧 / stale→陈旧 / unknown→未知', async () => {
    renderWithClient(<DiagnosticsView />)
    expect(await screen.findByText('各数据源时效')).toBeTruthy()
    expect(screen.getByText('正常')).toBeTruthy()
    expect(screen.getByText('偏旧')).toBeTruthy()
    expect(screen.getByText('陈旧')).toBeTruthy()
    expect(screen.getByText('未知')).toBeTruthy()
    expect(screen.getByText('2026-10-16')).toBeTruthy()
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(1)
    // 旧实现把 warn/stale 压成同词同色；现在严重度必须能从颜色区分
    expect(screen.getByText('陈旧').className).toContain('text-sf-danger')
    expect(screen.getByText('偏旧').className).toContain('text-sf-warn')
    expect(screen.queryByText('滞后')).toBeNull()
  })

  it('点击「开始检测」→ 对可探测端点发起真实 GET 并如实记录结果', async () => {
    probeMock.mockResolvedValue([{
      path: '/api/v2/read/daily-snapshot', httpStatus: 200, envelopeStatus: 'ok',
      envelopeCode: 'ok', ok: true, latencyMs: 42, detail: '正常',
    }])
    renderWithClient(<DiagnosticsView />)
    expect(await screen.findByText('开始检测')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '开始检测' }))
    expect(await screen.findByText('42 ms')).toBeTruthy()
    expect(probeMock).toHaveBeenCalledWith(['/api/v2/read/daily-snapshot'])
    expect(screen.getByText('1/1')).toBeTruthy()
    // 「正常」同时出现在时效表与探测结果表 → 至少 2 处
    expect(screen.getAllByText('正常').length).toBeGreaterThanOrEqual(2)
  })

  it('业务降级 code=unavailable → 单独标注，绝不洗成成功（0/1）', async () => {
    probeMock.mockResolvedValue([{
      path: '/api/v2/read/position-allocation', httpStatus: 200, envelopeStatus: 'error',
      envelopeCode: 'unavailable', ok: false, latencyMs: 12,
      detail: '业务降级（数据源暂不可用 / unavailable）',
    }])
    renderWithClient(<DiagnosticsView />)
    expect(await screen.findByText('开始检测')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '开始检测' }))
    expect(await screen.findByText(/业务降级（数据源暂不可用/)).toBeTruthy()
    expect(screen.getByText('error · unavailable')).toBeTruthy()
    expect(screen.getByText('0/1')).toBeTruthy()
    expect(screen.getByText(/业务降级 1 项（非接口故障）/)).toBeTruthy()
  })

  it('真接口故障 HTTP 500 → 不带业务降级标记，降级计数为 0', async () => {
    probeMock.mockResolvedValue([{
      path: '/api/v2/read/daily-snapshot', httpStatus: 500, envelopeStatus: null,
      envelopeCode: null, ok: false, latencyMs: 8, detail: 'HTTP 500',
    }])
    renderWithClient(<DiagnosticsView />)
    expect(await screen.findByText('开始检测')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '开始检测' }))
    expect(await screen.findByText('HTTP 500')).toBeTruthy()
    expect(screen.getByText('0/1')).toBeTruthy()
    expect(screen.getByText(/业务降级 0 项（非接口故障）/)).toBeTruthy()
  })

  it('四源探测三态：通 / 无数据 / 不通；真实异常原因不得被洗成「无数据」', async () => {
    diagMock.mockResolvedValue(makeDiag({
      probe: {
        available: true, reason: null,
        levels: [
          { level: 'L1', ok: true, detail: '20 行 / 600519', latency_ms: 59 },
          { level: 'L2', ok: false, detail: 'BaoStock: 无数据', latency_ms: 120 },
          { level: 'L4', ok: false, detail: '东方财富: ProxyError: Unable to connect to proxy', latency_ms: 254 },
        ],
      },
    }))
    renderWithClient(<DiagnosticsView />)
    expect(await screen.findByText('通')).toBeTruthy()
    expect(screen.getByText('无数据')).toBeTruthy()
    expect(screen.getByText('不通')).toBeTruthy()
    expect(screen.getByText(/ProxyError/)).toBeTruthy()
    expect(screen.getByText('不通').className).toContain('text-sf-danger')
    expect(screen.getByText('无数据').className).toContain('text-sf-warn')
  })

  it('sourceProbeKind：异常类名优先于「无数据」字样，空 detail 不虚报故障', () => {
    expect(sourceProbeKind({ ok: true, detail: null })).toBe('ok')
    expect(sourceProbeKind({ ok: false, detail: 'akshare: 无数据' })).toBe('no_data')
    expect(sourceProbeKind({ ok: false, detail: 'akshare: ProxyError: ... 无数据' })).toBe('failure')
    expect(sourceProbeKind({ ok: false, detail: '东方财富: RemoteDisconnected: ... 无数据' })).toBe('failure')
    expect(sourceProbeKind({ ok: false, detail: '' })).toBe('no_data')
    expect(sourceProbeKind({ ok: false, detail: '连接超时' })).toBe('failure')
    expect(sourceProbeKind({ ok: false, detail: 'BaoStock: 无数据（模拟夹具）' })).toBe('no_data')
  })
})

describe('DiagnosticsView · 牧羊人历史完整性（T-1286）', () => {
  const shepherd = {
    available: true,
    csv: { exists: true, rows: 4845, last_date: '2026-12-11', size_bytes: 539961 },
    mirror: { exists: true, rows: 4845, last_date: '2026-12-11', size_bytes: 539961 },
    synced: true,
    drift: {
      checked_at: '2026-12-12 00:10:05',
      since: '2026-11-27',
      overwrite: false,
      count: 1,
      items: [{ date: '2026-11-27', column: 'connect_2b', old: 29, new: 23, rel: 0.207 }],
    },
    reason: null,
  }

  it('主档与镜像一致时显示行数与末行日期，并列出漂移记录', async () => {
    diagMock.mockResolvedValue(makeDiag({ shepherd_history: shepherd }))
    renderWithClient(<DiagnosticsView />)

    expect(await screen.findByText('③ 牧羊人历史完整性')).toBeTruthy()
    expect(screen.getByText('主档行数')).toBeTruthy()
    expect(screen.getAllByText('4845').length).toBeGreaterThanOrEqual(2)
    expect(screen.getByText('一致')).toBeTruthy()
    // 漂移明细：列名 + 旧值/新值 + 相对变化
    expect(screen.getByText('connect_2b')).toBeTruthy()
    expect(screen.getByText('20.7%')).toBeTruthy()
  })

  it('★ 无法判定时显示「无法判定」，绝不洗成「一致」', async () => {
    diagMock.mockResolvedValue(makeDiag({
      shepherd_history: { ...shepherd, synced: null, drift: null },
    }))
    renderWithClient(<DiagnosticsView />)

    expect(await screen.findByText('无法判定')).toBeTruthy()
    expect(screen.queryByText('一致')).toBeNull()
    // 无漂移记录时如实说明，不装作「零漂移」
    expect(screen.getByText(/尚无漂移记录/)).toBeTruthy()
  })

  it('旧后端未部署该字段时显示「未提供」，不显示为健康', async () => {
    diagMock.mockResolvedValue(makeDiag({ shepherd_history: undefined }))
    renderWithClient(<DiagnosticsView />)

    expect(await screen.findByText(/后端未提供该字段/)).toBeTruthy()
  })
})
