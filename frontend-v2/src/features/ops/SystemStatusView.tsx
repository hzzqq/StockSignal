import type { ReactNode } from 'react'
import type { P1SyncStatus, BacktestRuns, DataRefreshState } from '@/api/schemas/read'
import type { DiagnosticsFreshness, DiagnosticsRefreshItem } from '@/api/schemas/diagnostics'
import {
  useP1SyncStatus,
  useBacktestRuns,
  useDataRefreshState,
  useDiagnostics,
} from '@/lib/queries'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { fmtNum } from '@/lib/format'
import { RetestButton } from '@/shared/ui/RetestButton'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'

/**
 * W3 后续簇 · 数据与运维状态页（/ops）。
 * 四个独立只读数据源（p1-sync-status / diagnostics.freshness / backtest-runs /
 * data-refresh-state），各自独立四态分发：任一失败不影响另外几块，不连带整页空白。
 *
 * T-1288 职责合并：原挂在 /diagnostics 的「各数据源时效」并入本页。
 * 依据是两类问题的性质不同——「时效」回答「数据新不新」（运行状态），
 * 「检测」回答「依赖能不能用、接口通不通」（主动动作）。/diagnostics 只保留后者。
 *
 * ⚠️ 安全：p1_sync_status.json 原始文件含 target_dir 绝对路径，后端已递归剔除；
 * 本页只渲染 schema 显式声明的字段，绝不遍历/展示 catchall 里的路径类信息。
 * ⚠️ 诚实：回测负收益、负 Sharpe 原样带符号显示，不取绝对值、不做平滑、
 * 不包装成「策略领先」；缺失字段一律 fmtNum → '—'，不补零。
 */
export function SystemStatusView() {
  const sync = useP1SyncStatus()
  const runs = useBacktestRuns()
  const refresh = useDataRefreshState()
  // probe=false：零网络、命中缓存秒回，本页不触网（真实探网仍只在 /diagnostics 手动触发）。
  const fresh = useDiagnostics()
  const freshData = fresh.data?.freshness

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle as="h1">数据与运维状态</SectionTitle>
        <span className="text-label text-sf-ink-3">4 个独立数据源</span>
        <a
          href="/breadth"
          className="ml-auto text-label text-sf-accent hover:text-sf-ink underline underline-offset-4"
        >
          ← 返回广度总览
        </a>
        <RetestButton
          label="重新检测四个数据源"
          loading={
            sync.isFetching || runs.isFetching || refresh.isFetching || fresh.isFetching
          }
          onRetest={() => {
            void sync.refetch()
            void runs.refetch()
            void refresh.refetch()
            void fresh.refetch()
          }}
        />
      </div>

      <section className="flow" aria-labelledby="ops-sync-title">
        <h2 id="ops-sync-title" className="text-title font-medium text-sf-ink-2">P1 信号同步</h2>
        <QueryState
          isLoading={sync.isLoading}
          isError={sync.isError}
          error={sync.error}
          isEmpty={!sync.data}
          emptyLabel="无同步状态记录"
        >
          {sync.data ? <SyncBody data={sync.data} /> : null}
        </QueryState>
      </section>

      <section className="flow" aria-labelledby="ops-fresh-title">
        <h2 id="ops-fresh-title" className="text-title font-medium text-sf-ink-2">数据源时效</h2>
        <QueryState
          isLoading={fresh.isLoading}
          isError={fresh.isError}
          error={fresh.error}
          isEmpty={!freshData}
          emptyLabel="无数据源时效记录"
        >
          {freshData ? (
            <div className="flow">
              <FreshnessBody data={freshData} />
              <RefreshPlanBody plan={fresh.data?.refresh_plan} />
            </div>
          ) : null}
        </QueryState>
      </section>

      <section className="flow" aria-labelledby="ops-runs-title">
        <h2 id="ops-runs-title" className="text-title font-medium text-sf-ink-2">回测运行记录</h2>
        <QueryState
          isLoading={runs.isLoading}
          isError={runs.isError}
          error={runs.error}
          isEmpty={!runs.data?.runs?.length}
          emptyLabel="无回测运行记录"
        >
          {runs.data ? <RunsBody data={runs.data} /> : null}
        </QueryState>
      </section>

      <section className="flow" aria-labelledby="ops-refresh-title">
        <h2 id="ops-refresh-title" className="text-title font-medium text-sf-ink-2">数据刷新状态</h2>
        <QueryState
          isLoading={refresh.isLoading}
          isError={refresh.isError}
          error={refresh.error}
          isEmpty={!refresh.data}
          emptyLabel="无刷新状态记录"
        >
          {refresh.data ? <RefreshBody data={refresh.data} /> : null}
        </QueryState>
      </section>
    </div>
  )
}

/** 带符号显示涨跌类数值；A 股价格域红涨绿跌，用 var() 而非通用 UI 色 class。 */
function signed(v: number | null | undefined, digits = 2): ReactNode {
  if (v === null || v === undefined) return fmtNum(v)
  const text = `${v > 0 ? '+' : ''}${v.toFixed(digits)}`
  return (
    <span
      style={{
        color: v > 0 ? 'var(--ss-up-ink)' : v < 0 ? 'var(--ss-down-ink)' : undefined,
      }}
    >
      {text}
    </span>
  )
}

/** 时效状态的中文标签。与 lib/freshness.ts 的 freshnessLabel 同源口径（warn/stale 分明），
 *  但用词保持「正常/偏旧/陈旧」——运维人员扫表时要的是严重度，不是「数据偏旧」这类长词。 */
function statusText(status: string): string {
  if (status === 'ok' || status === 'fresh') return '正常'
  if (status === 'stale') return '陈旧'
  if (status === 'warn') return '偏旧'
  if (status === 'unknown') return '未知'
  return status
}

function freshnessClass(status: string): string {
  if (status === 'ok' || status === 'fresh') return 'text-sf-ok'
  if (status === 'stale') return 'text-sf-danger'
  if (status === 'warn') return 'text-sf-warn'
  return 'text-sf-ink-3'
}

/**
 * 各数据源时效（T-1288 从 /diagnostics 迁入）。
 *
 * 诚实红线：as_of 是后端读到的**真实数据截止日**，缺失显示「—」，不用页面打开时刻冒充；
 * available=false 独立报 reason，绝不把空表包装成「全部正常」。
 */
function FreshnessBody({ data }: { data: DiagnosticsFreshness }) {
  if (!data.available) {
    return (
      <Card title="各数据源时效">
        <p className="text-body text-sf-warn">检测不可用：{data.reason ?? '未知原因'}</p>
      </Card>
    )
  }

  const rows = data.rows
  return (
    <Card
      title="各数据源时效"
      right={<span className="text-label text-sf-ink-3">真实数据截止日</span>}
    >
      {rows.length === 0 ? (
        <p className="text-body text-sf-ink-3">原始文件未提供逐源时效明细。</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-body border-collapse">
            <caption className="sr-only">各数据源真实数据截止日、滞后天数与状态</caption>
            <thead>
              <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                <th scope="col" className="text-left py-2 pr-3 font-normal">数据源</th>
                <th scope="col" className="text-left py-2 pr-3 font-normal">数据截止日</th>
                <th scope="col" className="text-right py-2 pr-3 font-normal">滞后天数</th>
                <th scope="col" className="text-left py-2 font-normal">状态</th>
              </tr>
            </thead>
            <tbody className="text-sf-ink-2">
              {rows.map((r) => (
                <tr
                  key={r.key}
                  className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2"
                >
                  <td className="py-1.5 pr-3">{r.name}</td>
                  <td className="py-1.5 pr-3 tabular-nums">{r.as_of ?? '—'}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(r.lag_days)}</td>
                  <td className={`py-1.5 ${freshnessClass(r.status)}`}>{statusText(r.status)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-label text-sf-ink-3 mt-2">
        分档口径与决策模块同源：滞后 &lt; 4 天正常、≥ 4 天偏旧、≥ 8 天陈旧；缺失值显「—」，不补 0。
        状态色用状态语义（sf-ok / sf-warn / sf-danger），与 A 股涨跌色无关。
      </p>
    </Card>
  )
}

/**
 * 「陈旧了怎么修」（T-1289）：复用后端 modules.data_health 的刷新注册表，
 * v1 `82_数据时效性看板` 早就有这块，v2 此前只搬了时效表、没搬指引。
 *
 * 三种状态必须分开（诚实红线）：
 *  - undefined（旧后端没这个字段）→ 显「未提供」，不是「无需刷新」；
 *  - null（后端算不出来）        → 显「不可得」，同样不是「无需刷新」；
 *  - []                          → 才是真的没有陈旧源。
 * 前端只渲染命令文本，不提供执行按钮：这些命令会联网抓数/写盘，必须由人确认后手动跑。
 */
function RefreshPlanBody({ plan }: { plan: DiagnosticsRefreshItem[] | null | undefined }) {
  if (plan === undefined) {
    return (
      <Card title="陈旧了怎么修">
        <p className="text-body text-sf-ink-3">
          后端未提供刷新计划（服务可能未重启 / 版本过旧）；时效与滞后仍以上表为准。
        </p>
      </Card>
    )
  }
  if (plan === null) {
    return (
      <Card title="陈旧了怎么修">
        <p className="text-body text-sf-warn">
          刷新计划生成失败（读不到健康数据）。这不等于「无需刷新」，请先看上面的时效表。
        </p>
      </Card>
    )
  }
  if (plan.length === 0) {
    return (
      <Card title="陈旧了怎么修">
        <p className="text-body text-sf-ink-2">
          当前没有陈旧或停更的源，无需刷新。有源变陈旧时，这里会给出对应命令。
        </p>
      </Card>
    )
  }
  return (
    <Card
      title={`陈旧了怎么修（${plan.length} 条命令）`}
      right={<span className="text-label text-sf-ink-3">只给命令，不自动执行</span>}
    >
      <div className="flow">
        {plan.map((p) => (
          <div key={p.cmd_id} className="rounded-tile border border-sf-line bg-sf-surface px-3 py-2">
            <div className="flex flex-wrap items-center gap-2 text-label">
              <span className="text-sf-ink">
                {p.mode === 'external' ? '跨仓数据' : '需联网'}
              </span>
              <span className="text-sf-ink-3">
                覆盖：{p.covers.length > 0 ? p.covers.join('、') : '—'}
              </span>
              {p.stale_sources.length > 0 ? (
                <span className="text-sf-warn">需刷新：{p.stale_sources.join('、')}</span>
              ) : null}
            </div>
            <pre className="mt-2 overflow-x-auto rounded-tile bg-sf-surface-2 px-3 py-2 text-label text-sf-ink-2 font-mono whitespace-pre-wrap break-all">
              {p.cmd.trim()}
            </pre>
            <p className="text-label text-sf-ink-3 mt-1">{p.desc}</p>
          </div>
        ))}
        <p className="text-label text-sf-ink-3">
          命令来自后端刷新注册表（与 v1 时效看板同一份）；每条都会联网抓数或写盘，
          所以这里只展示、不代跑，确认后请在仓库根手动执行。
        </p>
      </div>
    </Card>
  )
}

function SyncBody({ data }: { data: P1SyncStatus }) {
  const health = data.health
  const rows = health?.rows ?? []
  const counts = Object.entries(data.counts ?? {})

  return (
    <div className="flow">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="最近同步" value={data.run_at ?? '—'} />
        <Stat
          label="同步结果"
          value={typeof data.ok === 'boolean' ? (data.ok ? '正常' : '异常') : '—'}
        />
        <Stat
          label="运行模式"
          value={data.mode ?? '—'}
          sub={typeof data.interval_minutes === 'number' ? `每 ${data.interval_minutes} 分钟` : undefined}
        />
        <Stat label="健康检查" value={health?.status ?? '—'} />
      </div>

      {health?.message ? (
        <div
          role="status"
          className="flex items-start gap-2 rounded-tile border border-sf-line bg-sf-surface px-4 py-3 text-body text-sf-ink-2"
        >
          <span aria-hidden="true" className="mt-1.5 w-1.5 h-1.5 shrink-0 rounded-full bg-sf-accent" />
          <span>{health.message}</span>
        </div>
      ) : null}

      <Card title="同步计数与新鲜度明细">
        <p className="text-label text-sf-ink-3">
          本次计数：
          {counts.length > 0
            ? counts.map(([k, v]) => `${k} ${fmtNum(v)}`).join(' · ')
            : '原始文件未提供计数'}
          {typeof health?.age_days === 'number' ? ` · 最新信号滞后 ${health.age_days} 天` : ''}
        </p>
        {rows.length > 0 ? (
          <div className="overflow-x-auto mt-2">
            <table className="w-full text-body border-collapse">
              <caption className="sr-only">P1 各模型信号副本的最新数据日、滞后天数、结构校验与新鲜度状态</caption>
              <thead>
                <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                  <th scope="col" className="text-left py-2 pr-3 font-normal">模型</th>
                  <th scope="col" className="text-left py-2 pr-3 font-normal">最新数据日</th>
                  <th scope="col" className="text-right py-2 pr-3 font-normal">滞后天数</th>
                  <th scope="col" className="text-left py-2 pr-3 font-normal">结构校验</th>
                  <th scope="col" className="text-left py-2 font-normal">新鲜度</th>
                </tr>
              </thead>
              <tbody className="text-sf-ink-2">
                {rows.map((r) => (
                  <tr key={r.file ?? r.model_key ?? r.latest_date ?? 'row'} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                    <td className="py-1.5 pr-3">{r.model_key ?? r.file ?? '—'}</td>
                    <td className="py-1.5 pr-3 tabular-nums">{r.latest_date ?? '—'}</td>
                    <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(r.age_days)}</td>
                    <td className="py-1.5 pr-3">
                      {typeof r.structural_ok === 'boolean' ? (r.structural_ok ? '通过' : '未通过') : '—'}
                    </td>
                    <td className="py-1.5">
                      {typeof r.freshness_ok === 'boolean' ? (
                        r.freshness_ok ? (
                          <span className="text-sf-ok">达标</span>
                        ) : (
                          <span className="text-sf-warn">超 SLA</span>
                        )
                      ) : (
                        <span className="text-sf-ink-3">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-body text-sf-ink-3 mt-2">原始文件未提供逐模型明细。</p>
        )}
        <p className="text-label text-sf-ink-3 mt-2">
          数据来自 data/p1_sync_status.json；绝对路径类字段已由后端递归脱敏，本页不展示。
        </p>
      </Card>
    </div>
  )
}

function RunsBody({ data }: { data: BacktestRuns }) {
  const rows = data.runs
  return (
    <Card title={`运行记录（${rows.length} 次）`}>
      <div className="overflow-x-auto">
        <table className="w-full text-body border-collapse">
          <caption className="sr-only">
            回测运行记录，含运行编号、时间、状态、标的、策略、总收益率、最大回撤、夏普比率与交易笔数
          </caption>
          <thead>
            <tr className="text-label text-sf-ink-3 border-b border-sf-line">
              <th scope="col" className="text-left py-2 pr-3 font-normal">运行时间</th>
              <th scope="col" className="text-left py-2 pr-3 font-normal">标的 / 策略</th>
              <th scope="col" className="text-left py-2 pr-3 font-normal">状态</th>
              <th scope="col" className="text-right py-2 pr-3 font-normal">总收益%</th>
              <th scope="col" className="text-right py-2 pr-3 font-normal">最大回撤%</th>
              <th scope="col" className="text-right py-2 pr-3 font-normal">Sharpe</th>
              <th scope="col" className="text-right py-2 font-normal">交易笔数</th>
            </tr>
          </thead>
          <tbody className="text-sf-ink-2">
            {rows.map((r) => {
              const s = r.summary
              return (
                <tr key={r.run_id} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                  <td className="py-1.5 pr-3 tabular-nums" title={r.run_id}>{r.created_at ?? '—'}</td>
                  <td className="py-1.5 pr-3">
                    {s?.ticker ?? '—'} <span className="text-label text-sf-ink-3">/ {s?.strategy ?? '—'}</span>
                  </td>
                  <td className="py-1.5 pr-3">{r.status ?? '—'}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{signed(s?.total_return_pct)}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{signed(s?.max_drawdown_pct)}</td>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{signed(s?.sharpe_ratio)}</td>
                  <td className="py-1.5 text-right tabular-nums">{fmtNum(s?.trade_count)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="text-label text-sf-ink-3 mt-2">
        {`负收益与负 Sharpe 如实保留、未取绝对值；红涨绿跌沿用交易屏价格域语义。 `}
        <LeadText>回测结果不代表未来收益</LeadText>
        {`。数据来自 data/backtest_runs.json。`}
      </p>
    </Card>
  )
}

function RefreshBody({ data }: { data: DataRefreshState }) {
  return (
    <div className="flow">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="上次运行日" value={data.last_run_date ?? '—'} />
        <Stat label="运行结果" value={data.last_result ?? '—'} />
        <Stat label="今日尝试" value={fmtNum(data.attempts_today)} sub="次" />
        <Stat label="CSV 末行" value={data.last_csv_date ?? '—'} />
      </div>
      <Card title="运行明细">
        <p className="text-body text-sf-ink-2">完成时间：{data.finished_at ?? '—'}</p>
        <p className="text-label text-sf-ink-3 mt-2 font-mono break-all">
          {data.detail ?? '原始文件未提供明细'}
        </p>
        <p className="text-label text-sf-ink-3 mt-2">
          detail 为刷新脚本原始输出，未做解析或美化；数据来自 data/data_refresh_state.json。
        </p>
      </Card>
    </div>
  )
}
