import { useState } from 'react'
import { useEarningsCalendar } from '@/lib/queries'
import { recentAnnualReportLabels } from '@/lib/reportPeriods'
import { pinOption } from '@/lib/pinnedOption'
import { Card } from '@/shared/ui/Card'
import { Loading, ErrorState } from '@/shared/ui/States'
import { EmptyStateModern } from '@/shared/ui/EmptyStateModern'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { EarningsFinancialModal } from './EarningsFinancialModal'
import { downloadCsv, rowsToCsv } from '@/lib/csv'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'
import { Select } from '@/shared/ui/Field'
import { Button } from '@/shared/ui/Button'
import {
  EARNINGS_MARKETS,
  serializeEarningsSearch,
  type EarningsReport,
  type EarningsRouteSearch,
} from '@/lib/deeplink'

// 市场选项直接取白名单单一真理源（T-1357）：本文件此前另写一份三值数组，
// 与 deeplink 白名单各改各的，正是「URL 放行却没选项」的成因。
const MARKETS = EARNINGS_MARKETS
// T-1328：年报窗口按当前日期推导（此前写死 ['2026年报','2025年报',...]，跨年后默认就是旧一年度）
const PERIODS = recentAnnualReportLabels(4)

/** 端点已把 akshare 原始列规整成「披露时间」，但保留旧列名兼容（akshare 换版本 / 旧快照）。
 *  候选列全部取不到时如实返回「—」，不补零、不编造日期。 */
function pickDisclosure(row: Record<string, unknown>): string {
  for (const k of ['披露时间', '实际披露', '实际披露日期', '首次预约', '披露日期', '预约披露日期']) {
    const v = row[k]
    if (v !== null && v !== undefined && v !== '') return String(v).slice(0, 10)
  }
  return '—'
}

function pickStatus(row: Record<string, unknown>): string {
  const v = row['披露状态']
  return v !== null && v !== undefined && v !== '' ? String(v) : '—'
}

/** 报告期：端点规整后每行都带；旧快照缺失时回落到请求参数（真实查询期，非编造）。 */
function pickReportPeriod(row: Record<string, unknown>, fallback: string): string {
  const v = row['报告期']
  return v !== null && v !== undefined && v !== '' ? String(v) : fallback
}

/** A 股个股代码形态（6 位纯数字）才允许行点击弹财报详情；「—」等兜底码不可点。 */
const A_SHARE_CODE_RE = /^\d{6}$/

/**
 * 导出当前展示的披露日历（T-1328）。
 *
 * 列与页面表格一致（代码/名称/报告期/披露时间/状态）；页面上的「—」在 CSV 里留空，
 * 方便 Excel 直接算，也避免把占位符当真实值。
 */
export function buildCalendarCsv(
  rows: Record<string, unknown>[],
  fallbackPeriod: string,
): string {
  const blank = (v: string): string => (v === '—' ? '' : v)
  const data = rows.map((r) => ({
    代码: r['股票代码'] ?? r['代码'] ?? '',
    名称: r['股票简称'] ?? r['名称'] ?? '',
    报告期: blank(pickReportPeriod(r, fallbackPeriod)),
    披露时间: blank(pickDisclosure(r)),
    状态: blank(pickStatus(r)),
  }))
  return rowsToCsv(data, ['代码', '名称', '报告期', '披露时间', '状态'])
}

/**
 * 16 财报日历（v2 native /earnings-calendar）：财报预约披露日历（真实 akshare 数据源）。
 * 复用新增只读端点 /api/v2/read/earnings-calendar（包装 modules.fundflow.get_disclosure_calendar）。
 * 诚实红线：数据源限流/未披露时后端返回 unavailable=true + 空 rows，前端显诚实空态，绝不编造行；
 * 仅年报披露日历可得（akshare 限制），季报/中报由后端 best-effort 映射年报，页面如实呈现。
 */
export function EarningsCalendar({
  search,
  onSearchChange,
}: {
  /** 来自 validateSearch 的 ?market=&period=（T-1333）；缺省由页面回落当前披露窗口。 */
  search?: EarningsRouteSearch
  /** 参数变更时回写 URL（由路由 wrapper 提供；纯组件测试可不传）。 */
  onSearchChange?: (s: EarningsRouteSearch) => void
} = {}) {
  const [market, setMarket] = useState<string>(search?.market ?? '沪深京')
  // T-1328：默认期跟随「当前年报披露窗口」，不再写死 2025年报（跨年后默认就是旧一年度）
  const [period, setPeriod] = useState<string>(search?.period ?? PERIODS[0] ?? '')
  // 深链带来的报告期可能不在「最近 4 期」里（如 ?period=2022年报）→ 并进选项，
  // 否则下拉显示空白、用户以为参数丢了（共享实现见 lib/pinnedOption，T-1355 收口）。
  const periodOptions = pinOption(PERIODS, period)
  const [selectedCode, setSelectedCode] = useState<string | null>(search?.code ?? null)
  const [selectedName, setSelectedName] = useState<string | undefined>(undefined)
  // T-1340：弹窗三表 tab 也进 URL（分享「我在看这只票的资产负债表」）。
  const [reportTab, setReportTab] = useState<EarningsReport>(search?.report ?? 'income')
  const [saveMsg, setSaveMsg] = useState<string | null>(null)
  const q = useEarningsCalendar(market, period)
  const rows = q.data?.rows ?? []

  /**
   * 统一回写：市场 / 报告期 / 弹窗个股 / 三表 tab 作为一个整体序列化，
   * 任一项变化都不会把其余项从地址栏挤掉（T-1340）。
   */
  const syncSearch = (next: {
    market?: string
    period?: string
    /** null = 关闭弹窗（清掉 code 与 report）。 */
    code?: string | null
    report?: EarningsReport
  } = {}) => {
    const m = next.market ?? market
    const p = next.period ?? period
    const c = next.code === undefined ? selectedCode : next.code
    const r = next.report ?? reportTab
    onSearchChange?.(serializeEarningsSearch(m, p, c ?? undefined, c ? r : undefined))
  }

  /** 打开个股财报弹窗；URL 带上 code，分享出去即「我在看这只票的财报」。 */
  const openDetail = (code: string, name: string) => {
    setSelectedCode(code)
    setSelectedName(name !== '—' ? name : undefined)
    syncSearch({ code })
  }

  // 「最近披露日」：披露时间列的最小有效值（披露时间天然按日期序可比）；全缺如实「—」。
  const disclosures = rows.map((r) => pickDisclosure(r)).filter((d) => d !== '—')
  const latestDisc = disclosures.length > 0 ? disclosures.reduce((a, b) => (a < b ? a : b)) : '—'

  return (
    <div className="space-y-4">
      <SectionTitle as="h1">财报日历</SectionTitle>
      <p className="text-xs text-sf-ink-3">
        {`财报预约披露日历（数据来源：东方财富，年报）。`}
        <LeadText>只读视图，无写能力</LeadText>
        {`。`}
      </p>

      <Card>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <Select
            label="市场"
            value={market}
            onChange={(e) => {
              const next = e.target.value
              setMarket(next)
              syncSearch({ market: next })
            }}
          >
            {MARKETS.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </Select>
          <Select
            label="报告期"
            value={period}
            onChange={(e) => {
              const next = e.target.value
              setPeriod(next)
              syncSearch({ period: next })
            }}
          >
            {periodOptions.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </Select>
        </div>
      </Card>

      {q.isLoading && <Loading label="加载披露日历…" />}
      {q.isError && (
        <ErrorState message={q.error instanceof Error ? q.error.message : '披露日历加载失败'} />
      )}
      {q.data && q.data.unavailable && (
        <EmptyStateModern title="财报披露日历暂时取不到" description={q.data.note ?? undefined} />
      )}
      {q.data && !q.data.unavailable && rows.length === 0 && (
        <EmptyStateModern title="该市场/报告期暂无披露日历数据" description={q.data.note ?? undefined} />
      )}
      {q.data && !q.data.unavailable && rows.length > 0 && (
        <CollapsibleCard
          title={`${q.data.market} · ${q.data.period}`}
          summary={`${rows.length} 条 · 最近披露日 ${latestDisc}`}
          defaultOpen={false}
        >
          <div className="overflow-x-auto">
            <table className="w-full text-body">
              <thead>
                <tr className="border-b border-sf-line text-left text-label font-medium text-sf-ink-3">
                  <th className="py-2 pr-3">代码</th>
                  <th className="py-2 pr-3">名称</th>
                  <th className="py-2 pr-3">报告期</th>
                  <th className="py-2 pr-3">披露时间</th>
                  <th className="py-2 pr-3">状态</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => {
                  const code = r['股票代码'] ?? r['代码'] ?? '—'
                  const name = r['股票简称'] ?? r['名称'] ?? '—'
                  const rep = pickReportPeriod(r, q.data?.period ?? '—')
                  const disc = pickDisclosure(r)
                  const status = pickStatus(r)
                  const disclosed = status.includes('已披露')
                  const clickable = A_SHARE_CODE_RE.test(String(code))
                  return (
                    <tr
                      key={`${code}-${i}`}
                      className={`border-b border-sf-line/60 ${clickable ? 'cursor-pointer hover:bg-sf-surface-2' : ''}`}
                      title={clickable ? '点击查看财报详情' : undefined}
                      onClick={
                        clickable
                          ? () => openDetail(String(code), String(name))
                          : undefined
                      }
                    >
                      <td className="py-2 pr-3 text-sf-ink">
                        {clickable ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label={`查看 ${String(name)} 财报详情`}
                            onClick={(e) => {
                              e.stopPropagation()
                              openDetail(String(code), String(name))
                            }}
                          >
                            {String(code)}
                          </Button>
                        ) : (
                          String(code)
                        )}
                      </td>
                      <td className="py-2 pr-3 text-sf-ink">{String(name)}</td>
                      <td className="py-2 pr-3 text-sf-ink-2">{String(rep)}</td>
                      <td className="py-2 pr-3 text-sf-ink-2">{disc}</td>
                      <td className="py-2 pr-3">
                        <span
                          className={`rounded px-1.5 py-0.5 text-xs ${
                            disclosed ? 'bg-[var(--color-btn-bg)] text-[var(--color-btn-ink)]' : 'bg-sf-surface-2 text-sf-ink-3'
                          }`}
                        >
                          {status}
                        </span>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <Button
              variant="secondary"
              size="sm"
              aria-label="导出披露日历 CSV"
              onClick={() => {
                const csv = buildCalendarCsv(rows, q.data?.period ?? '')
                const name = `披露日历_${q.data?.market ?? '沪深京'}_${q.data?.period ?? ''}.csv`
                setSaveMsg(downloadCsv(csv, name) ? `已导出 ${rows.length} 条到 ${name}` : '未能保存（浏览器不支持下载）')
              }}
            >
              导出披露日历 CSV
            </Button>
            <span className="text-xs text-sf-ink-3">
              {`导出当前展示的 ${rows.length} 条；缺失字段在 CSV 中留空，不补 0`}
            </span>
          </div>
          {saveMsg && <p className="mt-2 text-xs text-sf-ink-3">{saveMsg}</p>}
          {q.data?.note && <p className="mt-3 text-xs text-sf-ink-3">{q.data.note}</p>}
        </CollapsibleCard>
      )}

      {/* 行点击财报弹窗：open=false 或 code=null 时不挂载查询、不发请求 */}
      <EarningsFinancialModal
        open={selectedCode !== null}
        onClose={() => {
          setSelectedCode(null)
          setSelectedName(undefined)
          // 关闭即从地址栏撤掉 code/report：URL 只表达「此刻能看到什么」。
          syncSearch({ code: null })
        }}
        code={selectedCode}
        name={selectedName}
        report={reportTab}
        onReportChange={(r) => {
          setReportTab(r)
          syncSearch({ report: r })
        }}
      />
    </div>
  )
}
