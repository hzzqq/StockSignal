import { createRouter } from '@tanstack/react-router'
import { appRoute, legacyRoute, loginRoute, rootRoute } from './routes/base'
import { marketRoutes } from './routes/market'
import { stockRoutes } from './routes/stock'
import { opsRoutes } from './routes/ops'
import { RouteError, RoutePending } from './RouteFallbacks'

/**
 * 路由装配（P2-6：2026-12-04 按域拆出）。
 *
 * 路由定义已拆到 `routes/`：
 *   - base.tsx    根布局 / 登录 / legacy 兼容层 / 鉴权外壳
 *   - lazy.tsx    全部 lazyRouteComponent 声明与懒加载占位
 *   - market.ts   行情、广度·情绪、板块资金、组合交易
 *   - stock.tsx   个股分析、选股、事件与政策研究
 *   - ops.tsx     运维诊断、平台设置、账号、AI 与研究证据
 *
 * 懒加载红线不变：页面组件必须走 lazyRouteComponent，别把静态 import 加回来
 * （守卫 tests/unit/route-lazy.test.ts 会扫 routes/ 全部文件）。
 */
const routeTree = rootRoute.addChildren([
  loginRoute,
  legacyRoute,
  appRoute.addChildren([
    ...marketRoutes,
    ...stockRoutes,
    ...opsRoutes,
  ]),
])

/**
 * W4-B 根因修复 · URL query 一律按「字符串」序列化。
 *
 * 缺陷：TanStack Router 1.170.46 默认 parseSearch = parseSearchWith(JSON.parse)
 * (@tanstack/router-core/dist/esm/searchParams.js:5)，内部先 qss.decode (:22)，
 * 再对数字开头的值调 JSON.parse（:3 的 jsonStart 含 \d、:26-29）。于是 6 位纯数字
 * 股票代码 '600519' 被解析成 number 600519；而 legacyRoute.validateSearch 的
 * `typeof raw.pick_stock === 'string'` 与 deeplink.ts pickCode 的 `typeof === 'string'`
 * 都会拒收 number，导致 /legacy redirect 后的 URL 丢失合法 code。
 * （'000001' 因前导零令 JSON.parse 抛错而保持字符串，恰好绕过该缺陷；
 *   直达 /stock/research?code=600519 因浏览器地址栏不被 rewrite 而看似正常。）
 *
 * 股票代码是字符串契约：这里用 URLSearchParams 把 query 值一律当字符串，
 * 并让 stringify 不给纯数字串加 JSON 引号（默认 stringifySearchWith
 * (JSON.stringify, JSON.parse) 会把 '600519' 写成 '"600519"'，令 URL 出现 %22
 * 而破坏 `code=600519` 字面量）。同时保住中文 hub_gyj_view 的解码。
 * 序列化配置也导出给运行时集成测试复用，避免测试与生产配置漂移。
 */
function parseSearchAsStrings(searchStr: string): Record<string, string> {
  const out: Record<string, string> = {}
  const s = searchStr.startsWith('?') ? searchStr.slice(1) : searchStr
  for (const [k, v] of new URLSearchParams(s)) out[k] = v
  return out
}

function stringifySearchAsStrings(search: Record<string, unknown>): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(search)) {
    if (v !== undefined && v !== null) p.set(k, String(v))
  }
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const searchSerialization = {
  parseSearch: parseSearchAsStrings,
  stringifySearch: stringifySearchAsStrings,
}

export const router = createRouter({
  routeTree,
  ...searchSerialization,
  /**
   * 路由意图预加载：鼠标悬停/触摸导航项即预取对应页面分包（只加载 JS 模块，
   * 不触发数据查询），点击时 chunk 已就绪，切换更快。默认 50ms 延迟防误触。
   */
  defaultPreload: 'intent',
  // 页面分包加载期间给出轻量加载态：150ms 内加载完不闪，超时才显示且至少停留 300ms。
  defaultPendingComponent: RoutePending,
  defaultPendingMs: 150,
  defaultPendingMinMs: 300,
  // 渲染/加载异常给出可操作的错误页（重试 / 刷新 / 回首页），替代默认极简报错。
  defaultErrorComponent: RouteError,
})

// 类型安全路由注册（TanStack Router v1 标准）
declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
