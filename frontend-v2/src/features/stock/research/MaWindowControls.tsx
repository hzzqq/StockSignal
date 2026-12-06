import { useState } from 'react'
import { DEFAULT_MA_PERIODS } from '../charts/KLineChart'

/**
 * K 线均线选择：预设周期 + 自定义周期（对齐 v1 `pages/11_股票选取.py`）。
 *
 * v1 口径：预设 [5,10,20,30,60,90,120,200,250]，默认 [5,20,60]；自定义逗号分隔正整数，
 * 与预设合并去重；无效 token 忽略并提示。v2 默认沿用图表原有的 [5,10,20]，避免视觉突变。
 */

export const MA_PRESETS: readonly number[] = [5, 10, 20, 30, 60, 90, 120, 200, 250]

/** 解析自定义均线文本：仅接受正整数；返回有效周期与无效 token（不抛错）。 */
export function parseCustomMa(raw: string): { periods: number[]; invalid: string[] } {
  const periods: number[] = []
  const invalid: string[] = []
  for (const token of raw.split(/[,，]/)) {
    const s = token.trim()
    if (s === '') continue
    if (!/^\d+$/.test(s) || Number(s) <= 0) {
      invalid.push(s)
      continue
    }
    periods.push(Number(s))
  }
  return { periods, invalid }
}

function sortedUnique(xs: number[]): number[] {
  return [...new Set(xs.filter((n) => Number.isInteger(n) && n > 0))].sort((a, b) => a - b)
}

const BTN_ACTIVE =
  'rounded-tile border border-sf-accent bg-sf-surface-2 px-2 py-0.5 text-label text-sf-ink'
const BTN_IDLE =
  'rounded-tile border border-sf-line bg-sf-surface px-2 py-0.5 text-label text-sf-ink-3 hover:text-sf-accent'

export function MaWindowControls({
  value,
  onChange,
}: {
  value: number[]
  onChange: (next: number[]) => void
}) {
  const [raw, setRaw] = useState('')
  const [invalid, setInvalid] = useState<string[]>([])
  const selected = new Set(value)
  const customOnly = value.filter((p) => !MA_PRESETS.includes(p))

  const toggle = (p: number) => {
    onChange(selected.has(p) ? value.filter((x) => x !== p) : sortedUnique([...value, p]))
  }

  const addCustom = () => {
    const parsed = parseCustomMa(raw)
    setInvalid(parsed.invalid)
    if (parsed.periods.length > 0) {
      onChange(sortedUnique([...value, ...parsed.periods]))
    }
    setRaw('')
  }

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="ma-controls">
      <span className="text-label text-sf-ink-3">均线</span>
      {MA_PRESETS.map((p) => (
        <button
          key={p}
          type="button"
          aria-label={`MA${p}`}
          aria-pressed={selected.has(p)}
          onClick={() => toggle(p)}
          className={selected.has(p) ? BTN_ACTIVE : BTN_IDLE}
        >
          {p}
        </button>
      ))}
      {customOnly.map((p) => (
        <button
          key={`custom-${p}`}
          type="button"
          aria-label={`MA${p}`}
          title="点击移除该自定义均线"
          onClick={() => onChange(value.filter((x) => x !== p))}
          className={BTN_ACTIVE}
        >
          {`${p} ×`}
        </button>
      ))}
      <input
        aria-label="自定义均线"
        value={raw}
        onChange={(e) => {
          setRaw(e.target.value)
          setInvalid([])
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            addCustom()
          }
        }}
        placeholder="自定义，如 30,90"
        className="w-32 rounded-tile border border-sf-line bg-sf-surface px-2 py-0.5 text-label text-sf-ink"
      />
      <button
        type="button"
        onClick={addCustom}
        className="rounded-tile border border-sf-line px-2 py-0.5 text-label text-sf-ink-2 hover:border-sf-accent"
      >
        添加
      </button>
      {invalid.length > 0 && (
        <span role="status" className="text-label text-sf-warn">
          {`已忽略无效均线周期：${invalid.join('、')}（仅接受正整数）`}
        </span>
      )}
    </div>
  )
}

/** 默认均线（供调用方初始化 state）。 */
export const DEFAULT_MA: readonly number[] = DEFAULT_MA_PERIODS
