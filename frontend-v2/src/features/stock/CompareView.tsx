import { StockSearchInput } from '@/shared/ui/StockSearchInput'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useQueries } from '@tanstack/react-query'
import { Card } from '@/shared/ui/Card'
import { EmptyStateModern } from '@/shared/ui/EmptyStateModern'
import { Skeleton } from '@/shared/ui/Skeleton'
import { EChart } from '@/shared/charts/EChart'
import type { EChartsOption } from 'echarts'
import { CHART } from '@/shared/charts/palette'
import { getCompareOne, type ComparePeriod } from '@/api/stock'
import type { CompareOne } from '@/api/schemas/stock'
import { inkForCell } from '@/lib/domainColor'
import { fmtNum } from '@/lib/format'
import { serializeCompareSearch } from '@/lib/deeplink'
import type { CompareRouteSearch } from '@/lib/deeplink'
import { AutoRefreshBar } from '@/shared/ui/AutoRefresh'

/**
 * W4-C · 多股对比页（/stock/compare，旧 24 页衍生）。
 *
 * 数据源：getCompareOne（/api/v2/read/compare-one，单股通用快照透传）。
 *  - useCompareMany 对 codes 切片 ≤4 并发（A1 方案：批次内 useQueries 并发、批间
 *    靠 `enabled` 门控顺序推进），返回逐股结果与 4 态。
 *  - 通用对比表：列=股票名称（缺失回落代码）、行=字段（31 字段中文标签映射，
 *    未映射字段原样回落）；每格按 domainInk/inkForCell 域级双色（价格域红涨绿跌、
 *    报告体绿涨红跌，负值翻转到该域下挫墨色；未知域中性）。颜色仅作域区分/
 *    强弱信号，不篡改为「红绿即涨跌」越权语义。
 *  - 多股数值对比图：**按字段分面**（每字段独立 y 轴小图，量纲不同不混轴）+
 *    每股固定一色（s1..s8 按股票索引循环，同股同色跨分面一致）+ 等价数据表。
 *    历史决策演进：「禁 palette 多色」→ 老板 2026-12-01 改多色多系列折线 →
 *    同日再改按字段分面柱状图（混轴折线可读性差）。
 *  - 逐股 4 态诚实降级：loading/error/empty/ok 分别渲染，error 不谎报为数据。
 */

const CODE_RE = /^\d{6}$/
const BATCH = 4
const FIVE_MIN = 5 * 60_000

/** 元字段：不参与「字段×股票」对比矩阵的渲染。 */
const META_FIELDS = new Set(['code', 'name', 'industry', 'date', 'note', 'period'])

/**
 * compare-one 字段中文标签（口径以后端 _w4c_compare_metrics 实算语义为准，
 * read_routes.py:2502：ma5v/ma10v/ma20v = 5/10/20 日均量——注意与 stock_research
 * 的 MA 均价口径不同，不得照抄旧页标签）。未映射字段回落英文原样（不臆造）。
 */
const FIELD_LABELS: Record<string, string> = {
  current_price: '现价',
  prev_close: '昨收(K线)',
  change_pct: '涨跌幅(%)',
  entry_price: '建议入场价',
  target_price: '目标价',
  stop_price: '止损价',
  atr14: 'ATR(14日)',
  support: '支撑位(60日低)',
  resistance: '压力位(60日高)',
  lo52: '52周最低',
  hi52: '52周最高',
  ma5v: '5日均量',
  ma10v: '10日均量',
  ma20v: '20日均量',
  trapped: '套牢区价位',
  vol_now: '最新成交量',
  vol_avg: '60日均量',
  vol_chg: '量能变化(%)',
  q_open: '今开',
  q_high: '今日最高',
  q_low: '今日最低',
  q_prev: '昨收(行情快照)',
  tech_score: '技术面评分',
  news_score: '舆情评分',
  macro_score: '宏观评分',
  vol_score: '量能评分',
  sector_score: '板块评分',
  composite: '综合评分',
  pos_pct: '正面情绪占比(%)',
  neg_pct: '负面情绪占比(%)',
  pos52: '52周区间位置(%)',
}

/** 字段中文标签：映射命中返回中文，未映射回落英文原样（诚实透出）。 */
export function fieldLabel(field: string): string {
  return FIELD_LABELS[field] ?? field
}

/** 纯函数：把数组按 size 切片（供 ≤4 并发分批与单测复用）。 */
export function chunkCodes<T>(arr: T[], size: number): T[][] {
  if (size <= 0) return [arr]
  const out: T[][] = []
  for (let i = 0; i < arr.length; i += size) out.push(arr.slice(i, i + size))
  return out
}

export interface ComparePerCode {
  code: string
  isLoading: boolean
  isError: boolean
  error: unknown
}

export interface CompareResult {
  /** code → 单股快照（或 null：未取/空/降级）。 */
  rows: Record<string, CompareOne | null>
  perCode: ComparePerCode[]
  isLoading: boolean
  isError: boolean
}

/**
 * 多股扇出 hook：批次内 useQueries 并发、批间 `enabled` 门控顺序推进，保证任意时刻
 * 在途请求 ≤ BATCH。返回 {rows, perCode}；rows 的 value 为 null 表示该股当前无数据
 * （未取/空/降级），由渲染层据 perCode 区分 4 态。
 */
export function useCompareMany(
  codes: string[],
  period: ComparePeriod = 'daily',
): CompareResult {
  // 去重 + 仅保留 6 位合法码；顺序稳定，保障 useQueries 调用数量恒定（hooks 规则）。
  const validCodes = useMemo(
    () => Array.from(new Set(codes.filter((c) => CODE_RE.test(c)))),
    [codes],
  )
  const [batch, setBatch] = useState(0)

  const queries = useQueries({
    queries: validCodes.map((code) => {
      const idx = validCodes.indexOf(code)
      const b = Math.floor(idx / BATCH)
      return {
        queryKey: ['read', 'compare-one', code, period] as const,
        queryFn: () => getCompareOne(code, period),
        enabled: b <= batch,
        staleTime: FIVE_MIN,
      }
    }),
  })

  // 批间顺序推进：当前批次全部 settle 后放行下一批（最后一批不再推进）。
  useEffect(() => {
    const total = Math.max(1, Math.ceil(validCodes.length / BATCH))
    if (batch >= total - 1) return
    const start = batch * BATCH
    const batchQueries = queries.slice(start, start + BATCH)
    const allSettled = batchQueries.length > 0 && batchQueries.every((q) => !q.isLoading)
    if (allSettled) setBatch((b) => b + 1)
  }, [queries, batch, validCodes.length])

  const rows: Record<string, CompareOne | null> = {}
  const perCode: ComparePerCode[] = validCodes.map((code, i) => {
    const q = queries[i]
    rows[code] = q.data ?? null
    return { code, isLoading: q.isLoading, isError: q.isError, error: q.error }
  })

  return {
    rows,
    perCode,
    isLoading: queries.some((q) => q.isLoading),
    isError: queries.some((q) => q.isError),
  }
}

/** 取所有快照的非元字段并集（稳定顺序：首个有数据对象的 key 优先）。 */
function unionFields(rows: Record<string, CompareOne | null>): string[] {
  const seen = new Set<string>()
  const ordered: string[] = []
  for (const data of Object.values(rows)) {
    if (!data) continue
    for (const k of Object.keys(data)) {
      if (META_FIELDS.has(k)) continue
      if (!seen.has(k)) {
        seen.add(k)
        ordered.push(k)
      }
    }
  }
  return ordered
}

/** 单股是否有可对比的非元字段（无 → empty 态）。 */
function hasMetrics(data: CompareOne | null): boolean {
  if (!data) return false
  return Object.keys(data).some((k) => !META_FIELDS.has(k))
}

/** 列头显示名：股票名称优先，缺失/空回落代码（诚实，不臆造名称）。 */
function displayNameOf(rows: Record<string, CompareOne | null>, code: string): string {
  const name = rows[code]?.name
  return typeof name === 'string' && name.trim() ? name : code
}

// 多股对比图：**按字段分面**（每字段一张独立 y 轴小图，解决不同量纲字段混轴
// 不可读的问题）+ 每只股票固定一种颜色（s1..s8 按股票索引循环，跨分面同股同色）。
// s1..s8 在 CHART/CHART_LIGHT 成对定义，经 EChart 的 remapChartColors 随主题重映射。
const COMPARE_SERIES_COLORS = [
  CHART.s1, CHART.s2, CHART.s3, CHART.s4, CHART.s5, CHART.s6, CHART.s7, CHART.s8,
] as const

/** 股票 → 固定颜色的映射（按其在对比列表中的索引循环取 s1..s8，跨分面一致）。 */
export function compareStockColors(codes: string[]): string[] {
  return codes.map((_, i) => COMPARE_SERIES_COLORS[i % COMPARE_SERIES_COLORS.length])
}

export interface CompareViewProps {
  /** 来自 resolveCompareSearch 的 {codes?, period?}；全 optional，E2E 可直接传字面量。 */
  search?: CompareRouteSearch
  /** codes 变更时回写 URL（T-1333，由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: { codes?: string; period?: string }) => void
}

export function CompareView({ search, onSearchChange }: CompareViewProps) {
  const [codesInput, setCodesInput] = useState<string>(
    () => (search?.codes ?? []).join(','),
  )
  const period = (search?.period as ComparePeriod) ?? 'daily'

  const codes = useMemo(() => {
    const fromInput = codesInput
      .split(',')
      .map((s) => s.trim())
      .filter((c) => CODE_RE.test(c))
    return Array.from(new Set([...(search?.codes ?? []), ...fromInput]))
  }, [codesInput, search?.codes])

  // 非法码提示：仅展示（过滤行为不变——非 6 位数字码静默忽略，不写进查询）。
  const invalidCodes = useMemo(
    () =>
      codesInput
        .split(',')
        .map((s) => s.trim())
        .filter((s) => s.length > 0 && !CODE_RE.test(s)),
    [codesInput],
  )

  const { rows, perCode } = useCompareMany(codes, period)
  const fields = unionFields(rows)

  // T-1333：代码集合变化时回写 URL（跳过首帧，避免把默认值硬塞进地址栏）。
  // 只写合法 6 位码；非法输入不写，用户地址栏仍是上一次有效视图。
  const syncedRef = useRef(false)
  useEffect(() => {
    if (!syncedRef.current) {
      syncedRef.current = true
      return
    }
    onSearchChange?.(serializeCompareSearch(codes, period))
  }, [codes, period, onSearchChange])

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">个股对比</h1>
        <span className="text-label text-sf-ink-3">数据源 compare-one</span>
      </div>

      <AutoRefreshBar />

      {/* 代码输入：逗号分隔；组件内过滤 6 位，非法码静默忽略（不写进查询）。 */}
      <label className="flex flex-wrap items-center gap-3 text-body">
        <span className="text-label text-sf-ink-3">股票代码（逗号分隔）</span>
        <input
          type="text"
          inputMode="numeric"
          value={codesInput}
          onChange={(e) => setCodesInput(e.target.value)}
          aria-label="股票代码（逗号分隔）"
          placeholder="600519,000001"
          className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2 text-body text-sf-ink tabular-nums"
        />
        <span className="text-label text-sf-ink-3">{`已选 ${codes.length} 只`}</span>
        {invalidCodes.length > 0 && (
          <span role="status" className="text-label text-sf-warn">
            {`存在非 6 位数字码（${invalidCodes.join('、')}），已忽略，仅合法码参与对比`}
          </span>
        )}
      </label>

      {/* 已选股票用名称展示（取 compare-one 返回的 name，未取到时回落代码）。 */}
      {codes.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" aria-label="已选对比股票名称">
          {codes.map((c) => (
            <span
              key={c}
              data-testid={`chip-${c}`}
              className="inline-flex items-center gap-1.5 rounded-full border border-sf-line bg-sf-surface-2 px-3 py-1 text-label text-sf-ink"
            >
              {displayNameOf(rows, c)}
              <span className="text-sf-ink-3 tabular-nums">{c}</span>
            </span>
          ))}
        </div>
      )}

      <div className="w-full sm:w-72">
        <StockSearchInput
          label="添加对比股票（代码 / 名称 / 首字母）"
          placeholder="搜索后加入对比"
          onSelect={(code) => {
            const parts = codesInput.split(',').map((x) => x.trim()).filter(Boolean)
            setCodesInput(Array.from(new Set([...parts, code])).join(','))
          }}
        />
      </div>

      {codes.length === 0 ? (
        <Card title="对比矩阵">
          <div role="status" className="py-10 text-center text-body text-sf-ink-2">
            请输入至少一只 6 位数字股票代码
          </div>
        </Card>
      ) : (
        <>
          <Card title="通用对比表（列=股票名称，行=字段）">
            {!perCode.some((p) => p.isLoading) && fields.length === 0 ? (
              <EmptyStateModern
                title="暂无对比数据"
                description="所有个股均无可用指标字段（取数失败或返回空）"
              />
            ) : (
              <CompareTable rows={rows} perCode={perCode} fields={fields} />
            )}
          </Card>

          <CompareChart rows={rows} perCode={perCode} fields={fields} />
        </>
      )}
    </div>
  )
}

/** 通用对比矩阵：逐股 4 态降级 + 域级双色。 */
function CompareTable({
  rows,
  perCode,
  fields,
}: {
  rows: Record<string, CompareOne | null>
  perCode: ComparePerCode[]
  fields: string[]
}) {
  const statusOf = (code: string) => perCode.find((p) => p.code === code)

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-body border-collapse">
        <caption className="sr-only">多股字段对比矩阵，列=股票名称（缺失回落代码），行=字段中文标签（未映射字段原样）</caption>
        <thead>
          <tr className="text-label text-sf-ink-3 border-b border-sf-line">
            <th scope="col" className="text-left py-2 pr-3 font-normal sticky left-0 bg-sf-surface">字段</th>
            {perCode.map((p) => (
              <th key={p.code} scope="col" className="text-left py-2 pr-3 font-normal">
                {displayNameOf(rows, p.code)}
                <span className="ml-1.5 text-sf-ink-3 tabular-nums text-xs">{p.code}</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="text-sf-ink-2">
          {fields.map((field) => (
            <tr key={field} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
              <th
                scope="row"
                title={field}
                className="text-left py-1.5 pr-3 font-normal text-sf-ink-3 sticky left-0 bg-sf-surface"
                style={{ color: inkForCell(field, undefined) }}
              >
                {fieldLabel(field)}
              </th>
              {perCode.map((p) => {
                const st = statusOf(p.code)!
                if (st.isLoading) {
                  return (
                    <td key={p.code} className="py-1.5 pr-3">
                      <Skeleton rows={1} variant="text" />
                    </td>
                  )
                }
                if (st.isError) {
                  return (
                    <td key={p.code} className="py-1.5 pr-3">
                      <span role="alert" className="text-sf-warn">
                        获取失败
                      </span>
                    </td>
                  )
                }
                const data = rows[p.code]
                if (!hasMetrics(data)) {
                  return (
                    <td key={p.code} className="py-1.5 pr-3 text-sf-ink-3">—</td>
                  )
                }
                const value = (data as Record<string, unknown>)[field]
                return (
                  <td
                    key={p.code}
                    className="py-1.5 pr-3 tabular-nums"
                    style={value === null || value === undefined ? undefined : { color: inkForCell(field, value) }}
                  >
                    {fmtNum(value)}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/**
 * 单字段分面柱状图 option 纯函数（便于单测）：x=股票名称（缺失回落代码）、
 * 单 bar 系列、每根柱按股票固定颜色（同股同色跨分面一致）；该字段缺失的股票
 * 不画柱（data 项 null，绝不补 0）。y 轴 scale 独立缩放——分面的核心价值。
 */
export function buildCompareFieldBarOption(
  rows: Record<string, CompareOne | null>,
  perCode: ComparePerCode[],
  field: string,
): EChartsOption {
  const codes = perCode.map((p) => p.code)
  const stockColors = compareStockColors(codes)
  const data = codes.map((code, i) => {
    const v = rows[code]
    const val = v ? (v as Record<string, unknown>)[field] : null
    return typeof val === 'number'
      ? { value: val, itemStyle: { color: stockColors[i] } }
      : null
  })
  // ⚠️ ECharts 是 canvas，吃不到 CSS 变量，颜色一律用 CHART hex 常量（经 EChart 的
  // remapChartColors 在 light 主题自动重映射）。
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' as const },
    grid: { left: 56, right: 12, top: 20, bottom: 44 },
    xAxis: {
      type: 'category' as const,
      data: codes.map((c) => displayNameOf(rows, c)),
      axisLabel: { color: CHART.ink3, hideOverlap: true, interval: 0 },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: {
      type: 'value' as const,
      scale: true,
      axisLine: { lineStyle: { color: CHART.line } },
      axisLabel: { color: CHART.ink3 },
      splitLine: { lineStyle: { color: CHART.line } },
    },
    series: [
      {
        name: fieldLabel(field),
        type: 'bar' as const,
        data,
        barMaxWidth: 26,
      },
    ],
  } as EChartsOption
}

/**
 * 「有差异」字段筛选纯函数：字段需在 ≥2 只股票上有有限数值、且取值不全等，
 * 才算「有差异」。缺失（null/NaN/Inf）不参与比较——只有一只股票有值 = 无法
 * 证明有差异 = 诚实筛掉，不空转出图。
 */
export function diffNumericFields(
  rows: Record<string, CompareOne | null>,
  perCode: ComparePerCode[],
  numericFields: string[],
): string[] {
  return numericFields.filter((field) => {
    const vals: number[] = []
    for (const p of perCode) {
      const v = rows[p.code]
      const val = v ? (v as Record<string, unknown>)[field] : null
      if (typeof val === 'number' && Number.isFinite(val)) vals.push(val)
    }
    return vals.length >= 2 && new Set(vals).size > 1
  })
}

function CompareChart({
  rows,
  perCode,
  fields,
}: {
  rows: Record<string, CompareOne | null>
  perCode: ComparePerCode[]
  fields: string[]
}) {
  const numericFields = useMemo(
    () =>
      fields.filter((f) => {
        for (const p of perCode) {
          const v = rows[p.code]
          if (v && typeof (v as Record<string, unknown>)[f] === 'number') return true
        }
        return false
      }),
    [fields, rows, perCode],
  )

  // 分面字段筛选：「全部」= numericFields；「有差异」= 只出跨股数值有差异的字段，
  // 避免几十个字段全画成小图淹没真正值得看的差异。等价数据表始终全量，不跟随筛选。
  const diffFields = useMemo(
    () => diffNumericFields(rows, perCode, numericFields),
    [rows, perCode, numericFields],
  )
  const [diffOnly, setDiffOnly] = useState(false)
  const shownFields = diffOnly ? diffFields : numericFields

  if (numericFields.length === 0) return null

  const codes = perCode.map((p) => p.code)

  return (
    <Card title="多股数值对比图（按字段分面 · 各字段独立坐标 · 同股同色）">
      <p className="mb-3 text-label text-sf-ink-3">
        每个字段一张独立坐标小图（量纲不同不混轴）；每只股票固定一种颜色，缺失不画柱不补零。
      </p>
      {/* 字段筛选 chips：全部 / 仅看有差异的字段（样式沿用趋势卡时间范围 radiogroup）。 */}
      <div role="radiogroup" aria-label="筛选显示字段" className="mb-3 flex flex-wrap items-center gap-2">
        <span className="text-label text-sf-ink-3">字段筛选</span>
        <button
          type="button"
          role="radio"
          aria-checked={!diffOnly}
          data-testid="facet-all"
          onClick={() => setDiffOnly(false)}
          className={`rounded-full border px-3 py-1 text-label transition-colors ${
            diffOnly
              ? 'border-sf-line text-sf-ink-3 hover:text-sf-ink-2'
              : 'border-sf-accent text-sf-accent'
          }`}
        >
          全部字段
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={diffOnly}
          data-testid="facet-diff"
          onClick={() => setDiffOnly(true)}
          className={`rounded-full border px-3 py-1 text-label transition-colors ${
            diffOnly
              ? 'border-sf-accent text-sf-accent'
              : 'border-sf-line text-sf-ink-3 hover:text-sf-ink-2'
          }`}
        >
          有差异
        </button>
        <span role="status" data-testid="facet-filter-status" className="text-label text-sf-ink-3">
          {`显示 ${shownFields.length}/${numericFields.length} 个字段`}
        </span>
      </div>
      {/* 分面小倍数网格：每字段独立 option，2 列（窄屏 1 列）。 */}
      {shownFields.length === 0 ? (
        <div role="status" className="py-6 text-center text-body text-sf-ink-2">
          各股数值完全相同（或仅 1 只股票），没有「有差异」的字段可显示
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {shownFields.map((field) => (
            <div key={field} className="rounded-tile border border-sf-line bg-sf-surface-2 p-2">
              <p data-testid={`facet-title-${field}`} className="mb-1 px-1 text-label text-sf-ink-3">{fieldLabel(field)}</p>
              <EChart
                option={buildCompareFieldBarOption(rows, perCode, field)}
                height={170}
                ariaLabel={`${fieldLabel(field)}各股对比柱状图，缺失的股票不绘制，关键数值见下方等价数据表`}
              />
            </div>
          ))}
        </div>
      )}
      {/* 等价数据表：图形不是唯一信息载体 */}
      <div className="overflow-x-auto mt-3">
        <table className="w-full text-body border-collapse">
          <caption className="sr-only">多股数值字段对比等价数据表</caption>
          <thead>
            <tr className="text-label text-sf-ink-3 border-b border-sf-line">
              <th scope="col" className="text-left py-2 pr-3 font-normal">字段</th>
              {codes.map((c) => (
                <th key={c} scope="col" className="text-left py-2 pr-3 font-normal">
                  {displayNameOf(rows, c)}
                  <span className="ml-1.5 text-sf-ink-3 tabular-nums text-xs">{c}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="text-sf-ink-2">
            {numericFields.map((field) => (
              <tr key={field} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                <th scope="row" title={field} className="text-left py-1.5 pr-3 font-normal text-sf-ink-3">{fieldLabel(field)}</th>
                {codes.map((c) => {
                  const v = rows[c]
                  const val = v ? (v as Record<string, unknown>)[field] : null
                  return (
                    <td key={c} className="py-1.5 pr-3 tabular-nums" style={typeof val === 'number' ? { color: inkForCell(field, val) } : undefined}>
                      {fmtNum(val)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}
