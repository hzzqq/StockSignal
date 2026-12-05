// @vitest-environment jsdom
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { handlers } from '@/mocks/handlers'
import { Providers } from '@/app/providers'
import { ResearchView } from '@/features/stock/ResearchView'
import { setPollTiming } from '@/features/stock/scoreTask'

/**
 * 20/24 深度分析补全 · 真实任务链路 E2E（MSW）。
 *
 * 覆盖：点击「生成五维综合评分」→ POST /api/tasks → 两轮轮询 → success result
 * → 五维加权雷达 + 权重表 + 作战计划（价格刻度/A-B 方案/风控清单/风险铁律）全部渲染。
 * 只桩掉 Router Link 与 EChart canvas；任务提交/轮询/结果解析走真实前端代码 + MSW 夹具。
 */
vi.mock('@tanstack/react-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@tanstack/react-router')>()
  return {
    ...actual,
    Link: ({ children, className }: { children?: ReactNode; className?: string }) => (
      <a className={className}>{children}</a>
    ),
  }
})
vi.mock('@/shared/charts/EChart', () => ({
  EChart: () => <div data-testid="echart" />,
}))

const server = setupServer(...handlers)
const FIND = { timeout: 5000 }

beforeAll(() => {
  server.listen({ onUnhandledRequest: 'bypass' })
  // 生产 1.5s/60s；测试压到 10ms，轮询两轮即成功。
  setPollTiming(10, 8000)
})
afterEach(() => {
  server.resetHandlers()
  cleanup()
})
afterAll(() => {
  server.close()
  setPollTiming(1500, 60_000)
})

describe('20/24 · 五维加权雷达 + 作战计划', () => {
  it('点击后经真实轮询渲染雷达与作战计划（不补 0）', async () => {
    render(
      <Providers>
        <ResearchView search={{ view: 'quick', code: '600519' }} />
      </Providers>,
    )

    fireEvent.click(await screen.findByRole('button', { name: /生成五维综合评分/ }, FIND))

    expect(await screen.findByText('信号归因 · 五维加权雷达', {}, FIND)).toBeTruthy()
    // 雷达图 + K线/分时等多张图并存，只要求至少一张 EChart 挂载。
    expect(screen.getAllByTestId('echart').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('技术指标 25%')).toBeTruthy()
    expect(screen.getByText('⚔️ 作战计划')).toBeTruthy()
    expect(screen.getByText('A 回踩建仓')).toBeTruthy()
    expect(screen.getByText('B 突破加仓')).toBeTruthy()
    expect(screen.getByText('风控清单')).toBeTruthy()
    expect(screen.getByText('风险铁律')).toBeTruthy()
    // 2026-12-05 续迁：数据透视 / 新闻情绪明细 / 板块分析 一并渲染
    expect(screen.getByText('📊 数据透视')).toBeTruthy()
    expect(screen.getByText('📰 情报面 · 新闻情绪明细')).toBeTruthy()
    expect(screen.getByText('📊 板块分析')).toBeTruthy()
    expect(screen.getByText('贵州茅台发布年度经营公告')).toBeTruthy()
    expect(screen.getByText('白酒')).toBeTruthy()
    expect(screen.getByText('🧩 情报面 · 多空归因')).toBeTruthy()
    expect(screen.getByText('利好清单（全集）')).toBeTruthy()
    expect(screen.getByText('致命风险（必须盯死）')).toBeTruthy()
  })
})
