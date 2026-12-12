import { useState } from 'react'
import { useDiagnostics } from '@/lib/queries'
import { probeEndpoints, mocksEnabled } from '@/api/diagnostics'
import { probeKind, sourceProbeKind } from '@/api/schemas/diagnostics'
import type { EndpointProbeResult } from '@/api/schemas/diagnostics'
import type {
  DiagnosticsFreshnessRow,
  DiagnosticsProbe,
  ShepherdHistoryHealth,
} from '@/api/schemas/diagnostics'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState, Loading } from '@/shared/ui/States'
import { fmtNum } from '@/lib/format'
import { SectionTitle, LeadText } from '@/shared/ui/EmphasisText'

/**
 * W4-D · 数据源与接口检测页（/diagnostics）——两块检测放同一页。
 *
 * ① 数据源检测：依赖/本地缓存可用性 + 各源真实数据截止日与滞后 + 四源真实网络探测。
 * ② 接口检测：对后端**动态枚举**出的只读端点逐个真实 GET，记录 HTTP 状态 / 信封 / 耗时。
 *
 * 诚实红线：
 *  - 每项检测失败都独立显示 available=false + reason，绝不把空结果包装成「全部正常」；
 *  - as_of 是真实数据截止日，不用探测时刻冒充；缺失显示「—」，不补 0；
 *  - 默认零网络（probe 需显式点击才触发）；
 *  - 开发态 MSW 会拦截请求，页面显式标注「结果为模拟响应，非真实后端连通性」；
 *  - 状态色用 sf-ok / sf-warn（状态语义），绝不误用 A 股涨跌色 ss-up / ss-down。
 */

const PROBE_LABEL: Record<string, string> = {
  L1: 'akshare', L2: 'BaoStock', L3: '新浪财经', L4: '东方财富',
}

function statusText(status: string): string {
  if (status === 'ok' || status === 'fresh') return '正常'
  // 与 lib/freshness.ts 的 freshnessLabel 同源：warn=偏旧（封顶 60%）/ stale=陈旧（封顶 40%）。
  // 旧实现把两档压成同一个「滞后」且同色，用户看不出严重度差别。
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

function statusClass(ok: boolean | null): string {
  if (ok === true) return 'text-sf-ok'
  if (ok === false) return 'text-sf-warn'
  return 'text-sf-ink-3'
}

export function DiagnosticsView() {
  const [wantProbe, setWantProbe] = useState(false)
  const [probeNonce, setProbeNonce] = useState(0)
  const [endpointResults, setEndpointResults] = useState<EndpointProbeResult[] | null>(null)
  const [probing, setProbing] = useState(false)
  const [probeError, setProbeError] = useState<string | null>(null)
  const diag = useDiagnostics(wantProbe, probeNonce)
  const mocked = mocksEnabled()

  const data = diag.data
  const endpoints = data?.endpoints ?? []
  const autoPaths = endpoints.filter((e) => e.probe_path).map((e) => e.probe_path as string)
  const skippedCount = endpoints.length - autoPaths.length
  // 未探测时为 null（页面显示「未检测」），绝不补 0 冒充「0 个成功」。
  const okEndpoints = endpointResults?.filter((r) => r.ok).length ?? null
  // 业务诚实降级单独计数：不是接口故障，但绝不并入成功数。
  const degradedCount = endpointResults?.filter((r) => probeKind(r) === 'degraded').length ?? null

  async function runEndpointProbe() {
    setProbing(true)
    setProbeError(null)
    try {
      setEndpointResults(await probeEndpoints(autoPaths))
    } catch (err) {
      setProbeError(err instanceof Error ? err.message : String(err))
      setEndpointResults([])
    } finally {
      setProbing(false)
    }
  }

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle as="h1">数据源与接口检测</SectionTitle>
        <span className="text-label text-sf-ink-3">主动检测 · 默认不触网</span>
      </div>

      {mocked ? (
        <div role="status" className="flex items-start gap-2 rounded-tile border border-sf-line bg-sf-surface px-4 py-3 text-body text-sf-ink-2">
          <span aria-hidden="true" className="mt-1.5 w-1.5 h-1.5 shrink-0 rounded-full bg-sf-warn" />
          <span>
            当前为开发 Mock 环境（MSW 已启用）：本页<strong>全部检测结果（含四源网络探测与接口检测）均为模拟数据</strong>，
            既不代表真实后端连通性，也不代表数据源通断。用 <code className="font-mono">start_frontend_v2.bat</code> 启动，
            或设 <code className="font-mono">VITE_ENABLE_MOCKS=false</code> 重启，才会连到真实后端。
          </span>
        </div>
      ) : null}

      <QueryState
        isLoading={diag.isLoading}
        isError={diag.isError}
        error={diag.error}
        isEmpty={!data}
        emptyLabel="无检测数据"
      >
        {data ? (
          <div className="flow">
            {/* ── 汇总 ── */}
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <Stat
                label="依赖与缓存"
                value={data.sources.available ? (data.sources.summary ?? '—') : '不可用'}
                sub={data.sources.available ? `探测于 ${data.sources.checked_at ?? '—'}` : '检测失败'}
              />
              <Stat
                label="数据源时效"
                value={data.freshness.available ? `${data.freshness.rows.length} 源` : '不可用'}
                sub={data.freshness.available
                  ? `正常 ${data.freshness.rows.filter((r) => r.status === 'ok').length} · 偏旧 ${data.freshness.rows.filter((r) => r.status === 'warn').length} · 陈旧 ${data.freshness.rows.filter((r) => r.status === 'stale').length}`
                  : '检测失败'}
              />
              <Stat label="只读端点" value={endpoints.length} sub={`${autoPaths.length} 个可自动探测`} />
              <Stat
                label="接口连通"
                value={endpointResults ? `${okEndpoints}/${endpointResults.length}` : '未检测'}
                sub={endpointResults && degradedCount !== null
                  ? `本次真实 GET 结果 · 业务降级 ${degradedCount} 项（非接口故障）`
                  : '点击「开始检测」'}
              />
            </div>

            {/* ── ① 数据源检测 ── */}
            <section className="flow" aria-labelledby="diag-sources-title">
              <h2 id="diag-sources-title" className="text-title font-medium text-sf-ink-2">① 数据源检测</h2>

              <Card title="依赖与本地缓存" right={
                <span className="text-label text-sf-ink-3">只读探测 · 不触网</span>
              }>
                {data.sources.available ? (
                  <div className="overflow-x-auto">
                    <table className="w-full text-body border-collapse">
                      <caption className="sr-only">各数据源依赖可用性与本地缓存状态</caption>
                      <thead>
                        <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                          <th scope="col" className="text-left py-2 pr-3 font-normal">数据源</th>
                          <th scope="col" className="text-left py-2 pr-3 font-normal">状态</th>
                          <th scope="col" className="text-left py-2 pr-3 font-normal">明细</th>
                          <th scope="col" className="text-left py-2 font-normal">缓存表行数</th>
                        </tr>
                      </thead>
                      <tbody className="text-sf-ink-2">
                        {data.sources.items.length > 0 ? data.sources.items.map((it) => (
                          <tr key={it.key} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                            <td className="py-1.5 pr-3">{it.label}</td>
                            <td className={`py-1.5 pr-3 ${statusClass(it.ok)}`}>{it.ok ? '可用' : '不可用'}</td>
                            <td className="py-1.5 pr-3 text-sf-ink-3">{it.detail ?? '—'}</td>
                            <td className="py-1.5 text-sf-ink-3 tabular-nums">
                              {it.tables && Object.keys(it.tables).length > 0
                                ? Object.entries(it.tables).map(([k, v]) => `${k} ${fmtNum(v)}`).join(' · ')
                                : '—'}
                            </td>
                          </tr>
                        )) : (
                          <tr><td colSpan={4} className="py-3 text-sf-ink-3">未提供逐源明细</td></tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="text-body text-sf-warn">检测不可用：{data.sources.reason ?? '未知原因'}</p>
                )}
              </Card>

              <Card title="各数据源时效" right={
                <span className="text-label text-sf-ink-3">真实数据截止日</span>
              }>
                {data.freshness.available ? (
                  <FreshnessTable rows={data.freshness.rows} />
                ) : (
                  <p className="text-body text-sf-warn">检测不可用：{data.freshness.reason ?? '未知原因'}</p>
                )}
              </Card>

              <Card
                title={mocked ? '四源网络探测（模拟数据）' : '四源真实网络探测'}
                right={
                  <button
                    type="button"
                    onClick={() => { setWantProbe(true); setProbeNonce((n) => n + 1) }}
                    disabled={diag.isFetching}
                    className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-label text-sf-ink hover:border-sf-accent transition-colors disabled:opacity-50"
                  >
                    {diag.isFetching
                      ? '探测中…'
                      : mocked
                        ? (wantProbe ? '重新查看模拟结果' : '查看模拟探测结果')
                        : (wantProbe ? '重新探测' : '开始真实网络探测')}
                  </button>
                }
              >
                <p className="text-label text-sf-ink-3 mb-2">
                  {mocked
                    ? '当前为 Mock 环境：点击只会读取 MSW 夹具里的模拟结果，不会发出任何真实网络请求；下方通断与耗时均不代表真实数据源状态。'
                    : '默认不触网；点击后后端对 akshare / BaoStock / 新浪 / 东方财富各发一次真实日线请求（约数秒），如实报告通断与耗时。'}
                </p>
                <p className="text-label text-sf-ink-3 mb-3">
                  结论分三态：「通」（拿到有效 K 线）、「无数据」（请求已完成但源返回空，非网络故障）、
                  「不通」（连接失败或异常，明细带真实原因）。注意 akshare 与东方财富共用东方财富行情接口
                  （push2his.eastmoney.com），两者同时失败可能只是同一个上游故障，四源并非四个独立上游。
                </p>
                {mocked && data.probe !== null ? (
                  <p role="note" className="text-label text-sf-warn mb-2">
                    以下四源结果来自 MSW 模拟夹具，并非真实探网数据。
                  </p>
                ) : null}
                <ProbeBody probe={data.probe} pending={diag.isFetching && wantProbe} mocked={mocked} />
              </Card>
            </section>

            {/* ── ② 接口检测 ── */}
            <section className="flow" aria-labelledby="diag-api-title">
              <h2 id="diag-api-title" className="text-title font-medium text-sf-ink-2">② 接口检测</h2>
              <Card
                title="只读端点连通性"
                right={
                  <button
                    type="button"
                    onClick={runEndpointProbe}
                    disabled={probing || autoPaths.length === 0}
                    className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-label text-sf-ink hover:border-sf-accent transition-colors disabled:opacity-50"
                  >
                    {probing ? '检测中…' : endpointResults ? '重新检测' : '开始检测'}
                  </button>
                }
              >
                <p className="text-label text-sf-ink-3">
                  端点清单由后端从 Flask 路由表动态枚举（共 {endpoints.length} 个，其中 {skippedCount} 个需参数（路径或 query）、跳过自动探测）。
                  检测对每个可探测端点发起真实 GET，记录 HTTP 状态、信封 status/code 与往返耗时；并发上限 4、单请求硬超时 8 秒。
                  {` 「业务降级」指后端如实返回无数据/样本不足/计算不可用（HTTP 200 + status=error），`}
                  <LeadText>不是接口故障，但仍不计入成功数</LeadText>
                  {`。`}
                </p>
                {probeError ? <p className="text-body text-sf-warn mt-2">检测异常：{probeError}</p> : null}
                {endpointResults && endpointResults.length > 0 ? (
                  <div className="overflow-x-auto mt-3">
                    <table className="w-full text-body border-collapse">
                      <caption className="sr-only">只读端点真实 GET 探测结果</caption>
                      <thead>
                        <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                          <th scope="col" className="text-left py-2 pr-3 font-normal">端点</th>
                          <th scope="col" className="text-left py-2 pr-3 font-normal">HTTP</th>
                          <th scope="col" className="text-left py-2 pr-3 font-normal">信封</th>
                          <th scope="col" className="text-right py-2 pr-3 font-normal">耗时</th>
                          <th scope="col" className="text-left py-2 font-normal">结论</th>
                        </tr>
                      </thead>
                      <tbody className="text-sf-ink-2">
                        {endpointResults.map((r) => (
                          <tr key={r.path} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
                            <td className="py-1.5 pr-3 font-mono text-label break-all">{r.path}</td>
                            <td className="py-1.5 pr-3 tabular-nums">{r.httpStatus ?? '—'}</td>
                            <td className="py-1.5 pr-3">{r.envelopeStatus ?? '—'}{r.envelopeCode ? ` · ${r.envelopeCode}` : ''}</td>
                            <td className="py-1.5 pr-3 text-right tabular-nums">
                              {r.latencyMs === null ? '—' : `${r.latencyMs} ms`}
                            </td>
                            <td className={`py-1.5 ${statusClass(r.ok)}`}>
                              {r.ok ? '正常' : r.detail}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : endpointResults ? (
                  <p className="text-body text-sf-ink-3 mt-3">没有可自动探测的端点。</p>
                ) : (
                  <p className="text-body text-sf-ink-3 mt-3">尚未检测。点击「开始检测」对 {autoPaths.length} 个端点发起真实请求。</p>
                )}
                {skippedCount > 0 ? (
                  <p className="text-label text-sf-ink-3 mt-2">
                    跳过（需参数）：{endpoints.filter((e) => e.needs_params).map((e) => e.path).join(' · ')}
                  </p>
                ) : null}
              </Card>
            </section>

            {/* ── ③ 牧羊人历史完整性（T-1286）── */}
            <section className="flow" aria-labelledby="diag-shepherd-title">
              <h2 id="diag-shepherd-title" className="text-title font-medium text-sf-ink-2">
                ③ 牧羊人历史完整性
              </h2>
              <ShepherdHistoryBody data={data.shepherd_history} />
            </section>

            <p className="text-label text-sf-ink-3">{data.note}</p>
          </div>
        ) : null}
      </QueryState>
    </div>
  )
}

function FreshnessTable({ rows }: { rows: DiagnosticsFreshnessRow[] }) {
  if (rows.length === 0) return <p className="text-body text-sf-ink-3">原始文件未提供逐源时效明细。</p>
  return (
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
            <tr key={r.key} className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2">
              <td className="py-1.5 pr-3">{r.name}</td>
              <td className="py-1.5 pr-3 tabular-nums">{r.as_of ?? '—'}</td>
              <td className="py-1.5 pr-3 text-right tabular-nums">{fmtNum(r.lag_days)}</td>
              <td className={`py-1.5 ${freshnessClass(r.status)}`}>{statusText(r.status)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ProbeBody({ probe, pending, mocked }: { probe: DiagnosticsProbe; pending: boolean; mocked: boolean }) {
  if (pending) return <Loading label="正在真实探网，请稍候…" />
  if (probe === null) return <p className="text-body text-sf-ink-3">尚未探测（默认零网络）。</p>
  if (!probe.available) {
    return <p className="text-body text-sf-warn">探测不可用：{probe.reason ?? '未知原因'}</p>
  }
  if (probe.levels.length === 0) return <p className="text-body text-sf-ink-3">探测未返回任何结果。</p>
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
      {probe.levels.map((lv) => {
        const kind = sourceProbeKind(lv)
        const label = kind === 'ok' ? '通' : kind === 'no_data' ? '无数据' : '不通'
        const tone = kind === 'ok' ? 'text-sf-ok' : kind === 'no_data' ? 'text-sf-warn' : 'text-sf-danger'
        return (
          <div key={lv.level} className="rounded-tile bg-sf-surface-2 border border-sf-line px-3.5 py-3">
            <div className="text-label text-sf-ink-3">
              {PROBE_LABEL[lv.level] ?? lv.level}
              {mocked ? <span className="ml-1 text-sf-warn">· 模拟</span> : null}
            </div>
            <div className={`text-kpi font-semibold leading-tight mt-0.5 ${tone}`}>
              {label}
            </div>
            <div className="text-label text-sf-ink-3 mt-1 tabular-nums">
              {lv.latency_ms === null || lv.latency_ms < 0 ? '—' : `${lv.latency_ms} ms`}
            </div>
            <div className="text-label text-sf-ink-3 mt-1 break-all" title={lv.detail ?? undefined}>
              {lv.detail ?? '—'}
            </div>
          </div>
        )
      })}
    </div>
  )
}

/** 牧羊人历史主档完整性（T-1286）：主档 vs git 镜像一致性 + 最近一次历史值漂移。 */
function ShepherdHistoryBody({ data }: { data: ShepherdHistoryHealth | null | undefined }) {
  if (!data) {
    return (
      <Card title="历史主档与镜像">
        <p className="text-body text-sf-ink-3">
          后端未提供该字段（当前部署版本早于本页），无法判断主档与镜像是否一致——不显示为「正常」。
        </p>
      </Card>
    )
  }
  if (!data.available) {
    return (
      <Card title="历史主档与镜像">
        <p className="text-body text-sf-warn">{data.reason ?? '主档与镜像均不可读'}</p>
      </Card>
    )
  }

  const syncText =
    data.synced === true ? '一致' : data.synced === false ? '不一致' : '无法判定'
  const syncClass =
    data.synced === true ? 'text-sf-ok' : data.synced === false ? 'text-sf-danger' : 'text-sf-ink-3'
  const drift = data.drift
  const items = drift?.items ?? []

  return (
    <div className="flow">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat
          label="主档行数"
          value={data.csv?.rows ?? '—'}
          sub={data.csv?.last_date ?? '末行日期未知'}
        />
        <Stat
          label="镜像行数"
          value={data.mirror?.rows ?? '—'}
          sub={data.mirror?.last_date ?? '末行日期未知'}
        />
        <Stat
          label="主档与镜像"
          value={<span className={syncClass}>{syncText}</span>}
          sub="data 不入 git，镜像是唯一耐久副本"
        />
        <Stat
          label="最近漂移"
          value={drift?.count === null || drift?.count === undefined ? '—' : drift.count}
          sub={drift?.checked_at ? `检出 ${drift.checked_at}` : '尚无记录'}
        />
      </div>

      <Card
        title="历史值漂移记录"
        right={<span className="text-label text-sf-ink-3">只告警 · 默认不覆盖已定值</span>}
      >
        {items.length === 0 ? (
          <p className="text-body text-sf-ink-3">
            {drift
              ? '最近一次刷新与基表重叠日期无数值漂移。'
              : '尚无漂移记录（新版刷新脚本落盘后才有）。'}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-body border-collapse">
              <caption className="sr-only">
                历史值漂移记录，含数据日期、指标列、原值、刷新值与本轮相对变化幅度
              </caption>
              <thead>
                <tr className="text-label text-sf-ink-3 border-b border-sf-line">
                  <th scope="col" className="text-left py-2 pr-3 font-normal">数据日期</th>
                  <th scope="col" className="text-left py-2 pr-3 font-normal">指标</th>
                  <th scope="col" className="text-right py-2 pr-3 font-normal">基表原值</th>
                  <th scope="col" className="text-right py-2 pr-3 font-normal">本次刷新值</th>
                  <th scope="col" className="text-right py-2 font-normal">相对变化</th>
                </tr>
              </thead>
              <tbody className="text-sf-ink-2">
                {items.map((it) => (
                  <tr
                    key={`${it.date}-${it.column}`}
                    className="border-b border-sf-line last:border-0 hover:bg-sf-surface-2"
                  >
                    <td className="py-1.5 pr-3 tabular-nums">{it.date}</td>
                    <td className="py-1.5 pr-3 font-mono text-label">{it.column}</td>
                    <td className="py-1.5 pr-3 text-right tabular-nums">{it.old}</td>
                    <td className="py-1.5 pr-3 text-right tabular-nums">{it.new}</td>
                    <td className="py-1.5 text-right tabular-nums">{(it.rel * 100).toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="text-label text-sf-ink-3 mt-2">
          漂移来自数据源重拉（同一历史日多次拉取可能不同），刷新默认不覆盖已定值；记录由
          scripts/refresh_shepherd_history_recent.py 落盘到 data/shepherd_drift_log.json。
        </p>
      </Card>
    </div>
  )
}
