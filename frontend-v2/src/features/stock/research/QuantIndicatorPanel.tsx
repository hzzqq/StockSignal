import { useMemo } from 'react'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { parseKlineRows } from '../charts/klineMath'
import { computeQuantIndicators } from '../charts/quantIndicators'

/**
 * 11 股票选取 · 原始量化指标明细（RSI / MACD / KDJ / BOLL）。
 *
 * 数据源：当前 /stock/research 已加载的 K 线 rows（与 K 线图同一份数据）。
 * 口径对齐 v1 modules/stock_research.py::_calc_quant_indicators；
 * 缺失/样本不足一律显「—」，绝不补 0、绝不跨缺口臆造。
 */

const PERIOD_LABEL: Record<string, string> = {
  daily: '日 K',
  weekly: '周 K',
  monthly: '月 K',
  yearly: '年 K',
}

function fmt(v: number | null, digits: number): string {
  return v === null || !Number.isFinite(v) ? '—' : v.toFixed(digits)
}

function signed(v: number, digits: number): string {
  const s = v.toFixed(digits)
  return v > 0 ? `+${s}` : s
}

function rsiTag(v: number): string {
  if (v >= 70) return '超买'
  if (v <= 30) return '超卖'
  return '中性'
}

/** 上游 KdjSnapshot 的 J 值判定，与 v1 一致：J>100 超买、J<0 超卖。 */
function kdjTag(j: number): string {
  if (j >= 100) return '超买'
  if (j <= 0) return '超卖'
  return '中性'
}

function bollTag(pct: number): string {
  if (pct >= 80) return '近上轨'
  if (pct <= 20) return '近下轨'
  return '轨道中部'
}

export function QuantIndicatorPanel({
  rows,
  period,
}: {
  rows: Record<string, unknown>[]
  period: string
}) {
  const qi = useMemo(() => computeQuantIndicators(parseKlineRows(rows)), [rows])
  const periodLabel = PERIOD_LABEL[period] ?? period

  const rsi = qi.rsi
  const macd = qi.macd
  const kdj = qi.kdj
  const boll = qi.boll

  return (
    <Card
      title="量化指标（RSI / MACD / KDJ / BOLL）"
      right={<span className="text-label text-sf-ink-3">{`基于当前 ${periodLabel}`}</span>}
    >
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat
          label="RSI(14)"
          value={fmt(rsi, 1)}
          sub={rsi === null ? '样本不足' : rsiTag(rsi)}
        />
        <Stat
          label="MACD 柱"
          value={macd === null ? '—' : signed(macd.hist, 3)}
          sub={
            macd === null
              ? '样本不足'
              : `DIF ${signed(macd.dif, 3)} / DEA ${signed(macd.dea, 3)} · ${macd.hist >= 0 ? '金叉/多头' : '死叉/空头'}`
          }
        />
        <Stat
          label="KDJ"
          value={kdj === null ? '—' : `K ${kdj.k.toFixed(0)} D ${kdj.d.toFixed(0)}`}
          sub={kdj === null ? '样本不足' : `J ${kdj.j.toFixed(0)} · ${kdjTag(kdj.j)}`}
        />
        <Stat
          label="BOLL 位置"
          value={boll === null ? '—' : `${boll.pct.toFixed(0)}%`}
          sub={boll === null ? '样本不足' : `${bollTag(boll.pct)} · 中轨 ${boll.mid.toFixed(2)}`}
        />
      </div>
      <p className="mt-3 text-label text-sf-ink-3">
        {`口径：RSI(14) 简单均值 / MACD(12,26,9) EMA / KDJ(9,3,3) / BOLL(20,2)；按当前 K 线区间日期升序计算，样本不足或价格缺失显示「—」，不补 0。当前 ${qi.sampleCount} 根。`}
      </p>
    </Card>
  )
}
