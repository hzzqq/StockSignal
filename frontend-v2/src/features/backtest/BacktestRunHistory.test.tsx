// @vitest-environment jsdom
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { http, HttpResponse } from 'msw'
import { handlers } from '@/mocks/handlers'
import { Providers } from '@/app/providers'
import { BacktestRunHistory } from './BacktestRunHistory'

/**
 * 回测历史记录面板（T-1325）：v2 端点已写 run 记录（T-1324），这里补上「看得见」。
 *
 * 诚实红线：旧记录没落盘费率 → 显示「未记录（旧版本）」，不补当前默认值；
 * 负收益如实保留，不取绝对值、不包装成「策略领先」。
 */
const server = setupServer(...handlers)

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }))
afterEach(() => {
  server.resetHandlers()
  cleanup()
})
afterAll(() => server.close())

const FIND = { timeout: 5000 }

function mockRuns(runs: unknown[]) {
  server.use(
    http.get('/api/v2/read/backtest-runs', () =>
      HttpResponse.json({ status: 'ok', code: 'ok', message: 'ok', data: { runs } }),
    ),
  )
}

function renderPanel() {
  const view = render(
    <Providers>
      <BacktestRunHistory />
    </Providers>,
  )
  // 面板默认折叠（历史不挤占主结果区），展开后才渲染表格。
  fireEvent.click(screen.getByRole('button', { name: /展开/ }))
  return view
}

describe('BacktestRunHistory · 成本口径与诚实降级', () => {
  it('新记录展示三档费率；负收益如实保留', async () => {
    mockRuns([
      {
        run_id: '20261214-101500-abc',
        created_at: '2026-12-14T10:15:00',
        status: 'success',
        params: {
          ticker: '600519',
          strategy: 'multi_factor',
          commission: 0.00025,
          slippage_pct: 0.001,
          stamp_tax_pct: 0.0005,
          source: 'v2-read-backtest',
        },
        summary: { ticker: '600519', strategy: 'multi_factor', total_return_pct: -1.88, max_drawdown_pct: -18.81 },
      },
    ])
    renderPanel()
    expect(await screen.findByText(/佣金 0\.025%/, undefined, FIND)).toBeTruthy()
    expect(screen.getByText(/-1\.88%/)).toBeTruthy()
  })

  it('旧记录（无成本字段）显示「未记录（旧版本）」而不是现行费率', async () => {
    mockRuns([
      {
        run_id: '20261023-162048-old',
        created_at: '2026-10-23T16:20:48',
        status: 'success',
        params: { ticker: '601088', strategy: 'ma_cross' },
        summary: { ticker: '601088', strategy: 'ma_cross', total_return_pct: 4.23 },
      },
    ])
    renderPanel()
    expect(await screen.findByText('未记录（旧版本）', undefined, FIND)).toBeTruthy()
    expect(screen.queryByText(/佣金 0\.025%/)).toBeNull()
  })

  it('无记录时给空态与下一步提示（不说实现细节）', async () => {
    mockRuns([])
    renderPanel()
    expect(await screen.findByText('还没有历史运行记录', undefined, FIND)).toBeTruthy()
    expect(screen.getByText(/跑一次上面的回测/)).toBeTruthy()
  })
})
