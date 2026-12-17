import { useMemo, useState } from 'react'
import type { MarketCube, MarketCubeCard, MarketCubeTab } from '@/api/schemas/read'
import { useMarketCube } from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { QueryState } from '@/shared/ui/States'
import { serializeMarketCubeSearch, type MarketCubeRouteSearch } from '@/lib/deeplink'

/**
 * 17 市场魔方（v1 → v2 迁移，2026-12-06）。
 *
 * 复刻微信小程序「市场魔方助手」：全球 / 日韩 / 有色 / AI 四个数据 tab + 设置说明。
 * 数据源 /market-cube?tab=；每路独立降级，单源失败显性标注「暂无数据」，不补 0、不编造。
 * A 股红涨绿跌：上涨红、下跌绿；unavailable 用中性弱文色，不冒充涨跌。
 */

type Tab = MarketCubeTab | 'settings'

const TABS: Array<{ key: Tab; label: string }> = [
  { key: 'global', label: '🌍 全球' },
  { key: 'korea', label: '🇯🇵 日韩' },
  { key: 'metals', label: '⛏ 有色' },
  { key: 'ai', label: '🤖 AI' },
  { key: 'settings', label: '⚙️ 设置' },
]

function cardColor(c: MarketCubeCard): string | undefined {
  if (c.status !== 'ok') return undefined
  if (c.delta_dir === 'up') return 'var(--ss-up-ink)'
  if (c.delta_dir === 'down') return 'var(--ss-down-ink)'
  return undefined
}

export function MarketCube({
  search,
  onSearchChange,
}: {
  /** 来自 validateSearch 的 ?tab=（T-1341）。 */
  search?: MarketCubeRouteSearch
  /** 切 tab 后回写 URL（由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: MarketCubeRouteSearch) => void
} = {}) {
  const [tab, setTab] = useState<Tab>(search?.tab ?? 'global')
  const queryTab: MarketCubeTab = tab === 'settings' ? 'global' : tab
  const q = useMarketCube(queryTab)

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">市场魔方 · 全球行情速览</h1>
        <span className="text-label text-sf-ink-3">
          数据源 /market-cube（复刻微信小程序「市场魔方助手」）
        </span>
        {q.data && <span className="ml-auto text-label text-sf-ink-3">更新：{q.data.updated_at}</span>}
      </div>
      <p className="text-label text-sf-ink-3">
        红涨绿跌 + ▲▼ 双编码；数据缺失显性标注「暂无数据」，绝不编造、不补 0。
      </p>

      <div className="flex flex-wrap items-center gap-2">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            aria-pressed={tab === t.key}
            onClick={() => {
              setTab(t.key)
              onSearchChange?.(serializeMarketCubeSearch(t.key))
            }}
            className={`rounded-tile border px-3 py-1 text-label ${
              tab === t.key
                ? 'border-sf-accent text-sf-ink'
                : 'border-sf-line text-sf-ink-2 hover:border-sf-accent'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'settings' ? (
        <SettingsTab />
      ) : (
        <QueryState
          isLoading={q.isLoading}
          isError={q.isError}
          error={q.error}
          isEmpty={!!q.data && q.data.sections.length === 0}
          emptyLabel="暂无可展示数据"
          emptyHint={q.data?.reason ?? '数据源暂不可用，未编造任何行情'}
          onRetry={() => q.refetch()}
          retrying={q.isRefetching}
        >
          {q.data ? <CubeBody data={q.data} showSummary={tab === 'global'} /> : null}
        </QueryState>
      )}
    </div>
  )
}

function CubeBody({ data, showSummary }: { data: MarketCube; showSummary: boolean }) {
  const summary = useMemo(() => {
    const cards = data.sections.flatMap((s) => s.cards)
    const ok = cards.filter((c) => c.status === 'ok')
    const up = ok.filter((c) => c.delta_dir === 'up').length
    const down = ok.filter((c) => c.delta_dir === 'down').length
    return { up, down, flat: ok.length - up - down, na: cards.length - ok.length }
  }, [data.sections])

  return (
    <div className="flow">
      {!data.available && (
        <div role="status" className="rounded-tile border border-sf-line bg-sf-surface px-3 py-2 text-body text-sf-warn">
          当前 tab 所有数据源均不可用：{data.reason ?? '未返回原因'}（不编造行情）
        </div>
      )}
      {showSummary && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Summary label="上涨" value={summary.up} color="var(--ss-up-ink)" />
          <Summary label="下跌" value={summary.down} color="var(--ss-down-ink)" />
          <Summary label="平盘" value={summary.flat} />
          <Summary label="数据缺失" value={summary.na} hint="unavailable 不计入涨跌" />
        </div>
      )}
      {data.sections.map((section) => (
        <Card key={section.title} title={section.title}>
          {section.cards.length === 0 ? (
            <div className="text-body text-sf-ink-3">—｜该区块暂无卡片</div>
          ) : (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
              {section.cards.map((c, i) => (
                <div
                  key={`${c.label}-${i}`}
                  className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2"
                >
                  <div className="text-label text-sf-ink-3">{c.label}</div>
                  <div
                    className="mt-0.5 text-kpi font-semibold tabular-nums"
                    style={{ color: cardColor(c) }}
                  >
                    {c.value}
                  </div>
                  <div
                    className="text-label tabular-nums"
                    style={{ color: cardColor(c) }}
                  >
                    {c.delta}
                  </div>
                  {c.meta && <div className="mt-1 text-label text-sf-ink-3">{c.meta}</div>}
                </div>
              ))}
            </div>
          )}
        </Card>
      ))}
      <div className="text-label text-sf-ink-3">{data.note}</div>
    </div>
  )
}

function Summary({
  label,
  value,
  color,
  hint,
}: {
  label: string
  value: number
  color?: string
  hint?: string
}) {
  return (
    <div className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2">
      <div className="text-label text-sf-ink-3">{label}</div>
      <div className="text-kpi font-semibold tabular-nums" style={{ color }}>
        {value}
      </div>
      {hint && <div className="text-label text-sf-ink-3">{hint}</div>}
    </div>
  )
}

function SettingsTab() {
  return (
    <Card title="数据说明">
      <p className="text-body text-sf-ink-2">
        数据来源：东财外盘商品实时（COMEX/LME）、新浪全球指数（znb_）、新浪外汇即期（fx_s）、
        东财外汇、中美国债收益率、同花顺概念/行业资金流、腾讯行情（VIX）。全部为公开查询数据，
        缓存 5~30 分钟。
      </p>
      <p className="mt-2 text-body text-sf-ink-2">
        本页所有数据仅供个人研究参考，不构成任何投资建议；数据可能延迟或缺失，
        缺失时显性标注（unavailable），不编造。
      </p>
      <p className="mt-2 text-label text-sf-ink-3">
        复刻自微信小程序「市场魔方助手」全球行情速览 · StockSignal 版
      </p>
    </Card>
  )
}
