import type { CompositeResult } from '../scoreTask'

/**
 * 20/24 深度分析 · 板块分析（2026-12-05 补）。
 *
 * 数据源：analysis 异步任务 result 的 `sector_analysis`（`modules.analysis_engine._sector_analysis`）：
 * name/full_name/change_pct/label/rank/total、peer_rank/peer_total/peer_avg_change/
 * peer_median_change/is_leader、top_peers/better_peers[{code,name,change_pct,market_cap}]。
 *
 * 个股研究页是报告体「绿涨红跌」：涨用 --color-doc-up（绿）、跌用 --color-doc-down（红）。
 * 诚实红线：涨跌幅/排名/同板块数据缺失时显「—/暂无」，不补 0、不编造成分股。
 */

type Peer = {
  code?: string | null
  name?: string | null
  change_pct?: number | null
  market_cap?: number | null
}

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

function chgColor(v: number | null): string {
  if (v === null) return 'var(--color-sf-ink-3)'
  if (v > 0) return 'var(--color-doc-up)'
  if (v < 0) return 'var(--color-doc-down)'
  return 'var(--color-sf-ink-3)'
}

function fmtChg(v: number | null): string {
  return v === null ? '—' : `${v > 0 ? '+' : ''}${v.toFixed(2)}%`
}

function fmtCap(v: number | null): string {
  if (v === null) return '—'
  if (v >= 100_000_000) return `${(v / 100_000_000).toFixed(1)}亿`
  if (v >= 10_000) return `${(v / 10_000).toFixed(1)}万`
  return v.toFixed(0)
}

function fmtCode(code: string | null | undefined): string {
  const s = String(code ?? '')
  return /^\d+$/.test(s) ? s.padStart(6, '0') : s || '—'
}

/** 板块行情结论（v1 同口径阈值：≥2% 强势 / ≥1% 偏强 / ≥-1% 横盘 / ≥-2% 偏弱 / 其余弱势）。 */
export function marketVerdict(name: string, change: number | null, rank: number | null, total: number | null): string {
  if (change === null) {
    return `主板块「${name}」暂无实时涨跌数据，无法判断板块是否有行情。建议结合大盘与五维雷达综合判断。`
  }
  let strength = '弱势下跌'
  let boom = '板块行情较差'
  if (change >= 2) {
    strength = '强势上涨'
    boom = '板块行情明确'
  } else if (change >= 1) {
    strength = '偏强运行'
    boom = '板块有温和行情'
  } else if (change >= -1) {
    strength = '横盘震荡'
    boom = '板块暂无单边行情'
  } else if (change >= -2) {
    strength = '偏弱调整'
    boom = '板块处于调整'
  }
  let rankDesc = '暂无全市场排名'
  if (rank !== null && total !== null && total > 0) {
    const pct = (rank / total) * 100
    if (pct <= 10) rankDesc = '板块热度处于全市场前 10%（头部）'
    else if (pct <= 30) rankDesc = '板块热度处于全市场前 30%（中上）'
    else if (pct <= 70) rankDesc = '板块热度处于全市场中游'
    else rankDesc = '板块热度处于全市场后 30%（落后）'
  }
  return `${boom}：${name} ${strength}（${fmtChg(change)}），${rankDesc}。`
}

/** 个股在板块内的定位描述（v1 同口径）。 */
export function peerPositionText(
  displayName: string,
  sectorName: string,
  peerRank: number | null,
  peerTotal: number | null,
  peerAvg: number | null,
  peerMedian: number | null,
  isLeader: boolean,
  changePct: number | null,
): string {
  let text: string
  if (peerRank !== null && peerTotal !== null && peerTotal > 0) {
    const pct = (peerRank / peerTotal) * 100
    let desc = '板块后排'
    if (pct <= 10) desc = '板块龙头/前排'
    else if (pct <= 30) desc = '板块中上游'
    else if (pct <= 70) desc = '板块中游'
    text = `${displayName} 在 ${sectorName} 板块 ${peerTotal} 只个股中排名第 ${peerRank}，处于${desc}。`
    if (isLeader) {
      text = `${displayName} 是 ${sectorName} 板块涨幅龙头，板块内共 ${peerTotal} 只个股。`
    }
  } else {
    text = `暂无 ${displayName} 在 ${sectorName} 板块内的排名数据。`
  }
  if (peerAvg !== null) {
    const base = changePct === null ? null : changePct
    if (base !== null) {
      const rel = base - peerAvg
      const relDesc =
        rel >= 2 ? '明显强于板块' : rel > 0 ? '强于板块' : rel > -2 ? '弱于板块' : '明显弱于板块'
      text += ` 相对板块平均涨跌幅（${fmtChg(peerAvg)}）${relDesc} ${rel >= 0 ? '+' : ''}${rel.toFixed(2)}%。`
    } else {
      text += ` 板块平均涨跌幅 ${fmtChg(peerAvg)}（个股涨跌幅未返回，无法计算相对强弱）。`
    }
  }
  if (peerMedian !== null) {
    text += ` 板块中位数涨跌幅 ${fmtChg(peerMedian)}。`
  }
  return text
}

function PeerTable({
  title,
  peers,
  showRank,
}: {
  title: string
  peers: Peer[]
  showRank?: boolean
}) {
  if (peers.length === 0) return null
  return (
    <div className="mt-3">
      <div className="mb-1 text-label font-semibold text-sf-ink-2">{title}</div>
      <div className="overflow-x-auto">
        <table className="w-full text-body border-collapse">
          <caption className="sr-only">{`${title}：代码 / 名称 / 涨跌幅 / 总市值`}</caption>
          <thead>
            <tr className="text-label text-sf-ink-3 border-b border-sf-line">
              {showRank && <th scope="col" className="text-center py-2 pr-2 font-normal">排名</th>}
              <th scope="col" className="text-left py-2 pr-3 font-normal">代码</th>
              <th scope="col" className="text-left py-2 pr-3 font-normal">名称</th>
              <th scope="col" className="text-left py-2 pr-3 font-normal">涨跌幅</th>
              <th scope="col" className="text-right py-2 pr-3 font-normal">总市值</th>
            </tr>
          </thead>
          <tbody className="text-sf-ink-2">
            {peers.slice(0, 5).map((p, i) => {
              const chg = num(p.change_pct)
              return (
                <tr key={`${p.code ?? i}-${i}`} className="border-b border-sf-line last:border-0">
                  {showRank && <td className="py-1.5 pr-2 text-center text-sf-ink-3">{i + 1}</td>}
                  <td className="py-1.5 pr-3 tabular-nums">{fmtCode(p.code)}</td>
                  <td className="py-1.5 pr-3">{p.name ?? '—'}</td>
                  <td className="py-1.5 pr-3 tabular-nums" style={{ color: chgColor(chg) }}>{fmtChg(chg)}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{fmtCap(num(p.market_cap))}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export function SectorAnalysis({ result }: { result: CompositeResult }) {
  const sa = result.sector_analysis
  if (!sa) {
    return (
      <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
        <h3 className="text-body font-semibold text-sf-ink mb-2">📊 板块分析</h3>
        <p role="status" className="text-body text-sf-ink-2">
          板块数据未返回（可能行业未识别或板块行情不可用），未编造板块与成分股。
        </p>
      </section>
    )
  }

  const name = sa.name ?? sa.full_name ?? '—'
  const fullName = sa.full_name ?? name
  const change = num(sa.change_pct)
  const rank = num(sa.rank)
  const total = num(sa.total)
  const label = sa.label ?? '—'
  const changeTxt = fmtChg(change)
  const rankTxt = rank !== null && total !== null ? `全市场第 ${rank}/${total} 强` : '—'
  const peerRank = num(sa.peer_rank)
  const peerTotal = num(sa.peer_total)
  const peerAvg = num(sa.peer_avg_change)
  const peerMedian = num(sa.peer_median_change)
  const isLeader = sa.is_leader === true
  const displayName = result.display_name ?? '该股'
  const changePct = num(result.change_pct)
  const sectorScore = num(result.sector_score)
  const topPeers = sa.top_peers ?? []
  const betterPeers = sa.better_peers ?? []

  return (
    <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
      <h3 className="text-body font-semibold text-sf-ink mb-2">📊 板块分析</h3>

      <div className="flex flex-wrap items-center gap-2">
        <span className="text-body font-semibold text-sf-ink">{name}</span>
        <span className="rounded-full border border-sf-line px-2 py-0.5 text-label text-sf-ink-3">
          {`板块强度 ${sectorScore === null ? '—' : sectorScore.toFixed(0)}`}
        </span>
        <span className="text-label font-semibold tabular-nums" style={{ color: chgColor(change) }}>
          {`${changeTxt} ${label}`}
        </span>
        <span className="rounded-full border border-sf-line px-2 py-0.5 text-label text-sf-ink-3">
          {rankTxt}
        </span>
      </div>

      <div className="mt-2 text-body text-sf-ink-2">
        <div>
          <b className="text-sf-ink">板块行情：</b>
          {marketVerdict(name, change, rank, total)}
        </div>
        <div className="mt-1">{`该主线属于「${fullName}」，实时涨跌幅 ${changeTxt}，${rankTxt}。`}</div>
        <div className="mt-1">
          <b className="text-sf-ink">个股定位：</b>
          {peerPositionText(displayName, name, peerRank, peerTotal, peerAvg, peerMedian, isLeader, changePct)}
        </div>
      </div>

      <PeerTable title="板块领涨 TOP5" peers={topPeers} />
      {betterPeers.length > 0 ? (
        <PeerTable title={`比 ${displayName} 更强的同板块个股`} peers={betterPeers} showRank />
      ) : peerRank === 1 ? (
        <p className="mt-2 text-label text-sf-ink-2">
          {`${displayName} 当前为该板块涨幅第一，暂无同板块个股比它更强。`}
        </p>
      ) : null}

      {topPeers.length === 0 && betterPeers.length === 0 && (
        <p role="status" className="mt-2 text-label text-sf-ink-3">
          暂无同板块对比数据（成分股行情未返回）。
        </p>
      )}

      <p className="mt-2 text-label text-sf-ink-3">
        板块与成分股数据来自实时行情快照，缺失字段显「—」；涨跌配色按本页报告体「绿涨红跌」。
      </p>
    </section>
  )
}
