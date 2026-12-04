import { createRootRoute, createRoute, Outlet, redirect } from '@tanstack/react-router'
import { LoginPage } from '@/features/auth/LoginPage'
import { requireAuth } from '../guards'
import { AppShell } from '../AppShell'
import { resolveLegacySearch } from '@/lib/deeplink'

/**
 * 根布局与鉴权外壳（P2-6：从 router.tsx 拆出，供各域路由模块共用）。
 * 拆出 base 的另一个原因：域模块只依赖本文件，避免 `routes/* → router → routes/*`
 * 的循环引用。
 */

// 根布局：仅渲染子路由出口（登录页、/legacy 兼容层与鉴权外壳并列挂在根下）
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

// W4-B · /legacy 旧链接兼容层：与 loginRoute 并列挂在 rootRoute（不能放 appRoute 下，
// 否则 requireAuth 会先把未登录用户跳去 /login，且 loginRoute 的 validateSearch 只留 from 会吞掉 query）。
// ⚠️ 这是客户端 history.replace，非 HTTP 302；纯 SPA + Vite dev proxy 产生不了 3xx。
export const legacyRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/legacy',
  validateSearch: (raw: Record<string, unknown>): Record<string, unknown> => ({
    hub_gyj_view: typeof raw.hub_gyj_view === 'string' ? raw.hub_gyj_view : undefined,
    pick_stock: typeof raw.pick_stock === 'string' ? raw.pick_stock : undefined,
  }),
  beforeLoad: ({ search }) => {
    const resolved = resolveLegacySearch(search)
    throw redirect({ to: '/stock/research', search: resolved, replace: true })
  },
  component: () => null,
})

// 鉴权外壳：所有子路由统一走 requireAuth，未登录跳 /login 并保留来源
export const appRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: 'app',
  beforeLoad: () => {
    requireAuth('/')
  },
  component: AppShell,
})
