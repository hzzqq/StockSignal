import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import type { ReactElement, ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MorningReport } from './MorningReport'
import type { MorningWatchlist, News } from '@/api/schemas/read'

vi.mock('@/api/read', () => ({
  getSectorRotation: vi.fn(),
  getMorningWatchlist: vi.fn(),
  getNews: vi.fn(),
  getEventLongList: vi.fn(),
  getReviewNotes: vi.fn(),
}))

vi.mock('@/api/stock', () => ({
  getIndexQuotes: vi.fn(),
}))

// TanStack Link 需要 RouterProvider；测试只关心页面内容，用最小 <a> 替身。
vi.mock('@tanstack/react-router', () => ({
  Link: ({ children, className }: { children?: ReactNode; className?: string }) => (
    <a className={className}>{children}</a>
  ),
}))

import {
  getEventLongList,
  getMorningWatchlist,
  getNews,
  getReviewNotes,
  getSectorRotation,
} from '@/api/read'
import { getIndexQuotes } from '@/api/stock'

const mSector = vi.mocked(getSectorRotation)
const mWatch = vi.mocked(getMorningWatchlist)
const mNews = vi.mocked(getNews)
const mEvent = vi.mocked(getEventLongList)
const mReview = vi.mocked(getReviewNotes)
const mIndex = vi.mocked(getIndexQuotes)

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0 } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

const sectorData = {
  items: [
    { name: '半导体', chg_pct: 3.52 },
    { name: '计算机', chg_pct: 2.45 },
    { name: '银行', chg_pct: 0.81 },
    { name: '医药', chg_pct: -0.66 },
    { name: '白酒', chg_pct: -1.24 },
  ],
  unavailable: [],
  date: null,
}

const watchData: MorningWatchlist = {
  items: [
    {
      code: '600519', name: '贵州茅台', price: 1500, change_amt: 20,
      change_pct: 1.35, amplitude: 2.36, volume: 12000, amount: 1.8e9,
      pe: 28.5, alr: 18.7, date: '2026-12-04',
    },
    {
      code: '000001', name: '平安银行', price: null, change_amt: null,
      change_pct: null, amplitude: null, volume: null, amount: null,
      pe: null, alr: null, date: null,
    },
  ],
  count: 2,
  unavailable: [],
  note: '快照说明',
}

const newsData: News = {
  keyword: '贵州茅台',
  items: [{ title: '茅台发布公告', url: 'https://example.com/a', date: '2026-12-04', source: 'eastmoney_web' }],
  count: 1,
  available: true,
  reason: null,
  note: '新闻说明',
}

const eventData = {
  items: [{ symbol: '600519', score: 92, source: 'P1-ev-top_long' }],
  count: 1,
  note: '看多榜说明',
}

beforeEach(() => {
  mSector.mockReset()
  mWatch.mockReset()
  mNews.mockReset()
  mEvent.mockReset()
  mReview.mockReset()
  mIndex.mockReset()

  mIndex.mockResolvedValue({ items: [], note: null })
  mSector.mockResolvedValue(sectorData)
  mWatch.mockResolvedValue(watchData)
  mNews.mockResolvedValue(newsData)
  mEvent.mockResolvedValue(eventData)
  mReview.mockResolvedValue({ date: '2026-03-01', content: '今日复盘：市场震荡。' })
})

describe('MorningReport 晨报主体 + 诚实红线', () => {
  it('渲染指数 / 板块 KPI / 自选股快照 / 事件榜', async () => {
    renderWithClient(<MorningReport />)
    expect(screen.getByText('每日晨报')).toBeTruthy()
    expect(await screen.findByText('上涨板块')).toBeTruthy()
    expect((await screen.findAllByText('2')).length).toBeGreaterThan(0) // 半导体 / 计算机 上涨
    expect(await screen.findByText('贵州茅台')).toBeTruthy()
    expect(screen.getAllByText('600519').length).toBeGreaterThan(0)
    expect(screen.getByText('P1-ev-top_long')).toBeTruthy()
  })

  it('自选股为空 → 引导去添加，不显示空表', async () => {
    mWatch.mockResolvedValue({ items: [], count: 0, unavailable: [], note: null })
    renderWithClient(<MorningReport />)
    expect(await screen.findByText('去添加自选股')).toBeTruthy()
    expect(screen.getByText(/当前账号暂无自选股/)).toBeTruthy()
  })

  it('点击自选股行 → 按名称请求新闻并展示', async () => {
    renderWithClient(<MorningReport />)
    fireEvent.click(await screen.findByText('贵州茅台'))
    const link = await screen.findByRole('link', { name: '茅台发布公告' })
    expect(link.getAttribute('href')).toBe('https://example.com/a')
    expect(mNews).toHaveBeenCalledWith('贵州茅台', 15)
  })

  it('新闻源不可用 → 显示后端 reason，不静默空态', async () => {
    mNews.mockResolvedValue({
      keyword: '贵州茅台', items: [], count: 0, available: false,
      reason: '资讯源超时', note: null,
    })
    renderWithClient(<MorningReport />)
    fireEvent.click(await screen.findByText('贵州茅台'))
    expect(await screen.findByText(/资讯源不可用：资讯源超时/)).toBeTruthy()
  })

  it('缺失字段显示「—」，不补 0', async () => {
    renderWithClient(<MorningReport />)
    await screen.findByText('平安银行')
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
    expect(screen.queryByText('0.00')).toBeNull()
  })

  it('复盘笔记：未选日期不发请求，选了日期才查询', async () => {
    renderWithClient(<MorningReport />)
    expect(screen.getByText(/未选择日期，不发起查询/)).toBeTruthy()
    expect(mReview).not.toHaveBeenCalled()

    const dateInput = document.querySelector('input[type="date"]') as HTMLInputElement
    fireEvent.change(dateInput, { target: { value: '2026-03-01' } })
    expect(await screen.findByText('今日复盘：市场震荡。')).toBeTruthy()
    expect(mReview).toHaveBeenCalledWith('2026-03-01')
  })
})
