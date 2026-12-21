import { Suspense } from 'react'
import { createRoute, useNavigate } from '@tanstack/react-router'
import { appRoute } from './base'
import { resolveBacktestSearch, resolveFactorSearch } from '@/lib/deeplink'
import type { BacktestRouteSearch, FactorRouteSearch } from '@/lib/deeplink'
import {
  LazyBacktest,
  LazyCatalogView,
  LazyDashboardCustom,
  LazyDataExport,
  LazyDataSourceView,
  LazyDiagnosticsView,
  LazyFactorAnalysis,
  LazyForumView,
  LazyGuideView,
  LazyLeadLagMatrixView,
  LazyMe,
  LazyPredictionLogView,
  LazyReviewNotes,
  LazyRulesLibrary,
  LazySettingsView,
  LazySystemStatusView,
  LazyThesisEvidence,
  LazyUserManagement,
  LazyXingchen,
  RouteLoading,
} from './lazy'

/** 运维诊断 / 平台设置 / 账号 / AI 与研究证据（P2-6：从 router.tsx 按域拆出）。 */

const predictionsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/predictions',
  component: LazyPredictionLogView,
})

const opsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/ops',
  component: LazySystemStatusView,
})

// W4-D · 数据源与接口检测（两块检测同页，主动探测、默认零网络）
const diagnosticsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/diagnostics',
  component: LazyDiagnosticsView,
})

// W4-E · 设置 / v1 功能全景 / 只读端点数据浏览器（侧边栏底部固定入口）
const settingsRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/settings',
  component: LazySettingsView,
})

const catalogRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/catalog',
  component: LazyCatalogView,
})

// W4-F · v1-only 迁移：66 维度领先滞后矩阵 / 96 新手教程（底部固定入口，不进 NAV）
const matrixRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/matrix',
  component: LazyLeadLagMatrixView,
})

const guideRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/guide',
  component: LazyGuideView,
})

// 71 因子分析：?codes=&factor=&days=&layers=&forward= 入边（T-1349）。
// 与 30 回测同范式：URL 只表达点过「运行分析」的那组参数，并作为首屏参数直接出结果。
const factorRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/factor',
  validateSearch: (raw: Record<string, unknown>): FactorRouteSearch => resolveFactorSearch(raw),
  component: FactorAnalysisRouteView,
})

/** 薄 wrapper：点「运行分析」后 `replace` 回写参数，复制地址即那次分析。 */
function FactorAnalysisRouteView() {
  const search = factorRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyFactorAnalysis
        search={search}
        onSearchChange={(next) => void navigate({ to: '/factor', search: next, replace: true })}
      />
    </Suspense>
  )
}

// 30 策略回测（v1 → v2 迁移）：单标的回测 + 每日选股批量回测。
// T-1336：?ticker=&start=&end=&strategy= 入边 + 点「运行回测」回写，跑出某次结果可分享。
const backtestRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/backtest',
  validateSearch: (raw: Record<string, unknown>): BacktestRouteSearch =>
    resolveBacktestSearch(raw),
  component: BacktestRouteView,
})

function BacktestRouteView() {
  const search = backtestRoute.useSearch()
  const navigate = useNavigate()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyBacktest
        search={search}
        onSearchChange={(next) =>
          void navigate({ to: '/backtest', search: next, replace: true })
        }
      />
    </Suspense>
  )
}

// 管理端（92 用户管理 V2 化）：底部固定入口，不进 NAV（保持导航分组/图标唯一守卫）
const usersRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/users',
  component: LazyUserManagement,
})

// 73 自定义看板（v2 native，旧 73 自定义看板页）：?widgets= 可选深链覆盖（逗号分隔 id）。
const dashboardCustomRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/dashboard-custom',
  validateSearch: (raw: Record<string, unknown>): { widgets?: string } => ({
    widgets: typeof raw.widgets === 'string' ? raw.widgets : undefined,
  }),
  component: LazyDashboardCustom,
})

// 95 数据导出（v2 native，旧 95 数据导出页）：浏览归档快照并导出原始 JSON（纯前端，无写能力）。
const dataExportRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/export',
  component: LazyDataExport,
})

// 91 我的（v2 native，旧 91 我的页）：展示登录身份 + 自定义看板偏好种子。
const meRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/me',
  component: LazyMe,
})

// 51 每日晨报 / 复盘笔记：逐日复盘笔记（只读，缺失即诚实空态）。
// 2026-12-05 B5：99 决策问答已降级 v1-only，本路由不再标为 99 的等价页。
const reviewNotesRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/review-notes',
  component: LazyReviewNotes,
})

// 83 分析规则库（v1 → v2 迁移，2026-12-06）：规则列表/启停/新增/删除/恢复 + 场景预览。
const rulesRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/rules',
  component: LazyRulesLibrary,
})

// 53 星辰 AI 助手（v2 native /xingchen）：多会话 + 后端持久化 + 404 回退旧单记录。
const xingchenRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/xingchen',
  component: LazyXingchen,
})

// 52 股吧社区（v2 native /forum）：列表/详情/发帖/评论/点赞/删除，后端 /api/forum。
const forumRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/forum',
  component: LazyForumView,
})

// 毕设证据页：v1 冻结不迁，v2 承接毕设全部内容（实验证据非生产信号）
const thesisRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/thesis',
  component: LazyThesisEvidence,
})

const dataRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/data',
  validateSearch: (raw: Record<string, unknown>): { path?: string } => ({
    path: typeof raw.path === 'string' ? raw.path : undefined,
  }),
  component: DataRouteView,
})

/** 薄 wrapper：把 query 里的端点路径传给纯组件（E2E 无需 RouterProvider）。 */
function DataRouteView() {
  const search = dataRoute.useSearch()
  return (
    <Suspense fallback={<RouteLoading />}>
      <LazyDataSourceView initialPath={search.path ?? ''} />
    </Suspense>
  )
}

export const opsRoutes = [
  predictionsRoute,
  opsRoute,
  diagnosticsRoute,
  settingsRoute,
  catalogRoute,
  matrixRoute,
  guideRoute,
  factorRoute,
  backtestRoute,
  usersRoute,
  dashboardCustomRoute,
  dataExportRoute,
  meRoute,
  reviewNotesRoute,
  rulesRoute,
  xingchenRoute,
  forumRoute,
  thesisRoute,
  dataRoute,
]
