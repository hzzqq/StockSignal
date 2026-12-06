// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { KlineBar } from '../charts/klineMath'
import { computeQuantIndicators } from '../charts/quantIndicators'
import { QuantIndicatorPanel } from './QuantIndicatorPanel'

function mkBar(date: string, close: number, spread = 1): KlineBar {
  return {
    date,
    open: close,
    high: close + spread,
    low: close - spread,
    close,
    volume: 1000,
  }
}

/** 连续 30 根，封闭区间 2026-01-01 ~ 2026-01-30，便于日期升序断言。 */
function series(values: number[], spread = 1): KlineBar[] {
  return values.map((v, i) => mkBar(`2026-01-${String(i + 1).padStart(2, '0')}`, v, spread))
}

function rising(n = 30): KlineBar[] {
  return series(Array.from({ length: n }, (_, i) => i + 1))
}

function toRows(bars: KlineBar[]): Record<string, unknown>[] {
  return bars.map((b) => ({ ...b }))
}

describe('computeQuantIndicators · 原始指标纯函数', () => {
  it('持续上涨 → RSI 100，MACD/KDJ/BOLL 均可用', () => {
    const qi = computeQuantIndicators(rising())
    expect(qi.rsi).toBe(100)
    expect(qi.macd).not.toBeNull()
    expect(qi.macd!.hist).toBeGreaterThan(0)
    expect(qi.kdj).not.toBeNull()
    expect(qi.boll).not.toBeNull()
    expect(qi.boll!.pct).toBeGreaterThan(0)
    expect(qi.boll!.pct).toBeLessThan(100)
  })

  it('持续下跌 → RSI 0，MACD 柱为负', () => {
    const qi = computeQuantIndicators(series(Array.from({ length: 30 }, (_, i) => 30 - i)))
    expect(qi.rsi).toBe(0)
    expect(qi.macd).not.toBeNull()
    expect(qi.macd!.hist).toBeLessThan(0)
  })

  it('横盘 → RSI 50、MACD 0、BOLL 位置 0%', () => {
    const qi = computeQuantIndicators(series(new Array(30).fill(10), 0))
    expect(qi.rsi).toBe(50)
    expect(qi.macd!.hist).toBeCloseTo(0, 10)
    expect(qi.boll!.pct).toBe(0)
  })

  it('样本不足时按指标分别返回 null，不编造', () => {
    const qi = computeQuantIndicators(rising(10))
    expect(qi.rsi).toBeNull() // 需 15 根
    expect(qi.macd).toBeNull() // 需 26 根
    expect(qi.boll).toBeNull() // 需 20 根
    expect(qi.kdj).not.toBeNull() // 10 根 ≥ 9
    expect(qi.sampleCount).toBe(10)
  })

  it('窗口内价格缺失 → 相关指标返回 null，不跨缺口计算', () => {
    const bars = rising()
    bars[bars.length - 1] = { ...bars[bars.length - 1], close: null }
    const qi = computeQuantIndicators(bars)
    expect(qi.rsi).toBeNull()
    expect(qi.macd).toBeNull()
    expect(qi.kdj).toBeNull()
    expect(qi.boll).toBeNull()
  })

  it('历史单点缺口在窗口外 → 不影响尾部指标，也不整块置空', () => {
    const bars = rising()
    bars[3] = { ...bars[3], close: null } // 距末尾第 26 根，落在尾部连续段之外
    const qi = computeQuantIndicators(bars)
    expect(qi.macd).not.toBeNull() // 尾部连续 26 根正好够 MACD
    expect(qi.kdj).not.toBeNull()
    expect(qi.rsi).not.toBeNull()
    expect(qi.boll).not.toBeNull()
    expect(qi.sampleCount).toBe(30)
  })

  it('缺口落在所需窗口内 → 该指标为 null，不跨缺口', () => {
    const bars = rising()
    bars[10] = { ...bars[10], close: null } // 距末尾第 19 根
    const qi = computeQuantIndicators(bars)
    expect(qi.macd).toBeNull() // 尾部有效段 19 < 26
    expect(qi.kdj).not.toBeNull() // 尾部有效段 19 ≥ 9
  })

  it('入参倒序也按 date 升序计算，结果与升序一致', () => {
    const asc = rising()
    const desc = [...asc].reverse()
    expect(computeQuantIndicators(desc)).toEqual(computeQuantIndicators(asc))
  })
})

describe('QuantIndicatorPanel · 页面渲染', () => {
  it('完整样本渲染四项指标，不含「样本不足」', () => {
    render(<QuantIndicatorPanel rows={toRows(rising())} period="daily" />)
    expect(screen.getByText('量化指标（RSI / MACD / KDJ / BOLL）')).toBeTruthy()
    expect(screen.getByText('RSI(14)')).toBeTruthy()
    expect(screen.getByText('100.0')).toBeTruthy()
    expect(screen.getByText('MACD 柱')).toBeTruthy()
    expect(screen.getByText('KDJ')).toBeTruthy()
    expect(screen.getByText('BOLL 位置')).toBeTruthy()
    expect(screen.queryByText('样本不足')).toBeNull()
  })

  it('样本不足 → 四项均显「—」并注明样本不足，不补 0', () => {
    render(<QuantIndicatorPanel rows={toRows(rising(3))} period="daily" />)
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(4)
    expect(screen.getAllByText('样本不足').length).toBeGreaterThanOrEqual(4)
    expect(screen.queryByText('0.0')).toBeNull()
  })

  it('K 线价格缺失 → 如实「—」，不拿 0 冒充', () => {
    const bars = rising()
    bars[bars.length - 1] = { ...bars[bars.length - 1], close: null }
    render(<QuantIndicatorPanel rows={toRows(bars)} period="weekly" />)
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(4)
    expect(screen.getByText('基于当前 周 K')).toBeTruthy()
  })
})
