import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import type { MorningWatchItem, SectorItem } from '@/api/schemas/read'
import {
  useEventLongList,
  useMorningWatchlist,
  useNews,
  useReviewNotes,
  useSectorRotation,
} from '@/lib/queries'
import { IndexQuotes } from '@/features/stock/components/IndexQuotes'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'
import { DOM_COLOR } from '@/shared/charts/palette'

/**
 * 51 页「每日晨报」V2 化（v1 → v2 迁移 P0）。
 *
 * 数据来源（全部只读端点）：
 *  - 指数速览：useIndexQuotes → /api/v2/read/index-quotes；
 *  - 板块 KPI + 领涨/领跌：useSectorRotation → /api/v2/read/sector-rotation；
 *  - 自选股快照：useMorningWatchlist → /api/v2/read/morning-watchlist（行情 + PE + 负债率）；
 *  - 个股相关新闻：useNews → /api/v2/read/news?keyword=；
 *  - 事件驱动看多榜：useEventLongList → /api/v2/read/event-long-list（P1 EV 真实信号）；
 *  - 复盘笔记：/review-notes 承接读写，本页保留只读入口。
 *
 * 红线：缺失字段一律「—」，不补 0、不用机器当天冒充数据日；红涨绿跌；
 * 新闻源不可用时显示后端 reason，不静默空态。
 */

const INPUT_CLS =
  'bg-sf-bg border border-sf-line text-sf-ink rounded px-2 py-1.5 outline-none focus:border-sf-accent'

function isNum(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v)
}

function fmtNum(v: unknown, digits = 2): string {
  return isNum(v) ? v.toFixed(digits) : '—'
}

function fmtSigned(v: unknown, digits = 2, suffix = ''): string {
  if (isNum(v)) return `${v > 0 ? '+' : ''}${v.toFixed(digits)}${suffix}`
  return '—'
}

function chgColor(v: unknown): string {
  if (isNum(v)) return v > 0 ? DOM_COLOR.up : v < 0 ? DOM_COLOR.down : DOM_COLOR.ink2
  return DOM_COLOR.ink2
}

function isSector(s: SectorItem): boolean {
  return !!s && !!s.name
}

function fmtVolume(v: unknown): string {
  if (!isNum(v)) return '—'
  if (Math.abs(v) >= 1e8) return `${(v / 1e8).toFixed(2)} 亿`
  if (Math.abs(v) >= 1e4) return `${(v / 1e4).toFixed(2)} 万`
  return String(Math.trunc(v))
}

function fmtAmount(v: unknown): string {
  if (!isNum(v)) return '—'
  if (Math.abs(v) >= 1e8) return `${(v / 1e8).toFixed(2)} 亿`
  if (Math.abs(v) >= 1e4) return `${(v / 1e4).toFixed(2)} 万`
  return v.toFixed(0)
}

/** 板块 KPI + 领涨/领跌 Top5：数据全部来自 sector-rotation；缺失显示「—」。 */
function SectorSummary({ watchCount }: { watchCount: number | null }) {
  const q = useSectorRotation()
  const items = (q.data?.items ?? []).filter(isSector)
  const withPct = items.filter((s) => isNum(s.chg_pct))
  const up = withPct.filter((s) => (s.chg_pct as number) > 0).length
  const down = withPct.filter((s) => (s.chg_pct as number) < 0).length
  const flat = withPct.length - up - down
  const topUp = [...withPct].sort((a, b) => (b.chg_pct as number) - (a.chg_pct as number)).slice(0, 5)
  const topDown = [...withPct].sort((a, b) => (a.chg_pct as number) - (b.chg_pct as number)).slice(0, 5)
  const hasData = withPct.length > 0

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="上涨板块" value={hasData ? String(up) : '—'} sub="涨跌幅 > 0" />
        <Stat label="下跌板块" value={hasData ? String(down) : '—'} sub="涨跌幅 < 0" />
        <Stat label="平/无数据" value={hasData ? String(flat) : '—'} sub={`板块总数 ${hasData ? withPct.length : '—'}`} />
        <Stat label="自选股" value={watchCount === null ? '—' : String(watchCount)} sub="快照与新闻按自选股生成" />
      </div>

      <Card title="🏭 领涨 / 领跌板块 Top5">
        <QueryState
          isLoading={q.isLoading}
          isError={q.isError}
          error={q.error}
          isEmpty={!!q.data && !hasData}
          emptyLabel="暂无板块行情"
          emptyHint="板块数据本次未取到（可能离线 / 接口受限），已如实标注，未编造板块列表"
        >
          <div className="grid md:grid-cols-2 gap-4">
            <div>
              <div className="text-xs font-semibold mb-2" style={{ color: 'var(--ss-up-ink)' }}>
                🟢 领涨板块
              </div>
              {topUp.length === 0 ? (
                <div className="text-xs text-sf-ink-3">—</div>
              ) : (
                topUp.map((s) => (
                  <div key={`up-${s.name}`} className="flex justify-between text-xs py-0.5">
                    <span>{s.name}</span>
                    <span className="tabular-nums" style={{ color: chgColor(s.chg_pct) }}>
                      {fmtSigned(s.chg_pct, 2, '%')}
                    </span>
                  </div>
                ))
              )}
            </div>
            <div>
              <div className="text-xs font-semibold mb-2" style={{ color: 'var(--ss-down-ink)' }}>
                🔴 领跌板块
              </div>
              {topDown.length === 0 ? (
                <div className="text-xs text-sf-ink-3">—</div>
              ) : (
                topDown.map((s) => (
                  <div key={`down-${s.name}`} className="flex justify-between text-xs py-0.5">
                    <span>{s.name}</span>
                    <span className="tabular-nums" style={{ color: chgColor(s.chg_pct) }}>
                      {fmtSigned(s.chg_pct, 2, '%')}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
          <div className="mt-2 text-[11px] opacity-70">
            数据源：行业资金流（akshare）；涨跌幅缺失的板块不参与 Top5 排序，也不补 0。
          </div>
        </QueryState>
      </Card>
    </div>
  )
}

/** 自选股快照 + 双击行查看新闻；空自选股给添加引导。 */
function WatchSnapshotCard({
  onSelect,
  selectedCode,
}: {
  onSelect: (item: MorningWatchItem | null) => void
  selectedCode: string | null
}) {
  const q = useMorningWatchlist(30)
  const [filter, setFilter] = useState('')
  const items = (q.data?.items ?? []).filter((it) => !!it)
  const keyword = filter.trim().toLowerCase()
  const filtered = keyword
    ? items.filter(
        (it) =>
          (it.name ?? '').toLowerCase().includes(keyword) ||
          (it.code ?? '').toLowerCase().includes(keyword),
      )
    : items
  const unavailable = (q.data?.unavailable ?? []).filter((k): k is string => typeof k === 'string')

  return (
    <Card title="📌 自选股快照">
      <QueryState isLoading={q.isLoading} isError={q.isError} error={q.error}>
        {q.data ? (
          items.length === 0 ? (
            <div className="text-xs text-sf-ink-3">
              当前账号暂无自选股。
              <Link to="/watch" className="text-sf-accent underline ml-1">
                去添加自选股
              </Link>
              ，快照与专属新闻会自动出现。
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2 mb-2">
                <input
                  type="search"
                  aria-label="搜索自选股（名称 / 代码）"
                  placeholder="🔍 搜索自选股（名称 / 代码）"
                  className={INPUT_CLS}
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                />
                <span className="text-[11px] text-sf-ink-3">
                  共 {items.length} 只（展示前 30 只）；点击某一行查看相关新闻
                </span>
              </div>
              {filtered.length === 0 ? (
                <div className="text-xs text-sf-ink-3">没有匹配「{filter}」的自选股。</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs border-collapse">
                    <thead>
                      <tr className="text-sf-ink-3 border-b border-sf-line">
                        <th className="text-left py-1.5 pr-2">名称</th>
                        <th className="text-left py-1.5 pr-2">代码</th>
                        <th className="text-right py-1.5 pr-2">现价</th>
                        <th className="text-right py-1.5 pr-2">涨跌幅</th>
                        <th className="text-right py-1.5 pr-2">涨跌额</th>
                        <th className="text-right py-1.5 pr-2">振幅</th>
                        <th className="text-right py-1.5 pr-2">成交量</th>
                        <th className="text-right py-1.5 pr-2">成交额</th>
                        <th className="text-right py-1.5 pr-2">PE</th>
                        <th className="text-right py-1.5 pr-2">资产负债率</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filtered.map((it) => {
                        const active = selectedCode === it.code
                        return (
                          <tr
                            key={it.code}
                            tabIndex={0}
                            aria-selected={active}
                            onClick={() => onSelect(it)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter' || e.key === ' ') onSelect(it)
                            }}
                            className={`cursor-pointer border-b border-sf-line/50 hover:bg-sf-surface-2 ${
                              active ? 'bg-sf-surface-2' : ''
                            }`}
                          >
                            <td className="py-1.5 pr-2">{it.name ?? '—'}</td>
                            <td className="py-1.5 pr-2 font-mono text-sf-ink-3">{it.code}</td>
                            <td className="py-1.5 pr-2 text-right tabular-nums" style={{ color: chgColor(it.change_pct) }}>
                              {fmtNum(it.price)}
                            </td>
                            <td className="py-1.5 pr-2 text-right tabular-nums" style={{ color: chgColor(it.change_pct) }}>
                              {fmtSigned(it.change_pct, 2, '%')}
                            </td>
                            <td className="py-1.5 pr-2 text-right tabular-nums" style={{ color: chgColor(it.change_amt) }}>
                              {fmtSigned(it.change_amt)}
                            </td>
                            <td className="py-1.5 pr-2 text-right tabular-nums">{fmtSigned(it.amplitude, 2, '%')}</td>
                            <td className="py-1.5 pr-2 text-right tabular-nums">{fmtVolume(it.volume)}</td>
                            <td className="py-1.5 pr-2 text-right tabular-nums">{fmtAmount(it.amount)}</td>
                            <td className="py-1.5 pr-2 text-right tabular-nums">{fmtNum(it.pe)}</td>
                            <td className="py-1.5 pr-2 text-right tabular-nums">
                              {isNum(it.alr) ? `${it.alr.toFixed(2)}%` : '—'}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
              {unavailable.length > 0 && (
                <div className="mt-2 text-[11px] text-sf-ink-3 border-l-2 border-sf-line pl-2">
                  本次降级项：{unavailable.join('、')}
                </div>
              )}
              <div className="mt-2 text-[11px] opacity-70">{q.data.note ?? ''}</div>
            </>
          )
        ) : null}
      </QueryState>
    </Card>
  )
}

/** 相关新闻：仅在选中自选股后请求；源不可用显示 reason，不静默空态。 */
function RelatedNewsCard({ selected }: { selected: MorningWatchItem | null }) {
  const keyword = selected?.name ?? ''
  const q = useNews(keyword, 15)

  return (
    <Card title={selected ? `📰 相关新闻 — ${selected.name ?? selected.code}（${selected.code}）` : '📰 相关新闻'}>
      {!selected ? (
        <div className="text-xs text-sf-ink-3">👆 请在上方「自选股快照」中点击某一行，查看该股票的相关新闻。</div>
      ) : (
        <>
          <QueryState isLoading={q.isLoading} isError={q.isError} error={q.error}>
            {q.data ? (
              q.data.available === false ? (
                <div className="text-xs rounded-tile border border-sf-warn px-3 py-2 text-sf-warn">
                  资讯源不可用：{q.data.reason ?? '未知原因'}。未编造新闻条目。
                </div>
              ) : q.data.items.length === 0 ? (
                <div className="text-xs text-sf-ink-3">
                  暂无与「{selected.name ?? selected.code}」相关的新闻，可稍后重试（资讯源每日更新）。
                </div>
              ) : (
                <ul className="space-y-1.5">
                  {q.data.items.slice(0, 12).map((n, i) => (
                    <li key={`${n.date ?? 'no-date'}-${i}`} className="text-xs">
                      <span className="text-sf-ink-3 mr-2">{n.date ?? '—'}</span>
                      {n.url ? (
                        <a
                          href={n.url}
                          target="_blank"
                          rel="noreferrer noopener"
                          className="text-sf-ink hover:text-sf-accent underline"
                        >
                          {n.title}
                        </a>
                      ) : (
                        <span>{n.title}</span>
                      )}
                      <span className="text-sf-ink-3 ml-2">_{n.source ?? '—'}_</span>
                    </li>
                  ))}
                </ul>
              )
            ) : null}
          </QueryState>
          <div className="mt-2 text-[11px] opacity-70">
            共 {q.data && isNum(q.data.count) ? q.data.count : '—'} 条，展示前{' '}
            {q.data ? Math.min(q.data.items.length, 12) : '—'} 条；{q.data?.note ?? ''}
          </div>
        </>
      )}
    </Card>
  )
}

/** 事件驱动看多榜：P1 EV top_long，支持导出 Markdown。 */
function EventLongListCard() {
  const q = useEventLongList(20)
  const rows = (q.data?.items ?? []).filter((r) => !!r)

  function exportMarkdown() {
    const lines = [
      '# 📈 事件驱动看多榜',
      '',
      '> 由 P1-QuantFactor 产出的事件因子多头候选池（EV 模型）。统计意义排序，非买卖指令。',
      '',
      '| # | 代码 | 事件因子分 | 来源 |',
      '| -- | -- | -- | -- |',
    ]
    rows.forEach((r, i) => {
      lines.push(
        `| ${i + 1} | \`${r.symbol ?? ''}\` | ${isNum(r.score) ? r.score.toFixed(1) : '—'} | ${r.source ?? ''} |`,
      )
    })
    const blob = new Blob([lines.join('\n') + '\n'], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = '事件驱动看多榜.md'
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <Card title="📈 事件驱动看多榜（v41 融合候选 · 真实信号）">
      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={!!q.data && rows.length === 0}
        emptyLabel="暂无 P1 事件信号"
        emptyHint="未找到 P1 信号（data/p1_signals/ 或 P1 产出目录）；接入真实信号后此处自动出现候选池"
      >
        {rows.length > 0 && (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-xs border-collapse">
                <caption className="sr-only">事件驱动看多榜：序号、代码、事件因子分、来源</caption>
                <thead>
                  <tr className="text-sf-ink-3 border-b border-sf-line">
                    <th className="text-left py-1.5 pr-2">#</th>
                    <th className="text-left py-1.5 pr-2">代码</th>
                    <th className="text-right py-1.5 pr-2">事件因子分</th>
                    <th className="text-left py-1.5 pr-2">来源</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={`${r.symbol ?? 'x'}-${i}`} className="border-b border-sf-line/50">
                      <td className="py-1.5 pr-2 text-sf-ink-3">{i + 1}</td>
                      <td className="py-1.5 pr-2 font-mono">{r.symbol ?? '—'}</td>
                      <td className="py-1.5 pr-2 text-right tabular-nums" style={{ color: DOM_COLOR.up }}>
                        {isNum(r.score) ? r.score.toFixed(1) : '—'}
                      </td>
                      <td className="py-1.5 pr-2 text-sf-ink-3">{r.source ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-2 flex items-center justify-between gap-2 flex-wrap">
              <span className="text-[11px] opacity-70">
                口径：事件因子分 = P1 模型百分位排名 × 100（越高越看多）；非买卖指令。
              </span>
              <button
                type="button"
                onClick={exportMarkdown}
                className="rounded border border-sf-line px-2 py-1 text-xs hover:border-sf-accent"
              >
                ⬇️ 导出事件池 (.md)
              </button>
            </div>
          </>
        )}
      </QueryState>
    </Card>
  )
}

/** 复盘笔记：读写由 /review-notes 承接；本页保留按日期只读入口。 */
function ReviewNotesReadCard() {
  const [date, setDate] = useState('')
  const q = useReviewNotes(date)

  return (
    <Card title="📝 复盘笔记">
      <div className="flex flex-wrap items-end gap-3">
        <label htmlFor="morning-report-date" className="text-xs text-sf-ink-2">
          日期（复盘笔记按日期归档）
          <input
            id="morning-report-date"
            type="date"
            className={`${INPUT_CLS} mt-1 block`}
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
        </label>
        <Link to="/review-notes" className="text-xs text-sf-accent underline mb-2">
          去复盘笔记编辑 / 上传图片 →
        </Link>
      </div>
      {!date && (
        <p role="status" className="text-label text-sf-ink-3 mt-2">
          未选择日期，不发起查询。
          <LeadText>机器当前日期不作为默认数据日</LeadText>
          。
        </p>
      )}
      <QueryState isLoading={q.isLoading} isError={q.isError} error={q.error} isEmpty={!!date && !q.data}>
        {q.data && (
          <pre className="mt-2 whitespace-pre-wrap text-sm text-sf-ink-2 font-sans">
            {q.data.content}
          </pre>
        )}
      </QueryState>
    </Card>
  )
}

export function MorningReport() {
  const morning = useMorningWatchlist(30)
  const watchCount = morning.data ? morning.data.count : null
  const [selected, setSelected] = useState<MorningWatchItem | null>(null)

  return (
    <div className="space-y-6">
      <div>
        <SectionTitle as="h1">每日晨报</SectionTitle>
        <div className="text-xs text-sf-ink-3 mt-1">
          开盘前速览：指数速览 → 板块强弱 → 自选股快照 → 相关新闻 → 事件驱动候选 → 复盘笔记。
          红涨绿跌；行情为加载时点快照，非实时逐笔，非投资建议。
        </div>
      </div>

      <IndexQuotes />

      <SectorSummary watchCount={watchCount} />

      <WatchSnapshotCard
        selectedCode={selected?.code ?? null}
        onSelect={(item) => setSelected(item)}
      />

      <RelatedNewsCard selected={selected} />

      <EventLongListCard />

      <ReviewNotesReadCard />

      <div className="text-xs text-sf-ink-3">
        ⚠️ 口径与来源：指数 = akshare 日线快照；板块 = 行业资金流；自选股快照 = 实时行情 + 市盈率TTM +
        资产负债率（缺失显示「—」，不补 0）；新闻 = 资讯源自动聚合；事件驱动看多榜 = P1 EV 离线信号；
        复盘笔记 = /review-notes 按日期持久化。本页为开盘前速览，非实时行情，非投资建议。
      </div>
    </div>
  )
}
