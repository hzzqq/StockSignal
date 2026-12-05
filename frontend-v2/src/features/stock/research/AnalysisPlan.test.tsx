import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { CompositeResult, CompositeTaskState } from '../scoreTask'
import { CompositeSection } from './CompositeSection'
import { BattlePlan, buildPlanRows, buildRiskRules, missingPlanFields } from './BattlePlan'
import { buildFiveDimRadarOption, fiveDimMissing } from './FiveDimRadar'
import { NewsSentiment } from './NewsSentiment'
import { SectorAnalysis } from './SectorAnalysis'
import { DataPerspective } from './DataPerspective'
import { FactorLists, buildLogicLists, buildRiseFallFactors } from './FactorLists'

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
  volume_info: { vol_ratio: 1.45, volume_price_label: '温和放量', volume_price_score: 62 },
  momentum: { returns: { '5日': 3.2, '20日': 8.4 }, momentum_score: 66, momentum_label: '偏强' },
  patterns: ['MACD金叉', '均线金叉'],
  news_rows: [
    { date: '2026-12-04', title: '贵州茅台发布年度经营公告', sentiment: '正面', score: 0.72 },
    { date: '2026-12-03', title: '白酒板块获北向资金净买入', sentiment: '正面', score: 0.61 },
    { date: '2026-12-02', title: '机构下调行业短期增速预期', sentiment: '负面', score: -0.43 },
  ],
  technical_profile: { short: 68, mid: 64, long: 61, composite: 65 },
  ma5v: 1502.3,
  ma10v: 1488.6,
  ma20v: 1465.2,
  deviation: 3.77,
  lo52: 1200,
  hi52: 1700,
  pos52: 64,
  trapped: 1690,
  vol_now: 32000,
  vol_avg: 28000,
  vol_chg: 14.3,
  q_amount: 4_860_000_000,
  sector_analysis: {
    name: '白酒',
    full_name: '白酒Ⅱ',
    change_pct: 1.35,
    label: '走强',
    rank: 12,
    total: 86,
    peer_rank: 3,
    peer_total: 20,
    peer_avg_change: 0.82,
    peer_median_change: 0.65,
    is_leader: false,
    top_peers: [
      { code: '000858', name: '五粮液', change_pct: 2.45, market_cap: 520_000_000_000 },
      { code: '600809', name: '山西汾酒', change_pct: 1.9, market_cap: 230_000_000_000 },
    ],
    better_peers: [
      { code: '000858', name: '五粮液', change_pct: 2.45, market_cap: 520_000_000_000 },
    ],
  },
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
    expect(screen.getByText(/排名 12\/86 强/)).toBeTruthy()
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

describe('新闻情绪明细（20/24 补）', () => {
  it('渲染情绪分布 + 新闻表 + 风险/催化提示', () => {
    render(<NewsSentiment result={full} />)

    expect(screen.getByText('正面 70%')).toBeTruthy()
    expect(screen.getByText('中性 10%')).toBeTruthy()
    expect(screen.getByText('负面 20%')).toBeTruthy()
    expect(screen.getByText('贵州茅台发布年度经营公告')).toBeTruthy()
    expect(screen.getByText(/积极催化/)).toBeTruthy()
  })

  it('负面占比≥30% → 显示风险警报，带真实止损价', () => {
    render(<NewsSentiment result={{ ...full, neg_pct: 35 }} />)
    expect(screen.getByText(/风险警报/)).toBeTruthy()
    expect(screen.getByText(/止损价 ¥1430.00/)).toBeTruthy()
  })

  it('关键词过滤只影响展示，不改原始条数', () => {
    render(<NewsSentiment result={full} />)
    fireEvent.change(screen.getByPlaceholderText(/输入关键词筛选标题/), {
      target: { value: '机构' },
    })

    expect(screen.getByText('机构下调行业短期增速预期')).toBeTruthy()
    expect(screen.queryByText('贵州茅台发布年度经营公告')).toBeNull()
    expect(screen.getByText(/共 3 条，筛选命中 1 条/)).toBeTruthy()
  })

  it('占比缺失 → 不画分布条；新闻为空 → 显式空态', () => {
    const { unmount } = render(<NewsSentiment result={{ ...full, pos_pct: null }} />)
    expect(screen.getByText(/新闻情绪占比未返回/)).toBeTruthy()
    unmount()

    render(<NewsSentiment result={{ ...full, news_rows: [] }} />)
    expect(screen.getByText(/暂无新闻数据/)).toBeTruthy()
  })
})

describe('板块分析（20/24 补）', () => {
  it('渲染板块行情/个股定位/领涨与更强个股表', () => {
    render(<SectorAnalysis result={full} />)

    expect(screen.getByText('白酒')).toBeTruthy()
    expect(screen.getByText('板块强度 69')).toBeTruthy()
    expect(screen.getByText('+1.35% 走强')).toBeTruthy()
    expect(screen.getByText('全市场第 12/86 强')).toBeTruthy()
    expect(screen.getByText(/排名第 3，处于板块中上游/)).toBeTruthy()
    expect(screen.getByText('板块领涨 TOP5')).toBeTruthy()
    expect(screen.getAllByText('五粮液').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('5200.0亿').length).toBeGreaterThanOrEqual(1)
  })

  it('板块数据缺失 → 诚实空态，不编造成分股', () => {
    render(<SectorAnalysis result={{ ...full, sector_analysis: null }} />)
    expect(screen.getByText(/板块数据未返回/)).toBeTruthy()
  })
})

describe('数据透视（20/24 补）', () => {
  it('渲染多周期/价格位置/乖离/52周/量能/筹码', () => {
    render(<DataPerspective result={full} />)

    expect(screen.getByText('短期 68')).toBeTruthy()
    expect(screen.getByText('中期 64')).toBeTruthy()
    expect(screen.getByText('长期 61')).toBeTruthy()
    expect(screen.getByText('综合 65')).toBeTruthy()
    expect(screen.getByText('¥1200.00 – ¥1700.00')).toBeTruthy()
    expect(screen.getByText(/近 20 日均量约 2.8 万手/)).toBeTruthy()
    expect(screen.getByText(/筹码结构/)).toBeTruthy()
  })

  it('MA20 缺失 → 价格链如实标 MA20(—)，不补值', () => {
    render(<DataPerspective result={{ ...full, ma20v: null }} />)
    expect(screen.getByText(/MA20\(—\)/)).toBeTruthy()
  })

  it('量能字段缺失 → 诚实提示，不把缺失当 0', () => {
    render(<DataPerspective result={{ ...full, vol_now: null }} />)
    expect(screen.getByText(/量能数据未完整返回/)).toBeTruthy()
  })
})

describe('多空归因（20/24 补）', () => {
  it('利好清单：多头排列/放量/板块/新闻/收益/形态均命中，前两名标核心', () => {
    const { rise } = buildRiseFallFactors(full)
    const titles = rise.map((f) => f.title)
    expect(titles).toContain('均线多头排列')
    expect(titles).toContain('量能明显放大')
    expect(titles).toContain('所属板块强势')
    expect(titles).toContain('正面新闻催化')
    expect(titles).toContain('近期收益为正')
    expect(titles).toContain('K线形态积极：MACD金叉')
    expect(rise[0].tag).toBe('核心')
    expect(rise[1].tag).toBe('核心')
  })

  it('利空清单：负面新闻压制命中；看空/空头数据触发致命风险', () => {
    const { fall } = buildRiseFallFactors(full)
    expect(fall.map((f) => f.title)).toContain('负面新闻压制')

    const bear = {
      ...full,
      verdict: '看空',
      trend: { arrangement: '空头排列', trend_score: 30 },
      volume_info: { vol_ratio: 0.6 },
      sector_score: 28,
      technical_profile: { short: 30, mid: 40, long: 45, composite: 35 },
    }
    const bearFactors = buildRiseFallFactors(bear)
    expect(bearFactors.fall.map((f) => f.title)).toEqual(
      expect.arrayContaining(['均线空头排列', '趋势动能偏弱', '量能持续萎缩', '所属板块弱势', '短中期共振向下']),
    )

    const { fatal } = buildLogicLists(bear)
    expect(fatal.map((f) => f.title)).toEqual(
      expect.arrayContaining(['空头共振+流动性枯竭', '板块系统性走弱']),
    )
  })

  it('利好逻辑/利空逻辑/致命风险按 verdict 与真实字段生成', () => {
    const bull = buildLogicLists(full)
    expect(bull.riseLogic.map((f) => f.title)).toContain('综合研判看多')
    expect(bull.fallLogic.map((f) => f.title)).toContain('负面事件压制')
    expect(bull.fatal.map((f) => f.title)).toContain('暂未识别到致命风险')

    const bear = buildLogicLists({ ...full, verdict: '看空' })
    expect(bear.fallLogic.map((f) => f.title)).toContain('综合研判看空')
  })

  it('渲染利好/利空清单、逻辑与致命风险卡', () => {
    render(<FactorLists result={full} />)

    expect(screen.getByText('🧩 情报面 · 多空归因')).toBeTruthy()
    expect(screen.getByText('利好清单（全集）')).toBeTruthy()
    expect(screen.getByText('利空清单（全集）')).toBeTruthy()
    expect(screen.getByText('利好逻辑')).toBeTruthy()
    expect(screen.getByText('利空逻辑')).toBeTruthy()
    expect(screen.getByText('致命风险（必须盯死）')).toBeTruthy()
    expect(screen.getByText('均线多头排列')).toBeTruthy()
    expect(screen.getByText('负面新闻压制')).toBeTruthy()
    expect(screen.getByText('综合研判看多')).toBeTruthy()
    expect(screen.getAllByText('核心').length).toBeGreaterThanOrEqual(2)
  })
})
