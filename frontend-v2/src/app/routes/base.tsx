import { createRootRoute, createRoute, Outlet } from '@tanstack/react-router'
import { LoginPage } from '@/features/auth/LoginPage'
import { requireAuth } from '../guards'
import { AppShell } from '../AppShell'

/**
 * 根布局与鉴权外壳（P2-6：从 router.tsx 拆出，供各域路由模块共用）。
 * 拆出 base 的另一个原因：域模块只依赖本文件，避免 `routes/* → router → routes/*`
 * 的循环引用。
 */

// 根布局：仅渲染子路由出口（登录页与鉴权外壳并列挂在根下）
export const rootRoute = createRootRoute({
  component: () => <Outlet />,
})

export const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/login',
  validateSearch: (search: Record<string, unknown>) => ({
    from: typeof search.from === 'string' ? search.from : '/',
  }),
  component: LoginPage,
})

// W4-B 的 /legacy 旧链接兼容层已于 v1 退役批次（B6）删除：
// 旧 v1 URL 的 hub_gyj_view / pick_stock query 不再有映射入口，/legacy 不再是合法路由。

// 鉴权外壳：所有子路由统一走 requireAuth，未登录跳 /login 并保留来源
export const appRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: 'app',
  beforeLoad: () => {
    requireAuth('/')
  },
  component: AppShell,
})
