import type { KlineBar } from './klineMath'

/**
 * 原始量化指标（RSI / MACD / KDJ / BOLL）纯函数实现。
 *
 * 口径对齐 v1 `modules/stock_research.py::_calc_quant_indicators`：
 *  - RSI(14)：简单移动平均法（gain/loss 取 14 日均值，RSI = 100 - 100/(1+RS)）；
 *  - MACD(12,26,9)：EMA 不调整（首值即首个收盘），柱 = (DIF - DEA) × 2；
 *  - KDJ(9,3,3)：RSV 的 9 日窗口，K/D 用 com=2（α=1/3）递推，J = 3K - 2D；
 *  - BOLL(20,2)：20 日均线 ± 2 倍样本标准差（ddof=1），位置 = 收盘在带内的百分比。
 *
 * 诚实红线：
 *  - 所需窗口内任一价格缺失 → 该指标返回 null，绝不跨缺口臆造、绝不补 0；
 *  - 样本不足 → null；
 *  - 入参按 date 升序排序后再计算，不依赖调用方的行序。
 */

export interface MacdSnapshot {
  dif: number
  dea: number
  /** MACD 柱 = 2 × (DIF - DEA)。 */
  hist: number
}

export interface KdjSnapshot {
  k: number
  d: number
  j: number
}

export interface BollSnapshot {
  /** 收盘价在布林带内的相对位置（0~100 的百分比）。 */
  pct: number
  upper: number
  mid: number
  lower: number
}

export interface QuantIndicators {
  rsi: number | null
  macd: MacdSnapshot | null
  kdj: KdjSnapshot | null
  boll: BollSnapshot | null
  /** 参与计算的连续有效收盘样本数（升序）。 */
  sampleCount: number
}

function finite(v: number | null): v is number {
  return v !== null && Number.isFinite(v)
}

function mean(values: number[]): number {
  let sum = 0
  for (const v of values) sum += v
  return sum / values.length
}

/** 样本标准差（ddof=1，与 pandas Series.std() 默认口径一致）。 */
function sampleStd(values: number[], avg: number): number {
  if (values.length < 2) return 0
  let sum = 0
  for (const v of values) sum += (v - avg) ** 2
  return Math.sqrt(sum / (values.length - 1))
}

/** pandas ewm(adjust=False) 等价：首值即种子，之后 y = (1-a)y' + a·x。 */
function ewmAdjustFalse(values: number[], span: number): number[] {
  const alpha = 2 / (span + 1)
  const out: number[] = new Array(values.length)
  let prev = values[0]
  out[0] = prev
  for (let i = 1; i < values.length; i++) {
    prev = (1 - alpha) * prev + alpha * values[i]
    out[i] = prev
  }
  return out
}

function computeRsi(closes: (number | null)[]): number | null {
  const need = 15 // 14 个涨跌差 + 首根
  if (closes.length < need) return null
  const tail = closes.slice(-need)
  if (!tail.every((v) => v !== null && Number.isFinite(v))) return null
  let gain = 0
  let loss = 0
  for (let i = 1; i < tail.length; i++) {
    const delta = (tail[i] as number) - (tail[i - 1] as number)
    if (delta >= 0) gain += delta
    else loss += -delta
  }
  const avgGain = gain / 14
  const avgLoss = loss / 14
  if (avgLoss === 0) return avgGain > 0 ? 100 : 50
  const rs = avgGain / avgLoss
  return 100 - 100 / (1 + rs)
}

function computeMacd(closes: (number | null)[]): MacdSnapshot | null {
  if (closes.length < 26) return null
  if (!closes.every((v) => v !== null && Number.isFinite(v))) return null
  const nums = closes as number[]
  const emaFast = ewmAdjustFalse(nums, 12)
  const emaSlow = ewmAdjustFalse(nums, 26)
  const dif = nums.map((_, i) => emaFast[i] - emaSlow[i])
  const dea = ewmAdjustFalse(dif, 9)
  const i = nums.length - 1
  return {
    dif: dif[i],
    dea: dea[i],
    hist: (dif[i] - dea[i]) * 2,
  }
}

function computeKdj(bars: KlineBar[]): KdjSnapshot | null {
  if (bars.length < 9) return null
  const highs = bars.map((b) => b.high)
  const lows = bars.map((b) => b.low)
  const closes = bars.map((b) => b.close)
  if (![...highs, ...lows, ...closes].every((v) => finite(v))) return null

  const rsv: number[] = []
  for (let i = 8; i < bars.length; i++) {
    let low9 = lows[i] as number
    let high9 = highs[i] as number
    for (let j = i - 8; j <= i; j++) {
      low9 = Math.min(low9, lows[j] as number)
      high9 = Math.max(high9, highs[j] as number)
    }
    const close = closes[i] as number
    const range = high9 - low9
    // 与 v1 一致：区间为 0 时用 1e-9 防除零，分子此时同为 0，RSV = 0。
    rsv.push(range === 0 ? 0 : ((close - low9) / range) * 100)
  }
  const alpha = 1 / 3 // ewm(com=2) → alpha = 1/(1+2)
  let k = rsv[0]
  let d = k
  for (let i = 1; i < rsv.length; i++) {
    k = (1 - alpha) * k + alpha * rsv[i]
    d = (1 - alpha) * d + alpha * k
  }
  return { k, d, j: 3 * k - 2 * d }
}

function computeBoll(closes: (number | null)[]): BollSnapshot | null {
  if (closes.length < 20) return null
  const window = closes.slice(-20)
  if (!window.every((v) => v !== null && Number.isFinite(v))) return null
  const nums = window as number[]
  const mid = mean(nums)
  const std = sampleStd(nums, mid)
  const upper = mid + 2 * std
  const lower = mid - 2 * std
  const range = upper - lower
  const last = nums[nums.length - 1]
  // 与 v1 一致：带宽为 0 时用 1e-9 防除零；分子此时同为 0，位置 = 0%。
  const pct = range === 0 ? 0 : ((last - lower) / range) * 100
  return { pct, upper, mid, lower }
}

export function computeQuantIndicators(bars: KlineBar[]): QuantIndicators {
  const ordered = [...bars]
    .filter((b) => b.date !== '')
    .sort((a, b) => a.date.localeCompare(b.date))
  const closes = ordered.map((b) => b.close)
  return {
    rsi: computeRsi(closes),
    macd: computeMacd(closes),
    kdj: computeKdj(ordered),
    boll: computeBoll(closes),
    sampleCount: ordered.length,
  }
}
