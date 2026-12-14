import { rowsToCsv } from '@/lib/csv'
import type {
  FundFlowIndustryRow,
  FundFlowMarginRow,
  FundFlowMarketRow,
} from '@/api/schemas/read'

/**
 * 35 资金流向导出（T-1329）：把页面上三张明细表按**所见列**转成 CSV。
 *
 * 与 v1 的差异如实记：v1 35 页的「导出 CSV」导的是走势对比视图（行业指数 / ETF 价格）
 * 的时间序列，v2 该页没有那个视图，所以这里导的是 v2 实际展示的三张表，
 * 不做「导一个页面上看不到的东西」的假承接。
 *
 * 数值原样写入（单位见表头），缺失留空——不把展示层的「—」写进文件，也不补 0。
 */
function n(v: number | null | undefined): number | '' {
  return typeof v === 'number' && Number.isFinite(v) ? v : ''
}
function s(v: string | null | undefined): string {
  return typeof v === 'string' ? v : ''
}

const INDUSTRY_COLS = ['行业', '涨跌幅%', '流入(亿)', '流出(亿)', '净额(亿)', '领涨股', '领涨股涨跌幅%']

export function buildIndustryCsv(rows: FundFlowIndustryRow[]): string {
  return rowsToCsv(
    rows.map((r) => ({
      行业: s(r.industry),
      '涨跌幅%': n(r.chg_pct),
      '流入(亿)': n(r.inflow),
      '流出(亿)': n(r.outflow),
      '净额(亿)': n(r.net),
      领涨股: s(r.leader),
      '领涨股涨跌幅%': n(r.leader_chg_pct),
    })),
    INDUSTRY_COLS,
  )
}

const MARKET_COLS = ['日期', '上证涨跌幅%', '主力净流入(亿)', '超大单(亿)', '大单(亿)', '中单(亿)']

export function buildMarketCsv(rows: FundFlowMarketRow[]): string {
  return rowsToCsv(
    rows.map((r) => ({
      日期: s(r.date),
      '上证涨跌幅%': n(r.index_chg_pct),
      '主力净流入(亿)': n(r.main_net),
      '超大单(亿)': n(r.super_net),
      '大单(亿)': n(r.big_net),
      '中单(亿)': n(r.mid_net),
    })),
    MARKET_COLS,
  )
}

const MARGIN_COLS = [
  '日期',
  '沪融资买入(亿)',
  '深融资买入(亿)',
  '合计买入(亿)',
  '沪融资余额(亿)',
  '深融资余额(亿)',
  '合计余额(亿)',
]

export function buildMarginCsv(rows: FundFlowMarginRow[]): string {
  return rowsToCsv(
    rows.map((r) => ({
      日期: s(r.date),
      '沪融资买入(亿)': n(r.sh_rzmr_yi),
      '深融资买入(亿)': n(r.sz_rzmr_yi),
      '合计买入(亿)': n(r.total_rzmr_yi),
      '沪融资余额(亿)': n(r.sh_rzye_yi),
      '深融资余额(亿)': n(r.sz_rzye_yi),
      '合计余额(亿)': n(r.total_rzye_yi),
    })),
    MARGIN_COLS,
  )
}
