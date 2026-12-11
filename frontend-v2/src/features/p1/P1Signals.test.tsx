import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { P1Signals, signalFileTitle } from './P1Signals'

vi.mock('@/api/read', () => ({
  getP1Signals: vi.fn(),
}))
import { getP1Signals } from '@/api/read'
const mocked = vi.mocked(getP1Signals)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const okData = {
  signal_h10: {
    latest_date: '2026-10-16',
    generated_at: '2026-11-02',
    top_long: [{ symbol: '600000', name: '浦发银行', pred: 0.1234, rank: 1.5 }],
    top_short: [{ symbol: '600001', name: '邯郸钢铁', pred: 0.5, rank: 2.0 }],
  },
}

beforeEach(() => {
  mocked.mockReset()
})

describe('P1Signals 四态', () => {
  it('loading 显示加载占位', () => {
    mocked.mockImplementation(() => new Promise<never>(() => {}))
    renderWithClient(<P1Signals />)
    expect(screen.getByText('加载中…')).toBeTruthy()
  })

  it('error 显示错误态', async () => {
    mocked.mockRejectedValue(new Error('P1 信号加载失败'))
    renderWithClient(<P1Signals />)
    await expect(screen.findByText('P1 信号加载失败')).resolves.toBeTruthy()
  })

  it('ok 渲染信号文件 + 多空 TOP 表（含名称列，pred/rank 格式化，null→—）', async () => {
    mocked.mockResolvedValue(okData)
    renderWithClient(<P1Signals />)
    // 标题始终存在，改用数据态才出现的信号文件名作为加载完成信号
    expect(await screen.findByText('signal_h10')).toBeTruthy()
    expect(screen.getByText('P1 量化信号')).toBeTruthy()
    expect(screen.getByText(/数据日 2026-10-16 · 生成时间 2026-11-02/)).toBeTruthy()
    expect(screen.getByText('多头 TOP')).toBeTruthy()
    expect(screen.getByText('空头 TOP')).toBeTruthy()
    // 读屏要能报出表名：每张表都带 sr-only caption（2026-12-11 语义巡检）
    expect(screen.getByRole('table', { name: /多头 TOP：代码、名称、预测得分、全市场分位/ })).toBeTruthy()
    expect(screen.getByRole('table', { name: /空头 TOP：代码、名称、预测得分、全市场分位/ })).toBeTruthy()
    // 表头出现「名称」（多头/空头两张表各一列）
    expect(screen.getAllByText('名称')).toHaveLength(2)
    // 股票名称/代码在榜单与「一句话结论」中都会出现，用 getAllByText 证明渲染
    expect(screen.getAllByText('浦发银行').length).toBeGreaterThan(0)
    expect(screen.getAllByText('邯郸钢铁').length).toBeGreaterThan(0)
    expect(screen.getAllByText('600000').length).toBeGreaterThan(0)
    expect(screen.getByText('0.1234')).toBeTruthy()
    expect(screen.getByText('1.500')).toBeTruthy()
    expect(screen.getAllByText('600001').length).toBeGreaterThan(0)
    // 新手模式默认开启：显示 3 步引导；关闭后隐藏
    expect(screen.getByTestId('p1-beginner-guide')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('新手模式'))
    expect(screen.queryByTestId('p1-beginner-guide')).toBeNull()
  })

  it('融合信号显示「设计性滞后」说明；普通模型不显示（避免误判为停更）', async () => {
    mocked.mockResolvedValue({
      signal_fusion_h10: {
        latest_date: '2026-11-26',
        generated_at: '2026-12-11T16:00:54',
        model: 'fusion',
        horizon: 10,
        top_long: [{ symbol: '600000', name: '浦发银行', pred: 0.1, rank: 1.0 }],
        top_short: [],
      },
      signal_gru_h10: {
        latest_date: '2026-12-10',
        generated_at: '2026-12-11T15:58:11',
        model: 'gru',
        horizon: 10,
        top_long: [{ symbol: '600519', name: '贵州茅台', pred: 0.2, rank: 1.0 }],
        top_short: [],
      },
    })
    const { container } = renderWithClient(<P1Signals />)
    // 文件名符合 signal_<模型>_h<窗口> → 渲染为中文卡片标题
    expect(await screen.findByText(/信号模型 fusion · 预测窗口 10 天/)).toBeTruthy()
    // 融合卡片的说明只出现一次，且点明「不是抓取失败」
    expect(screen.getAllByTestId('fusion-lag-note')).toHaveLength(1)
    expect(container.textContent).toContain('设计上比四路模型滞后约 10 个交易日')
    expect(container.textContent).toContain('不是抓取失败')
  })

  it('空对象 → 暂无 P1 信号文件（诚实空态）', async () => {
    mocked.mockResolvedValue({})
    renderWithClient(<P1Signals />)
    await expect(screen.findByText('暂无 P1 信号文件')).resolves.toBeTruthy()
    expect(screen.getByText(/data\/p1_signals/)).toBeTruthy()
  })

  it('name 为 null 或缺失时显示「—」（诚实空，不编造名称）', async () => {
    mocked.mockResolvedValue({
      signal_nullname: {
        latest_date: '2026-10-16',
        generated_at: '2026-11-02',
        // 多头：name 显式为 null；空头：name 字段缺失
        top_long: [{ symbol: '600000', name: null, pred: 0.1234, rank: 1.5 }],
        top_short: [{ symbol: '600001', pred: 0.5, rank: 2.0 }],
      },
    })
    renderWithClient(<P1Signals />)
    expect(await screen.findByText('signal_nullname')).toBeTruthy()
    // pred/rank 均为有效数值，出现的「—」只能来自 name（null 与缺失各一处）
    expect(screen.getAllByText('—')).toHaveLength(2)
    expect(screen.getAllByText('600000').length).toBeGreaterThan(0)
    expect(screen.getAllByText('600001').length).toBeGreaterThan(0)
  })

  it('signal_<模型>_h<窗口>.json 文件名 → 中文卡片标题（用户可读）；解析不出原样保留', async () => {
    mocked.mockResolvedValue({
      'signal_baseline20_h20.json': {
        latest_date: '2026-11-30',
        generated_at: '2026-12-01T17:48:56',
        top_long: [{ symbol: '600000', name: '浦发银行', pred: 0.1, rank: 1.0 }],
      },
    })
    renderWithClient(<P1Signals />)
    // 文件名被翻译成中文标题（不再裸露 signal_*.json）
    expect(await screen.findByText('信号模型 baseline20 · 预测窗口 20 天')).toBeTruthy()
    expect(screen.queryByText('signal_baseline20_h20.json')).toBeNull()
    // ISO 时间戳的 T 转为空格，英文键 latest_date/generated 换成中文标签
    expect(screen.getByText(/数据日 2026-11-30 · 生成时间 2026-12-01 17:48:56/)).toBeTruthy()
    // signalFileTitle 纯函数：非标准命名原样返回，不编造语义
    expect(signalFileTitle('signal_h10')).toBe('signal_h10')
    expect(signalFileTitle('别的文件.json')).toBe('别的文件.json')
  })
})
