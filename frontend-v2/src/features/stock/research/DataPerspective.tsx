import type { ReactNode } from 'react'
import type { CompositeResult } from '../scoreTask'

/**
 * 20/24 深度分析 · 数据透视（2026-12-05 补）。
 *
 * 数据源：analysis 异步任务 result（`modules.analysis_engine.run_analysis`）：
 * technical_profile{short,mid,long,composite}、ma5v/ma10v/ma20v（日线均线价）、
 * lo52/hi52/pos52、trapped（120 日高点）、vol_now/vol_avg/vol_chg/q_amount、support。
 *
 * 与 v1 的差异（页面已标注）：v1 用日线最后收盘价算乖离，v2 只有实时现价
 * current_price；因此乖离与价格位置按「实时现价 vs 日线均线」计算，盘后两者一致，
 * 盘中可能有小幅差异。缺失值一律「—」，不补 0。
 */

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

function price(v: number | null): string {
  return v === null ? '—' : `¥${v.toFixed(2)}`
}

function score(v: number | null): string {
  return v === null ? '—' : v.toFixed(0)
}

function pct(v: number | null): string {
  return v === null ? '—' : `${v > 0 ? '+' : ''}${v.toFixed(1)}%`
}

function chipColor(v: number | null): string {
  if (v === null) return 'var(--color-sf-ink-3)'
  if (v >= 60) return 'var(--color-doc-up)'
  if (v <= 40) return 'var(--color-doc-down)'
  return 'var(--color-sf-warn)'
}

function MiniCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded-tile border border-sf-line bg-sf-surface p-2.5">
      <div className="text-label text-sf-ink-3">{title}</div>
      <div className="mt-1 text-body text-sf-ink-2">{children}</div>
    </div>
  )
}

export function DataPerspective({ result }: { result: CompositeResult }) {
  const current = num(result.current_price)
  const ma5 = num(result.ma5v)
  const ma10 = num(result.ma10v)
  const ma20 = num(result.ma20v)
  const profile = result.technical_profile
  const short = num(profile?.short)
  const mid = num(profile?.mid)
  const long = num(profile?.long)
  const composite = num(profile?.composite)
  const lo52 = num(result.lo52)
  const hi52 = num(result.hi52)
  const pos52 = num(result.pos52)
  const trapped = num(result.trapped)
  const support = num(result.support)
  const volNow = num(result.vol_now)
  const volAvg = num(result.vol_avg)
  const volChg = num(result.vol_chg)
  const qAmount = num(result.q_amount)

  const dev5 = current !== null && ma5 !== null && ma5 > 0 ? ((current - ma5) / ma5) * 100 : null
  const dev10 = current !== null && ma10 !== null && ma10 > 0 ? ((current - ma10) / ma10) * 100 : null
  const dev20 = current !== null && ma20 !== null && ma20 > 0 ? ((current - ma20) / ma20) * 100 : null
  const distHigh = current !== null && hi52 !== null && hi52 > 0 ? (current / hi52 - 1) * 100 : null
  const drawdown = current !== null && trapped !== null && trapped > 0 ? (current / trapped - 1) * 100 : null
  const posDesc = pos52 === null ? '—' : pos52 < 50 ? '中下部' : '中上部'

  // 价格位置链：只对已返回的均线做比较，缺失段如实标「—」。
  const chain: string[] = [`价 ${price(current)}`]
  if (current !== null && ma5 !== null) chain.push(`${current >= ma5 ? '>' : '<'} MA5(${ma5.toFixed(1)})`)
  else chain.push(`MA5(${ma5 === null ? '—' : ma5.toFixed(1)})`)
  if (ma5 !== null && ma10 !== null) chain.push(`${ma5 >= ma10 ? '>' : '<'} MA10(${ma10.toFixed(1)})`)
  else chain.push(`MA10(${ma10 === null ? '—' : ma10.toFixed(1)})`)
  if (current !== null && ma20 !== null) {
    chain.push(current < ma20 ? `· MA20(${ma20.toFixed(1)}) 压制` : `> MA20(${ma20.toFixed(1)})`)
  } else {
    chain.push(`MA20(${ma20 === null ? '—' : ma20.toFixed(1)})`)
  }

  const volDesc =
    volChg === null ? '—' : volChg > 30 ? '明显放量' : volChg > 0 ? '温和放大' : volChg < -15 ? '缩量' : '地量企稳'
  const volHealth = volChg === null ? '—' : Math.abs(volChg) < 40 ? '健康换手而非过热' : '异常波动需警惕'
  const amountTxt = qAmount === null ? '—' : `${(qAmount / 100_000_000).toFixed(2)}亿`

  return (
    <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
      <h3 className="text-body font-semibold text-sf-ink mb-2">📊 数据透视</h3>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
        <MiniCard title="技术面 · 多周期">
          <div className="flex flex-wrap gap-1.5 text-label">
            <span style={{ color: chipColor(short) }}>{`短期 ${score(short)}`}</span>
            <span style={{ color: chipColor(mid) }}>{`中期 ${score(mid)}`}</span>
            <span style={{ color: chipColor(long) }}>{`长期 ${score(long)}`}</span>
          </div>
          <div className="mt-1 text-label text-sf-ink-3">{`综合 ${score(composite)}`}</div>
        </MiniCard>

        <MiniCard title="价格位置（相对关键均线）">
          <div className="tabular-nums">{chain.join(' ')}</div>
        </MiniCard>

        <MiniCard title="乖离率（现价 vs 均线）">
          <div className="tabular-nums">
            <span style={{ color: dev5 !== null && dev5 >= 0 ? 'var(--color-doc-up)' : 'var(--color-doc-down)' }}>{`MA5 ${pct(dev5)}`}</span>
            {` · `}
            <span style={{ color: dev10 !== null && dev10 >= 0 ? 'var(--color-doc-up)' : 'var(--color-doc-down)' }}>{`MA10 ${pct(dev10)}`}</span>
            {` · `}
            <span style={{ color: dev20 !== null && dev20 >= 0 ? 'var(--color-doc-up)' : 'var(--color-doc-down)' }}>{`MA20 ${pct(dev20)}`}</span>
          </div>
        </MiniCard>

        <MiniCard title="52 周区间">
          <div className="tabular-nums">{`${price(lo52)} – ${price(hi52)}`}</div>
          <div className="mt-1 text-label text-sf-ink-3">
            {`现处${posDesc}${distHigh === null ? '' : `，距前高 ${distHigh > 0 ? '+' : ''}${distHigh.toFixed(0)}%`}`}
          </div>
        </MiniCard>
      </div>

      <div className="mt-3 text-body text-sf-ink-2">
        <div>
          <b className="text-sf-ink">量能分析：</b>
          {volAvg === null || volNow === null || volChg === null
            ? '量能数据未完整返回（缺失字段显「—」，未补 0）。'
            : `近 20 日均量约 ${(volAvg / 10000).toFixed(1)} 万手；最新一日 ${(volNow / 10000).toFixed(1)} 万手，较前一日 ${pct(volChg)}（${volDesc}）；成交额 ${amountTxt}（实时行情），当前属${volHealth}。`}
        </div>
        <div className="mt-1">
          <b className="text-sf-ink">筹码结构：</b>
          {trapped === null || current === null || hi52 === null
            ? '筹码数据未完整返回（缺失字段显「—」，未补 0）。'
            : `近 120 日自 ${trapped.toFixed(2)} 高点回落至现价 ${current.toFixed(2)}（约 ${drawdown === null ? '—' : `${drawdown > 0 ? '+' : ''}${drawdown.toFixed(1)}%`}），${trapped.toFixed(2)}–${hi52.toFixed(2)} 区间为近期密集成交套牢区，反弹至此抛压显著；前低 ${price(support)} 为强支撑，MA5/MA10 为短期依托。`}
        </div>
      </div>

      <p className="mt-2 text-label text-sf-ink-3">
        乖离与价格位置按「实时现价 vs 日线均线」计算（v1 用日线收盘价，盘后一致）；缺失字段如实「—」，不补 0。
      </p>
    </section>
  )
}
