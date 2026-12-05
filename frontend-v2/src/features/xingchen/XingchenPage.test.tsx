import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('@/api/chat', () => ({
  submitAiConsult: vi.fn(),
  getAiConsultTask: vi.fn(),
  cancelAiConsult: vi.fn(),
  listConversations: vi.fn(),
  createConversation: vi.fn(),
  getConversationMessages: vi.fn(),
  saveConversationMessages: vi.fn(),
  deleteConversation: vi.fn(),
  exportConversationJson: vi.fn(),
  exportConversationMarkdown: vi.fn(),
  getChatHistory: vi.fn(),
}))

import {
  listConversations,
  getChatHistory,
  createConversation,
  saveConversationMessages,
} from '@/api/chat'
import { resetXingchen, useXingchenStore } from './useXingchen'
import { XingchenPage } from './XingchenPage'

describe('XingchenPage', () => {
  beforeEach(() => {
    resetXingchen()
    vi.mocked(listConversations).mockReset()
    vi.mocked(getChatHistory).mockReset()
    vi.mocked(createConversation).mockReset()
    vi.mocked(saveConversationMessages).mockReset()
  })

  it('挂载即 bootstrap，渲染侧栏 + 空态 hero', async () => {
    vi.mocked(listConversations).mockResolvedValue({ conversations: [] } as never)
    render(<XingchenPage />)
    // 侧栏头部
    expect(screen.getByText('对话')).toBeTruthy()
    expect(screen.getByText('＋ 新对话')).toBeTruthy()
    // 空态 hero（ChatPanel）
    expect(screen.getByText('🌟 星辰 AI')).toBeTruthy()
    // 输入框常驻可见：高度链塌陷时最容易整块消失的部分
    expect(screen.getByPlaceholderText(/问点什么/)).toBeTruthy()
    // 主动重取入口
    expect(screen.getByRole('button', { name: /重新载入会话/ })).toBeTruthy()
  })

  it('会话载入中显示状态条，不把空白当成正常', () => {
    vi.mocked(listConversations).mockImplementation(() => new Promise(() => {}))
    useXingchenStore.setState({ booting: true })
    render(<XingchenPage />)
    expect(screen.getByRole('status').textContent).toContain('正在载入历史会话')
    // 加载中也保留可解释空态与输入框，绝不白屏
    expect(screen.getByText('🌟 星辰 AI')).toBeTruthy()
    expect(screen.getByPlaceholderText(/问点什么/)).toBeTruthy()
    useXingchenStore.setState({ booting: false })
  })

  it('清空当前对话需二次确认，确认后同步清空后端消息', async () => {
    // 让 bootstrap 停在加载中，避免它覆盖测试预置的 active 会话
    vi.mocked(listConversations).mockImplementation(() => new Promise(() => {}))
    const id = useXingchenStore.getState().createSession('待清空')
    useXingchenStore.setState((s) => ({
      sessions: {
        ...s.sessions,
        [id]: {
          ...s.sessions[id],
          convId: 11,
          messages: [{ id: 'm1', kind: 'user', role: 'user', content: '你好', status: 'done' }],
        },
      },
      activeId: id,
    }))
    vi.mocked(saveConversationMessages).mockResolvedValue(undefined)
    render(<XingchenPage />)

    fireEvent.click(screen.getByLabelText('清空当前对话'))
    expect(saveConversationMessages).not.toHaveBeenCalled()
    fireEvent.click(screen.getByLabelText('确认清空当前对话'))
    await waitFor(() => expect(saveConversationMessages).toHaveBeenCalledWith(11, []))
    await waitFor(() => expect(useXingchenStore.getState().sessions[id].messages).toEqual([]))
  })

  it('多会话接口 404 → 回退旧历史并自愈落库为「历史对话」', async () => {
    vi.mocked(listConversations).mockRejectedValue(new Error('404 not found'))
    vi.mocked(getChatHistory).mockResolvedValue({
      messages: [{ role: 'user', content: '旧问题' }],
    })
    vi.mocked(createConversation).mockResolvedValue({ id: 42, title: '历史对话' })
    vi.mocked(saveConversationMessages).mockResolvedValue(undefined)
    render(<XingchenPage />)

    await waitFor(() => expect(createConversation).toHaveBeenCalledWith('历史对话'))
    await waitFor(() =>
      expect(saveConversationMessages).toHaveBeenCalledWith(
        42,
        [expect.objectContaining({ role: 'user', content: '旧问题' })],
      ),
    )
    const st = useXingchenStore.getState()
    expect(st.sessions['s-legacy']?.convId).toBe(42)
    expect(st.sessions['s-legacy']?.messages[0]?.content).toBe('旧问题')
  })
})
