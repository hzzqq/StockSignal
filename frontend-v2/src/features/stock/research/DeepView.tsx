import { useQuery } from '@tanstack/react-query'
import type { ResearchDeep } from '@/api/schemas/stock'
import { getResearchDeep } from '@/api/stock'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { fmtNum } from '@/lib/format'
import { inkForCell } from '@/lib/domainColor'
import { useCompositeTask } from '../scoreTask'
import { CompositeSection } from './CompositeSection'
import { StockVideos } from './StockVideos'

/**
 * deep 子视图：
 *  - 上：/read/research-deep 的轻量同步技术快照（价格/PE/均线/振幅等），快速可见；
 *  - 中：analysis 后台任务的 56 键深度结果（复用 scoreTask 模块级任务态与 CompositeSection），
 *    用户点「生成深度分析」才发起，和五维综合评分共用同一份结果，不重复跑任务；
 *  - 下：相关视频。
 *
 * 诚实边界：同步/异步两条链路独立；任一链路缺失只影响自身，不补 0、不伪造分数；
 * 任务进行中/失败/超时均如实提示。
 */
const DEEP_META = new Set(['code', 'name', 'industry', 'date', 'note', 'period', 'deep_analysis_available'])

export function DeepView({ code, name }: { code: string; name?: string | null }) {
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['read', 'research-deep', code],
    queryFn: () => getResearchDeep(code),
    enabled: /^\d{6}$/.test(code),
    staleTime: 5 * 60_000,
  })
  const techKeys = data ? Object.keys(data).filter((k) => !DEEP_META.has(k)) : []

  return (
    <>
      <Card title="深度分析 · 同步技术快照">
        <QueryState
          isLoading={isLoading}
          isError={isError}
          error={error}
          isEmpty={!!data && techKeys.length === 0}
          emptyLabel="暂无同步技术快照"
          emptyHint="research-deep 未返回技术字段；下方异步深度分析仍可独立运行"
        >
          {data && techKeys.length > 0 ? <DeepBody data={data} /> : null}
        </QueryState>
      </Card>
      <AnalysisMeta code={code} />
      <CompositeSection
        code={code}
        title="深度分析（56 键异步任务）"
        ctaLabel="生成深度分析（异步约 10-30 秒）"
        intro="由后台 analysis 引擎计算五维评分、作战计划、新闻情绪、板块分析与数据透视；本页不自动发起。"
      />
      {/* 2026-12-05 补：v1 深度分析页底部的相关视频（搜索链接 + 外链内联播放） */}
      <StockVideos key={code} code={code} name={name} />
    </>
  )
}

/** 异步深度结果的元信息 / 数据来源 / 行情补充 / 告警（全部可选，缺失不渲染或显「—」）。 */
function AnalysisMeta({ code }: { code: string }) {
  const st = useCompositeTask(code)
  if (st.phase !== 'done' || !st.result) return null
  const r = st.result
  const provenance = (
    [
      ['行业', r.industry],
      ['板块', r.board],
      ['数据源', r.data_src],
      ['行情源', r.quote_src],
    ] as Array<[string, string | null | undefined]>
  ).filter(([, v]) => typeof v === 'string' && v.trim() !== '') as Array<[string, string]>
  const quotes: Array<[string, number | null | undefined]> = [
    ['昨收', r.prev_close],
    ['行情昨收', r.q_prev],
    ['今开', r.q_open],
    ['今日最高', r.q_high],
    ['今日最低', r.q_low],
    ['昨日成交量', r.vol_prev],
  ]
  const hasQuote = quotes.some(([, v]) => typeof v === 'number')
  const warnings = r._warnings ?? []
  if (provenance.length === 0 && !hasQuote && warnings.length === 0) return null

  return (
    <Card title="分析元信息与数据来源">
      {provenance.length > 0 && (
        <div className="flex flex-wrap gap-x-6 gap-y-2 text-body text-sf-ink-2">
          {provenance.map(([k, v]) => (
            <span key={k}>
              <span className="text-sf-ink-3">{`${k}：`}</span>
              {v}
            </span>
          ))}
        </div>
      )}
      {hasQuote && (
        <div className="mt-3 grid grid-cols-2 md:grid-cols-4 gap-3">
          {quotes.map(([k, v]) => (
            <Stat key={k} label={k} value={typeof v === 'number' ? fmtNum(v) : '—'} />
          ))}
        </div>
      )}
      {warnings.length > 0 && (
        <div role="status" className="mt-3 text-label text-sf-warn">
          {`数据告警（${warnings.length}）：${warnings.join('；')}`}
        </div>
      )}
    </Card>
  )
}

export function DeepBody({ data }: { data: ResearchDeep }) {
  const techKeys = Object.keys(data).filter((k) => !DEEP_META.has(k))
  if (techKeys.length === 0) {
    return (
      <div role="status" className="py-10 text-center text-body text-sf-ink-2">
        暂无同步技术快照
      </div>
    )
  }

  return (
    <CollapsibleCard
      title="深度技术字段"
      summary={(() => {
        const rec = data as Record<string, unknown>
        const cell = (k: string) => (typeof rec[k] === 'number' ? fmtNum(rec[k]) : '—')
        return `price ${cell('price')} · pe_ttm ${cell('pe_ttm')} · ma5 ${cell('ma5')}`
      })()}
      defaultOpen={true}
    >
      <div className="overflow-x-auto">
        <table className="w-full text-body border-collapse">
          <caption className="sr-only">个股深度技术字段，列名取后端原始响应 key，未做重排</caption>
          <thead>
            <tr className="text-label text-sf-ink-3 border-b border-sf-line">
              <th scope="col" className="text-left py-2 pr-3 font-normal">字段</th>
              <th scope="col" className="text-left py-2 pr-3 font-normal tabular-nums">数值</th>
            </tr>
          </thead>
          <tbody className="text-sf-ink-2">
            {techKeys.map((k) => {
              const v = (data as Record<string, unknown>)[k]
              return (
                <tr key={k} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                  <th
                    scope="row"
                    className="text-left py-1.5 pr-3 font-normal text-sf-ink-3"
                    style={{ color: inkForCell(k, undefined) }}
                  >
                    {k}
                  </th>
                  <td
                    className="py-1.5 pr-3 tabular-nums"
                    style={typeof v === 'number' ? { color: inkForCell(k, v) } : undefined}
                  >
                    {fmtNum(v)}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </CollapsibleCard>
  )
}
