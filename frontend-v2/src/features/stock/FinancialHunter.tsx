import { StockSearchInput } from '@/shared/ui/StockSearchInput'
import { useState } from 'react'
import type { FinancialReport } from '@/api/stock'
import { useFinancialsReport, useStockProfile } from '@/lib/queries'
import type { Financials } from '@/api/schemas/stock'
import { Card } from '@/shared/ui/Card'
import { QueryState } from '@/shared/ui/States'
import { fmtNum } from '@/lib/format'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'
import { EarningsHunterPanel } from './EarningsHunterPanel'
import {
  serializeFinancialHunterSearch,
  type FinancialHunterRouteSearch,
} from '@/lib/deeplink'

/**
 * 77 财报猎手（/financial-hunter，v2 native，旧 77 财报猎手页）。
 * 数据源：getFinancials（/api/v2/read/financials），按报表（income/balance/cash）切换。
 *
 * 诚实红线（与 FundamentalsView 同款）：null 数值显示「缺失」/「—」而非 0；date 为 null
 * 显示「暂无权威数据日」，禁用当前日期兜底；note 原文展示，不改写、不包装成投资建议。
 * 能力边界（parity D 后）：本页上半部为「逐股票深挖」视图（输入代码 → 多期财报三表之一）；
 * 跨股筛选 = 业绩预告信号扫描（EarningsHunterPanel → GET /api/v2/read/earnings-hunter，
 * 封装 modules.financial_hunter.scan，best-effort，无数据 available=false 原文透出）。
 * 2026-12-05 勘测纠偏：v1 77 本身只有这一种跨股筛选（报告期/最小变动幅度/信号级别），
 * 没有「任意财务字段组合查询」；v2 已完整承接，不再列为缺口。
 */
const CODE_RE = /^\d{6}$/
const DEFAULT_CODE = '600519'
const REPORTS: { key: FinancialReport; label: string }[] = [
  { key: 'income', label: '利润表' },
  { key: 'balance', label: '资产负债表' },
  { key: 'cash', label: '现金流量表' },
]

export interface FinancialHunterProps {
  /** 来自 validateSearch 的 ?code=&report=&period=&min_pct=&signals=&scanned=（T-1350）。 */
  search?: FinancialHunterRouteSearch
  /** 换股票 / 切报表 / 点扫描后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: FinancialHunterRouteSearch) => void
}

export function FinancialHunter({ search, onSearchChange }: FinancialHunterProps = {}) {
  const initialCode =
    search?.code && CODE_RE.test(search.code) ? search.code : DEFAULT_CODE
  const [codeInput, setCodeInput] = useState(initialCode)
  const [applied, setApplied] = useState(initialCode)
  const [report, setReport] = useState<FinancialReport>(search?.report ?? 'income')
  // 名称回显：搜索命中候选的 name 即时显示；trust 后端 profile 为准（同源个股研究页）。
  // 手动输入/深链无候选时 selectedName=null → 由 profile 名称兜底，仍拿不到就只显代码（不臆造）。
  const [selectedName, setSelectedName] = useState<string | null>(null)
  const q = useFinancialsReport(applied, report)
  const profile = useStockProfile(applied)

  /** 只回写本区状态（code/report）；扫描区的参数从当前 URL 沿用，两块互不挤掉。 */
  const syncView = (code: string, next: FinancialReport) =>
    onSearchChange?.(
      serializeFinancialHunterSearch({
        ...search,
        code,
        // 默认报表（利润表）不写键，地址栏只留偏离默认的部分。
        report: next === 'income' ? undefined : next,
      }),
    )

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle as="h1">财报猎手</SectionTitle>
        <span className="text-label text-sf-ink-3">数据源 financials（三表合并，逐报表切换）</span>
      </div>

      {/* 代码输入：统一 StockSearchInput；选中即 setCodeInput + setApplied（无手输 + 查询按钮双轨）。 */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="w-full sm:w-72">
          <StockSearchInput
            value={codeInput}
            label="搜索股票（代码 / 名称 / 首字母）"
            onSelect={(code, item) => {
              setCodeInput(code)
              setApplied(code)
              setSelectedName(item?.name ?? null)
              // 选中即回写：分享链接打开就是这只票这张表（非法码不会走到这里）。
              syncView(code, report)
            }}
          />
        </div>

        <div role="tablist" aria-label="报表类型" className="flex gap-2 ml-auto">
          {REPORTS.map((r) => (
            <button
              key={r.key}
              type="button"
              role="tab"
              aria-selected={report === r.key}
              onClick={() => {
                setReport(r.key)
                syncView(applied, r.key)
              }}
              className={`text-label px-3 py-1.5 rounded-tile border ${
                report === r.key
                  ? 'border-sf-accent text-sf-accent'
                  : 'border-sf-line text-sf-ink-3'
              }`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>

      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={!!q.data && q.data.rows.length === 0}
        emptyLabel="暂无财报数据"
        emptyHint="该标的暂无财报数据（未做任何填充，不代表业绩为 0）"
      >
        {q.data ? (
          <HunterBody
            data={q.data}
            code={applied}
            selectedName={selectedName}
            profileName={profile.data?.name ?? null}
            search={search}
            onSearchChange={onSearchChange}
          />
        ) : null}
      </QueryState>
    </div>
  )
}

function HunterBody({
  data,
  code,
  selectedName,
  profileName,
  search,
  onSearchChange,
}: {
  data: Financials
  code: string
  selectedName: string | null
  profileName: string | null
  search?: FinancialHunterRouteSearch
  onSearchChange?: (s: FinancialHunterRouteSearch) => void
}) {
  // 名称：后端 profile 为准（真实取数），搜索候选名即时补充；都没有就只显代码，不臆造。
  const name = profileName || selectedName || null
  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3 text-body">
        <span className="text-sf-ink-3">数据日</span>
        {data.date === null ? (
          <span role="status" className="text-sf-warn">
            暂无权威数据日
          </span>
        ) : (
          <span className="text-sf-ink tabular-nums">{`权威数据日：${data.date}`}</span>
        )}
        <span className="text-label text-sf-ink-3">{`代码 ${code}`}</span>
        {name && (
          <span data-testid="financial-hunter-name" className="text-body font-medium text-sf-ink">
            {name}
          </span>
        )}
        <span className="text-label text-sf-ink-3">{`报表 ${data.report}`}</span>
      </div>

      <Card title="多期财报明细">
        <FinancialTable rows={data.rows} />
      </Card>

      <Card title="口径说明">
        <p className="text-body text-sf-ink-2">
          {data.note === null ? '原始响应未提供口径说明' : data.note}
        </p>
        <ul className="mt-3 space-y-1 text-label text-sf-ink-3 list-disc pl-5">
          <li>
            本页上半部分为「逐股票深挖」视图：输入 6 位代码后按所选报表展示多期财务数据；
            跨股筛选由下方「业绩预告信号扫描」面板承接（parity D，东财业绩预告 best-effort）。
          </li>
          <li>
            {`数据日来自后端原始响应，`}
            <LeadText>可能来自过期缓存（旧交易日），不标注「今日」</LeadText>
            {`。`}
          </li>
        </ul>
      </Card>

      <EarningsHunterPanel search={search} onSearchChange={onSearchChange} />
    </div>
  )
}

/** 中文动态列名：判空后再取首行 keys 渲染，不做重排。 */
function FinancialTable({ rows }: { rows: Financials['rows'] }) {
  const cols = rows.length > 0 ? Object.keys(rows[0]) : []
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-body border-collapse">
        <caption className="sr-only">多期财报明细，列名来自后端原始响应，未做重排</caption>
        <thead>
          <tr className="text-label text-sf-ink-3 border-b border-sf-line">
            {cols.map((c) => (
              <th key={c} scope="col" className="text-left py-2 pr-3 font-normal">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="text-sf-ink-2">
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
              {cols.map((c) => (
                <td key={c} className="py-1.5 pr-3 tabular-nums">
                  {fmtNum(r[c])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
