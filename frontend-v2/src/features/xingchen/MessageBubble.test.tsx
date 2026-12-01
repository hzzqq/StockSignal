import { describe, it, expect, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { MessageBubble } from './MessageBubble'
import type { ChatMessage } from '@/api/schemas/chat'

function msg(p: Partial<ChatMessage>): ChatMessage {
  return {
    id: 'm1',
    kind: 'assistant',
    role: 'assistant',
    content: '',
    ...p,
  } as ChatMessage
}

describe('MessageBubble 判别渲染', () => {
  it('user → 右气泡显示文本', () => {
    render(<MessageBubble msg={msg({ kind: 'user', content: '茅台怎么看' })} />)
    expect(screen.getByText('茅台怎么看')).toBeTruthy()
  })

  it('assistant 带正文 → 渲染 Markdown + 复制按钮', () => {
    render(<MessageBubble msg={msg({ content: '结论是 **看好**', status: 'done' })} />)
    expect(screen.getByText('结论是')).toBeTruthy()
    expect(screen.getByText('⧉ 复制')).toBeTruthy()
  })

  it('assistant 带 process → 渲染问题分析卡（默认折叠）', () => {
    render(<MessageBubble msg={msg({ content: 'x', status: 'done', process: ['步骤一'] })} />)
    expect(screen.queryByText('步骤一')).toBeNull()
  })

  it('assistant error → 错误态', () => {
    render(<MessageBubble msg={msg({ status: 'error', errors: ['后台开小差'] })} />)
    expect(screen.getByText('后台开小差')).toBeTruthy()
  })

  it('param-prompt → 缺参追问卡片', () => {
    render(
      <MessageBubble
        msg={msg({ kind: 'param-prompt', paramPrompt: ['请补充股票代码'] })}
      />,
    )
    expect(screen.getByText('需要补充一点信息')).toBeTruthy()
    expect(screen.getByText(/请补充股票代码/)).toBeTruthy()
  })

  it('assistant 带 analysisMeta（完成态）→ 外壳：标题卡 + 维度已返回 + 分析完成', () => {
    render(
      <MessageBubble
        msg={msg({
          content: '结论：看好',
          status: 'done',
          analysisMeta: {
            topic: '600519',
            styleLabel: '深度研究',
            dimensions: [
              { label: '基本面', desc: '业绩' },
              { label: '技术面', desc: '趋势' },
            ],
          },
        })}
      />,
    )
    expect(screen.getByText('600519 · 深度研究')).toBeTruthy()
    expect(screen.getByText('基本面')).toBeTruthy()
    expect(screen.getByText('技术面')).toBeTruthy()
    expect(screen.getAllByText('已返回').length).toBeGreaterThan(0)
    expect(screen.getByText('分析完成')).toBeTruthy()
  })

  it('assistant 带 analysisMeta + fresh → 生成中态（正在生成结论 + 维度分析中）', () => {
    vi.useFakeTimers()
    try {
      render(
        <MessageBubble
          msg={msg({
            content: '结论：看好',
            status: 'done',
            fresh: true,
            analysisMeta: {
              topic: '600519',
              styleLabel: '深度研究',
              dimensions: [{ label: '基本面', desc: '业绩' }],
            },
          })}
        />,
      )
      expect(screen.getByText('正在生成结论…')).toBeTruthy()
      expect(screen.getByText('分析中')).toBeTruthy()
      // 初始未揭示完成，不应显示「分析完成」
      expect(screen.queryByText('分析完成')).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })

  it('assistant 占位 streaming → done+fresh（同实例）→ 正文必须显现，不得空壳完成态', async () => {
    const id = 'edge-stream-done-' + Date.now()
    const { rerender } = render(
      <MessageBubble msg={msg({ id, content: '', status: 'streaming' })} />,
    )
    expect(screen.queryByText('正文必须显现')).toBeNull()

    rerender(
      <MessageBubble msg={msg({ id, content: '正文必须显现', status: 'done', fresh: true })} />,
    )
    // 状态边沿必须进入揭示态。修复前 revealDone 停留在 streaming 期的 true，
    // 直接显示「分析完成」且正文被 slice(0,0) 截空——即用户截图事故现场。
    expect(screen.getByText('正在生成结论…')).toBeTruthy()
    expect(screen.queryByText('分析完成')).toBeNull()

    await waitFor(() => expect(screen.getByText('正文必须显现')).toBeTruthy(), { timeout: 3000 })
    expect(screen.getByText('分析完成')).toBeTruthy()
  })
})
