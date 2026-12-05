// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { SkillsResponse } from '@/api/schemas/read'
import { RulesLibrary } from './RulesLibrary'

vi.mock('@/lib/queries/skills', () => ({
  useSkills: vi.fn(),
  useSkillsPreview: vi.fn(),
  useCreateSkill: vi.fn(),
  useSetSkillEnabled: vi.fn(),
  useDeleteSkill: vi.fn(),
  useResetSkills: vi.fn(),
}))

import {
  useCreateSkill,
  useDeleteSkill,
  useResetSkills,
  useSetSkillEnabled,
  useSkills,
  useSkillsPreview,
} from '@/lib/queries/skills'

const mockedSkills = vi.mocked(useSkills)
const mockedPreview = vi.mocked(useSkillsPreview)
const mockedCreate = vi.mocked(useCreateSkill)
const mockedToggle = vi.mocked(useSetSkillEnabled)
const mockedDelete = vi.mocked(useDeleteSkill)
const mockedReset = vi.mocked(useResetSkills)

const asState = <T,>(o: Record<string, unknown>) => o as unknown as T

const data: SkillsResponse = {
  scopes: [
    { key: 'review', label: 'AI 当日复盘' },
    { key: 'premarket', label: '盘前计划' },
    { key: 'stock', label: '个股观察' },
    { key: 'report', label: '研报摘要' },
    { key: 'decision', label: '决策解释' },
  ],
  skills: [
    {
      id: 'builtin-honest', name: '诚实口径（内置）', desc: '数据缺失必须说缺',
      instruction: '任何数据缺失就明确写「缺」。', scopes: ['review'], enabled: true, builtin: true,
    },
    {
      id: 'builtin-emotion', name: '情绪周期口径（内置）', desc: '按牧羊人口径',
      instruction: '按项目情绪指标口径描述。', scopes: ['review'], enabled: true, builtin: true,
    },
    {
      id: 'custom-1', name: '我的复盘口径', desc: '先看数据日期',
      instruction: '先看数据日期，再给结论。', scopes: ['review'], enabled: true, builtin: false,
    },
  ],
  count: 3,
}

function installMutations() {
  const createMutate = vi.fn()
  const toggleMutate = vi.fn()
  const deleteMutate = vi.fn()
  const resetMutate = vi.fn()
  mockedCreate.mockReturnValue(asState({ mutate: createMutate, isPending: false, error: null }))
  mockedToggle.mockReturnValue(asState({ mutate: toggleMutate, isPending: false, error: null }))
  mockedDelete.mockReturnValue(asState({ mutate: deleteMutate, isPending: false, error: null }))
  mockedReset.mockReturnValue(asState({ mutate: resetMutate, isPending: false, error: null }))
  return { createMutate, toggleMutate, deleteMutate, resetMutate }
}

beforeEach(() => {
  vi.clearAllMocks()
  mockedPreview.mockReturnValue(asState({
    isLoading: false,
    isError: false,
    data: { scope: 'review', count: 2, prompt: '# 分析规则\n## 诚实口径（内置）' },
  }))
})

describe('RulesLibrary · 页面四态', () => {
  it('loading 显示加载占位', () => {
    mockedSkills.mockReturnValue(asState({ isLoading: true }))
    installMutations()
    render(<RulesLibrary />)
    expect(screen.getByRole('status')).toBeTruthy()
  })

  it('error 显示错误态', () => {
    mockedSkills.mockReturnValue(asState({ isError: true, error: new Error('规则库加载失败') }))
    installMutations()
    render(<RulesLibrary />)
    expect(screen.getByRole('alert').textContent).toContain('规则库加载失败')
  })

  it('ok 渲染 KPI / 预览 / 规则列表 / 新增表单', () => {
    mockedSkills.mockReturnValue(asState({ data }))
    installMutations()
    render(<RulesLibrary />)
    expect(screen.getByText('规则总数')).toBeTruthy()
    expect(screen.getByText('我的复盘口径')).toBeTruthy()
    expect(screen.getByText(/将注入 2 条规则/)).toBeTruthy()
    expect(screen.getByText(/# 分析规则/)).toBeTruthy()
    expect(screen.getByText('新增规则')).toBeTruthy()
  })

  it('新增规则：空名称提示错误，不调用写接口', () => {
    mockedSkills.mockReturnValue(asState({ data }))
    const { createMutate } = installMutations()
    render(<RulesLibrary />)
    fireEvent.click(screen.getByRole('button', { name: '保存规则' }))
    expect(screen.getByText('规则名称不能为空')).toBeTruthy()
    expect(createMutate).not.toHaveBeenCalled()
  })

  it('新增规则：填写完整后提交正确 payload', () => {
    mockedSkills.mockReturnValue(asState({ data }))
    const { createMutate } = installMutations()
    render(<RulesLibrary />)
    fireEvent.change(screen.getByPlaceholderText('如：复盘先看数据日期'), {
      target: { value: '先看数据日期' },
    })
    fireEvent.change(screen.getByPlaceholderText(/任何数据缺失/), {
      target: { value: '缺失就写缺，不补 0。' },
    })
    const scopeButtons = screen.getAllByRole('button', { name: 'AI 当日复盘' })
    fireEvent.click(scopeButtons[scopeButtons.length - 1])
    fireEvent.click(screen.getByRole('button', { name: '保存规则' }))
    expect(createMutate).toHaveBeenCalledWith(
      { name: '先看数据日期', desc: '', instruction: '缺失就写缺，不补 0。', scopes: ['review'] },
      expect.objectContaining({ onSuccess: expect.any(Function), onError: expect.any(Function) }),
    )
  })

  it('删除需二次确认；确认后调用 DELETE', () => {
    mockedSkills.mockReturnValue(asState({ data }))
    const { deleteMutate } = installMutations()
    render(<RulesLibrary />)
    fireEvent.click(screen.getAllByRole('button', { name: '删除' })[2])
    fireEvent.click(screen.getByRole('button', { name: '确认删除' }))
    expect(deleteMutate).toHaveBeenCalledWith(
      { id: 'custom-1' },
      expect.objectContaining({ onSettled: expect.any(Function) }),
    )
  })

  it('恢复默认需二次确认', () => {
    mockedSkills.mockReturnValue(asState({ data }))
    const { resetMutate } = installMutations()
    render(<RulesLibrary />)
    fireEvent.click(screen.getByRole('button', { name: '恢复内置默认规则' }))
    fireEvent.click(screen.getByRole('button', { name: '确认恢复默认' }))
    expect(resetMutate).toHaveBeenCalled()
  })
})
