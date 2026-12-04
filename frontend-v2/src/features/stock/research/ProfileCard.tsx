import type { StockProfile } from '@/api/schemas/stock'
import { useStockProfile } from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { QueryState } from '@/shared/ui/States'
import { Stat } from '@/shared/ui/Stat'
import { fmtNum } from '@/lib/format'
import { CHIP } from './shared'

/**
 * 股票名称+简介信息卡（GET /api/v2/read/stock-profile）。
 * 诚实红线：name/industry/board/core_business/price/market_cap 逐字段独立降级，
 * null 如实展示（core_business null → 「暂无简介（同花顺源不可用）」，不拿行业顶替、不编造）；
 * date 生产恒 null（get_fundamentals 无数据日字段）→ 「暂无权威数据日」，禁当前日期兜底。
 */
export function ProfileCard({ code }: { code: string }) {
  const q = useStockProfile(code)
  return (
    <Card title="股票信息">
      <QueryState isLoading={q.isLoading} isError={q.isError} error={q.error} isEmpty={false}>
        {q.data ? <ProfileBody d={q.data} /> : null}
      </QueryState>
    </Card>
  )
}

function ProfileBody({ d }: { d: StockProfile }) {
  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-page font-semibold text-sf-ink">{d.name ?? '—'}</span>
        <span className={`${CHIP} tabular-nums`}>{d.code}</span>
        {d.industry !== null && <span className={CHIP}>{d.industry}</span>}
        {d.board !== null && <span className={CHIP}>{d.board}</span>}
      </div>
      {d.core_business === null ? (
        <p className="text-label text-sf-ink-3">暂无简介（同花顺源不可用）</p>
      ) : (
        <p className="text-body text-sf-ink-2">{d.core_business}</p>
      )}
      <div className="grid grid-cols-2 gap-3">
        <Stat label="最新价" value={d.price === null ? '—' : fmtNum(d.price)} />
        <Stat label="总市值（亿）" value={d.market_cap === null ? '—' : fmtNum(d.market_cap)} />
      </div>
      {d.date === null ? (
        <p role="status" className="text-label text-sf-warn">暂无权威数据日</p>
      ) : (
        <p className="text-label text-sf-ink-3">{`权威数据日：${d.date}`}</p>
      )}
      <p className="text-label text-sf-ink-3">{d.note}</p>
    </div>
  )
}
