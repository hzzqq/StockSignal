import { useState } from 'react'
import { serializeLimitUpSearch, type LimitUpRouteSearch } from '@/lib/deeplink'
import { useLimitUpReview } from '@/lib/queries'
import type { LeaderRow, LimitUpPool } from '@/api/schemas/read'
import { Card } from '@/shared/ui/Card'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { DataTable, type DataTableColumn } from '@/shared/ui/DataTable'
import { Loading, ErrorState } from '@/shared/ui/States'
import { EmptyStateModern } from '@/shared/ui/EmptyStateModern'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'

type PoolRow = LimitUpPool['rows'][number]

/** 涨停池明细列：板数 / 封单 / 成交额可排序（缺失排最后，不补 0）。 */
const POOL_COLUMNS: DataTableColumn<PoolRow>[] = [
  { key: 'name', title: '名称', render: (r) => <span className="text-sf-ink">{r.name}</span> },
  { key: 'code', title: '代码', render: (r) => r.code },
  { key: 'industry', title: '行业', render: (r) => r.industry },
  {
    key: 'boards',
    title: '板数',
    align: 'right',
    render: (r) => <span className="text-sf-ink">{r.boards}</span>,
    sortValue: (r) => r.boards,
  },
  {
    key: 'seal',
    title: '封单(万)',
    align: 'right',
    // 后端透传 akshare 原始值，单位为「元」；列标题是「万」→ 必须 /1e4，
    // 否则 3.7 亿元会被显示成 371787780，读成 3.7 亿万元（2026-12-11 实测缺陷）。
    render: (r) => (r.seal != null ? (r.seal / 1e4).toFixed(0) : '—'),
    sortValue: (r) => r.seal ?? null,
  },
  {
    key: 'amount',
    title: '成交额(万)',
    align: 'right',
    render: (r) => (r.amount != null ? (r.amount / 1e4).toFixed(0) : '—'),
    sortValue: (r) => r.amount ?? null,
  },
  { key: 'first_seal_band', title: '首次封板', render: (r) => r.first_seal_band },
  {
    key: 'broken',
    title: '炸板',
    align: 'center',
    render: (r) => (r.broken ? '是' : '否'),
  },
]

/** 龙头评分榜列：综合 / 高度 / 封单 / 板块 / 成交额可排序。 */
const LEADER_COLUMNS: DataTableColumn<LeaderRow>[] = [
  { key: 'name', title: '名称', render: (l) => <span className="text-sf-ink">{l.name}</span> },
  { key: 'code', title: '代码', render: (l) => l.code },
  {
    key: 'boards',
    title: '板数',
    align: 'right',
    render: (l) => <span className="text-sf-ink">{l.boards}</span>,
    sortValue: (l) => l.boards,
  },
  {
    key: 'score',
    title: '综合',
    align: 'right',
    render: (l) => (
      <span className="font-medium text-sf-ink">{l.score != null ? l.score.toFixed(1) : '—'}</span>
    ),
    sortValue: (l) => l.score ?? null,
  },
  {
    key: 's_height',
    title: '高度',
    align: 'right',
    render: (l) => (l.s_height != null ? l.s_height.toFixed(1) : '—'),
    sortValue: (l) => l.s_height ?? null,
  },
  {
    key: 's_seal',
    title: '封单',
    align: 'right',
    render: (l) => (l.s_seal != null ? l.s_seal.toFixed(1) : '—'),
    sortValue: (l) => l.s_seal ?? null,
  },
  {
    key: 's_ind',
    title: '板块',
    align: 'right',
    render: (l) => (l.s_ind != null ? l.s_ind.toFixed(1) : '—'),
    sortValue: (l) => l.s_ind ?? null,
  },
  {
    key: 's_amt',
    title: '成交额',
    align: 'right',
    render: (l) => (l.s_amt != null ? l.s_amt.toFixed(1) : '—'),
    sortValue: (l) => l.s_amt ?? null,
  },
]

const DATE_RE = /^\d{8}$/

/** 后端 unavailable_fields 的字段名 → 中文标签（诚实标注"源数据缺该列"）。 */
const UNAVAILABLE_LABELS: Record<string, string> = {
  boards: '连板数',
  broken: '炸板次数',
  industry: '所属行业',
  seal: '封板资金',
  amount: '成交额',
}

/** 70 涨停复盘 × 龙头识别（v2 native /limit-up-review）：实时涨停池（东财，10 分钟缓存）。
 *  诚实红线：联网不可用时 pool.available=false + reason，前端显诚实降级，不展示陈旧/编造数据；
 *  缺值（如某行 seal 为 null）显「—」，不补零。date 可选（YYYYMMDD），缺省自动选最近有数据交易日。 */
export function LimitUpReview({
  search,
  onSearchChange,
}: {
  /** 来自 validateSearch 的 ?date=（T-1344）；缺省=最近交易日。 */
  search?: LimitUpRouteSearch
  /** 点查询/重置后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: LimitUpRouteSearch) => void
} = {}) {
  // 输入框草稿与已查询日期分开：URL 只跟「已查询」的那次走。
  const [draft, setDraft] = useState(search?.date ?? '')
  const [date, setDate] = useState<string | undefined>(search?.date)
  const q = useLimitUpReview(date)
  const data = q.data
  const poolUnavailable = (data?.pool.unavailable_fields ?? []).map(
    (f) => UNAVAILABLE_LABELS[f] ?? f,
  )

  const submit = () => {
    const v = draft.trim()
    if (v === '') {
      setDate(undefined)
      onSearchChange?.({})
      return
    }
    if (!DATE_RE.test(v)) return // 畸形不提交，避免把脏参数喂给后端
    const next = serializeLimitUpSearch(v)
    if (next.date === undefined) return // 日历上不存在（如 20260231）同样不提交
    setDate(v)
    onSearchChange?.(next)
  }

  return (
    <div className="space-y-4">
      <SectionTitle as="h1">涨停复盘 × 龙头识别</SectionTitle>
      <p className="text-xs text-sf-ink-3">
        {`数据源：东方财富涨停池（10 分钟缓存，非实时行情）。龙头评分为启发式加权，`}
        <LeadText>不构成投资建议</LeadText>
        {`。`}
      </p>

      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-sf-ink-2">
            交易日（YYYYMMDD，留空=最近交易日）
            <input
              className="mt-1 w-44 bg-sf-bg border border-sf-line text-sf-ink rounded px-2 py-1.5 outline-none focus:border-sf-accent"
              value={draft}
              placeholder="例如 20261106"
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') submit()
              }}
            />
          </label>
          <button
            className="rounded-tile bg-[var(--color-btn-bg)] px-3 py-1.5 text-sm text-[var(--color-btn-ink)]"
            onClick={submit}
          >
            查询
          </button>
          <button
            className="rounded-tile border border-sf-line px-3 py-1.5 text-sm text-sf-ink-2"
            onClick={() => {
              setDraft('')
              setDate(undefined)
              onSearchChange?.({})
            }}
          >
            重置
          </button>
          {data?.date && (
            <span className="text-xs text-sf-ink-3">当前数据日：{data.date}</span>
          )}
        </div>
      </Card>

      {q.isLoading && <Loading label="加载涨停复盘…" />}
      {q.isError && (
        <ErrorState message={q.error instanceof Error ? q.error.message : '涨停复盘加载失败'} />
      )}

      {data && (
        <>
          {/* 涨停池 */}
          {data.pool.available ? (
            <Card
              title={`涨停池（${data.pool.count} 只 · 首板 ${data.pool.first_boards} · 连板 ${data.pool.connect_boards} · 最高 ${data.pool.max_boards} 板 · 炸板 ${data.pool.broken_count}）`}
            >
              <div className="mb-3 flex flex-wrap gap-2 text-xs">
                {Object.entries(data.pool.bands).map(([k, v]) => (
                  <span key={k} className="rounded bg-sf-surface-2 px-2 py-1 text-sf-ink-2">
                    {k}：{v}
                  </span>
                ))}
              </div>

              {/* 诚实标注：这些字段源数据缺失，表内显「—」而不是补 0 */}
              {poolUnavailable.length > 0 && (
                <p className="mb-3 text-xs text-sf-ink-3">
                  源数据缺少 {poolUnavailable.join(' / ')} 字段，相关数值显示「—」
                  （不补 0 冒充）；龙头评分仅按可得维度加权。
                </p>
              )}

              {/* 涨停池明细动辄几十上百行，默认折叠为一行摘要（入池家数 + 最高板，真实可算）；
                  板位分布 / 字段缺失标注等诚实信息留在折叠卡外，不被藏匿。 */}
              <CollapsibleCard
                title="涨停池明细"
                summary={`入池 ${data.pool.count} 家 · 最高 ${data.pool.max_boards} 板`}
                defaultOpen={false}
                className="mt-3"
              >
                <DataTable
                  columns={POOL_COLUMNS}
                  rows={data.pool.rows}
                  rowKey={(r) => r.code}
                  bordered={false}
                  pageSize={50}
                  caption="涨停池明细"
                />
              </CollapsibleCard>

              {/* 龙头评分榜：独立折叠卡，summary=榜单条数（真实可算） */}
              <CollapsibleCard
                title="龙头评分榜"
                summary={`榜单 ${data.pool.leaderboard.length} 条`}
                defaultOpen={false}
                className="mt-5"
              >
                <DataTable
                  columns={LEADER_COLUMNS}
                  rows={data.pool.leaderboard}
                  rowKey={(l) => l.code}
                  bordered={false}
                  pageSize={50}
                  caption="龙头评分榜"
                />
              </CollapsibleCard>

              {data.pool.themes.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2 text-xs">
                  {data.pool.themes.map((t) => (
                    <span key={t.industry} className="rounded bg-sf-surface-2 px-2 py-1 text-sf-ink-2">
                      {t.industry}：{t.count}
                    </span>
                  ))}
                </div>
              )}
            </Card>
          ) : (
            <EmptyStateModern title="涨停池暂时取不到（联网不可用）" description={data.pool.reason ?? '东财涨停池数据源不可达'} />
          )}

          {/* 连板梯队 */}
          <Card title="连板梯队">
            {data.ladder.available ? (
              <>
                <div className="mb-3 flex flex-wrap gap-2 text-xs text-sf-ink-2">
                  <span>最高 {data.ladder.max_boards} 板</span>
                  <span>连板合计 {data.ladder.total_connect}</span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {data.ladder.distribution.map(([b, c]) => (
                    <span key={b} className="rounded bg-sf-surface-2 px-2 py-1 text-sf-ink-2">
                      {b} 板：{c} 只
                    </span>
                  ))}
                </div>
                {data.ladder.gaps.length > 0 && (
                  <p className="mt-3 text-xs text-sf-warn">
                    梯队断层（缺失板数）：{data.ladder.gaps.join(' / ')} 板
                  </p>
                )}
              </>
            ) : (
              <EmptyStateModern title="连板梯队暂时取不到" description={data.ladder.reason ?? undefined} />
            )}
          </Card>

          {/* 上下文（状态机 / 温度 / 牧羊人） */}
          {data.context.available && (
            <Card title="市场上下文">
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
                <div>
                  <div className="text-label text-sf-ink-3">涨停失败率</div>
                  <div className="text-lg font-semibold text-sf-ink">
                    {data.context.fail_ratio != null ? `${data.context.fail_ratio.toFixed(1)}%` : '—'}
                  </div>
                </div>
                <div>
                  <div className="text-label text-sf-ink-3">涨停家数</div>
                  <div className="text-lg font-semibold text-sf-ink">
                    {data.context.limit_up_cnt != null ? data.context.limit_up_cnt : '—'}
                  </div>
                </div>
                <div>
                  <div className="text-label text-sf-ink-3">市场周期</div>
                  <div className="text-lg font-semibold text-sf-ink">
                    {data.context.cycle ?? '—'}
                  </div>
                </div>
                <div>
                  <div className="text-label text-sf-ink-3">市场温度</div>
                  <div className="text-lg font-semibold text-sf-ink">
                    {data.context.temperature != null ? data.context.temperature : '—'}
                  </div>
                </div>
                <div>
                  <div className="text-label text-sf-ink-3">状态机</div>
                  <div className="text-lg font-semibold text-sf-ink">
                    {data.context.state ?? '—'}
                  </div>
                </div>
                <div>
                  <div className="text-label text-sf-ink-3">置信度</div>
                  <div className="text-lg font-semibold text-sf-ink">
                    {data.context.confidence != null ? data.context.confidence.toFixed(2) : '—'}
                  </div>
                </div>
              </div>
            </Card>
          )}

          {data.note && <p className="text-xs text-sf-ink-3">{data.note}</p>}
        </>
      )}
    </div>
  )
}
