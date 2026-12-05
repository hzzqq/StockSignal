import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { CompositeResult, CompositeTaskState } from '../scoreTask'
import { CompositeSection } from './CompositeSection'
import { BattlePlan, buildPlanRows, buildRiskRules, missingPlanFields } from './BattlePlan'
import { buildFiveDimRadarOption, fiveDimMissing } from './FiveDimRadar'

vi.mock('../scoreTask', () => ({
  useCompositeTask: vi.fn(),
  submitAnalysisTask: vi.fn(),
}))
vi.mock('@/shared/charts/EChart', () => ({
  EChart: () => <div data-testid="echart" />,
}))

import { useCompositeTask } from '../scoreTask'
const mockedTask = vi.mocked(useCompositeTask)

/** analysis_engine.run_analysis 结果的最小真实子集（数值为测试夹具）。 */
const full: CompositeResult = {
  ticker: '600519',
  display_name: '贵州茅台',
  composite: 74.2,
  verdict: '看多',
  tech_score: 66.8,
  news_score: 71.5,
  macro_score: 60,
  vol_score: 55.3,
  sector_score: 68.9,
  current_price: 1520.5,
  support: 1450,
  resistance: 1600,
  entry_price: 1510,
  target_price: 1660,
  stop_price: 1430,
  atr14: 28.4,
  position_advice: '分批低吸，回踩 ¥1510.00 补第二笔',
  pos_pct: 70,
  neg_pct: 20,
  trend: { arrangement: '多头排列', trend_score: 68 },
  sector_analysis: { rank: 3, total: 52 },
}

function doneState(result: CompositeResult): CompositeTaskState {
  return {
    phase: 'done',
    taskId: 'task-1',
    startedAt: 0,
    stage: null,
    elapsedS: 1,
    result,
    error: null,
  }
}

beforeEach(() => {
  mockedTask.mockReset()
})

describe('五维加权雷达（20/24 补）', () => {
  it('五维齐全 → 绘制雷达 + 权重表带真实得分/新闻占比/板块排名', () => {
    mockedTask.mockReturnValue(doneState(full))
    render(<CompositeSection code="600519" />)

    expect(screen.getByText('信号归因 · 五维加权雷达')).toBeTruthy()
    expect(screen.getByTestId('echart')).toBeTruthy()
    expect(screen.getByText('技术指标 25%')).toBeTruthy()
    expect(screen.getByText('66.80')).toBeTruthy()
    expect(screen.getByText(/正面占比 70%/)).toBeTruthy()
    expect(screen.getByText(/排名 3\/52 强/)).toBeTruthy()
    expect(screen.getByText('五维加权汇总（以后端为准，前端不重算）')).toBeTruthy()
  })

  it('缺一维 → 不画雷达（不补 0），显式 4/5 维有效', () => {
    mockedTask.mockReturnValue(doneState({ ...full, sector_score: null }))
    render(<CompositeSection code="600519" />)

    expect(screen.getByText(/五维数据不全（4\/5 维有效）/)).toBeTruthy()
    expect(screen.queryByTestId('echart')).toBeNull()
  })

  it('buildFiveDimRadarOption：缺任一维返回 null；fiveDimMissing 计数正确', () => {
    expect(buildFiveDimRadarOption(full)).not.toBeNull()
    expect(buildFiveDimRadarOption({ ...full, news_score: null })).toBeNull()
    expect(fiveDimMissing(full)).toBe(0)
    expect(fiveDimMissing({ ...full, news_score: null, vol_score: null })).toBe(2)
  })
})

describe('作战计划（20/24 补）', () => {
  it('看多 → A 回踩建仓 + B 突破加仓 + 仓位建议 + 风险铁律', () => {
    render(<BattlePlan result={full} />)

    expect(screen.getByText('⚔️ 作战计划')).toBeTruthy()
    expect(screen.getByText('A 回踩建仓')).toBeTruthy()
    expect(screen.getByText('B 突破加仓')).toBeTruthy()
    expect(screen.getByText(/仓位建议：分批低吸/)).toBeTruthy()
    expect(screen.getByText('绝不追高')).toBeTruthy()
    expect(screen.getByText('盯结构变化')).toBeTruthy()
    expect(screen.getByText(/硬止损 ¥1430.00（ATR14≈¥28.40）/)).toBeTruthy()
  })

  it('看空 → A 反弹空 + B 破位追空', () => {
    const rows = buildPlanRows('看空', 100, 90, 110, 80, 105, 108)
    expect(rows[0].name).toBe('A 反弹空')
    expect(rows[1].name).toBe('B 破位追空')
    const rules = buildRiskRules({ ...full, verdict: '看空' })
    expect(rules[0].title).toBe('绝不裸追下方')
  })

  it('关键价位缺失 → 不生成刻度条与方案表，显式列出缺失字段', () => {
    const broken = { ...full, stop_price: null, atr14: null }
    render(<BattlePlan result={broken} />)

    expect(missingPlanFields(broken)).toEqual(['止损价'])
    expect(screen.getByText(/关键价位缺失（止损价）/)).toBeTruthy()
    expect(screen.queryByText('A 回踩建仓')).toBeNull()
    // 风险铁律仍诚实提示止损价未返回，而不是补 0
    expect(screen.getByText('止损必设')).toBeTruthy()
    expect(screen.getByText(/止损价未返回/)).toBeTruthy()
  })

  it('ATR14 缺失 → 止损铁律不编 ATR，只给真实止损位', () => {
    const rules = buildRiskRules({ ...full, atr14: null })
    const stopRule = rules.find((r) => r.title === '止损必设')
    expect(stopRule?.desc).toContain('硬止损 ¥1430.00')
    expect(stopRule?.desc).not.toContain('ATR14≈')
  })
})
