// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { VoiceTranscribe } from '@/api/schemas/read'
import { VoiceEvents } from './VoiceEvents'

vi.mock('@/lib/queries/voice', () => ({
  useVoiceEvents: vi.fn(),
  useTranscribeVoiceEvent: vi.fn(),
  useClearVoiceEvents: vi.fn(),
  useSaveVoiceToDb: vi.fn(),
}))

import {
  useClearVoiceEvents,
  useSaveVoiceToDb,
  useTranscribeVoiceEvent,
  useVoiceEvents,
} from '@/lib/queries/voice'

const mockedList = vi.mocked(useVoiceEvents)
const mockedTranscribe = vi.mocked(useTranscribeVoiceEvent)
const mockedClear = vi.mocked(useClearVoiceEvents)
const mockedSave = vi.mocked(useSaveVoiceToDb)

const asState = <T,>(o: Record<string, unknown>) => o as unknown as T

const listData = {
  items: [{
    ts: '2026-03-01 10:00:00', text: '某公司中标大单', event: '硬逻辑',
    urgency: '已发生/突发', sentiment: '利好', sentiment_lean: 'positive',
  }],
  count: 1,
}

const okResult: VoiceTranscribe = {
  ok: true,
  status: 'ok',
  message: '转写成功',
  saved: true,
  text: '某公司突发中标大单，利好',
  card: {
    text: '某公司突发中标大单，利好',
    factors: {
      available: true,
      hard_logic: { status: 'ok', hard_logic: '硬逻辑', evidence: ['中标'] },
    },
    urgency: { level: 'urgent', keywords: ['突发'], label: '已发生/突发' },
    sentiment: { lean: 'positive', keywords: ['中标'], label: '利好' },
  },
  entry: {
    ts: '2026-03-01 10:01:00', text: '某公司突发中标大单，利好', event: '硬逻辑',
    urgency: '已发生/突发', sentiment: '利好', sentiment_lean: 'positive',
  },
}

const failResult: VoiceTranscribe = {
  ok: false,
  status: 'no_key',
  message: '未配置 STARFIELD_LLM_API_KEY，无法语音转写',
  saved: false,
  text: null,
  card: null,
  entry: null,
}

function install(over: { transcribe?: (file: File, opts: { onSuccess: (d: VoiceTranscribe) => void }) => void } = {}) {
  const clearMutate = vi.fn()
  const saveMutate = vi.fn()
  mockedClear.mockReturnValue(asState({ mutate: clearMutate, isPending: false, error: null }))
  mockedSave.mockReturnValue(asState({ mutate: saveMutate, isPending: false, error: null, data: null }))
  mockedTranscribe.mockReturnValue(asState({
    mutate: over.transcribe ?? vi.fn(),
    isPending: false,
    error: null,
  }))
  return { clearMutate, saveMutate }
}

function upload() {
  const input = document.querySelector('input[type="file"]') as HTMLInputElement
  const file = new File(['x'], 'a.webm', { type: 'audio/webm' })
  fireEvent.change(input, { target: { files: [file] } })
}

beforeEach(() => {
  vi.clearAllMocks()
  mockedList.mockReturnValue(asState({ data: listData, isLoading: false, isError: false }))
})

describe('VoiceEvents · 页面', () => {
  it('历史加载中显示占位', () => {
    mockedList.mockReturnValue(asState({ isLoading: true }))
    install()
    render(<VoiceEvents />)
    expect(screen.getByRole('status')).toBeTruthy()
  })

  it('音频选择框有可访问名称（file input 无 label 时读屏只报按钮）', () => {
    install()
    render(<VoiceEvents />)
    expect(screen.getByLabelText('上传或录制音频文件')).toBeTruthy()
  })

  it('历史加载失败显示错误态', () => {
    mockedList.mockReturnValue(asState({ isLoading: false, isError: true, error: new Error('list down') }))
    install()
    render(<VoiceEvents />)
    expect(screen.getByRole('alert').textContent).toContain('list down')
  })

  it('转写失败如实展示原因，不显示因子卡', () => {
    install({ transcribe: (_f, opts) => opts.onSuccess(failResult) })
    render(<VoiceEvents />)
    upload()
    expect(screen.getByText(/未配置 STARFIELD_LLM_API_KEY/)).toBeTruthy()
    expect(screen.queryByText('事件性质')).toBeNull()
  })

  it('转写成功展示文本与确定性因子标签', () => {
    install({ transcribe: (_f, opts) => opts.onSuccess(okResult) })
    render(<VoiceEvents />)
    upload()
    expect(screen.getByText('某公司突发中标大单，利好')).toBeTruthy()
    expect(screen.getByText(/事件性质：硬逻辑/)).toBeTruthy()
    expect(screen.getByText(/时间敏感度：已发生\/突发/)).toBeTruthy()
    expect(screen.getByText(/情绪倾向：利好/)).toBeTruthy()
  })

  it('清空历史需二次确认', () => {
    const { clearMutate } = install()
    render(<VoiceEvents />)
    fireEvent.click(screen.getByRole('button', { name: '清空历史语音事件' }))
    fireEvent.click(screen.getByRole('button', { name: '确认清空全部' }))
    expect(clearMutate).toHaveBeenCalled()
  })

  it('写入事件主表：带 entry 与 ticker 调用', () => {
    const { saveMutate } = install({ transcribe: (_f, opts) => opts.onSuccess(okResult) })
    render(<VoiceEvents />)
    upload()
    fireEvent.change(screen.getByPlaceholderText(/关联股票代码/), { target: { value: '601088' } })
    fireEvent.click(screen.getByRole('button', { name: '写入主表' }))
    expect(saveMutate).toHaveBeenCalledWith(
      expect.objectContaining({ text: '某公司突发中标大单，利好', ticker: '601088' }),
      expect.objectContaining({ onSuccess: expect.any(Function) }),
    )
  })
})
