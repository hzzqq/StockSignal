// @vitest-environment jsdom
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { http, HttpResponse } from 'msw'
import { handlers } from '@/mocks/handlers'
import { Providers } from '@/app/providers'
import { analysisTaskResult } from '@/mocks/fixtures'
import { setPollTiming } from '../scoreTask'
import { DeepView } from './DeepView'

/**
 * DeepView 异步深度分析（56 键）集成守卫：
 *  - 提交 type=analysis 且 include_df=false（不传 365 行日线大对象）；
 *  - 成功后渲染综合分/verdict/元信息，失败如实报错，不伪造分数；
 *  - 结果缺可选键时元信息卡不渲染，评分照常。
 */
const server = setupServer(...handlers)

// jsdom 无 canvas；桩掉 EChart，避免 zrender 在卸载后访问空 canvas。
vi.mock('@/shared/charts/EChart', () => ({
  EChart: () => <div data-testid="echart" />,
}))

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }))
afterEach(() => {
  server.resetHandlers()
  cleanup()
})
afterAll(() => server.close())

const FIND = { timeout: 5000 }
const ok = (data: unknown) => HttpResponse.json({ status: 'ok', code: 'ok', message: 'ok', data })

function renderDeep(code = '600519') {
  return render(
    <Providers>
      <DeepView code={code} name="贵州茅台" />
    </Providers>,
  )
}

describe('DeepView · 56 键异步深度分析', () => {
  it('提交 analysis（include_df:false），成功后渲染评分、元信息与行情补充', async () => {
    setPollTiming(20, 5000)
    let submitted: unknown = null
    server.use(
      http.post('/api/tasks/', async ({ request }) => {
        submitted = await request.json()
        return ok({ task_id: 't-deep', status: 'pending' })
      }),
      http.get('/api/tasks/t-deep', () =>
        ok({
          task_id: 't-deep',
          task_type: 'analysis',
          status: 'success',
          progress: 1,
          stage: 'done',
          logs: [],
          result: analysisTaskResult,
          error: null,
        }),
      ),
    )
    renderDeep()
    fireEvent.click(await screen.findByRole('button', { name: /生成深度分析/ }, FIND))

    expect(await screen.findByText('看多', {}, FIND)).toBeTruthy()
    expect(screen.getByText('74.2')).toBeTruthy()
    expect(screen.getAllByText(/白酒/).length).toBeGreaterThan(0)
    expect(screen.getAllByText('1502.50').length).toBeGreaterThan(0)
    expect(screen.getByText('行情昨收')).toBeTruthy()
    expect(screen.getByText('昨日成交量')).toBeTruthy()
    expect(screen.getByText('28000')).toBeTruthy()
    expect(submitted).toEqual({
      type: 'analysis',
      payload: { ticker: '600519', include_df: false },
    })
  })

  it('任务失败 → 如实错误提示，不伪造分数', async () => {
    setPollTiming(20, 5000)
    server.use(
      http.post('/api/tasks/', () => ok({ task_id: 't-err', status: 'pending' })),
      http.get('/api/tasks/t-err', () =>
        ok({
          task_id: 't-err',
          task_type: 'analysis',
          status: 'error',
          progress: 0.5,
          stage: 'analyzing',
          logs: [],
          result: null,
          error: '数据源超时',
        }),
      ),
    )
    renderDeep('600520')
    fireEvent.click(await screen.findByRole('button', { name: /生成深度分析/ }, FIND))

    expect(
      await screen.findByText(
        /深度分析（56 键异步任务）失败：后台任务失败：数据源超时/,
        {},
        FIND,
      ),
    ).toBeTruthy()
    expect(screen.queryByText('看多')).toBeNull()
  })

  it('结果缺可选元信息键 → 元信息卡不渲染，评分照常', async () => {
    setPollTiming(20, 5000)
    server.use(
      http.post('/api/tasks/', () => ok({ task_id: 't-min', status: 'pending' })),
      http.get('/api/tasks/t-min', () =>
        ok({
          task_id: 't-min',
          task_type: 'analysis',
          status: 'success',
          progress: 1,
          stage: 'done',
          logs: [],
          result: { ticker: '600519', composite: 50, verdict: '观望' },
          error: null,
        }),
      ),
    )
    renderDeep('600521')
    fireEvent.click(await screen.findByRole('button', { name: /生成深度分析/ }, FIND))

    expect(await screen.findByText('观望', {}, FIND)).toBeTruthy()
    expect(screen.queryByText('分析元信息与数据来源')).toBeNull()
  })

  it('轮询遇到瞬时网络失败 → 自动重试后成功，不误报失败', async () => {
    setPollTiming(20, 5000)
    let calls = 0
    server.use(
      http.post('/api/tasks/', () => ok({ task_id: 't-retry', status: 'pending' })),
      http.get('/api/tasks/t-retry', () => {
        calls += 1
        if (calls === 1) {
          return HttpResponse.json(
            { status: 'error', code: 'transient', message: '网络抖动', data: null },
            { status: 502 },
          )
        }
        return ok({
          task_id: 't-retry',
          task_type: 'analysis',
          status: 'success',
          progress: 1,
          stage: 'done',
          logs: [],
          result: { ticker: '600522', composite: 60, verdict: '观望' },
          error: null,
        })
      }),
    )
    renderDeep('600522')
    fireEvent.click(await screen.findByRole('button', { name: /生成深度分析/ }, FIND))

    expect(await screen.findByText('观望', {}, FIND)).toBeTruthy()
    expect(calls).toBeGreaterThanOrEqual(2)
  })
})
