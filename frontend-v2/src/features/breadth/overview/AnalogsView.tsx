import type { MarketTemperature } from '@/api/schemas/read'
import { fmtNum } from '@/lib/format'

/**
 * 历史情境类比：最多 8 个相似日网格卡。后5日上涨占比 >0.5 用红色系、<=0.5 用绿色系
 * ——这是历史后市统计展示，遵循 A股涨红跌绿；缺失显「—」，绝不补 0。
 */
export function AnalogsView({ a }: { a: MarketTemperature['analogs'] }) {
  if (!a.available) {
    return <div className="text-body text-sf-ink-3">{a.reason ?? '历史情境类比不可得'}</div>
  }
  const rows = a.analogs ?? []

  return (
    <div>
      {a.today_metrics && (
        <div className="text-label text-sf-ink-3 mb-2">
          当日画像：红盘比 {fmtNum(a.today_metrics.red_ratio)}% · 涨停 {fmtNum(a.today_metrics.limit_up)} · 跌停{' '}
          {fmtNum(a.today_metrics.limit_down)}
        </div>
      )}
      {rows.length === 0 ? (
        <div className="text-body text-sf-ink-3">{a.reason ?? '无相似历史日'}</div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {rows.slice(0, 8).map((an) => {
            const upFrac = an.forward?.d5?.up_frac ?? null
            // 后市统计配色（A股涨红跌绿语义）：up_frac>0.5 红、<=0.5 绿；缺失不着色显「—」。
            // 涨跌色按设计守卫以 var() 内联（ss-up/down 是价格域语义色，禁 Tailwind class）。
            const upColor =
              upFrac == null || !Number.isFinite(upFrac)
                ? undefined
                : upFrac > 0.5
                  ? 'var(--color-ss-up)'
                  : 'var(--color-ss-down)'
            return (
              <div key={an.date} className="rounded-tile border border-sf-line px-3 py-2">
                <div className="text-sm text-sf-ink font-semibold">
                  {an.date}
                  <span className="ml-2 text-label font-normal text-sf-ink-3">{an.state ?? '—'}</span>
                </div>
                <div className="text-label text-sf-ink-3 mt-0.5">
                  相似距离 {an.distance == null || !Number.isFinite(an.distance) ? '—' : an.distance.toFixed(2)}
                </div>
                <div className="text-xs mt-1.5 text-sf-ink-2" style={upColor ? { color: upColor } : undefined}>
                  <div>后5日红盘率 {fmtNum(an.forward?.d5?.avg_red ?? null)}%</div>
                  <div>
                    后5日上涨占比{' '}
                    {upFrac == null || !Number.isFinite(upFrac)
                      ? '—'
                      : `${(upFrac * 100).toFixed(0)}%`}
                  </div>
                  <div>后10日红盘率 {fmtNum(an.forward?.d10?.avg_red ?? null)}%</div>
                  <div>后20日红盘率 {fmtNum(an.forward?.d20?.avg_red ?? null)}%</div>
                </div>
              </div>
            )
          })}
        </div>
      )}
      <p className="text-label text-sf-ink-3 mt-2">历史相似≠预测</p>
    </div>
  )
}
