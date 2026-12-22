import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AdvisorNotesPanel } from './AdvisorNotesPanel'
import type {
  AdvisorNotesData,
  AdvisorNotesBacktestData,
} from '@/api/schemas/advisorNotes'

vi.mock('@/api/advisorNotes', () => ({
  getAdvisorNotes: vi.fn(),
  putAdvisorNote: vi.fn(),
  deleteAdvisorNote: vi.fn(),
  backfillAdvisorNotes: vi.fn(),
  getAdvisorNotesBacktest: vi.fn(),
}))
import {
  getAdvisorNotes,
  putAdvisorNote,
  deleteAdvisorNote,
  backfillAdvisorNotes,
  getAdvisorNotesBacktest,
} from '@/api/advisorNotes'

const mockedNotes = vi.mocked(getAdvisorNotes)
const mockedPut = vi.mocked(putAdvisorNote)
const mockedDelete = vi.mocked(deleteAdvisorNote)
const mockedBackfill = vi.mocked(backfillAdvisorNotes)
const mockedBacktest = vi.mocked(getAdvisorNotesBacktest)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const notesData: AdvisorNotesData = {
  notes: {
    '2026-12-20': {
      date: '2026-12-20',
      user_note: '情绪回暖，打板赚钱效应尚可',
      indicators: { up_count: 3000 },
    },
  },
  count: 1,
}

const backtestUnavailable: AdvisorNotesBacktestData = {
  analysis: {
    rows: [],
    by_cycle: [],
    accuracy: { total: 0, hit: 0, rate: null },
    verdict_dist: {},
  },
  summary: '历史样本不足，暂无回测结论。',
  available: false,
  reason: '所选区间暂无数据（未开始统计或数据源未覆盖）',
}

beforeEach(() => {
  mockedNotes.mockReset()
  mockedPut.mockReset()
  mockedDelete.mockReset()
  mockedBackfill.mockReset()
  mockedBacktest.mockReset()
  mockedNotes.mockResolvedValue(notesData)
})

describe('AdvisorNotesPanel · 笔记列表读态', () => {
  it('loading → 不渲染笔记行', () => {
    mockedNotes.mockReturnValue(new Promise(() => {}) as ReturnType<typeof getAdvisorNotes>)
    renderWithClient(<AdvisorNotesPanel />)
    expect(screen.queryByText('2026-12-20')).toBeNull()
  })

  it('ok → 渲染笔记列表（日期/手记/回填状态）', async () => {
    renderWithClient(<AdvisorNotesPanel />)
    expect(await screen.findByText('2026-12-20')).toBeTruthy()
    expect(screen.getByText('情绪回暖，打板赚钱效应尚可')).toBeTruthy()
    expect(screen.getByText(/未回填次日实际/)).toBeTruthy()
    expect(screen.getByText('已有笔记（1 条）')).toBeTruthy()
  })

  it('空 → 诚实空态「暂无笔记」，不伪造笔记', async () => {
    mockedNotes.mockResolvedValue({ notes: {}, count: 0 })
    renderWithClient(<AdvisorNotesPanel />)
    await waitFor(() => expect(screen.getByText('暂无笔记')).toBeTruthy())
    expect(screen.queryByText('2026-12-20')).toBeNull()
  })

  it('error → 原样带出 error.message，不吞异常', async () => {
    mockedNotes.mockRejectedValue(new Error('笔记加载失败'))
    renderWithClient(<AdvisorNotesPanel />)
    await expect(screen.findByText('笔记加载失败')).resolves.toBeTruthy()
  })
})

describe('AdvisorNotesPanel · 保存（PUT）诚实降级', () => {
  it('保存成功 → 显示「已保存」并刷新列表', async () => {
    mockedPut.mockResolvedValue({ saved: true, date: '2026-12-20' })
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.change(screen.getByLabelText('笔记日期'), { target: { value: '2026-12-20' } })
    fireEvent.click(screen.getByRole('button', { name: '保存笔记' }))
    expect(await screen.findByText(/✅ 已保存/)).toBeTruthy()
    // useMutation 会给 mutationFn 传第二个 context 参数，这里只断言第一个入参
    expect(mockedPut.mock.calls[0]?.[0]).toEqual(
      expect.objectContaining({
        date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
        indicators: expect.objectContaining({ up_count: 3000 }),
      }),
    )
    // 保存成功后失效列表查询重新取数
    await waitFor(() => expect(mockedNotes.mock.calls.length).toBeGreaterThanOrEqual(2))
  })

  it('saved=False → 如实显示失败文案，绝不显示「已保存」（诚实红线）', async () => {
    mockedPut.mockResolvedValue({ saved: false, date: '2026-12-20' })
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.change(screen.getByLabelText('笔记日期'), { target: { value: '2026-12-20' } })
    fireEvent.click(screen.getByRole('button', { name: '保存笔记' }))
    expect(
      await screen.findByText(/保存失败.*saved=False/),
    ).toBeTruthy()
    expect(screen.queryByText(/✅ 已保存/)).toBeNull()
  })

  it('网络异常 → 显示真实错误信息', async () => {
    mockedPut.mockRejectedValue(new Error('HTTP 502'))
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.change(screen.getByLabelText('笔记日期'), { target: { value: '2026-12-20' } })
    fireEvent.click(screen.getByRole('button', { name: '保存笔记' }))
    expect(await screen.findByText(/保存失败：HTTP 502/)).toBeTruthy()
  })

  it('indicators 非法 JSON → 前端拦截，不发请求', async () => {
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.change(screen.getByLabelText('当日指标 JSON'), { target: { value: '' } })
    fireEvent.change(screen.getByLabelText('当日指标 JSON'), { target: { value: '{broken' } })
    fireEvent.change(screen.getByLabelText('笔记日期'), { target: { value: '2026-12-20' } })
    fireEvent.click(screen.getByRole('button', { name: '保存笔记' }))
    expect(screen.getByText(/indicators 须为非空 JSON 对象/)).toBeTruthy()
    expect(mockedPut).not.toHaveBeenCalled()
  })

  it('日期未选（诚实红线：默认留空，不用当天日期冒充数据日）→ 前端拦截，不发请求', async () => {
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    // 默认日期为空串，仅当用户显式选择后才允许提交
    expect(screen.getByLabelText('笔记日期')).toHaveProperty('value', '')
    fireEvent.click(screen.getByRole('button', { name: '保存笔记' }))
    expect(screen.getByText(/请先显式选择笔记日期/)).toBeTruthy()
    expect(mockedPut).not.toHaveBeenCalled()
  })
})

describe('AdvisorNotesPanel · 删除（DELETE）幂等', () => {
  it('deleted=False（笔记不存在）→ 如实提示「笔记不存在」', async () => {
    mockedDelete.mockResolvedValue({ deleted: false, date: '2026-12-20' })
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.click(screen.getByRole('button', { name: '删除 2026-12-20 笔记' }))
    expect(await screen.findByText(/笔记不存在.*无需删除/)).toBeTruthy()
    expect(mockedDelete.mock.calls[0]?.[0]).toBe('2026-12-20')
  })

  it('删除失败 → role=alert 显示错误', async () => {
    mockedDelete.mockRejectedValue(new Error('删除请求失败'))
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.click(screen.getByRole('button', { name: '删除 2026-12-20 笔记' }))
    expect(await screen.findByText('删除请求失败')).toBeTruthy()
  })
})

describe('AdvisorNotesPanel · 回填（POST backfill）诚实降级', () => {
  it('available=False → 原样展示后端 reason，不伪造回填数', async () => {
    mockedBackfill.mockResolvedValue({
      available: false,
      backfilled: null,
      reason: '真源 CSV 缺少必需列: zt_prev_ret',
    })
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.click(screen.getByRole('button', { name: '执行回填' }))
    expect(
      await screen.findByText(/回填未执行.*真源 CSV 缺少必需列: zt_prev_ret/),
    ).toBeTruthy()
    expect(screen.queryByText(/回填完成/)).toBeNull()
  })

  it('available=True → 显示真实回填条数', async () => {
    mockedBackfill.mockResolvedValue({ available: true, backfilled: 3, reason: null })
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.click(screen.getByRole('button', { name: '执行回填' }))
    expect(await screen.findByText(/回填完成，更新 3 条笔记/)).toBeTruthy()
  })

  it('backfilled=null → 不渲染 0 条（诚实红线），如实说无法确认更新条数', async () => {
    mockedBackfill.mockResolvedValue({ available: true, backfilled: null, reason: null })
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.click(screen.getByRole('button', { name: '执行回填' }))
    expect(
      await screen.findByText(/回填完成，但后端未返回回填条数，无法确认更新条数/),
    ).toBeTruthy()
    expect(screen.queryByText(/更新 0 条/)).toBeNull()
  })
})

describe('AdvisorNotesPanel · 回测（GET backtest）诚实降级', () => {
  it('available=False → 原样展示后端 reason，不显示命中率', async () => {
    mockedBacktest.mockResolvedValue(backtestUnavailable)
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.click(screen.getByRole('button', { name: '运行回测' }))
    expect(mockedBacktest).toHaveBeenCalledWith(60)
    expect(
      await screen.findByText(/回测不可用：所选区间暂无数据/),
    ).toBeTruthy()
    expect(screen.queryByText(/准确率/)).toBeNull()
  })

  it('available=True → 渲染 summary 与真实命中统计', async () => {
    mockedBacktest.mockResolvedValue({
      analysis: {
        rows: [],
        by_cycle: [],
        accuracy: { total: 10, valid: 8, hit: 5, rate: 62.5 },
        verdict_dist: {},
      },
      summary: '回测 10 个交易日，方向命中 5 次。',
      available: true,
      reason: null,
    })
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.click(screen.getByRole('button', { name: '运行回测' }))
    expect(await screen.findByText(/回测 10 个交易日，方向命中 5 次。/)).toBeTruthy()
    expect(screen.getByText(/准确率 62.5%/)).toBeTruthy()
  })

  it('accuracy 缺失 → 显示「统计不可用」，绝不显示 0 样本 / 0 命中（诚实红线）', async () => {
    mockedBacktest.mockResolvedValue({
      analysis: { rows: [], by_cycle: [], verdict_dist: {} },
      summary: '回测 10 个交易日，方向命中 5 次。',
      available: true,
      reason: null,
    } as unknown as AdvisorNotesBacktestData)
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    fireEvent.click(screen.getByRole('button', { name: '运行回测' }))
    expect(await screen.findByText(/统计不可用/)).toBeTruthy()
    expect(screen.queryByText(/样本 0 个交易日/)).toBeNull()
    expect(screen.queryByText(/方向命中 0 次/)).toBeNull()
  })

  it('条数未知：count 缺失 → 标题显示「条数未知」，不显示 0 条', async () => {
    mockedNotes.mockResolvedValue({ notes: { '2026-12-20': { date: '2026-12-20' } } } as unknown as AdvisorNotesData)
    renderWithClient(<AdvisorNotesPanel />)
    await screen.findByText('2026-12-20')
    // count 字段缺失时（mock 绕过 schema），标题不得显示 0 条
    expect(screen.queryByText(/已有笔记（0 条）/)).toBeNull()
    expect(screen.getByText('已有笔记（条数未知）')).toBeTruthy()
  })
})
