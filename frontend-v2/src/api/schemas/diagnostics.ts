import { z } from 'zod'

/**
 * W4-D · 数据源 / 接口检测契约。
 *
 * 诚实红线：
 *  - 每个检测项都带 available 布尔标志；取数失败时 available=false + reason，
 *    不得把空数组包装成「全部正常」。
 *  - as_of / lag_days 是各源**真实数据截止日**，允许 null；禁止用探测时刻冒充。
 *  - probe 默认 null（零网络）；只有显式触发才有值。
 *  - 接口清单来自后端 Flask url_map 动态枚举，前端不硬编码端点列表。
 */
const NullableString = z.string().nullable()
const NullableNumber = z.number().nullable()

export const DiagnosticsSourceItemSchema = z.object({
  key: z.string(),
  label: z.string(),
  ok: z.boolean(),
  detail: NullableString,
  tables: z.record(z.string(), z.number()).nullable().optional(),
})
export type DiagnosticsSourceItem = z.infer<typeof DiagnosticsSourceItemSchema>

export const DiagnosticsSourcesSchema = z.object({
  available: z.boolean(),
  summary: NullableString,
  checked_at: NullableString,
  items: z.array(DiagnosticsSourceItemSchema),
  reason: NullableString,
})
export type DiagnosticsSources = z.infer<typeof DiagnosticsSourcesSchema>

export const DiagnosticsFreshnessRowSchema = z.object({
  key: z.string(),
  name: z.string(),
  as_of: NullableString,
  lag_days: NullableNumber,
  status: z.string(),
})
export type DiagnosticsFreshnessRow = z.infer<typeof DiagnosticsFreshnessRowSchema>

export const DiagnosticsFreshnessSchema = z.object({
  available: z.boolean(),
  rows: z.array(DiagnosticsFreshnessRowSchema),
  reason: NullableString,
})
export type DiagnosticsFreshness = z.infer<typeof DiagnosticsFreshnessSchema>

export const DiagnosticsEndpointSchema = z.object({
  path: z.string(),
  needs_params: z.boolean(),
  probe_path: NullableString,
  // 必填 query 参数名；需参端点不得自动探测。示例参数仅数据浏览器使用。
  required_query: z.array(z.string()).default([]),
  sample_query: NullableString.default(null),
})
export type DiagnosticsEndpoint = z.infer<typeof DiagnosticsEndpointSchema>

export const DiagnosticsProbeLevelSchema = z.object({
  level: z.string(),
  ok: z.boolean(),
  detail: NullableString,
  latency_ms: NullableNumber,
})
export type DiagnosticsProbeLevel = z.infer<typeof DiagnosticsProbeLevelSchema>

export type SourceProbeKind = 'ok' | 'no_data' | 'failure'

/**
 * 四源真实探网结果的三态语义（UI 与测试共用，禁止各处靠文案猜）。
 *  - ok      ：拿到有效 K 线；
 *  - no_data ：请求已完成但源确实返回空（业务降级，不是网络不通）；
 *  - failure ：连接失败 / 异常 / 超时（真故障，detail 带真实原因）。
 *
 * 后端 `_fetch_level` 现已把 `observe_source` 吞掉的真实异常带进 detail，
 * 因此异常类名优先判定：异常消息里即便恰好含「无数据」也不能误判成业务空数据。
 * 历史缺陷：旧实现把 ok=false 一律显示「不通」，而 detail 写「无数据」，自相矛盾。
 */
export function sourceProbeKind(
  lv: Pick<DiagnosticsProbeLevel, 'ok' | 'detail'>,
): SourceProbeKind {
  if (lv.ok) return 'ok'
  const d = lv.detail ?? ''
  if (/\b[A-Za-z][A-Za-z0-9_]*(?:Error|Exception|Timeout|Refused|Disconnected)\b/.test(d)) return 'failure'
  if (d === '' || /无数据|空数据|校验未通过|日期范围外/.test(d)) return 'no_data'
  return 'failure'
}

export const DiagnosticsProbeSchema = z.object({
  available: z.boolean(),
  levels: z.array(DiagnosticsProbeLevelSchema),
  reason: NullableString,
}).nullable()
export type DiagnosticsProbe = z.infer<typeof DiagnosticsProbeSchema>

/**
 * 陈旧/停更源的刷新计划（T-1289）：只展示命令与依赖，**前端不执行任何命令**。
 *
 * 三态语义（务必分开渲染，别把「算不出来」洗成「不用修」）：
 *  - 数组非空：有陈旧/停更源，逐条给出命令、模式与覆盖源；
 *  - 空数组  ：当前没有陈旧/停更源，无需刷新；
 *  - null    ：计划生成失败（读不到健康数据）→ 显示「不可得」。
 *
 * mode：`live` = 本仓可直接跑（需联网）；`external` = 数据来自独立仓库，
 * 本仓只能拉取副本，命令里已写明跨仓前提。
 */
export const DiagnosticsRefreshItemSchema = z.object({
  cmd_id: z.string(),
  cmd: z.string(),
  mode: z.string(),
  desc: z.string(),
  covers: z.array(z.string()).default([]),
  stale_sources: z.array(z.string()).default([]),
})
export type DiagnosticsRefreshItem = z.infer<typeof DiagnosticsRefreshItemSchema>

/**
 * 牧羊人历史主档完整性（T-1286）。
 *
 * 为什么单独一块：`data/` 被 gitignore，`backups/shepherd_history_restored.csv`
 * 是唯一的耐久副本；而刷新脚本每天会重算近端窗口，数据源本身在漂移
 * （实测同一历史日 connect_2b 多次拉取得 17/23/24）。这两件事以前只写日志。
 *
 * 诚实红线：
 *  - `rows` / `last_date` 读不到就是 null，不用 0 或空串冒充；
 *  - `synced` 三态：true=一致 / false=不一致 / **null=无法判定**（绝不谎报一致）。
 */
export const ShepherdFileStatsSchema = z.object({
  exists: z.boolean(),
  rows: NullableNumber,
  last_date: NullableString,
  size_bytes: NullableNumber,
})
export type ShepherdFileStats = z.infer<typeof ShepherdFileStatsSchema>

export const ShepherdDriftItemSchema = z.object({
  date: z.string(),
  column: z.string(),
  old: z.number(),
  new: z.number(),
  rel: z.number(),
})
export type ShepherdDriftItem = z.infer<typeof ShepherdDriftItemSchema>

export const ShepherdDriftSchema = z.object({
  checked_at: NullableString,
  since: NullableString,
  overwrite: z.boolean().nullable().optional(),
  count: NullableNumber,
  items: z.array(ShepherdDriftItemSchema).default([]),
})
export type ShepherdDrift = z.infer<typeof ShepherdDriftSchema>

export const ShepherdHistoryHealthSchema = z.object({
  available: z.boolean(),
  csv: ShepherdFileStatsSchema.nullable(),
  mirror: ShepherdFileStatsSchema.nullable(),
  synced: z.boolean().nullable(),
  drift: ShepherdDriftSchema.nullable(),
  reason: NullableString,
})
export type ShepherdHistoryHealth = z.infer<typeof ShepherdHistoryHealthSchema>

export const DiagnosticsSchema = z.object({
  sources: DiagnosticsSourcesSchema,
  freshness: DiagnosticsFreshnessSchema,
  // 旧后端（未部署该字段）时为 undefined → 「怎么修」区块显示「未提供」，不假装无需刷新。
  refresh_plan: z.array(DiagnosticsRefreshItemSchema).nullable().optional(),
  // 旧后端（未部署该字段）时为 undefined → 面板显示「未提供」，不伪装成健康。
  shepherd_history: ShepherdHistoryHealthSchema.nullable().optional(),
  endpoints: z.array(DiagnosticsEndpointSchema),
  probe: DiagnosticsProbeSchema,
  note: z.string(),
})
export type Diagnostics = z.infer<typeof DiagnosticsSchema>

/** 后端「诚实业务降级」业务码（HTTP 200 + status=error）。
 *  与 backend/api/read_routes.py 里 fail(..., http_status=200) 的 code 集合同源：
 *  数据缺失 / 样本不足 / 计算不可用。这些不是接口故障，但**仍不算成功**；
 *  诊断页单独标注，绝不把 error 洗成 ok。 */
export const BUSINESS_DEGRADED_CODES: Record<string, string> = {
  not_found: '数据文件缺失',
  invalid_data: '本地数据解析失败',
  unavailable: '数据源暂不可用',
  compute_error: '计算降级',
  insufficient_data: '样本不足',
}

export type ProbeKind = 'ok' | 'degraded' | 'failure'

/** 纯函数：区分「成功 / 业务诚实降级 / 真接口故障」，UI 与测试共用。 */
export function probeKind(
  r: Pick<EndpointProbeResult, 'ok' | 'httpStatus' | 'envelopeStatus' | 'envelopeCode'>,
): ProbeKind {
  if (r.ok) return 'ok'
  const code = r.envelopeCode
  const is2xx = r.httpStatus !== null && r.httpStatus >= 200 && r.httpStatus < 300
  if (is2xx && r.envelopeStatus === 'error' && code && BUSINESS_DEGRADED_CODES[code]) {
    return 'degraded'
  }
  return 'failure'
}

/** 单个接口的真实 GET 探测结果（浏览器 → Vite proxy → 后端，端到端）。 */
export interface EndpointProbeResult {
  path: string
  httpStatus: number | null
  envelopeStatus: string | null
  /** 后端信封 code；用于区分业务降级与接口故障，缺失为 null。 */
  envelopeCode: string | null
  ok: boolean
  latencyMs: number | null
  detail: string
}
