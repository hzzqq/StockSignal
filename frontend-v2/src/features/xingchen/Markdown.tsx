import { useMemo } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Components } from 'react-markdown'

/**
 * Markdown 渲染（react-markdown + remark-gfm）。
 * - 表格 / 列表 / 行内码 / 引用块 走语义令牌，跟随 data-theme。
 * - `[S1]` 引用徽标：预处理为 `#xc-src-1` 锚点，由 a 渲染器识别为带
 *   cursor:help 的 S# 徽标（标题提示「引用来源 S1」），不破坏 markdown 结构。
 *
 * 设计红线：不引入 FinPilot 的 antd 样式，仅复用其「react-markdown + remark-gfm」
 * 选型思路（见 V2-XINGCHEN-AI-DESIGN.md §8.9）。
 */

function preprocess(src: string): string {
  return (src || '').replace(/\[S(\d+)\]/g, '[S$1](#xc-src-$1)')
}

/**
 * 给 Markdown 表格生成可访问名称：取**该表格之前最近的标题**（如「一、市场快照（真实数据）」）。
 * react-markdown 的 table 节点带 position.start.line，按行号精确匹配，不做猜测。
 * 没有任何前置标题时用中性名「报告表格」——宁可笼统，也不编造语义。
 */
function tableCaptions(src: string): Map<number, string> {
  const map = new Map<number, string>()
  const lines = src.split('\n')
  const isDelimiter = (l: string) => /^\s*\|[\s:|-]+\|\s*$/.test(l) && l.includes('-')
  let heading = ''
  for (let i = 0; i < lines.length; i++) {
    const h = /^\s{0,3}#{1,6}\s+(.*)$/.exec(lines[i])
    if (h) {
      heading = h[1].replace(/\s+#+\s*$/, '').trim()
      continue
    }
    if (lines[i].includes('|') && i + 1 < lines.length && isDelimiter(lines[i + 1])) {
      map.set(i + 1, heading ? `${heading} · 表格` : '报告表格')
    }
  }
  return map
}

const baseComponents: Components = {
  a({ href, children }) {
    if (href && href.startsWith('#xc-src-')) {
      const n = href.replace('#xc-src-', '')
      return (
        <span
          className="mx-0.5 inline-flex cursor-help items-center rounded bg-sf-surface-2 px-1 align-middle text-label text-sf-accent"
          title={`引用来源 S${n}`}
          aria-label={`引用来源 S${n}`}
        >
          S{n}
        </span>
      )
    }
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" className="text-sf-accent underline">
        {children}
      </a>
    )
  },
  th({ children }) {
    return (
      <th className="border border-sf-line bg-sf-surface-2 px-2 py-1 text-left font-medium text-sf-ink-2">
        {children}
      </th>
    )
  },
  td({ children }) {
    return <td className="border border-sf-line px-2 py-1 text-sf-ink-2">{children}</td>
  },
  // 报告正文标题整体降一级：页面已有 h1（T-1278 标题层级收敛），
  // Markdown 的 # 只能是 h2，否则一页出现两个 h1。
  h1({ children }) {
    return <h2 className="mb-1 mt-3 border-l-[3px] pl-2 text-[1.2rem] font-semibold text-sf-ink" style={{ borderColor: 'var(--color-brand-1)' }}>{children}</h2>
  },
  h2({ children }) {
    return <h3 className="mb-1 mt-3 border-l-[3px] pl-2 text-[1.08rem] font-semibold text-sf-ink" style={{ borderColor: 'var(--color-brand-1)' }}>{children}</h3>
  },
  h3({ children }) {
    // AI 回应的「结论 / 板块方向 / 综合判断」等分节标题：品牌色条 + 提亮，扫读时一眼定位
    return <h4 className="mb-1 mt-2 border-l-[3px] pl-2 text-[1rem] font-bold text-sf-ink" style={{ borderColor: 'var(--color-brand-2)' }}>{children}</h4>
  },
  p({ children }) {
    return <p className="my-1.5 leading-relaxed text-sf-ink-2">{children}</p>
  },
  ul({ children }) {
    return (
      <ul
        className="my-1.5 list-disc space-y-1 pl-5 text-sf-ink-2 [&::marker]:text-sf-accent"
      >
        {children}
      </ul>
    )
  },
  ol({ children }) {
    return (
      <ol
        className="my-1.5 list-decimal space-y-1 pl-5 text-sf-ink-2 [&::marker]:text-sf-accent"
      >
        {children}
      </ol>
    )
  },
  blockquote({ children }) {
    return (
      <blockquote className="my-2 rounded-tile border-l-2 py-1.5 pl-3 text-sf-ink-2" style={{ borderColor: 'var(--color-sf-warn)' }}>
        {children}
      </blockquote>
    )
  },
  hr() {
    return <hr className="my-3 border-sf-line" />
  },
  strong({ children }) {
    // 重点词从「纯加粗」升级为品牌色加粗——AI 回应的关键结论/数据不再淹没在正文里
    return (
      <strong className="font-bold" style={{ color: 'var(--color-brand-ink)' }}>
        {children}
      </strong>
    )
  },
  code({ className, children }) {
    const isBlock = /language-/.test(className || '')
    if (isBlock) {
      return <code className="font-mono text-sf-ink">{children}</code>
    }
    return (
      <code className="rounded bg-sf-surface-2 px-1 py-0.5 text-[0.88em] text-sf-accent">{children}</code>
    )
  },
  pre({ children }) {
    return (
      <pre className="my-3 overflow-auto rounded-tile border border-sf-line bg-sf-surface-2 p-3 text-body">
        {children}
      </pre>
    )
  },
}

export function Markdown({ content }: { content: string }) {
  const src = useMemo(() => preprocess(content), [content])
  const components = useMemo<Components>(() => {
    const caps = tableCaptions(src)
    return {
      ...baseComponents,
      table({ children, node }) {
        // 行号取 react-markdown 保留的源码位置：表格起始行 → 最近标题
        const pos = (node as { position?: { start?: { line?: number } } } | undefined)?.position
        const line = pos?.start?.line
        const caption = line != null ? caps.get(line) : undefined
        return (
          <table className="my-3 w-full border-collapse text-body">
            {caption ? <caption className="sr-only">{caption}</caption> : null}
            {children}
          </table>
        )
      },
    }
  }, [src])
  return (
    <div className="xc-markdown">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {src}
      </ReactMarkdown>
    </div>
  )
}
