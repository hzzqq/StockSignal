import { useState, type FormEvent } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  getNlScreenPresets,
  postNlScreenPreset,
  deleteNlScreenPresets,
} from '@/api/nlExecute'
import { useNlScreenExecute } from '@/lib/queries/screener'
import { Card } from '@/shared/ui/Card'
import { Button } from '@/shared/ui/Button'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'
import { Select } from '@/shared/ui/Field'
import { fmtNum } from '@/lib/format'

/**
 * 81 自然语言选股 · 执行筛选（parity D，挂 /stock/screener 语义解析卡之下）。
 *
 * 诚实红线（照 v1 口径）：
 *  - 执行依赖联网取数（local_api / akspot / all 三级降级）；候选池取不到 → available=false
 *    + reason 原文透出（离线环境本就只展示解析，这是能力边界不是故障）；
 *  - 结果是真实筛选行，绝不伪造；二道闸排雷异常降级放行时如实标注 note。
 *
 * 方案保存/清空（B3，对接 A4-T3 presets 端点）：
 *  - 方案存档为全局共享 JSON 文件，非账号隔离——UI 如实标注后端 note 语义；
 *  - saved=false / cleared=-1 是后端 200 包裹的真实失败，如实呈现不洗成成功；
 *  - 清空为危险操作，走两步确认（参考 VoiceEvents 惯例）。
 *  hooks 就地声明（lib/queries/screener.ts 不在本批次写集内，避免并行冲突）。
 */
const LABEL_CLS = 'block text-label text-sf-ink-3'
const INPUT_CLS =
  'mt-1 rounded-tile border border-sf-line bg-sf-surface px-2.5 py-1.5 text-body text-sf-ink outline-none focus:border-sf-accent'
const SCOPES = [
  { value: 'local_api', label: '本地 API 池' },
  { value: 'akspot', label: '实时行情快照' },
  { value: 'all', label: '三级降级（本地→实时→自选）' },
] as const
const PRESETS_KEY = ['nl-screen-presets'] as const
/** 与后端 _GLOBAL_NOTE 同语义；note 取不到（读取失败）时也如实标注。 */
const GLOBAL_SHARED_NOTE = '全局共享，非账号隔离'

function errText(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

export function NlExecutePanel() {
  const [query, setQuery] = useState('创业板 市盈率<30 前10')
  const [scope, setScope] = useState<(typeof SCOPES)[number]['value']>('all')
  const [customCodes, setCustomCodes] = useState('')
  const ex = useNlScreenExecute()

  // ── 方案保存/清空（B3）──
  const qc = useQueryClient()
  const presets = useQuery({
    queryKey: PRESETS_KEY,
    queryFn: () => getNlScreenPresets(),
    retry: false,
  })
  const refreshPresets = () => void qc.invalidateQueries({ queryKey: PRESETS_KEY })
  const savePreset = useMutation({
    mutationFn: (q: string) => postNlScreenPreset(q),
    onSuccess: refreshPresets,
  })
  const clearPresets = useMutation({
    mutationFn: () => deleteNlScreenPresets(),
    onSuccess: refreshPresets,
  })
  const [confirmClear, setConfirmClear] = useState(false)

  function submit(e: FormEvent) {
    e.preventDefault()
    if (!query.trim()) return
    ex.reset()
    ex.mutate({
      query: query.trim(),
      scope,
      custom_codes: customCodes.trim() || undefined,
    })
  }

  const d = ex.data
  // 候选池取不到且报错指向自定义代码为空时，给出可操作引导：灰字是示例，需用户真正键入。
  const poolHint =
    !!d && !d.available && /候选池获取失败|未提供或解析后为空/.test(d.reason ?? '')

  return (
    <Card title="自然语言选股 · 执行筛选（81 页执行链路，需联网取候选池）">
      <form onSubmit={submit} className="space-y-3">
        <label className={LABEL_CLS}>
          选股意图（大白话）
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="自然语言执行条件"
            placeholder="例：创业板 市盈率<30 且 营收增长>20% 剔除ST 前10"
            className={`${INPUT_CLS} w-full`}
          />
        </label>
        <div className="grid gap-3 sm:grid-cols-2">
          <Select
            label="候选池"
            aria-label="候选池来源"
            value={scope}
            onChange={(e) => setScope(e.target.value as typeof scope)}
          >
            {SCOPES.map((s) => (
              <option key={s.value} value={s.value}>{s.label}</option>
            ))}
          </Select>
          <label className={LABEL_CLS}>
            自定义代码池（可选，逗号分隔 6 位代码）
            <input
              aria-label="自定义代码池"
              value={customCodes}
              onChange={(e) => setCustomCodes(e.target.value)}
              placeholder="例如：600519,000001（请实际输入）"
              className={INPUT_CLS}
            />
          </label>
        </div>
        <Button type="submit" variant="primary" size="sm" disabled={!query.trim() || ex.isPending}>
          {ex.isPending ? '执行中…' : '🚀 执行筛选'}
        </Button>
        {ex.isError && (
          <p className="text-label text-sf-danger">执行请求失败：{errText(ex.error)}</p>
        )}
      </form>

      {/* ── 已保存选股方案（B3）：全局共享、非账号隔离，如实标注 ── */}
      <div
        data-testid="nl-presets-section"
        className="mt-3 space-y-2 rounded-tile border border-sf-line p-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-label text-sf-ink-3">
            已保存选股方案{presets.data ? `（${presets.data.count} 条）` : ''}
            ：{presets.data?.note ?? GLOBAL_SHARED_NOTE}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              data-testid="nl-preset-save"
              disabled={!query.trim() || savePreset.isPending}
              onClick={() => savePreset.mutate(query.trim())}
            >
              {savePreset.isPending ? '保存中…' : '💾 保存为方案'}
            </Button>
            {confirmClear ? (
              <>
                <Button
                  type="button"
                  variant="danger"
                  size="sm"
                  data-testid="nl-preset-clear-confirm"
                  disabled={clearPresets.isPending}
                  onClick={() =>
                    clearPresets.mutate(undefined, { onSettled: () => setConfirmClear(false) })
                  }
                >
                  {clearPresets.isPending ? '清空中…' : '确认清空全部方案'}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  data-testid="nl-preset-clear-cancel"
                  disabled={clearPresets.isPending}
                  onClick={() => setConfirmClear(false)}
                >
                  取消
                </Button>
              </>
            ) : (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                data-testid="nl-preset-clear"
                disabled={presets.isLoading || clearPresets.isPending}
                onClick={() => setConfirmClear(true)}
              >
                🗑 清空方案
              </Button>
            )}
          </div>
        </div>
        {/* 清空确认的上下文说明：全局共享意味着影响所有使用者，不是当前账号私有数据。 */}
        {confirmClear && (
          <p className="text-label text-sf-warn">
            清空将删除{presets.data?.count ?? '全部'}条已保存方案（{presets.data?.note ?? GLOBAL_SHARED_NOTE}），不可恢复。
          </p>
        )}
        {savePreset.isError && (
          <p className="text-label text-sf-danger">保存方案请求失败：{errText(savePreset.error)}</p>
        )}
        {savePreset.data && !savePreset.data.saved && (
          <p data-testid="nl-preset-save-failed" className="text-label text-sf-danger">
            保存失败：选股方案未能落盘（全局共享，非账号隔离）
          </p>
        )}
        {clearPresets.isError && (
          <p className="text-label text-sf-danger">清空方案请求失败：{errText(clearPresets.error)}</p>
        )}
        {clearPresets.data && clearPresets.data.cleared < 0 && (
          <p data-testid="nl-preset-clear-failed" className="text-label text-sf-danger">
            清空失败：选股方案存档清除失败（全局共享，非账号隔离）
          </p>
        )}
        {clearPresets.data && clearPresets.data.cleared >= 0 && (
          <p className="text-label text-sf-ink-2">
            已清空 {clearPresets.data.cleared} 条方案{clearPresets.data.cleared === 0 ? '（存档本为空或文件缺失，如实为 0）' : ''}。
          </p>
        )}
        {presets.isError ? (
          <p className="text-label text-sf-danger">方案读取失败：{errText(presets.error)}</p>
        ) : presets.data && presets.data.presets.length > 0 ? (
          <ul className="space-y-1" aria-label="已保存选股方案列表">
            {presets.data.presets.map((p, i) => (
              <li key={`${p.ts ?? ''}-${i}`}>
                <button
                  type="button"
                  className="w-full rounded-tile border border-sf-line bg-sf-surface-2 px-2.5 py-1.5 text-left text-body text-sf-ink-2 hover:bg-sf-surface focus:border-sf-accent"
                  onClick={() => setQuery(p.query)}
                  title="点击回填到选股意图输入框"
                >
                  <span className="text-label text-sf-ink-3">{p.ts ?? '—'}</span>
                  <span className="ml-2">{p.query}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : presets.data ? (
          <p className="text-label text-sf-ink-3">暂无已保存方案（不伪造列表）。</p>
        ) : (
          <p className="text-label text-sf-ink-3">方案读取中…</p>
        )}
      </div>

      {d && !d.available && (
        <div className="mt-3 space-y-1 rounded-tile border border-sf-line p-3">
          <p className="text-label text-sf-danger">本次执行未产出结果</p>
          <p className="text-label text-sf-ink-2">{d.reason ?? '后端未返回原因'}</p>
          {poolHint && (
            <p data-testid="nl-execute-pool-hint" className="text-label text-sf-warn">
              自定义代码池输入框中的灰字（如 600519,000001）只是示例格式，并非已填代码。
              请在该框中实际键入 6 位代码（多个用逗号分隔）后重试；或先配置自选股 / 确保联网。
            </p>
          )}
          {d.spec && d.spec.unparsed.length > 0 && (
            <p className="text-label text-sf-ink-3">未理解词：{d.spec.unparsed.join('；')}</p>
          )}
        </div>
      )}

      {d?.available && (
        <div className="mt-3 space-y-3">
          <p className="text-label text-sf-ink-2">
            候选池 {d.n_universe} → 条件命中 {d.n_matched} → 二道闸排雷后 {d.rows.length} 行
            （耗时 {d.elapsed_ms}ms{d.source_used ? `，来源 ${d.source_used}` : ''}）
          </p>
          {d.gated_out.count > 0 && (
            <p className="text-label text-sf-warn">
              二道闸排除 {d.gated_out.count} 只
              {d.gated_out.items.length > 0 &&
                `：${d.gated_out.items
                  .map((k) => `${String(k.name ?? k.code)}(${String(k.code ?? '')})`)
                  .join('、')}`}
            </p>
          )}
          {d.gated_out.note && (
            <p className="text-label text-sf-warn">{d.gated_out.note}</p>
          )}
          {d.spec && d.spec.unparsed.length > 0 && (
            <p className="text-label text-sf-ink-3">未理解词已如实标注：{d.spec.unparsed.join('；')}</p>
          )}
          {d.rows.length === 0 ? (
            <p className="text-xs text-sf-ink-3">条件命中为空（或全部被二道闸排除），不伪造结果行。</p>
          ) : (
            /* 结果明细动辄数十行，默认折叠为一行摘要；候选池/命中/排雷统计与空态提示留在折叠卡外，不被藏匿。 */
            <CollapsibleCard
              title="执行结果明细"
              summary={`命中 ${d.rows.length} 条`}
              defaultOpen={false}
            >
              <NlRowsTable rows={d.rows} />
            </CollapsibleCard>
          )}
          <p className="text-xs text-sf-ink-3">{d.note ?? ''}</p>
        </div>
      )}
    </Card>
  )
}

/** 动态中文列名来自后端原始记录；NaN 已由后端转 null，fmtNum 显示「—」。 */
function NlRowsTable({ rows }: { rows: Record<string, unknown>[] }) {
  const cols = rows.length > 0 ? Object.keys(rows[0]) : []
  return (
    <div className="max-h-80 overflow-auto rounded-tile border border-sf-line">
      <table className="w-full text-body">
        <caption className="sr-only">自然语言选股执行结果，列名来自后端原始记录</caption>
        <thead className="sticky top-0 bg-sf-surface">
          <tr className="text-label text-sf-ink-3 text-left">
            {cols.map((c) => (
              <th key={c} className="py-1 px-2 font-normal">{c}</th>
            ))}
          </tr>
        </thead>
        <tbody className="text-sf-ink-2">
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-sf-line hover:bg-sf-surface-2">
              {cols.map((c) => (
                <td key={c} className="py-1 px-2 tabular-nums">{fmtNum(r[c])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
