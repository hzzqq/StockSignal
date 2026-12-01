// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { getStockKline, type KlineParams } from '@/api/stock'
import { apiFetch } from '@/api/client'
import { StockKlineSchema } from '@/api/schemas/stock'

vi.mock('@/api/client', () => ({ apiFetch: vi.fn() }))

// 用 spy 接管 useQuery，纯函数式断言 queryKey/queryFn，无需渲染 React 树。
const { useQuerySpy } = vi.hoisted(() => ({ useQuerySpy: vi.fn() }))
vi.mock('@tanstack/react-query', () => ({
  useQuery: (opts: unknown) => useQuerySpy(opts),
}))

import { useStockKline } from '@/lib/queries'

const fetchMock = vi.mocked(apiFetch)

const OK = {
  code: '600519',
  period: 'daily',
  rows: [],
  date: null,
  note: 'test',
}

beforeEach(() => {
  fetchMock.mockReset()
  fetchMock.mockResolvedValue(OK as never)
  useQuerySpy.mockReset()
  useQuerySpy.mockReturnValue({})
})

/** 取 apiFetch 第 1 个参数（URL），避免断言整个调用对象。 */
function lastUrl(): string {
  const calls = fetchMock.mock.calls
  return calls[calls.length - 1][0] as string
}

describe('getStockKline · 周期 + 起止日期参数', () => {
  it('空 params 只拼 code，不伪造 period / start / end 默认值', async () => {
    await getStockKline('600519')
    expect(lastUrl()).toBe('/v2/read/stock-kline?code=600519')

    await getStockKline('600519', {})
    expect(lastUrl()).toBe('/v2/read/stock-kline?code=600519')
  })

  it('period 四值按 code/period 顺序正确拼入', async () => {
    for (const period of ['daily', 'weekly', 'monthly', 'yearly'] as const) {
      await getStockKline('600519', { period })
      expect(lastUrl()).toBe(`/v2/read/stock-kline?code=600519&period=${period}`)
    }
  })

  it('period 非法（非白名单）→ 抛中文错误且零请求', async () => {
    await expect(
      getStockKline('600519', { period: 'minute' as KlineParams['period'] }),
    ).rejects.toThrow('period 须为 daily / weekly / monthly / yearly')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('start / end 格式非法（20260101、2026-02-30）→ 抛错且零请求', async () => {
    for (const bad of ['20260101', '2026-02-30', '2026/01/01', '']) {
      await expect(getStockKline('600519', { start: bad })).rejects.toThrow(
        'start 须为有效的 YYYY-MM-DD 日期',
      )
      await expect(getStockKline('600519', { end: bad })).rejects.toThrow(
        'end 须为有效的 YYYY-MM-DD 日期',
      )
    }
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('start > end → 抛错且零请求', async () => {
    await expect(
      getStockKline('600519', { start: '2026-05-01', end: '2026-01-01' }),
    ).rejects.toThrow('start 不得晚于 end')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('只给 start / 只给 end 正常拼入（另一端不伪造）', async () => {
    await getStockKline('600519', { start: '2026-01-01' })
    expect(lastUrl()).toBe('/v2/read/stock-kline?code=600519&start=2026-01-01')

    await getStockKline('600519', { end: '2026-12-31' })
    expect(lastUrl()).toBe('/v2/read/stock-kline?code=600519&end=2026-12-31')

    await getStockKline('600519', {
      period: 'weekly',
      start: '2026-01-01',
      end: '2026-12-31',
    })
    expect(lastUrl()).toBe(
      '/v2/read/stock-kline?code=600519&period=weekly&start=2026-01-01&end=2026-12-31',
    )
  })

  it('合法闰日 2028-02-29 通过 UTC 往返校验', async () => {
    await getStockKline('600519', { start: '2028-02-29' })
    expect(lastUrl()).toBe('/v2/read/stock-kline?code=600519&start=2028-02-29')
  })

  it('6 位代码校验仍先于 params 生效', async () => {
    await expect(getStockKline('abc', { period: 'daily' })).rejects.toThrow('股票代码须为 6 位数字')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

describe('StockKlineSchema · 新旧响应兼容', () => {
  it('旧响应无 start/end 字段可解析', () => {
    const parsed = StockKlineSchema.parse({
      code: '600519',
      period: 'daily',
      rows: [],
      date: '2026-01-01',
      note: 'ok',
    })
    expect(parsed.start).toBeUndefined()
    expect(parsed.end).toBeUndefined()
  })

  it('新响应 start/end=null 可解析（未提供日期不伪造）', () => {
    const parsed = StockKlineSchema.parse({ ...OK, start: null, end: null })
    expect(parsed.start).toBeNull()
    expect(parsed.end).toBeNull()
  })

  it('新响应回显具体起止日期可解析', () => {
    const parsed = StockKlineSchema.parse({
      ...OK,
      period: 'weekly',
      start: '2026-01-01',
      end: '2026-03-31',
    })
    expect(parsed.start).toBe('2026-01-01')
    expect(parsed.end).toBe('2026-03-31')
  })
})

type QueryOpts = {
  queryKey: unknown[]
  queryFn: () => Promise<unknown>
  enabled: boolean
  staleTime: number
}
function lastQueryOpts(): QueryOpts {
  const calls = useQuerySpy.mock.calls
  return calls[calls.length - 1][0] as QueryOpts
}

describe('useStockKline · params 进 queryKey 且进 queryFn', () => {
  it('默认 params 的 queryKey 归一为 daily/null，enabled/staleTime 不变', () => {
    useStockKline('600519')
    const opts = lastQueryOpts()
    expect(opts.queryKey).toEqual(['read', 'stock-kline', '600519', 'daily', null, null])
    expect(opts.enabled).toBe(true)
    expect(opts.staleTime).toBe(5 * 60 * 1000)
  })

  it('周期 / 起止日期变更 → queryKey 变更（触发重新取数）', () => {
    useStockKline('600519', { period: 'weekly' })
    const keyWeekly = lastQueryOpts().queryKey
    useStockKline('600519', { period: 'weekly', start: '2026-01-01' })
    const keyWithStart = lastQueryOpts().queryKey
    useStockKline('600519', { period: 'weekly', start: '2026-01-01', end: '2026-03-31' })
    const keyWithEnd = lastQueryOpts().queryKey

    expect(keyWeekly).toEqual(['read', 'stock-kline', '600519', 'weekly', null, null])
    expect(keyWithStart).toEqual(['read', 'stock-kline', '600519', 'weekly', '2026-01-01', null])
    expect(keyWithEnd).toEqual([
      'read', 'stock-kline', '600519', 'weekly', '2026-01-01', '2026-03-31',
    ])
    expect(keyWeekly).not.toEqual(keyWithStart)
    expect(keyWithStart).not.toEqual(keyWithEnd)
  })

  it('queryFn 把 params 完整透传给 getStockKline', async () => {
    useStockKline('600519', { period: 'monthly', start: '2026-01-01', end: '2026-12-31' })
    await lastQueryOpts().queryFn()
    expect(lastUrl()).toBe(
      '/v2/read/stock-kline?code=600519&period=monthly&start=2026-01-01&end=2026-12-31',
    )
  })

  it('非法代码 enabled=false（不发请求）', () => {
    useStockKline('bad', { period: 'daily' })
    expect(lastQueryOpts().enabled).toBe(false)
  })
})
