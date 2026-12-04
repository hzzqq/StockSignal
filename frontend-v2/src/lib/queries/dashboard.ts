import type { UseMutationResult } from '@tanstack/react-query'
import { useWriteMutation } from '@/lib/mutations'
import {
  UserDashboardDataSchema,
  type UserDashboardData,
} from '@/api/schemas/batchBWrite'

/**
 * 看板偏好保存（P2-7：原 queriesBatchB 按领域拆分）。
 * 写经统一 mutation 工厂，成功后失效本域 key 与既有 ['read', 'user-dashboard']。
 */

const DASHBOARD_KEYS = {
  userDashboard: ['user-dashboard'] as const,
}

/** 既有 read 读 key（写入后一并失效，让已有页面重取真实值）。 */
const LEGACY_DASHBOARD_READ_KEY = ['read', 'user-dashboard'] as const

/**
 * 页面传 string[]（组件 id 顺序即展示顺序），本层包成契约的 { widgets: string[] }
 * 请求体；响应由 UserDashboardDataSchema 严格解包。
 */
export function useUpdateUserDashboard(): UseMutationResult<
  UserDashboardData,
  Error,
  string[]
> {
  return useWriteMutation<string[], UserDashboardData>({
    path: '/v2/read/user-dashboard',
    method: 'PUT',
    body: (vars) => ({ widgets: vars }),
    schema: UserDashboardDataSchema,
    invalidateKeys: [DASHBOARD_KEYS.userDashboard, LEGACY_DASHBOARD_READ_KEY],
  })
}
