import type { CompositeResult } from '../scoreTask'

/**
 * 20/24 深度分析 · 作战计划（2026-12-05 补）。
 *
 * 口径对齐 v1 `modules/stock_analysis_helpers.py`：
 *  - `_battle_plan_scale`：支撑/入场/现价/目标/止损价格刻度条；
 *  - `_build_plan_rows`：按 verdict 生成 A/B 两方案（看空/看多/持有）；
 *  - `_build_risk_iron_rules`：按现价、止损、均线形态生成风险铁律。
 *
 * 配色：个股研究页是报告体「绿涨红跌」（v1 同口径），DOM 用 --color-doc-up/doc-down；
 * 这是价格域语义，不沿用交易屏红涨绿跌。
 *
 * 诚实红线：关键价位任一缺失（null/0/非有限数）→ 不生成刻度条与方案表，显式列出
 * 缺失字段；绝不像 v1 那样用 0 或 current*1.1 兜底伪造价位。ATR/均线形态缺失时
 * 对应风控条目改写或省略，不补值。
 */

export interface PlanRow {
  name: string
  trigger: string
  entry: string
  stop: string
  target: string
}

export interface RiskRule {
  title: string
  desc: string
  level: 'core' | 'warn' | 'info'
}

const PLAN_PRICE_FIELDS = [
  { key: 'current_price', label: '现价' },
  { key: 'support', label: '支撑价' },
  { key: 'resistance', label: '压力价' },
  { key: 'entry_price', label: '入场价' },
  { key: 'target_price', label: '目标价' },
  { key: 'stop_price', label: '止损价' },
] as const

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) && v > 0 ? v : null
}

function p(v: number): string {
  return v.toFixed(2)
}

/** 关键价位缺失清单：缺失字段中文名（用于诚实提示，不补 0）。 */
export function missingPlanFields(r: CompositeResult): string[] {
  return PLAN_PRICE_FIELDS.filter((f) => num(r[f.key]) === null).map((f) => f.label)
}

/** v1 `_build_plan_rows` 的等价实现：A/B 两方案。 */
export function buildPlanRows(
  verdict: string | null | undefined,
  current: number,
  support: number,
  resistance: number,
  target: number,
  stop: number,
  entry: number,
): PlanRow[] {
  const v = verdict || '持有'
  if (v === '看空') {
    return [
      {
        name: 'A 反弹空',
        trigger: `反弹至 ${p(entry)}–${p(resistance)} 受阻`,
        entry: `${p(entry)}–${p(resistance)} 分批`,
        stop: `${p(stop)}（破则认错）`,
        target: `${p(support)} → ${p(target)}`,
      },
      {
        name: 'B 破位追空',
        trigger: `${p(support)} 有效跌破（收盘+放量）`,
        entry: '跟空',
        stop: p(current),
        target: `${p(target)} → ${p(support * 0.97)}`,
      },
    ]
  }
  if (v === '看多') {
    return [
      {
        name: 'A 回踩建仓',
        trigger: `回调至 ${p(support)}–${p(entry)} 企稳`,
        entry: `${p(support)}–${p(entry)} 分批`,
        stop: `${p(stop)}（破则认错）`,
        target: `${p(target)} → ${p(resistance)}`,
      },
      {
        name: 'B 突破加仓',
        trigger: `放量突破 ${p(resistance)}`,
        entry: '跟多',
        stop: p(entry),
        target: `${p(resistance)} → ${p(resistance * 1.05)}`,
      },
    ]
  }
  return [
    {
      name: 'A 区间低吸',
      trigger: `回调至 ${p(support)} 附近企稳`,
      entry: `${p(support)}–${p(entry)} 分批`,
      stop: p(stop),
      target: `${p(target)} 附近减仓`,
    },
    {
      name: 'B 观望',
      trigger: `等方向明确：突破 ${p(resistance)} 或跌破 ${p(support)}`,
      entry: '不进场',
      stop: '—',
      target: '等更清晰拐点',
    },
  ]
}

/** v1 `_build_risk_iron_rules` 的等价实现（缺失 ATR/形态时不补值）。 */
export function buildRiskRules(r: CompositeResult): RiskRule[] {
  const current = num(r.current_price)
  const stop = num(r.stop_price)
  const support = num(r.support)
  const resistance = num(r.resistance)
  const entry = num(r.entry_price)
  const atr = num(r.atr14)
  const verdict = r.verdict || '持有'
  const arrangement = r.trend?.arrangement || ''
  const items: RiskRule[] = []

  if (verdict === '看空' && current !== null) {
    items.push({
      title: '绝不裸追下方',
      desc:
        resistance !== null
          ? `当前价 ¥${p(current)} 处偏空区域，无明确反弹信号前不追空；等反弹至 ¥${p(resistance)} 附近再布局。`
          : `当前价 ¥${p(current)} 处偏空区域，无明确反弹信号前不追空（压力位未返回）。`,
      level: 'core',
    })
  } else if (verdict === '看多' && current !== null) {
    items.push({
      title: '绝不追高',
      desc:
        entry !== null
          ? `当前价 ¥${p(current)} 处偏多区域，等回踩 ¥${p(entry)} 附近或缩量回调再建仓。`
          : `当前价 ¥${p(current)} 处偏多区域，等缩量回调再建仓（入场价未返回）。`,
      level: 'core',
    })
  } else if (current !== null) {
    items.push({
      title: '不押注方向',
      desc:
        resistance !== null && support !== null
          ? `当前处于震荡/持有状态，等待价格明确突破 ¥${p(resistance)} 或跌破 ¥${p(support)} 后再加仓。`
          : '当前处于震荡/持有状态，等待价格明确突破关键位后再加仓（支撑/压力未返回）。',
      level: 'core',
    })
  }

  if (stop !== null) {
    items.push({
      title: '止损必设',
      desc:
        atr !== null
          ? `硬止损 ¥${p(stop)}（ATR14≈¥${p(atr)}），破则无条件离场，禁止补仓摊平。`
          : `硬止损 ¥${p(stop)}，破则无条件离场，禁止补仓摊平（ATR14 未返回）。`,
      level: 'warn',
    })
  } else {
    items.push({
      title: '止损必设',
      desc: '止损价未返回，无法给出硬止损位；建仓前必须先自行设定离场线。',
      level: 'warn',
    })
  }

  items.push({
    title: '仓位纪律',
    desc: '单标的 ≤ 总仓位 30%；首仓试探，确认趋势后再加；亏损单不加仓。',
    level: 'warn',
  })

  if (arrangement) {
    items.push({
      title: '盯结构变化',
      desc: `当前均线形态「${arrangement}」，若形态破坏（如多头排列走平/空头排列被突破），立即重新评估。`,
      level: 'info',
    })
  }
  return items
}

/** v1 风控清单四条（止损/止盈用真实价位，缺失显示「—」）。 */
function riskChecklist(r: CompositeResult): string[] {
  const stop = num(r.stop_price)
  const target = num(r.target_price)
  return [
    `止损价：${stop === null ? '—' : `¥${p(stop)}`}（破位无条件离场）`,
    `止盈价：${target === null ? '—' : `¥${p(target)}`}（到达分批兑现）`,
    '失效条件：突发利空 / 放量跌穿支撑 / 宏观转弱（PMI<50）',
    '仓位纪律：单标的 ≤ 总仓位 30%，亏损单不补仓摊平',
  ]
}

const RISK_LEVEL_COLOR: Record<RiskRule['level'], string> = {
  core: 'var(--color-sf-danger)',
  warn: 'var(--color-sf-warn)',
  info: 'var(--color-sf-ink-3)',
}

interface ScaleMarker {
  label: string
  price: number
  color: string
}

/** 价格刻度条：位置按 [support*0.95, resistance*1.05] 线性映射，近似价位去重。 */
function PriceScale({ r }: { r: CompositeResult }) {
  const current = num(r.current_price)
  const support = num(r.support)
  const resistance = num(r.resistance)
  const target = num(r.target_price)
  const stop = num(r.stop_price)
  const entry = num(r.entry_price)
  const verdict = r.verdict || '持有'
  if (current === null || support === null || resistance === null || resistance <= support) {
    return (
      <p role="status" className="text-label text-sf-ink-3">
        支撑/压力价位缺失或异常，不绘制价格刻度条（不补 0）。
      </p>
    )
  }

  const lo = support * 0.95
  const hi = resistance * 1.05
  const span = hi - lo
  const pos = (v: number) => Math.max(3, Math.min(97, ((v - lo) / span) * 100))

  const curColor =
    verdict === '看多'
      ? 'var(--color-doc-up)'
      : verdict === '看空'
        ? 'var(--color-doc-down)'
        : 'var(--color-sf-ink-2)'

  const raw: Array<ScaleMarker | null> = [
    { label: '支撑', price: support, color: 'var(--color-doc-down)' },
    entry === null ? null : { label: '入场', price: entry, color: 'var(--color-sf-warn)' },
    { label: '现价', price: current, color: curColor },
    target === null ? null : { label: '目标', price: target, color: 'var(--color-doc-up)' },
    stop === null ? null : { label: '止损', price: stop, color: 'var(--color-doc-down)' },
  ]
  const seen = new Set<number>()
  const markers: ScaleMarker[] = []
  for (const m of raw) {
    if (m === null || m.price <= 0) continue
    const key = Math.round(pos(m.price))
    if (seen.has(key)) continue
    seen.add(key)
    markers.push(m)
  }

  return (
    <div className="pt-10">
      <div
        className="relative h-2.5 rounded-full"
        style={{
          background:
            'linear-gradient(90deg, var(--color-doc-down), var(--color-sf-warn), var(--color-doc-up))',
        }}
      >
        {markers.map((m) => (
          <div
            key={`${m.label}-${m.price}`}
            className="absolute -top-1 h-4 w-0.5"
            style={{ left: `${pos(m.price)}%`, background: m.color, transform: 'translateX(-50%)' }}
          >
            <span
              className="absolute -top-6 left-1/2 whitespace-nowrap text-[11px] tabular-nums"
              style={{ color: m.color, transform: 'translateX(-50%)' }}
            >
              {`${m.label} ¥${p(m.price)}`}
            </span>
          </div>
        ))}
      </div>
      <div className="mt-2 flex justify-between text-label text-sf-ink-3">
        <span>{`支撑 ¥${p(support)}`}</span>
        <span>{`压力 ¥${p(resistance)}`}</span>
      </div>
    </div>
  )
}

export function BattlePlan({ result }: { result: CompositeResult }) {
  const missing = missingPlanFields(result)
  const rules = buildRiskRules(result)
  const advice =
    typeof result.position_advice === 'string' && result.position_advice.trim()
      ? result.position_advice
      : null

  return (
    <section className="rounded-tile border border-sf-line bg-sf-surface-2 p-3">
      <h4 className="text-body font-semibold text-sf-ink mb-2">⚔️ 作战计划</h4>

      {advice !== null && (
        <p className="mb-3 rounded-tile border-l-2 border-sf-accent bg-sf-surface px-3 py-2 text-body text-sf-ink-2">
          {`仓位建议：${advice}`}
        </p>
      )}

      {missing.length > 0 ? (
        <div role="status" className="text-body text-sf-ink-2">
          {`关键价位缺失（${missing.join('、')}），不生成价格刻度条与 A/B 方案，不补 0。`}
        </div>
      ) : (
        <>
          <PriceScale r={result} />
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-body border-collapse">
              <caption className="sr-only">作战计划 A/B 两方案：触发条件、入场、止损、目标</caption>
              <thead>
                <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                  <th scope="col" className="text-left py-2 pr-3 font-normal">方案</th>
                  <th scope="col" className="text-left py-2 pr-3 font-normal">触发条件</th>
                  <th scope="col" className="text-left py-2 pr-3 font-normal">入场</th>
                  <th scope="col" className="text-left py-2 pr-3 font-normal">止损</th>
                  <th scope="col" className="text-left py-2 pr-3 font-normal">目标</th>
                </tr>
              </thead>
              <tbody className="text-sf-ink-2">
                {buildPlanRows(
                  result.verdict,
                  num(result.current_price)!,
                  num(result.support)!,
                  num(result.resistance)!,
                  num(result.target_price)!,
                  num(result.stop_price)!,
                  num(result.entry_price)!,
                ).map((row, i) => (
                  <tr key={row.name} className="border-b border-sf-line last:border-0">
                    <th scope="row" className="text-left py-1.5 pr-3 font-normal text-sf-ink">
                      <span
                        className="rounded-full border px-2 py-0.5 text-label"
                        style={{
                          color: i === 0 ? 'var(--color-sf-accent)' : 'var(--color-sf-ink-3)',
                          borderColor: i === 0 ? 'var(--color-sf-accent)' : 'var(--color-sf-line)',
                        }}
                      >
                        {row.name}
                      </span>
                    </th>
                    <td className="py-1.5 pr-3">{row.trigger}</td>
                    <td className="py-1.5 pr-3 tabular-nums">{row.entry}</td>
                    <td className="py-1.5 pr-3 tabular-nums">{row.stop}</td>
                    <td className="py-1.5 pr-3">{row.target}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-3">
        <div>
          <div className="text-body font-semibold text-sf-ink mb-1">风控清单</div>
          <ul className="list-disc pl-5 text-label text-sf-ink-2 leading-relaxed">
            {riskChecklist(result).map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </div>
        <div>
          <div className="text-body font-semibold text-sf-ink mb-1">风险铁律</div>
          <ul className="space-y-1">
            {rules.map((it) => (
              <li key={it.title} className="text-label text-sf-ink-2">
                <b style={{ color: RISK_LEVEL_COLOR[it.level] }}>{it.title}</b>
                {`：${it.desc}`}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <p className="mt-3 text-label text-sf-ink-3">
        作战计划由程序基于公开数据与本地规则生成，非 AI 洞见，不构成投资建议；价位缺失时不补 0。
      </p>
    </section>
  )
}
