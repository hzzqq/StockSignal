import { useState } from 'react'
import type { BreadthHistoryPoint } from '@/api/schemas/read'
import type { EChartsOption } from 'echarts'
import { EChart } from '@/shared/charts/EChart'
import { CHART } from '@/shared/charts/palette'
import { num } from './shared'

/**
 * 长周期广度历史的日期区间过滤（纯函数，供单测直接断言）。
 * ISO 日期字符串（YYYY-MM-DD）字典序即时间序，直接字符串比较，不经 new Date 兜底。
 * 合法区间 = 起止都非空 且 起 ≤ 止；非法区间由调用方禁用按钮，函数不裁剪数据。
 */
export function histRangeValid(start: string, end: string): boolean {
  return start !== '' && end !== '' && start <= end
}

/** 按 [start, end] 闭区间过滤（含两端）；仅按真实日期裁剪，缺失数据不补 0。 */
export function filterBreadthHistoryByRange(
  series: BreadthHistoryPoint[],
  start: string,
  end: string,
): BreadthHistoryPoint[] {
  return series.filter((p) => p.date >= start && p.date <= end)
}

/** 图下口径说明按视图模式如实书写：区间筛选 / 全历史 / 默认近 250 日。 */
export function histCaption(view: 'recent' | 'full' | 'range', total: number, shown: number, start: string, end: string): string {
  if (view === 'range') return `区间筛选 ${start} ~ ${end}（命中 ${shown} 个交易日）`
  if (view === 'full') return `全历史（共 ${total} 个交易日）`
  return `展示最近 250 个（共 ${total} 个交易日）`
}

export function BreadthHistoryTrend({ series }: { series: BreadthHistoryPoint[] }) {
  // 真实文件跨 2007→2026（数千交易日）。默认展示最近 250 个保证可读；
  // 日期区间选择后按真实日期过滤（缺失数据不补 0），「全历史」按钮放开全部。
  const [rangeStart, setRangeStart] = useState('')
  const [rangeEnd, setRangeEnd] = useState('')
  const [view, setView] = useState<'recent' | 'full' | 'range'>('recent')
  const rangeOk = histRangeValid(rangeStart, rangeEnd)

  const shown =
    view === 'range' && rangeOk
      ? filterBreadthHistoryByRange(series, rangeStart, rangeEnd)
      : view === 'full'
        ? series
        : series.slice(-250)
  const dates = shown.map((p) => p.date)
  const up = shown.map((p) => num(p.up_count))
  const down = shown.map((p) => num(p.down_count))
  const red = shown.map((p) => num(p.red_ratio))

  const option: EChartsOption = {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: {
      data: ['上涨家数', '下跌家数', '红盘比%'],
      textStyle: { color: CHART.ink2 },
      top: 0,
    },
    grid: { left: 48, right: 48, top: 28, bottom: 52 },
    dataZoom: [{ type: 'inside' }, { type: 'slider', bottom: 6, height: 18 }],
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { color: CHART.ink2, hideOverlap: true },
      axisLine: { lineStyle: { color: CHART.line } },
    },
    yAxis: [
      {
        type: 'value',
        name: '家数',
        axisLabel: { color: CHART.ink2 },
        splitLine: { lineStyle: { color: CHART.line } },
      },
      {
        type: 'value',
        name: '红盘比%',
        max: 100,
        position: 'right',
        axisLabel: { color: CHART.ink2 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '上涨家数',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: up,
        itemStyle: { color: CHART.up },
        lineStyle: { color: CHART.up, width: 1.2 },
      },
      {
        name: '下跌家数',
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: down,
        itemStyle: { color: CHART.down },
        lineStyle: { color: CHART.down, width: 1.2 },
      },
      {
        name: '红盘比%',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        showSymbol: false,
        data: red,
        itemStyle: { color: CHART.ink2 },
        lineStyle: { color: CHART.ink2, width: 1, type: 'dashed' },
      },
    ],
  }

  return (
    <div>
      <div className="flex flex-wrap items-end gap-3 mb-2 text-label text-sf-ink-3">
        <label>
          起
          <input
            type="date"
            aria-label="历史区间起始日期"
            value={rangeStart}
            onChange={(e) => setRangeStart(e.target.value)}
            className="ml-1 rounded-tile border border-sf-line bg-sf-surface px-2 py-1 text-sm text-sf-ink"
          />
        </label>
        <label>
          止
          <input
            type="date"
            aria-label="历史区间结束日期"
            value={rangeEnd}
            onChange={(e) => setRangeEnd(e.target.value)}
            className="ml-1 rounded-tile border border-sf-line bg-sf-surface px-2 py-1 text-sm text-sf-ink"
          />
        </label>
        <button
          type="button"
          disabled={!rangeOk}
          onClick={() => setView('range')}
          className="rounded-tile border border-sf-line bg-sf-surface px-3 py-1 text-sm text-sf-ink disabled:opacity-40 disabled:cursor-not-allowed"
        >
          查区间
        </button>
        <button
          type="button"
          onClick={() => setView('full')}
          className="rounded-tile border border-sf-line bg-sf-surface px-3 py-1 text-sm text-sf-ink"
        >
          全历史
        </button>
        <button
          type="button"
          onClick={() => setView('recent')}
          className="rounded-tile border border-sf-line bg-sf-surface px-3 py-1 text-sm text-sf-ink"
        >
          近 250 日
        </button>
      </div>
      <EChart option={option} height={280} ariaLabel="长周期广度历史折线图：逐日涨跌家数与红盘比" />
      <div className="text-xs text-sf-ink-3 mt-1">
        数据来自 data/shepherd_history.json（逐日广度，{histCaption(view, series.length, shown.length, rangeStart, rangeEnd)}）
      </div>
    </div>
  )
}
