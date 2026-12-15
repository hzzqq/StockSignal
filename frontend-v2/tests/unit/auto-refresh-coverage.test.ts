// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

/**
 * 自动刷新接线守卫（T-1332）。
 *
 * 背景：v1 有 24 个页面用 `run_every=60` 自动刷新，v2 只给其中 17 个页面接了
 * `<AutoRefreshBar />`，另有 3 个页面**故意不接**（本身已有任务/流式轮询），
 * 1 个是重定向页。这些口径只写在人脑和看板里，容易失传：
 *  - 漏接 → 用户以为页面会自己更新，盯着停住的数据；
 *  - 多接 → 页面已有轮询再叠一层定时失效，请求翻倍。
 *
 * 本守卫把两份名单钉死：接入清单必须都有，排除清单必须都没有。
 * 名单变化时改这里，等于强制在评审里说明「为什么这一页要/不要」。
 */

const FEATURES = join(process.cwd(), 'src/features')

/** 必须接入（v1 里是纯数据刷新，v2 没有其他轮询机制）。 */
const MUST_HAVE = [
  'quote-board/QuoteBoard.tsx', // 10 行情看板
  'sector-rotation/SectorRotation.tsx', // 12 板块轮动
  'market/MarketStrength.tsx', // 13 市场强弱
  'market/MarketSentimentTabbed.tsx', // 50 市场情绪 + 15 市场驱动力（tab 容器）
  'matrix/LeadLagMatrixView.tsx', // 66 维度领先滞后矩阵（/matrix）
  'stock/CompareView.tsx', // 21 多股对比
  'stock/FundamentalsView.tsx', // 22 基本面分析
  'event/StockEventTracker.tsx', // 23 事件追踪
  'stock/ResearchView.tsx', // 24 个股研究
  'paper/PaperTrades.tsx', // 42 模拟交易
  'trading/TradingAccount.tsx', // 43 实盘交易
  'trading/CondOrders.tsx', // 44 智能条件单
  'alerts/Alerts.tsx', // 47 价格预警 + 94 消息中心
  'community/ForumView.tsx', // 52 股吧
  'decision/DecisionPanel.tsx', // 54 今日决策面板
  'p1/P1Tabbed.tsx', // 55 P1 量化信号
  'strong/Strong.tsx', // 76 实时强势榜
  'watch/Watch.tsx', // 14 智能盯盘
  'fundflow/FundFlow.tsx', // 35 资金流向
]

/** 故意不接：页面本身已有轮询/流式机制，再叠定时失效会让请求翻倍。 */
const MUST_NOT_HAVE: Array<{ file: string; why: string }> = [
  { file: 'quantagent/QuantAgent.tsx', why: '任务进度轮询（refetchInterval）已在，页面数据本身不随时间变' },
  { file: 'pattern/PatternScan.tsx', why: '扫描是手动提交的异步任务，结果存模块级 store，轮询在 usePatternScan' },
  { file: 'xingchen/XingchenPage.tsx', why: '对话是流式/长任务，重取历史消息会打断生成态' },
]

function read(rel: string): string {
  return readFileSync(join(FEATURES, rel), 'utf-8')
}

describe('自动刷新接线守卫', () => {
  it('接入清单里的页面都必须有 <AutoRefreshBar /> 与 import（漏接会盯住停住的数据）', () => {
    const missing = MUST_HAVE.filter((rel) => {
      const src = read(rel)
      return !(src.includes("from '@/shared/ui/AutoRefresh'") && src.includes('<AutoRefreshBar />'))
    })
    expect(missing, `以下页面漏接自动刷新：${missing.join('、')}`).toEqual([])
  })

  it('排除清单里的页面必须没有 <AutoRefreshBar />（已有轮询，叠加会让请求翻倍）', () => {
    const wrong = MUST_NOT_HAVE.filter(({ file }) => read(file).includes('<AutoRefreshBar />')).map(
      ({ file, why }) => `${file}（${why}）`,
    )
    expect(wrong, `以下页面不该接自动刷新：${wrong.join('；')}`).toEqual([])
  })

  it('扫描面下限：两份名单合计 ≥ 20 个页面，防止路径写错导致空集恒真', () => {
    expect(MUST_HAVE.length + MUST_NOT_HAVE.length).toBeGreaterThanOrEqual(20)
    // 逐条真实可读（路径写错会在这里直接抛 ENOENT，而不是静默跳过）
    for (const rel of [...MUST_HAVE, ...MUST_NOT_HAVE.map((x) => x.file)]) {
      expect(read(rel).length).toBeGreaterThan(100)
    }
  })
})
