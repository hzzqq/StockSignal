/**
 * 只读端点响应 schema（W1 后端 /api/v2/read/*）。
 *
 * 字段以本仓真实数据文件（`data/daily_snapshot.json` / `snapshots/*.json` /
 * `p1_signals/signal_*.json` / `paper_*.json` 等）2026-11-06 真扫得到的结构为准，
 * 不臆造字段名。深度嵌套且前端不逐一渲染的容器用 `z.record` / `z.unknown()` 兜底，
 * 但凡渲染到的字段都显式声明类型。缺失文件 → 信封返回 status=error，前端判空渲染「无数据」。
 *
 * 红线（PLAN.md §4.3 / §5）：解析失败即抛错，禁止 `?? 0` / 默认值兜底。
 *
 * P2-6（2026-12-04）：原单文件近 2000 行，按领域拆到本目录；调用点仍统一
 * `@/api/schemas/read`，无需改动。
 */
export * from './shared'
export * from './dashboard'
export * from './public'
export * from './p1'
export * from './p1_sync'
export * from './recommend'
export * from './paper'
export * from './account'
export * from './breadth'
export * from './events'
export * from './backtest'
export * from './ops'
export * from './panorama'
export * from './portfolio'
export * from './screener'
export * from './fundflow'
export * from './trading'
export * from './macro'
export * from './dragon'
export * from './theme'
export * from './policy'
export * from './market'
export * from './analytics'
export * from './limitup'
export * from './sentiment'
export * from './temperature'
export * from './skills'
export * from './quantagent'
export * from './voice'
export * from './marketCube'
export * from './decisionQa'
export * from './realTrading'
export * from './stock'
export * from './thesis'
