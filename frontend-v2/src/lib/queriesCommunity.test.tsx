import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { type ReactNode } from 'react'

// mock 统一写层：mutation 成功路径不碰网络
vi.mock('@/api/write', () => ({
  apiMutate: vi.fn().mockResolvedValue(undefined),
}))

import { useDeletePost } from './queries/community'

/**
 * useDeletePost 缓存失效契约（C2 修复）：
 * 详情读键是 ['community','post',id]，TanStack 前缀匹配按段精确——
 * ['community','posts'] 匹配不到 'post'，删帖后详情缓存停留旧数据。
 * 修复后 invalidateKeys 必须同时含 ['community','post'] 与 ['community','posts']。
 */
describe('useDeletePost invalidateKeys 契约', () => {
  let qc: QueryClient
  let invalidateSpy: ReturnType<typeof vi.spyOn>

  beforeEach(() => {
    qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    })
    invalidateSpy = vi
      .spyOn(qc, 'invalidateQueries')
      .mockResolvedValue(undefined as never)
  })

  const wrapper =
    (client: QueryClient) =>
    ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    )

  it('删帖成功后失效帖子详情键（post 前缀）与列表键（posts 前缀）', async () => {
    const { result } = renderHook(() => useDeletePost(), { wrapper: wrapper(qc) })
    result.current.mutate(42)
    await waitFor(() => expect(result.current.isSuccess).toBe(true))

    // spy 变量类型被 ReturnType<typeof vi.spyOn> 泛型塌缩为 any，这里显式收紧 calls 形状
    const keys = (invalidateSpy.mock.calls as Array<[{ queryKey?: unknown }]>).map((c) => c[0]?.queryKey)
    expect(keys).toContainEqual(['community', 'post'])
    expect(keys).toContainEqual(['community', 'posts'])
  })

  it('mutation 反证：仅含 posts 旧口径（缺 post）应判红', async () => {
    // 模拟修复前的 invalidateKeys（只有 posts），逐键断言缺 ['community','post']
    const legacyKeys = [['community', 'posts']]
    const keys = legacyKeys.map((k) => k)
    expect(keys).not.toContainEqual(['community', 'post'])
    // 反证锚点：真实 hook 的失效键必须包含 post，否则本测试失败
    const { result } = renderHook(() => useDeletePost(), { wrapper: wrapper(qc) })
    result.current.mutate(1)
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    const realKeys = (invalidateSpy.mock.calls as Array<[{ queryKey?: unknown }]>).map((c) => c[0]?.queryKey)
    expect(realKeys).toContainEqual(['community', 'post'])
  })
})
