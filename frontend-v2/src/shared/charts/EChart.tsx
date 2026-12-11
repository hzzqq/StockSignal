import { useEffect, useMemo, useRef } from 'react'
import type { ECharts, EChartsOption } from 'echarts'
import { remapChartColors, type ChartTheme } from './palette'
import { buildChartTable } from './a11y'

interface EChartProps {
  option: EChartsOption
  height?: number
  className?: string
  /** 无障碍：图表文本替代。canvas 内容读屏不可达，必须给出一句可理解的描述。 */
  ariaLabel?: string
}

/** 从根元素 data-theme 读当前生效主题（由 index.html FOUC 脚本 / applyTheme 写入）。 */
function readChartTheme(): ChartTheme {
  try {
    if (typeof document !== 'undefined' && document.documentElement?.dataset.theme === 'light') {
      return 'light'
    }
  } catch {
    /* SSR / 异常环境回落 dark */
  }
  return 'dark'
}

/**
 * 轻量 ECharts 封装：动态加载 ./echartsSetup（按需注册版 echarts/core），
 * 仅当图表挂载时才拉取图表分包，主包不静态依赖 echarts；vite.config 的
 * manualChunks 再把 echarts(+zrender) 独立成块。
 * 全量 echarts 主包会让分包虚胖到 1.1 MB；新增图表类型须同步
 * echartsSetup.ts 的 use([...]) 清单，否则静默不渲染（守卫见测试）。
 * 纯展示组件：option 变化只调 setOption，不重建实例；卸载时 dispose 释放 canvas。
 *
 * 主题：初始 / 更新 setOption 均经 remapChartColors；订阅 ss-theme-change 自定义事件，
 * 主题切换时仅重映射 option 后 setOption(notMerge)，绝不 dispose / 重建实例（不依赖 React Context）。
 *
 * 无障碍（DESIGN.md §5）：容器 role=img + aria-label，并提供 sr-only 文本替代；
 * 图形不是唯一信息载体，同页 Stat / 脚注给出关键数值。
 */
export function EChart({ option, height = 220, className, ariaLabel }: EChartProps) {
  const elRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<ECharts | null>(null)
  const optionRef = useRef<EChartsOption>(option)
  optionRef.current = option

  useEffect(() => {
    let disposed = false
    let ro: ResizeObserver | undefined
    void (async () => {
      const { init } = await import('./echartsSetup')
      if (disposed || !elRef.current) return
      const chart = init(elRef.current)
      chartRef.current = chart
      chart.setOption(remapChartColors(optionRef.current, readChartTheme()) as EChartsOption)
      ro = new ResizeObserver(() => chart.resize())
      ro.observe(elRef.current)
    })()
    return () => {
      disposed = true
      ro?.disconnect()
      chartRef.current?.dispose()
      chartRef.current = null
    }
  }, [])

  useEffect(() => {
    chartRef.current?.setOption(remapChartColors(option, readChartTheme()) as EChartsOption)
  }, [option])

  // 主题切换：只重映射当前 option 后 setOption，不 dispose / reinit。
  useEffect(() => {
    if (typeof window === 'undefined') return
    const onThemeChange = (e: Event) => {
      const chart = chartRef.current
      if (!chart) return
      const detail = (e as CustomEvent<ChartTheme>).detail
      const next: ChartTheme = detail === 'light' || detail === 'dark' ? detail : readChartTheme()
      chart.setOption(remapChartColors(optionRef.current, next) as EChartsOption, { notMerge: true })
    }
    window.addEventListener('ss-theme-change', onThemeChange)
    return () => window.removeEventListener('ss-theme-change', onThemeChange)
  }, [])

  const label = ariaLabel ?? '数据图表'
  // 逐点数据替代：类目轴 + line/bar/scatter 时把真实数据还原成 sr-only 数据表；
  // 结构不匹配（饼图/树图/热力图等）返回 null，退回原来的一句文字替代。
  const table = useMemo(() => buildChartTable(option), [option])
  return (
    <div className={className}>
      <div
        ref={elRef}
        role="img"
        aria-label={label}
        style={{ height, width: '100%' }}
      />
      {table ? (
        <div className="sr-only">
          <table>
            <caption>
              {`${label} · 数据表（共 ${table.totalPoints} 点${table.truncated ? `，仅列最近 ${table.rows.length} 点` : ''}）`}
            </caption>
            <thead>
              <tr>
                {table.head.map((h, i) => (
                  <th key={`h-${i}`} scope="col">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, ri) => (
                <tr key={`r-${ri}`}>
                  {row.map((cell, ci) =>
                    ci === 0 ? (
                      <th key={`c-${ci}`} scope="row">{cell}</th>
                    ) : (
                      <td key={`c-${ci}`}>{cell}</td>
                    ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <span className="sr-only">{label}（图形内容，关键数值见同页指标卡与脚注）</span>
      )}
    </div>
  )
}
