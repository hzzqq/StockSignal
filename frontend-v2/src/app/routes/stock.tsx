import { Suspense } from 'react'
import { createRoute, useNavigate } from '@tanstack/react-router'
import { appRoute } from './base'
import {
  resolveResearchSearch,
  resolveCompareSearch,
  resolveEarningsSearch,
  resolveScreenerSearch,
  resolveFinancialHunterSearch,
  type EarningsRouteSearch,
} from '@/lib/deeplink'
import type {
  ResearchRouteSearch,
  CompareRouteSearch,
  ScreenerRouteSearch,
  FinancialHunterRouteSearch,
} from '@/lib/deeplink'
import {
  LazyCompareView,
  LazyEarningsCalendar,
  LazyEventBacktest,
  LazyFinancialHunter,
  LazyFundamentalsView,
  LazyPolicyTransmission,
  LazyResearchView,
  LazyScreener,
  LazySixDimView,
  RouteLoading,
} from './lazy'

/** 个股分析 / 选股 / 事件与政策研究（P2-6：从 router.tsx 按域拆出）。 */

const sixDimRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/stock/six-dim',
  component: LazySixDimView,
})

// W4-B · /stock/research（旧 24 页）：validateSearch 输出全字段 optional（ResearchRouteSearch），
// 避免 AppShell.tsx 泛化 <Link to={it.to}> 因 search 必填而 tsc 失败；1.170.46 中 validateSearch
// 同步早于渲染，无需 beforeLoad/useEffect 即可首帧预选。
const researchRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/stock/research',
  validateSearch: (raw: Record<string, unknown>): ResearchRouteSearch => {
    const r = resolveResearchSearch(raw)
    return r.code === undefined ? { view: r.view } : { view: r.view, code: r.code }
  },
  component: ResearchRouteView,
})

// W4-B · /stock/fundamentals（旧 22 页）：?code= 入边（旧 24:114-118 反向深链）。
// validateSearch 校验 6 位，缺/非法不写 code 键；页面纯组件统一回落到默认 '600519'
// （与 W4-A SixDimView / 旧 search_ui.py:235 一致）。默认值由组件而非路由注入，
// 这样输出全字段 optional，AppShell 泛化 <Link> 不受影响。
const fundamentalsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/stock/fundamentals',
  validateSearch: (raw: Record<string, unknown>): { code?: string } => {
    const code = raw.code
    return typeof code === 'string' && /^\d{6}$/.test(code) ? { code } : {}
  },
  component: FundamentalsRouteView,
})

/** 薄 wrapper：只读取已由 validateSearch 预选的 search，传给纯组件（E2E 无需 RouterProvider）。
 *  T-1333：页面内改视图 / 换股后 `replace` 回写 URL，复制地址即可分享当前视图。 */
function ResearchRouteView() {
  const search = researchRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyResearchView
        search={search}
        onSearchChange={(s) =>
          void navigate({ to: '/stock/research', search: s, replace: true })
        }
      />
    </Suspense>
  )
}

function FundamentalsRouteView() {
  const search = fundamentalsRoute.useSearch()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyFundamentalsView search={search} />
    </Suspense>
  )
}

// W4-C · /stock/compare（多股对比）：?codes=逗号分隔&period=... 入边。
// validateSearch 输出全字段 optional（codes/period 均为字符串，解析在组件内做），
// 沿用 researchRoute 同款写法，避免 AppShell 泛化 <Link> 因 search 必填而 tsc 失败。
const compareRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/stock/compare',
  validateSearch: (raw: Record<string, unknown>): { codes?: string; period?: string } => ({
    codes: typeof raw.codes === 'string' ? raw.codes : undefined,
    period: typeof raw.period === 'string' ? raw.period : undefined,
  }),
  component: CompareRouteView,
})

/** 薄 wrapper：把字符串态 search 经 resolveCompareSearch 归一后传给纯组件；
 *  代码集合变化后 `replace` 回写 URL（T-1333），分享链接即当前对比列表。 */
function CompareRouteView() {
  const search = compareRoute.useSearch()
  const navigate = useNavigate()
  const resolved = resolveCompareSearch(search) as CompareRouteSearch
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyCompareView
        search={resolved}
        onSearchChange={(next) =>
          void navigate({ to: '/stock/compare', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 选股框架（/stock/screener）：v2 真实选股入口聚合 + 自然语言选股语义解析层
// + v1 31/33/81 三类选股意图的如实落地状态（不做假入口、不编造候选池）。
// T-1347：?q= 只表达**已提交**的自然语言条件（点「解析」才写），打开链接即解析并回显。
const screenerRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/stock/screener',
  validateSearch: (raw: Record<string, unknown>): ScreenerRouteSearch =>
    resolveScreenerSearch(raw),
  component: ScreenerRouteView,
})

/** 薄 wrapper：提交条件后 `replace` 回写 URL，分享链接即那次解析的输入。 */
function ScreenerRouteView() {
  const search = screenerRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyScreener
        search={search}
        onSearchChange={(s) =>
          void navigate({ to: '/stock/screener', search: s, replace: true })
        }
      />
    </Suspense>
  )
}

// 77 财报猎手（v2 native，旧 77 财报猎手页）：?code=&report=&period=&min_pct=&signals=&scanned=（T-1350）。
// 上半部逐股深挖（code + 报表）与下半部业绩预告扫描各自回写，两块互不挤掉。
const financialHunterRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/financial-hunter',
  validateSearch: (raw: Record<string, unknown>): FinancialHunterRouteSearch =>
    resolveFinancialHunterSearch(raw),
  component: FinancialHunterRouteView,
})

/** 薄 wrapper：换票/切报表/点扫描后 `replace` 回写，复制地址即当前视图与那次扫描配置。 */
function FinancialHunterRouteView() {
  const search = financialHunterRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyFinancialHunter
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/financial-hunter', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 16 财报日历（v2 native，旧 16 财报日历页）：财报披露日历（真实 akshare 数据源）。
// T-1333：?market=&period= 入边 + 页面改选后回写，报告期/市场可分享（v1 是 session_state，会话关掉就丢）。
const earningsCalendarRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/earnings-calendar',
  validateSearch: (raw: Record<string, unknown>): EarningsRouteSearch => resolveEarningsSearch(raw),
  component: EarningsCalendarRouteView,
})

function EarningsCalendarRouteView() {
  const search = earningsCalendarRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyEarningsCalendar
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/earnings-calendar', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

const eventBacktestRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/event-backtest',
  component: LazyEventBacktest,
})

const policyTransmissionRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/policy-transmission',
  component: LazyPolicyTransmission,
})

export const stockRoutes = [
  sixDimRoute,
  researchRoute,
  fundamentalsRoute,
  compareRoute,
  screenerRoute,
  financialHunterRoute,
  earningsCalendarRoute,
  eventBacktestRoute,
  policyTransmissionRoute,
]
