import { useState } from 'react'
import type { RealAccount, RealOrder, RealPosition } from '@/api/schemas/read'
import {
  useBrokerHealth,
  usePlaceRealOrder,
  useRealAccount,
  useRealOrders,
  useRealPositions,
  useSaveRealAccount,
  useSyncRealOrders,
} from '@/lib/queries/realTrading'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'

/**
 * 43 实盘交易（v1 → v2 迁移，2026-12-06 老板明确授权接入真实下单）。
 *
 * 安全约束（后端强制，前端再加一道确认）：
 *  - 默认 broker_type=sim / live_mode=false，仅模拟账本；
 *  - sim 不允许开启 live_mode（后端拒绝）；
 *  - live 下单必须在前端勾选「确认真实资金下单」；
 *  - 所有订单经后端 execute_order 风控（交易时段/单笔上限/当日亏损停手）并写流水。
 */

const BROKER_LABEL: Record<string, string> = {
  sim: '模拟账本',
  qmt: 'QMT（迅投）',
  easytrader: '同花顺客户端',
}
const STATUS_LABEL: Record<string, string> = {
  filled: '已成交', partial: '部分成交', submitted: '已提交',
  cancelled: '已撤单', rejected: '已拒绝', failed: '失败',
}

function money(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? `¥${v.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}` : '—'
}
function num(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? v.toLocaleString('zh-CN', { maximumFractionDigits: 2 }) : '—'
}
function sideColor(side: string): string | undefined {
  if (side === 'buy') return 'var(--ss-up-ink)'
  if (side === 'sell') return 'var(--ss-down-ink)'
  return undefined
}
function sideText(side: string): string {
  return side === 'buy' ? '买入 ▲' : side === 'sell' ? '卖出 ▼' : side
}
function str(v: unknown): string {
  return typeof v === 'string' ? v : ''
}

export function RealTrading() {
  const accQ = useRealAccount()
  const posQ = useRealPositions()
  const ordQ = useRealOrders()

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">实盘交易</h2>
        <span className="text-label text-sf-ink-3">
          数据源 /trade/*（默认模拟账本 · live 模式显式开启 · 全量订单流水可审计）
        </span>
      </div>
      <div role="alert" className="rounded-tile border border-sf-warn bg-sf-surface px-3 py-2 text-body text-sf-warn">
        ⚠️ 资金安全提示：默认「模拟账本」仅虚拟撮合。只有选择真实券商并显式开启「实盘模式」后，
        才会以真实资金下单；下单前还会经过后端风控与前端二次确认。
      </div>

      <QueryState
        isLoading={accQ.isLoading}
        isError={accQ.isError}
        error={accQ.error}
        onRetry={() => accQ.refetch()}
        retrying={accQ.isRefetching}
      >
        {accQ.data ? (
          <AccountSection
            key={`${accQ.data.id}-${accQ.data.updated_at ?? ''}-${accQ.data.live_mode}`}
            acc={accQ.data}
          />
        ) : null}
      </QueryState>

      {accQ.data && <OrderForm acc={accQ.data} />}

      <PositionsCard q={posQ} />
      <OrdersCard
        q={ordQ}
        isLive={Boolean(accQ.data && accQ.data.live_mode && accQ.data.broker_type !== 'sim')}
      />
    </div>
  )
}

function AccountSection({ acc }: { acc: RealAccount }) {
  const save = useSaveRealAccount()
  const health = useBrokerHealth()
  const cfg = acc.broker_config ?? {}
  const [brokerType, setBrokerType] = useState(acc.broker_type)
  const [liveMode, setLiveMode] = useState(acc.live_mode)
  const [maxAmount, setMaxAmount] = useState(acc.max_order_amount)
  const [lossLimit, setLossLimit] = useState(acc.daily_loss_limit)
  const [qmtPath, setQmtPath] = useState(str(cfg.qmt_path))
  const [accountId, setAccountId] = useState(str(cfg.account_id))
  const [clientUse, setClientUse] = useState(str(cfg.use) || 'ths')
  const [exePath, setExePath] = useState(str(cfg.exe_path))
  const [prepareFile, setPrepareFile] = useState(str(cfg.prepare_file))
  const [password, setPassword] = useState(str(cfg.password) || '******')
  const [confirmClear, setConfirmClear] = useState(false)

  const isLive = acc.live_mode && acc.broker_type !== 'sim'
  const pausedDate = acc.risk_paused_date || ''

  const saveCfg = () => {
    const body: Parameters<typeof save.mutate>[0] = {
      broker_type: brokerType,
      live_mode: brokerType === 'sim' ? false : liveMode,
      max_order_amount: maxAmount,
      daily_loss_limit: lossLimit,
    }
    if (brokerType === 'qmt') body.broker_config = { qmt_path: qmtPath, account_id: accountId }
    if (brokerType === 'easytrader') {
      body.broker_config = {
        use: clientUse, exe_path: exePath, prepare_file: prepareFile, password,
      }
    }
    save.mutate(body)
  }

  return (
    <div className="flow">
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <Stat label="券商通道" value={BROKER_LABEL[acc.broker_type] ?? acc.broker_type} />
        <Stat label="当前模式" value={isLive ? '实盘' : '模拟'} color={isLive ? 'var(--ss-up-ink)' : undefined} />
        <Stat label="可用资金" value={money(acc.cash)} />
        <Stat label="总资产" value={money(acc.total_assets)} />
        <Stat
          label="亏损停手线"
          value={money(acc.daily_loss_limit)}
          sub={pausedDate ? `停手记录 ${pausedDate}（仅当日生效）` : '触发后自动停手'}
          color={pausedDate ? 'var(--color-sf-warn)' : undefined}
        />
      </div>

      <Card title="账户配置">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <label className="text-label text-sf-ink-3">
            券商通道
            <select
              value={brokerType}
              onChange={(e) => {
                const v = e.target.value
                setBrokerType(v)
                if (v === 'sim') setLiveMode(false)
              }}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
            >
              <option value="sim">模拟账本（默认，虚拟撮合）</option>
              <option value="qmt">QMT（迅投极速交易）</option>
              <option value="easytrader">同花顺客户端（easytrader）</option>
            </select>
          </label>
          <label className="mt-5 flex items-center gap-2 text-label text-sf-ink-2">
            <input
              type="checkbox"
              checked={liveMode}
              disabled={brokerType === 'sim'}
              onChange={(e) => setLiveMode(e.target.checked)}
            />
            开启实盘模式（真实下单）
            {brokerType === 'sim' && <span className="text-sf-ink-3">（模拟通道不可开）</span>}
          </label>
          <label className="text-label text-sf-ink-3">
            单笔金额上限（元）
            <input
              type="number"
              min={1000}
              step={1000}
              value={maxAmount}
              onChange={(e) => setMaxAmount(Number(e.target.value))}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
          </label>
          <label className="text-label text-sf-ink-3">
            当日亏损停手线（元）
            <input
              type="number"
              min={1000}
              step={1000}
              value={lossLimit}
              onChange={(e) => setLossLimit(Number(e.target.value))}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums"
            />
          </label>
        </div>

        {brokerType === 'qmt' && (
          <div className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-3">
            <label className="text-label text-sf-ink-3">
              QMT 客户端路径
              <input value={qmtPath} onChange={(e) => setQmtPath(e.target.value)}
                placeholder="如 C:/国金QMT/userdata_mini"
                className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink" />
            </label>
            <label className="text-label text-sf-ink-3">
              资金账号
              <input value={accountId} onChange={(e) => setAccountId(e.target.value)}
                className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink" />
            </label>
          </div>
        )}
        {brokerType === 'easytrader' && (
          <div className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-3">
            <label className="text-label text-sf-ink-3">
              客户端类型
              <input value={clientUse} onChange={(e) => setClientUse(e.target.value)}
                placeholder="ths / universal / joinquant"
                className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink" />
            </label>
            <label className="text-label text-sf-ink-3">
              客户端 exe 路径
              <input value={exePath} onChange={(e) => setExePath(e.target.value)}
                placeholder="如 C:/同花顺/xiadan.exe"
                className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink" />
            </label>
            <label className="text-label text-sf-ink-3">
              自动登录配置文件（可选）
              <input value={prepareFile} onChange={(e) => setPrepareFile(e.target.value)}
                className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink" />
            </label>
            <label className="text-label text-sf-ink-3">
              交易密码（保持 ****** 表示沿用已保存）
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink" />
            </label>
          </div>
        )}

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button type="button" onClick={saveCfg} disabled={save.isPending}
            className="rounded-tile border border-sf-accent bg-sf-surface-2 px-4 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50">
            {save.isPending ? '保存中…' : '保存配置'}
          </button>
          <button type="button" onClick={() => health.mutate()} disabled={health.isPending}
            className="rounded-tile border border-sf-line px-3 py-1.5 text-body text-sf-ink-2 hover:border-sf-accent disabled:opacity-50">
            {health.isPending ? '自检中…' : '券商通道自检'}
          </button>
          {pausedDate && (!confirmClear ? (
            <button type="button"
              onClick={() => setConfirmClear(true)}
              disabled={save.isPending}
              className="rounded-tile border border-sf-warn px-3 py-1.5 text-body text-sf-warn disabled:opacity-50">
              清除停手标记
            </button>
          ) : (
            <>
              <button type="button"
                onClick={() => save.mutate({ clear_risk_pause: true }, { onSettled: () => setConfirmClear(false) })}
                disabled={save.isPending}
                className="rounded-tile border border-sf-warn px-3 py-1.5 text-body text-sf-warn disabled:opacity-50">
                确认清除（解除停手）
              </button>
              <button type="button" onClick={() => setConfirmClear(false)}
                className="rounded-tile border border-sf-line px-3 py-1.5 text-body text-sf-ink-2 hover:border-sf-accent">
                取消
              </button>
            </>
          ))}
        </div>
        {save.error && <div role="alert" className="mt-2 text-body text-sf-warn">保存失败：{save.error.message}</div>}
        {health.data && (
          <div className={`mt-2 text-body ${health.data.ok ? 'text-sf-ink-2' : 'text-sf-warn'}`}>
            {health.data.message}
          </div>
        )}
        {health.error && <div role="alert" className="mt-2 text-body text-sf-warn">自检失败：{health.error.message}</div>}
        {acc.live_mode && brokerType !== 'sim' && (
          <div className="mt-2 text-label text-sf-warn">当前为实盘模式：提交委托将触发真实资金下单。</div>
        )}
      </Card>
    </div>
  )
}

function OrderForm({ acc }: { acc: RealAccount }) {
  const place = usePlaceRealOrder()
  const [code, setCode] = useState('600519')
  const [side, setSide] = useState<'buy' | 'sell'>('buy')
  const [quantity, setQuantity] = useState(100)
  const [price, setPrice] = useState<number>(0)
  const [confirmedSig, setConfirmedSig] = useState<string | null>(null)

  const isLive = acc.live_mode && acc.broker_type !== 'sim'
  const codeOk = /^\d{6}$/.test(code.trim())
  const qtyOk = Number.isInteger(quantity) && quantity > 0 && quantity % 100 === 0
  // 负价/非数值是输入错误：禁用提交并提示，绝不悄悄回落成市价单。
  const priceOk = Number.isFinite(price) && price >= 0
  // 确认签名含账户模式与全部下单字段：改代码/方向/数量/价格或账户模式后自动失效。
  const formSig = `${isLive}|${code.trim()}|${side}|${quantity}|${price}`
  const liveConfirmed = isLive && confirmedSig === formSig
  const canSubmit = codeOk && qtyOk && priceOk && (!isLive || liveConfirmed) && !place.isPending

  const submit = () => {
    if (!canSubmit) return
    place.mutate(
      {
        stock_code: code.trim(),
        side,
        quantity,
        price: price === 0 ? null : price,
      },
      { onSuccess: () => setConfirmedSig(null) },
    )
  }

  return (
    <Card title="手动下单">
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
        <label className="text-label text-sf-ink-3">
          股票代码
          <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="6 位代码"
            className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums" />
        </label>
        <label className="text-label text-sf-ink-3">
          方向
          <select value={side} onChange={(e) => setSide(e.target.value as 'buy' | 'sell')}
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
        <label className="text-label text-sf-ink-3">
          限价（0=市价）
          <input type="number" min={0} step={0.01} value={price}
            onChange={(e) => setPrice(Number(e.target.value))}
            className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink tabular-nums" />
        </label>
      </div>
      {isLive && (
        <label className="mt-3 flex items-center gap-2 text-label text-sf-warn">
          <input
            type="checkbox"
            checked={liveConfirmed}
            onChange={(e) => setConfirmedSig(e.target.checked ? formSig : null)}
          />
          我确认这是真实资金下单，并已核对代码/方向/数量/价格
        </label>
      )}
      {!codeOk && <div className="mt-1 text-label text-sf-warn">股票代码须为 6 位数字。</div>}
      {!qtyOk && <div className="mt-1 text-label text-sf-warn">数量须为 100 的正整数倍。</div>}
      {!priceOk && <div className="mt-1 text-label text-sf-warn">限价须为 0（市价）或正数。</div>}
      <button type="button" onClick={submit} disabled={!canSubmit}
        className="mt-3 rounded-tile border border-sf-accent bg-sf-surface-2 px-4 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50">
        {place.isPending ? '提交中…' : isLive ? '提交真实委托' : '提交模拟委托'}
      </button>
      {place.data && (
        <div className="mt-2 text-body text-sf-ink-2">
          委托结果：{STATUS_LABEL[place.data.status] ?? place.data.status}
          {place.data.broker_order_id ? ` · 券商委托号 ${place.data.broker_order_id}` : ''}
          {place.data.message ? ` · ${place.data.message}` : ''}
        </div>
      )}
      {place.error && <div role="alert" className="mt-2 text-body text-sf-warn">下单失败：{place.error.message}</div>}
      <p className="mt-2 text-label text-sf-ink-3">
        后端风控：交易时段 / 单笔金额上限 / 当日亏损停手线；订单成功、拒绝、失败均写订单流水。
      </p>
    </Card>
  )
}

function PositionsCard({ q }: { q: ReturnType<typeof useRealPositions> }) {
  return (
    <Card title={`当前持仓（${q.data?.length ?? '—'}）`}>
      <QueryState isLoading={q.isLoading} isError={q.isError} error={q.error}
        isEmpty={q.data?.length === 0} emptyLabel="暂无持仓"
        emptyHint="真实/模拟账户暂无持仓记录" onRetry={() => q.refetch()} retrying={q.isRefetching}>
        {q.data && q.data.length > 0 ? (
          <div className="overflow-auto max-h-80 rounded-tile border border-sf-line">
            <table className="w-full text-label">
              <thead className="bg-sf-surface-2 text-sf-ink-3">
                <tr>
                  {['代码', '名称', '持仓', '可用', '成本价', '现价', '市值', '盈亏', '盈亏%'].map((h) => (
                    <th key={h} className="whitespace-nowrap px-2 py-1.5 text-left font-normal">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="text-sf-ink-2 tabular-nums">
                {q.data.map((r: RealPosition) => (
                  <tr key={r.id} className="border-t border-sf-line">
                    <td className="px-2 py-1">{r.stock_code}</td>
                    <td className="px-2 py-1">{r.stock_name || '—'}</td>
                    <td className="px-2 py-1">{num(r.quantity)}</td>
                    <td className="px-2 py-1">{num(r.available)}</td>
                    <td className="px-2 py-1">{num(r.avg_cost)}</td>
                    <td className="px-2 py-1">{num(r.last_price)}</td>
                    <td className="px-2 py-1">{money(r.market_value)}</td>
                    <td className="px-2 py-1" style={{ color: r.pnl === null ? undefined : r.pnl >= 0 ? 'var(--ss-up-ink)' : 'var(--ss-down-ink)' }}>{money(r.pnl)}</td>
                    <td className="px-2 py-1" style={{ color: r.pnl_pct === null ? undefined : r.pnl_pct >= 0 ? 'var(--ss-up-ink)' : 'var(--ss-down-ink)' }}>{r.pnl_pct == null ? '—' : `${num(r.pnl_pct)}%`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </QueryState>
    </Card>
  )
}

function OrdersCard({ q, isLive }: { q: ReturnType<typeof useRealOrders>; isLive: boolean }) {
  const sync = useSyncRealOrders()
  return (
    <Card title={`订单流水（${q.data?.length ?? '—'}）`}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        {isLive && (
          <button type="button" onClick={() => sync.mutate()} disabled={sync.isPending}
            className="rounded-tile border border-sf-accent bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50">
            {sync.isPending ? '同步中…' : '同步委托'}
          </button>
        )}
        {sync.data && (
          <span className={`text-label ${sync.data.ok === false ? 'text-sf-warn' : 'text-sf-ink-2'}`}>
            {sync.data.message || `同步 ${sync.data.synced} 笔`}
          </span>
        )}
        {sync.error && <span role="alert" className="text-label text-sf-warn">同步失败：{sync.error.message}</span>}
        {isLive && !sync.data && !sync.error && (
          <span className="text-label text-sf-ink-3">成交/撤单以券商回报为准，可手动同步或等待交易时段自动同步。</span>
        )}
      </div>
      <QueryState isLoading={q.isLoading} isError={q.isError} error={q.error}
        isEmpty={q.data?.length === 0} emptyLabel="暂无订单" emptyHint="下单后会写入订单流水（含拒绝/失败）"
        onRetry={() => q.refetch()} retrying={q.isRefetching}>
        {q.data && q.data.length > 0 ? (
          <div className="overflow-auto max-h-80 rounded-tile border border-sf-line">
            <table className="w-full text-label">
              <thead className="bg-sf-surface-2 text-sf-ink-3">
                <tr>
                  {['时间', '代码', '名称', '方向', '价格', '数量', '成交', '金额', '状态', '模式', '来源'].map((h) => (
                    <th key={h} className="whitespace-nowrap px-2 py-1.5 text-left font-normal">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="text-sf-ink-2 tabular-nums">
                {q.data.map((o: RealOrder) => (
                  <tr key={o.id} className="border-t border-sf-line">
                    <td className="px-2 py-1">{o.created_at ?? '—'}</td>
                    <td className="px-2 py-1">{o.stock_code}</td>
                    <td className="px-2 py-1">{o.stock_name || '—'}</td>
                    <td className="px-2 py-1" style={{ color: sideColor(o.side) }}>{sideText(o.side)}</td>
                    <td className="px-2 py-1">{num(o.price)}</td>
                    <td className="px-2 py-1">{num(o.quantity)}</td>
                    <td className="px-2 py-1">{o.filled_qty ? `${num(o.filled_qty)}/${num(o.quantity)}` : '—'}</td>
                    <td className="px-2 py-1">{money(o.amount)}</td>
                    <td className="px-2 py-1">{STATUS_LABEL[o.status] ?? o.status}</td>
                    <td className="px-2 py-1">{o.mode}</td>
                    <td className="px-2 py-1">{o.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </QueryState>
    </Card>
  )
}
