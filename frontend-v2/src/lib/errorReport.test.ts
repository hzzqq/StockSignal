/**
 * reportClientError 契约测试：
 *  1. 正常错误 → POST /api/client-log，体含白名单字段；
 *  2. 同 message + route 10s 内去重，只发一次；
 *  3. fetch 失败（断网/后端未起）静默，不向调用方抛错；
 *  4. 超长字段按上限截断；
 *  5. 非 Error 值也能上报为字符串。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { _resetErrorReportStateForTest, reportClientError } from './errorReport'

const fetchMock = vi.fn()

beforeEach(() => {
  _resetErrorReportStateForTest()
  fetchMock.mockReset()
  fetchMock.mockResolvedValue(new Response('{}', { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
  window.history.pushState({}, '', '/')
})

function lastBody(): Record<string, string> {
  const init = fetchMock.mock.calls.at(-1)?.[1] as RequestInit | undefined
  return JSON.parse(String(init?.body ?? '{}')) as Record<string, string>
}

describe('reportClientError', () => {
  it('正常上报：POST /client-log 且只带白名单字段', () => {
    reportClientError(new Error('boom'), { route: '/decision', source: 'test' })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/client-log')
    const body = lastBody()
    expect(body.message).toBe('boom')
    expect(body.route).toBe('/decision')
    expect(body.source).toBe('test')
    expect(Object.keys(body).sort()).toEqual(
      ['message', 'route', 'source', 'stack', 'userAgent'].sort(),
    )
  })

  it('同 message + route 10s 内只上报一次', () => {
    reportClientError(new Error('dup'), { route: '/x' })
    reportClientError(new Error('dup'), { route: '/x' })
    expect(fetchMock).toHaveBeenCalledTimes(1)

    // 不同 route 视为不同错误
    reportClientError(new Error('dup'), { route: '/y' })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('fetch 失败时静默，不向调用方抛错', async () => {
    fetchMock.mockRejectedValue(new Error('network down'))
    expect(() => reportClientError(new Error('boom'), { route: '/x' })).not.toThrow()
    // 让被吞掉的 rejection 走完，确认没有未处理的 Promise 拒绝
    await Promise.resolve()
  })

  it('超长 message 截断到 2000', () => {
    reportClientError(new Error('m'.repeat(5000)), { route: '/x' })
    expect(lastBody().message).toHaveLength(2000)
  })

  it('非 Error 值也可上报为字符串', () => {
    reportClientError('plain failure', { route: '/x' })
    expect(lastBody().message).toBe('plain failure')
  })
})
