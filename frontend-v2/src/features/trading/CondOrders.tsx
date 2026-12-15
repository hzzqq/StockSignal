import { useState } from 'react'
import type { CondOrder } from '@/api/schemas/read'
import {
  useCondOrders,
  useCreateCondOrder,
  useDeleteCondOrder,
  useRealAccount,
  useScanCondOrders,
  useToggleCondOrder,
} from '@/lib/queries/realTrading'
import { Card } from '@/shared/ui/Card'
import { QueryState } from '@/shared/ui/States'
import { AutoRefreshBar } from '@/shared/ui/AutoRefresh'

/**
 * 44 智能条件单（v1 → v2 迁移，2026-12-06 老板明确授权接入真实下单）。
 *
 * 触发类型：单股/全市场融资买入额阈值、MA5 上穿/跌破。
 * 触发后按账户当前模式（sim/live）下单——live 时会触发真实资金委托。
 * 前端不使用本地日期兜底；到期判断与扫描全部由后端完成。
 */

const TRIGGERS: Array<{ key: string; label: string }> = [
  { key: 'margin_stock', label: '单股融资买入额 ≥ 阈值（万元）' },
  { key: 'margin_market', label: '全市场融资买入额 ≥ 阈值（亿元）' },
  { key: 'ma5_break_up', label: '沿 5 日均线上涨突破（上穿 MA5）' },
  { key: 'ma5_break_down', label: '沿 5 日均线下跌破位（跌破 MA5）' },
]
const STATUS: Record<string, string> = {
  pending: '待触发', triggered: '已触发待成交', filled: '已成交',
  failed: '触发失败', cancelled: '已撤销', expired: '已过期',
}
const TRIGGER_LABEL: Record<string, string> = Object.fromEntries(TRIGGERS.map((t) => [t.key, t.label]))

function sideColor(action: string): string | undefined {
  if (action === 'buy') return 'var(--ss-up-ink)'
  if (action === 'sell') return 'var(--ss-down-ink)'
  return undefined
}

export function CondOrders() {
  const list = useCondOrders()
  const acc = useRealAccount()
  const create = useCreateCondOrder()
  const toggle = useToggleCondOrder()
  const remove = useDeleteCondOrder()
  const scan = useScanCondOrders()

  const [code, setCode] = useState('600519')
  const [triggerType, setTriggerType] = useState('margin_stock')
  const [action, setAction] = useState<'buy' | 'sell'>('buy')
  const [threshold, setThreshold] = useState(5000)
  const [confirmPct, setConfirmPct] = useState(0)
  const [quantity, setQuantity] = useState(100)
  const [expireDate, setExpireDate] = useState('')
  const [confirmedCreateSig, setConfirmedCreateSig] = useState<string | null>(null)
  const [scanArmedSig, setScanArmedSig] = useState<string | null>(null)
  const [confirmDel, setConfirmDel] = useState<number | null>(null)

  const accData = acc.data ?? null
  const accountReady = accData !== null
  const isLive = accData !== null && accData.live_mode === true && accData.broker_type !== 'sim'
  const accountLoading = !!acc.isLoading
  const accountError = !!acc.isError
  const accountSig = `${isLive}|${accData?.broker_type ?? ''}|${accData?.live_mode ?? ''}`
  const codeOk = /^\d{6}$/.test(code.trim())
  const qtyOk = Number.isInteger(quantity) && quantity > 0 && quantity % 100 === 0
  const paramOk = triggerType === 'margin_stock' || triggerType === 'margin_market'
    ? threshold > 0
    : confirmPct >= 0
  // 确认签名包含账户模式与全部下单字段：任一字段或模式变化都会自动失效，无需手动重置。
  const formSig = `${accountSig}|${code.trim()}|${triggerType}|${action}|${threshold}|${confirmPct}|${quantity}|${expireDate.trim()}`
  const createConfirmed = isLive && confirmedCreateSig === formSig
  const canCreate = accountReady && codeOk && qtyOk && paramOk && (!isLive || createConfirmed) && !create.isPending
  const scanArmed = isLive && scanArmedSig === accountSig

  const submit = () => {
    if (!canCreate) return
    const params: Record<string, number> = triggerType === 'margin_stock' || triggerType === 'margin_market'
      ? { threshold }
      : { confirm_pct: confirmPct }
    create.mutate(
      {
        stock_code: code.trim(),
        trigger_type: triggerType as 'margin_stock' | 'margin_market' | 'ma5_break_up' | 'ma5_break_down',
        action,
        trigger_params: params,
        quantity,
        expire_date: expireDate.trim() || null,
      },
      { onSuccess: () => { setCode('600519'); setConfirmedCreateSig(null) } },
    )
  }

  const runScan = () => {
    if (!accountReady) return
    if (isLive && !scanArmed) {
      setScanArmedSig(accountSig)
      return
    }
    scan.mutate(undefined, { onSettled: () => setScanArmedSig(null) })
  }

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">智能条件单</h1>
        <span className="text-label text-sf-ink-3">
          数据源 /cond-orders（交易时段后台扫描 + 可手动扫描）
        </span>
      </div>
      <AutoRefreshBar />
      <div role="alert" className="rounded-tile border border-sf-warn bg-sf-surface px-3 py-2 text-body text-sf-warn">
        {accountLoading
          ? '账户模式加载中：暂不能创建或扫描条件单。'
          : accountError
            ? '账户模式加载失败：为避免误判模拟/实盘，暂不能创建或扫描条件单。'
            : !accountReady
              ? '账户模式未知：暂不能创建或扫描条件单，请先到「实盘交易」确认账户。'
              : isLive
                ? '当前为实盘，将触发真实资金委托。'
                : '当前为模拟账本，仅虚拟撮合。'}
        条件单创建后由后台调度器在交易时段自动扫描。
      </div>

      <Card title="新建条件单">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <label className="text-label text-sf-ink-3">
            触发后交易的股票
            <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="6 位代码"
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums" />
          </label>
          <label className="text-label text-sf-ink-3">
            触发条件
            <select value={triggerType} onChange={(e) => setTriggerType(e.target.value)}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink">
              {TRIGGERS.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
            </select>
          </label>
          <label className="text-label text-sf-ink-3">
            触发动作
            <select value={action} onChange={(e) => setAction(e.target.value as 'buy' | 'sell')}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink">
              <option value="buy">买入 ▲</option>
              <option value="sell">卖出 ▼</option>
            </select>
          </label>
          <label className="text-label text-sf-ink-3">
            数量（股，100 的整数倍）
            <input type="number" min={100} step={100} value={quantity}
              onChange={(e) => setQuantity(Number(e.target.value))}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums" />
          </label>
          {triggerType === 'margin_stock' || triggerType === 'margin_market' ? (
            <label className="text-label text-sf-ink-3">
              融资买入额阈值（{triggerType === 'margin_stock' ? '万元' : '亿元'}）
              <input type="number" min={0} step={0.1} value={threshold}
                onChange={(e) => setThreshold(Number(e.target.value))}
                className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums" />
            </label>
          ) : (
            <label className="text-label text-sf-ink-3">
              突破确认幅度（%）
              <input type="number" min={0} max={10} step={0.1} value={confirmPct}
                onChange={(e) => setConfirmPct(Number(e.target.value))}
                className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums" />
            </label>
          )}
          <label className="text-label text-sf-ink-3">
            到期日（可选，YYYY-MM-DD）
            <input value={expireDate} onChange={(e) => setExpireDate(e.target.value)} placeholder="2026-12-31"
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums" />
          </label>
        </div>
        {!codeOk && <div className="mt-1 text-label text-sf-warn">股票代码须为 6 位数字。</div>}
        {!qtyOk && <div className="mt-1 text-label text-sf-warn">数量须为 100 的正整数倍。</div>}
        {!paramOk && <div className="mt-1 text-label text-sf-warn">阈值须为正数。</div>}
        {isLive && (
          <label className="mt-3 flex items-center gap-2 text-label text-sf-warn">
            <input
              type="checkbox"
              checked={createConfirmed}
              onChange={(e) => setConfirmedCreateSig(e.target.checked ? formSig : null)}
            />
            我确认这是实盘条件单，触发后将用真实资金下单
          </label>
        )}
        <button type="button" onClick={submit} disabled={!canCreate}
          className="mt-3 rounded-tile border border-sf-accent bg-sf-surface-2 px-4 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50">
          {create.isPending ? '创建中…' : '创建条件单'}
        </button>
        {create.error && <div role="alert" className="mt-2 text-body text-sf-warn">创建失败：{create.error.message}</div>}
        {create.data && <div className="mt-2 text-body text-sf-ink-2">已创建条件单 #{create.data.id}</div>}
      </Card>

      <Card title="条件单列表">
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <button type="button" onClick={runScan} disabled={!accountReady || scan.isPending}
            className="rounded-tile border border-sf-line px-3 py-1.5 text-body text-sf-ink-2 hover:border-sf-accent disabled:opacity-50">
            {scan.isPending ? '扫描中…' : scanArmed ? '确认扫描（实盘将触发真实委托）' : '立即扫描一轮'}
          </button>
          {scanArmed && (
            <span role="status" className="text-label text-sf-warn">
              再次点击将立即扫描；实盘账户可能触发真实委托。
            </span>
          )}
          <span className="text-label text-sf-ink-3">
            调度器交易时段自动扫描；手动扫描会立即检查全部待触发条件单。
          </span>
        </div>
        {scan.data && (
          <div className="mb-2 text-label text-sf-ink-2">
            扫描完成：检查 {scan.data.checked} · 触发 {scan.data.triggered} · 成交 {scan.data.filled} · 失败 {scan.data.failed} · 过期 {scan.data.expired}
          </div>
        )}
        {scan.error && <div role="alert" className="mb-2 text-body text-sf-warn">扫描失败：{scan.error.message}</div>}

        <QueryState
          isLoading={list.isLoading}
          isError={list.isError}
          error={list.error}
          isEmpty={list.data?.length === 0}
          emptyLabel="暂无条件单"
          emptyHint="在上方新建融资阈值或 MA5 突破/破位条件单"
          onRetry={() => list.refetch()}
          retrying={list.isRefetching}
        >
          {list.data && list.data.length > 0 ? (
            <div className="flow">
              {list.data.map((c: CondOrder) => (
                <CondRow
                  key={c.id}
                  order={c}
                  confirming={confirmDel === c.id}
                  onAskDelete={() => setConfirmDel(c.id)}
                  onCancelDelete={() => setConfirmDel(null)}
                  onConfirmDelete={() => remove.mutate(c.id, { onSettled: () => setConfirmDel(null) })}
                  onToggle={() => toggle.mutate({ id: c.id, active: !c.active })}
                />
              ))}
            </div>
          ) : null}
        </QueryState>
        {(toggle.error || remove.error) && (
          <div role="alert" className="mt-2 text-body text-sf-warn">
            操作失败：{(toggle.error ?? remove.error)?.message}
          </div>
        )}
      </Card>
    </div>
  )
}

function CondRow({
  order,
  confirming,
  onAskDelete,
  onCancelDelete,
  onConfirmDelete,
  onToggle,
}: {
  order: CondOrder
  confirming: boolean
  onAskDelete: () => void
  onCancelDelete: () => void
  onConfirmDelete: () => void
  onToggle: () => void
}) {
  const p = order.trigger_params
  const desc = order.trigger_type === 'margin_stock' || order.trigger_type === 'margin_market'
    ? `融资买入额 ≥ ${String(p.threshold ?? '—')} ${order.trigger_type === 'margin_stock' ? '万元' : '亿元'}`
    : `${order.trigger_type === 'ma5_break_up' ? '上穿' : '跌破'} 5 日均线（确认 ${String(p.confirm_pct ?? '0')}%）`
  return (
    <div className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <strong className="text-body text-sf-ink">{order.stock_name || order.stock_code}</strong>
        <span className="text-label text-sf-ink-3">{order.stock_code}</span>
        <span className="text-label text-sf-ink-3">{TRIGGER_LABEL[order.trigger_type] ?? order.trigger_type}</span>
        <span className="ml-auto text-label text-sf-ink-2">{STATUS[order.status] ?? order.status}</span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-3 text-label text-sf-ink-3">
        <span>{desc}</span>
        <span style={{ color: sideColor(order.action) }}>
          触发后：{order.action === 'buy' ? '买入 ▲' : '卖出 ▼'} {order.quantity} 股
        </span>
        {order.expire_date && <span>到期 {order.expire_date}</span>}
        {order.triggered_info && <span>信息：{order.triggered_info}</span>}
        <div className="ml-auto flex items-center gap-2">
          {order.status === 'pending' && (
            <button type="button" onClick={onToggle}
              className="rounded-tile border border-sf-line px-2.5 py-1 text-label text-sf-ink-2 hover:border-sf-accent">
              {order.active ? '停用' : '启用'}
            </button>
          )}
          {confirming ? (
            <>
              <button type="button" onClick={onConfirmDelete}
                className="rounded-tile border border-sf-warn px-2.5 py-1 text-label text-sf-warn">确认删除</button>
              <button type="button" onClick={onCancelDelete}
                className="rounded-tile border border-sf-line px-2.5 py-1 text-label text-sf-ink-3">取消</button>
            </>
          ) : (
            <button type="button" onClick={onAskDelete}
              className="rounded-tile border border-sf-line px-2.5 py-1 text-label text-sf-ink-3 hover:border-sf-warn">删除</button>
          )}
        </div>
      </div>
    </div>
  )
}
