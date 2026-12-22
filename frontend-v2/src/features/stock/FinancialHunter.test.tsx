// @vitest-environment jsdom
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { http, HttpResponse } from 'msw'
import { handlers } from '@/mocks/handlers'
import { financialsFull } from '@/mocks/fixtures'
import { Providers } from '@/app/providers'
import { FinancialHunter } from './FinancialHunter'

/**
 * 财报猎手 · 已有 E2E（tests/integration/w4-financial-hunter.test.tsx）已守：null→「—」、
 * date:null、note:null、rows=[] 空态、tablist 选中互斥 + report 回显。
 * 本文件只补它**没覆盖**的边界：非法输入零请求、Enter 提交、深链预选、
 * 查询失败错误态（不伪装成「无数据」）、report 是否真的传到 API。
 */
const calls = vi.hoisted(() => ({
  list: [] as Array<{ code: string; report: string }>,
}))

const server = setupServer(...handlers)

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }))
afterEach(() => {
  server.resetHandlers()
  cleanup()
  calls.list.length = 0
})
afterAll(() => server.close())

const FIND = { timeout: 5000 }
const ok = (data: unknown) =>
  HttpResponse.json({ status: 'ok', code: 'ok', message: 'ok', data })

/** 记录每次 financials 请求的 code/report 参数，便于断言「零请求」与参数透传。 */
function recordCalls() {
  server.use(
    http.get('/api/v2/read/financials', ({ request }) => {
      const u = new URL(request.url)
      const report = u.searchParams.get('report') ?? 'income'
      calls.list.push({ code: u.searchParams.get('code') ?? '', report })
      // 与真实 handler 一致：report 由后端回显，页面显示 data.report（以后端为准）。
      return ok({ ...financialsFull, report })
    }),
  )
}

function renderView(search?: { code?: string; report?: 'balance' | 'cash' }) {
  return render(
    <Providers>
      <FinancialHunter search={search} />
    </Providers>,
  )
}

describe('FinancialHunter · 已有 E2E 未覆盖的交互/错误边界', () => {
  it('非法输入无查询入口 → Enter 不触发请求，applied 未被污染', async () => {
    recordCalls()
    renderView()
    await screen.findByText('权威数据日：2025-09-30', {}, FIND)
    calls.list.length = 0

    const input = screen.getByRole('combobox', { name: '搜索股票（代码 / 名称 / 首字母）' })
    fireEvent.change(input, { target: { value: 'abc' } })
    // 'abc' 无候选 → 下拉显「未找到匹配的股票」，也无「直接按代码查询」入口
    await screen.findByText('未找到匹配的股票', {}, FIND)
    expect(screen.queryByRole('button', { name: /直接按代码/ })).toBeNull()
    fireEvent.keyDown(input, { key: 'Enter' })
    await new Promise((r) => setTimeout(r, 100))
    expect(calls.list).toHaveLength(0)
    expect(screen.getByText('代码 600519')).toBeTruthy() // applied 未被非法值污染
  })

  it('直接代码查询提交合法 code，请求参数带新 code', async () => {
    recordCalls()
    renderView()
    await screen.findByText('权威数据日：2025-09-30', {}, FIND)
    calls.list.length = 0

    const input = screen.getByRole('combobox', { name: '搜索股票（代码 / 名称 / 首字母）' })
    fireEvent.change(input, { target: { value: '000001' } })
    const rawBtn = await screen.findByRole(
      'button',
      { name: /直接按代码 000001 查询/ },
      FIND,
    )
    fireEvent.click(rawBtn)
    await screen.findByText('代码 000001', {}, FIND)
    expect(calls.list.at(-1)?.code).toBe('000001')
  })

  it('默认 600519 → 信息栏显示真实股票名称「贵州茅台」（后端 profile 取数）', async () => {
    recordCalls()
    renderView()
    expect(await screen.findByTestId('financial-hunter-name', {}, FIND)).toBeTruthy()
    expect(screen.getByTestId('financial-hunter-name').textContent).toBe('贵州茅台')
    expect(screen.getByText('代码 600519')).toBeTruthy() // 代码仍在，不替换
  })

  it('深链无 profile 名称（000001 nameless）→ 不臆造名称，只显代码', async () => {
    recordCalls()
    renderView({ code: '000001' })
    await screen.findByText('代码 000001', {}, FIND)
    await new Promise((r) => setTimeout(r, 100))
    expect(screen.queryByTestId('financial-hunter-name')).toBeNull()
  })

  it('深链 search.code 预选：首帧即按该 code 查询，不回落默认 600519', async () => {
    recordCalls()
    renderView({ code: '000002' })

    await screen.findByText('代码 000002', {}, FIND)
    expect(calls.list[0]?.code).toBe('000002')
    expect(calls.list.some((c) => c.code === '600519')).toBe(false)
  })

  it('⚠️ 查询失败 → ErrorState(alert) 显示真实原因，绝不伪装成「暂无财报数据」', async () => {
    server.use(
      http.get('/api/v2/read/financials', () =>
        HttpResponse.json(
          { status: 'error', code: 'boom', message: '财报接口 500', data: null },
          { status: 200 },
        ),
      ),
    )
    renderView()

    expect(await screen.findByText('财报接口 500', {}, FIND)).toBeTruthy()
    expect(screen.getByRole('alert')).toBeTruthy()
    expect(screen.queryByText('暂无财报数据')).toBeNull()
  })

  it('切换报表 tab → report 参数真的透传到 API（不只是 UI 回显）', async () => {
    recordCalls()
    renderView()
    await screen.findByText('权威数据日：2025-09-30', {}, FIND)
    calls.list.length = 0

    fireEvent.click(screen.getByRole('tab', { name: '现金流量表' }))
    await screen.findByText('报表 cash', {}, FIND)
    expect(calls.list.at(-1)?.report).toBe('cash')
    expect(calls.list.at(-1)?.code).toBe('600519')
  })
})

describe('FinancialHunter · 深链回写（T-1350）', () => {
  it('?report=balance 入边：打开即资产负债表（不是默认利润表）', async () => {
    recordCalls()
    renderView({ code: '600519', report: 'balance' })
    await screen.findByText('报表 balance', {}, FIND)
    expect(
      screen.getByRole('tab', { name: '资产负债表' }).getAttribute('aria-selected'),
    ).toBe('true')
    expect(calls.list.at(-1)?.report).toBe('balance')
  })

  it('切报表后回写 URL；切回利润表时 report 键消失（默认不占地址栏）', async () => {
    recordCalls()
    const onSearchChange = vi.fn()
    render(
      <Providers>
        <FinancialHunter search={{ code: '600519' }} onSearchChange={onSearchChange} />
      </Providers>,
    )
    await screen.findByText('权威数据日：2025-09-30', {}, FIND)

    fireEvent.click(screen.getByRole('tab', { name: '现金流量表' }))
    expect(onSearchChange).toHaveBeenLastCalledWith({ code: '600519', report: 'cash' })
    fireEvent.click(screen.getByRole('tab', { name: '利润表' }))
    expect(onSearchChange).toHaveBeenLastCalledWith({ code: '600519' })
  })

  it('选股后回写 code（分享链接打开就是那只票）', async () => {
    recordCalls()
    const onSearchChange = vi.fn()
    render(
      <Providers>
        <FinancialHunter search={{ code: '600519' }} onSearchChange={onSearchChange} />
      </Providers>,
    )
    await screen.findByText('权威数据日：2025-09-30', {}, FIND)

    fireEvent.change(screen.getByRole('combobox', { name: '搜索股票（代码 / 名称 / 首字母）' }), {
      target: { value: '000001' },
    })
    fireEvent.click(
      await screen.findByRole('button', { name: /直接按代码 000001 查询/ }, FIND),
    )
    expect(onSearchChange).toHaveBeenLastCalledWith({ code: '000001' })
  })
})
