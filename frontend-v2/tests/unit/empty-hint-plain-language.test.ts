// @vitest-environment node
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

/**
 * T-1316 守卫：空态提示必须说人话。
 *
 * 缺陷证据（2026-12-14 全仓扫描）：用户可见的 emptyHint 里写着实现细节——
 *   「rows 为空数组，未做填充」「breadth-timeseries 为空数组，未做填充」
 *   「regime available=false 或 latest 缺失，未编造状态」
 *   「data/alert_rules.json 当前缺失」「webapps 下的 meta.json 未找到」
 * 普通用户看不懂字段名与文件名，只会以为页面坏了。诚实语义（未填充/未编造）要保留，
 * 但字段名、文件名、布尔表达式一律不许直出。
 *
 * 只扫 emptyHint 的值，不扫注释与 API 层文案——`available=false` 在 schema 注释里是
 * 给开发看的契约说明，不该被这条规矩误伤。
 */

const SRC = join(process.cwd(), 'src')

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    if (statSync(p).isDirectory()) walk(p, out)
    else if (name.endsWith('.tsx') && !name.endsWith('.test.tsx')) out.push(p)
  }
  return out
}

/** 从 `emptyHint=` 之后取出属性值原文（支持双引号字面量、单引号、以及 {} 表达式）。 */
function extractValue(text: string, from: number): string {  let i = from
  while (i < text.length && /\s/.test(text[i])) i += 1
  const at = text[i]
  if (at === '"' || at === "'") {
    let j = i + 1
    while (j < text.length && text[j] !== at) {
      if (text[j] === '\\') j += 1
      j += 1
    }
    return text.slice(i, j + 1)
  }
  if (at === '{') {
    let depth = 0
    let j = i
    for (; j < text.length; j += 1) {
      if (text[j] === '{') depth += 1
      else if (text[j] === '}') {
        depth -= 1
        if (depth === 0) {
          j += 1
          break
        }
      }
    }
    return text.slice(i, j)
  }
  return ''
}

/** 空态文案的两个入口：QueryState 的 emptyHint、EmptyStateModern 的 description。 */
const MARKERS = ['emptyHint=', 'description='] as const

function hintsOf(file: string): string[] {
  const text = readFileSync(file, 'utf8')
  const out: string[] = []
  for (const marker of MARKERS) {
    let idx = text.indexOf(marker)
    while (idx !== -1) {
      out.push(extractValue(text, idx + marker.length))
      idx = text.indexOf(marker, idx + marker.length)
    }
  }
  return out
}

/**
 * 用户实际能看到的文本。
 * - 字符串字面量：原样；
 * - {} 表达式：只取其中的字符串字面量（`d?.available === false ? d.reason : undefined`
 *   这类条件判断本身不展示给用户，真正展示的是后端 reason，不该被误判）。
 */
function userVisibleTexts(value: string): string[] {
  const v = value.trim()
  if (v.startsWith('"') || v.startsWith("'")) return [v]
  const out: string[] = []
  const re = /(['"])((?:\\.|(?!\1).)*)\1/g
  let m: RegExpExecArray | null
  while ((m = re.exec(v)) !== null) out.push(m[2])
  return out
}

const BANNED: ReadonlyArray<readonly [string, RegExp]> = [
  ['「为空数组」这类实现细节', /为空数组/],
  ['布尔表达式直出（available=false）', /available\s*===?\s*false|available=false/],
  ['文件名/目录直出（.json / data/ / webapps/）', /\.json|\.csv|data\/|webapps\//],
]

const files = walk(SRC)

describe('空态文案必须是用户能看懂的话', () => {
  it('扫描面足够大（防止守卫空跑成假绿）', () => {
    const withHints = files.filter((f) => hintsOf(f).length > 0)
    expect(withHints.length).toBeGreaterThanOrEqual(20)
  })

  for (const [label, re] of BANNED) {
    it(`emptyHint 不允许出现 ${label}`, () => {
      const bad: string[] = []
      for (const f of files) {
        for (const h of hintsOf(f)) {
          for (const t of userVisibleTexts(h)) {
            if (re.test(t)) bad.push(`${f.replace(SRC, 'src')}: ${t.replace(/\s+/g, ' ').slice(0, 90)}`)
          }
        }
      }
      expect(bad, `以下空态提示含技术黑话：\n${bad.join('\n')}`).toEqual([])
    })
  }
})
