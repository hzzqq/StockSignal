import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { StockSearchInput } from '@/shared/ui/StockSearchInput'
import { SectionTitle } from '@/shared/ui/EmphasisText'
import type { ResearchRouteSearch, ResearchView as ViewMode } from '@/lib/deeplink'
import { serializeResearchSearch } from '@/lib/deeplink'
import type { KlineParams, KlinePeriod } from '@/api/stock'
import { useStockKline, useStockProfile } from '@/lib/queries'
import { ProfileCard } from './research/ProfileCard'
import { QuickView } from './research/QuickView'
import { DeepView } from './research/DeepView'

export { DeepBody } from './research/DeepView'
import { AutoRefreshBar } from '@/shared/ui/AutoRefresh'

/**
 * W4-B · 个股研究页（/stock/research，旧 24 页）。
 * 数据源：getStockKline（/api/v2/read/stock-kline）+ getStockIntraday
 * （/api/v2/read/stock-intraday，含昨收基准 prev_close），仅 quick 子视图用。
 *
 * 首帧预选：view 由 validateSearch 归一后的 search.view 经 useState 初始值决定（不用 useEffect），
 * 缺/非法 → quick；code 输入框缺 code → 默认 600519，非 6 位 → 校验提示且不发请求（hook enabled=false）。
 * 诚实红线：rows 空 → EmptyState、date:null →「暂无权威数据日」（禁当前日期兜底）、note 原文展示；
 * 分时数据源独立四态（加载 / 失败 / rows=[] / 有数据）均显式渲染，绝不静默省略整块；
 * deep 子视图调 getResearchDeep 渲染技术字段表（域级双色），deep_analysis_available===false 显豁免卡，
 * 不造假数据、不画空图表。
 *
 * 涨跌色口径：个股页价格域 = 报告体语义（涨绿跌红），由 priceDomain="report" 显式注入
 * （DESIGN.md §3/§6.2「K线阴阳线：按 priceDomain 注入，报告体页面不得沿用交易屏红涨绿跌」）。
 */
const CODE_RE = /^\d{6}$/
const DEFAULT_CODE = '600519'


/** 起止日期输入：仅 YYYY-MM-DD 合法值才透传给后端，空串视为未指定（不臆造默认日期）。 */
const YMD_RE = /^\d{4}-\d{2}-\d{2}$/
export interface ResearchViewProps {
  /** 来自 validateSearch 的 {view?, code?}；全 optional，E2E 可直接传字面量。 */
  search?: ResearchRouteSearch
  /** 参数变更时回写 URL（T-1333，由路由 wrapper 提供）；纯组件测试可不传。 */
  onSearchChange?: (s: ResearchRouteSearch) => void
}

export function ResearchView({ search, onSearchChange }: ResearchViewProps) {
  const [view, setView] = useState<ViewMode>(() =>
    search?.view === 'deep' ? 'deep' : 'quick',
  )
  const initialCode =
    search?.code && CODE_RE.test(search.code) ? search.code : DEFAULT_CODE
  const [input, setInput] = useState(initialCode)
  // 选中项名称（来自搜索结果 item），仅用于回显；未匹配到名称（直接按代码查询）时如实只显代码。
  const [codeName, setCodeName] = useState<string | null>(null)
  // K 线周期与起止日期（蓝圈控件）：默认日 K + 无日期边界，与改造前行为一致。
  const [period, setPeriod] = useState<KlinePeriod>('daily')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')

  const valid = CODE_RE.test(input)
  /** 切换子视图并回写 URL（非法输入不把 code 写进地址栏）。 */
  function changeView(next: ViewMode) {
    setView(next)
    onSearchChange?.(serializeResearchSearch(next, valid ? input : undefined))
  }
  // 前端只做快速失败：日期须为 YYYY-MM-DD 且 start<=end；非法区间不发给后端，
  // 退化为只按周期取数并显式提示，绝不把非法日期拼进 query 让后端 400。
  const startOk = start === '' || YMD_RE.test(start)
  const endOk = end === '' || YMD_RE.test(end)
  const dateInvalid = !startOk || !endOk || (start !== '' && end !== '' && start > end)
  // 非法区间：只按周期取数，绝不把非法 start/end 拼进 query。前端快速失败，
  // 不让 API 层抛错把整块 K 线拖进 error 态（诚实提示 + 真实日 K 数据都要在）。
  const klineParams: KlineParams = dateInvalid
    ? { period }
    : {
        period,
        ...(start !== '' ? { start } : {}),
        ...(end !== '' ? { end } : {}),
      }
  const kline = useStockKline(input, klineParams)
  // 反向出边携带当前有效代码（非法输入时回落到初始预选值），不把非法 code 写进 URL。
  const linkCode = valid ? input : initialCode
  // 当前标的是否有真实名称：先取 profile（深链/默认代码也有），再退本次搜索选中项；
  // 两者都没有就只显代码，不臆造。注意 ProfileCard 也调 useStockProfile(linkCode)，
  // 同 queryKey 共享缓存，这里不产生额外请求。
  const profileName = useStockProfile(linkCode).data?.name ?? null
  const resolvedName = profileName ?? codeName

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle as="h1">个股研究</SectionTitle>
        <AutoRefreshBar />
        <span className="text-label text-sf-ink-3">数据源 stock-kline</span>
        <div className="ml-auto flex flex-wrap items-center gap-3">
          {/* 跨页入口带当前有效代码：站内原先只有侧栏能进事件追踪，深链没法被走到。 */}
          <Link
            to="/stock-events"
            search={{ code: linkCode }}
            className="text-label text-sf-accent hover:text-sf-ink underline underline-offset-4"
          >
            {`看事件追踪（${linkCode}）→`}
          </Link>
          <Link
            to="/stock/fundamentals"
            search={{ code: linkCode }}
            className="text-label text-sf-accent hover:text-sf-ink underline underline-offset-4"
          >
            {`← 返回基本面分析（${linkCode}）`}
          </Link>
        </div>
      </div>

      {/* 股票名称+简介信息卡：页面顶部，代码输入区上方；code 变更即随当前有效代码刷新。 */}
      <ProfileCard code={linkCode} />

      {/* 分段 radiogroup：原生 button 键盘可达，aria-checked 标注当前视图。 */}
      <div role="radiogroup" aria-label="研究视图" className="flex flex-wrap gap-2">
        <button
          type="button"
          role="radio"
          aria-checked={view === 'quick'}
          onClick={() => changeView('quick')}
          className={`rounded-tile border px-4 py-2 text-body ${
            view === 'quick'
              ? 'border-sf-line bg-sf-surface-2 text-sf-ink'
              : 'border-sf-line bg-sf-surface text-sf-ink-3'
          }`}
        >
          ⚡ 快速选取
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={view === 'deep'}
          onClick={() => changeView('deep')}
          className={`rounded-tile border px-4 py-2 text-body ${
            view === 'deep'
              ? 'border-sf-line bg-sf-surface-2 text-sf-ink'
              : 'border-sf-line bg-sf-surface text-sf-ink-3'
          }`}
        >
          🔬 深度分析
        </button>
      </div>

      {/* 代码输入：统一 StockSearchInput（代码/名称/拼音召回）。选中后回写并回显
          name(code)；未匹配到名称时如实只显代码。非法码不发请求（useStockKline enabled=false）。 */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="w-full sm:w-72">
          <StockSearchInput
            value={input}
            label="搜索股票（代码 / 名称 / 首字母）"
            onSelect={(code, item) => {
              setInput(code)
              setCodeName(item?.name ?? null)
              // 选中合法代码才回写 URL，分享出去的地址就是当前这只票
              onSearchChange?.(serializeResearchSearch(view, code))
            }}
          />
        </div>
        <span data-testid="current-stock-name" className="text-label text-sf-ink-3">
          {`当前标的：${resolvedName ? `${resolvedName}（${linkCode}）` : linkCode}`}
        </span>
      </div>

      {view === 'quick' ? (
        <QuickView
          kline={kline}
          valid={valid}
          code={input}
          period={period}
          start={start}
          end={end}
          dateInvalid={dateInvalid}
          onPeriodChange={setPeriod}
          onStartChange={setStart}
          onEndChange={setEnd}
        />
      ) : (
        <DeepView code={linkCode} name={resolvedName} />
      )}
    </div>
  )
}
