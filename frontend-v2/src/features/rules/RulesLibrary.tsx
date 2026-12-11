import { useMemo, useState } from 'react'
import type { Skill } from '@/api/schemas/read'
import {
  useCreateSkill,
  useDeleteSkill,
  useResetSkills,
  useSetSkillEnabled,
  useSkills,
  useSkillsPreview,
} from '@/lib/queries/skills'
import { Card } from '@/shared/ui/Card'
import { Stat } from '@/shared/ui/Stat'
import { QueryState } from '@/shared/ui/States'
import { fmtNum } from '@/lib/format'

/**
 * 83 分析规则库（v1 → v2 迁移，2026-12-06）。
 *
 * 把老板自己的复盘口径/交易框架/禁做事项沉淀成可复用规则，注入 AI 各场景。
 * 红线：
 *  - 规则约束的是 AI 的**分析方式**，不代替输入数据；页面明确提示不要把行情数字写死。
 *  - 规则由人维护，不提供在线改写内容入口（与 v1 一致：只新增/启停/删除/恢复默认）。
 *  - 删除与恢复默认都需二次确认（不可恢复操作）。
 */

const DEFAULT_NEW = { name: '', desc: '', instruction: '', scopes: [] as string[] }

export function RulesLibrary() {
  const q = useSkills()

  return (
    <div className="flow">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">分析规则库</h1>
        <span className="text-label text-sf-ink-3">
          数据源 /skills（modules.ai_skills，人维护、改动即时生效）
        </span>
      </div>
      <p className="text-label text-sf-ink-3">
        规则用于约束 AI 的分析方式，不代替输入数据。请勿把行情数字写死在规则里——
        数据源一变，写死的规则会让 AI 持续给出过期结论。
      </p>

      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        onRetry={() => q.refetch()}
        retrying={q.isRefetching}
      >
        {q.data ? <RulesBody data={q.data} /> : null}
      </QueryState>
    </div>
  )
}

type RulesData = NonNullable<ReturnType<typeof useSkills>['data']>

function RulesBody({ data }: { data: RulesData }) {
  const [scope, setScope] = useState(data.scopes[0]?.key ?? 'review')
  const preview = useSkillsPreview(scope)
  const create = useCreateSkill()
  const toggle = useSetSkillEnabled()
  const remove = useDeleteSkill()
  const reset = useResetSkills()

  const [form, setForm] = useState(DEFAULT_NEW)
  const [formError, setFormError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null)
  const [confirmReset, setConfirmReset] = useState(false)
  const [openInstruction, setOpenInstruction] = useState<string | null>(null)

  const labels = useMemo(
    () => Object.fromEntries(data.scopes.map((s) => [s.key, s.label])),
    [data.scopes],
  )

  const enabledCount = data.skills.filter((s) => s.enabled).length
  const builtinCount = data.skills.filter((s) => s.builtin).length

  const submit = () => {
    setFormError(null)
    if (!form.name.trim()) {
      setFormError('规则名称不能为空')
      return
    }
    if (!form.instruction.trim()) {
      setFormError('请填写规则指令')
      return
    }
    if (form.scopes.length === 0) {
      setFormError('请至少选择一个生效范围')
      return
    }
    create.mutate(
      {
        name: form.name.trim(),
        desc: form.desc.trim(),
        instruction: form.instruction.trim(),
        scopes: form.scopes,
      },
      {
        onSuccess: () => setForm(DEFAULT_NEW),
        onError: (e) => setFormError(e.message),
      },
    )
  }

  const toggleScope = (key: string) => {
    setForm((f) =>
      f.scopes.includes(key)
        ? { ...f, scopes: f.scopes.filter((k) => k !== key) }
        : { ...f, scopes: [...f.scopes, key] },
    )
  }

  return (
    <div className="flow">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="规则总数" value={fmtNum(data.skills.length)} sub="人维护，不由模型自动改写" />
        <Stat label="启用中" value={fmtNum(enabledCount)} sub="命中场景即注入 AI 分析" />
        <Stat label="内置规则" value={fmtNum(builtinCount)} sub="可一键恢复默认" />
        <Stat label="生效场景" value={fmtNum(data.scopes.length)} sub="复盘 / 盘前 / 个股 / 研报 / 决策" />
      </div>

      <Card title="规则预览（该场景实际注入的片段）">
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <span className="text-label text-sf-ink-3">场景</span>
          {data.scopes.map((s) => (
            <button
              key={s.key}
              type="button"
              onClick={() => setScope(s.key)}
              className={`rounded-tile border px-3 py-1 text-label ${
                scope === s.key
                  ? 'border-sf-accent text-sf-ink'
                  : 'border-sf-line text-sf-ink-2 hover:border-sf-accent'
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>
        {preview.isLoading ? (
          <div role="status" className="py-4 text-body text-sf-ink-3">加载预览中…</div>
        ) : preview.isError ? (
          <div role="alert" className="text-body text-sf-warn">
            预览加载失败：{preview.error instanceof Error ? preview.error.message : '未知错误'}
          </div>
        ) : preview.data && preview.data.count > 0 ? (
          <>
            <div className="text-label text-sf-ink-3 mb-1">
              「{labels[scope] ?? scope}」将注入 {preview.data.count} 条规则
            </div>
            <pre className="max-h-64 overflow-auto rounded-tile border border-sf-line bg-sf-surface-2 p-3 text-label text-sf-ink-2 whitespace-pre-wrap">
              {preview.data.prompt}
            </pre>
          </>
        ) : (
          <div className="text-body text-sf-ink-3">该场景暂无启用规则，AI 将按默认习惯回答。</div>
        )}
      </Card>

      <Card title="规则列表">
        {data.skills.length === 0 ? (
          <div className="text-body text-sf-ink-3">还没有任何规则，可在下方新增。</div>
        ) : (
          <div className="flow">
            {data.skills.map((s) => (
              <SkillRow
                key={s.id}
                skill={s}
                labels={labels}
                toggling={toggle.isPending}
                open={openInstruction === s.id}
                onToggleOpen={() => setOpenInstruction(openInstruction === s.id ? null : s.id)}
                onToggleEnabled={() => toggle.mutate({ id: s.id, enabled: !s.enabled })}
                confirming={confirmDelete === s.id}
                onAskDelete={() => setConfirmDelete(s.id)}
                onCancelDelete={() => setConfirmDelete(null)}
                onConfirmDelete={() => {
                  remove.mutate(
                    { id: s.id },
                    { onSettled: () => setConfirmDelete(null) },
                  )
                }}
              />
            ))}
          </div>
        )}
        {(toggle.error || remove.error) && (
          <div role="alert" className="mt-2 text-body text-sf-warn">
            操作失败：{(toggle.error ?? remove.error)?.message}
          </div>
        )}
      </Card>

      <Card title="新增规则">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="text-label text-sf-ink-3">
            规则名称
            <input
              value={form.name}
              maxLength={100}
              placeholder="如：复盘先看数据日期"
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
            />
          </label>
          <label className="text-label text-sf-ink-3">
            一句话描述
            <input
              value={form.desc}
              maxLength={200}
              placeholder="一句话说明这条口径"
              onChange={(e) => setForm({ ...form, desc: e.target.value })}
              className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
            />
          </label>
        </div>
        <label className="mt-3 block text-label text-sf-ink-3">
          规则指令（将直接注入模型）
          <textarea
            value={form.instruction}
            maxLength={5000}
            rows={5}
            placeholder="例如：任何数据缺失就明确写「缺」，禁止用示例数据冒充真实数据。"
            onChange={(e) => setForm({ ...form, instruction: e.target.value })}
            className="mt-1 w-full rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-1.5 text-body text-sf-ink"
          />
        </label>
        <div className="mt-3">
          <div className="text-label text-sf-ink-3 mb-1">生效范围</div>
          <div className="flex flex-wrap gap-2">
            {data.scopes.map((s) => (
              <button
                key={s.key}
                type="button"
                aria-pressed={form.scopes.includes(s.key)}
                onClick={() => toggleScope(s.key)}
                className={`rounded-tile border px-3 py-1 text-label ${
                  form.scopes.includes(s.key)
                    ? 'border-sf-accent text-sf-ink'
                    : 'border-sf-line text-sf-ink-3 hover:border-sf-accent'
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>
        </div>
        {formError && <div role="alert" className="mt-2 text-body text-sf-warn">{formError}</div>}
        {create.error && (
          <div role="alert" className="mt-2 text-body text-sf-warn">
            保存失败：{create.error.message}
          </div>
        )}
        <button
          type="button"
          onClick={submit}
          disabled={create.isPending}
          className="mt-3 rounded-tile border border-sf-accent bg-sf-surface-2 px-4 py-1.5 text-body text-sf-ink hover:border-sf-accent disabled:opacity-50"
        >
          {create.isPending ? '保存中…' : '保存规则'}
        </button>
      </Card>

      <Card title="恢复内置默认规则">
        <p className="text-body text-sf-ink-2">
          恢复内置默认会清掉所有自定义规则，且不可撤销。
        </p>
        {confirmReset ? (
          <div className="mt-2 flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                reset.mutate(undefined, { onSettled: () => setConfirmReset(false) })
              }}
              disabled={reset.isPending}
              className="rounded-tile border border-sf-warn px-3 py-1.5 text-body text-sf-warn disabled:opacity-50"
            >
              {reset.isPending ? '恢复中…' : '确认恢复默认'}
            </button>
            <button
              type="button"
              onClick={() => setConfirmReset(false)}
              className="rounded-tile border border-sf-line px-3 py-1.5 text-body text-sf-ink-2 hover:border-sf-accent"
            >
              取消
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={() => setConfirmReset(true)}
            className="mt-2 rounded-tile border border-sf-line px-3 py-1.5 text-body text-sf-ink-2 hover:border-sf-accent"
          >
            恢复内置默认规则
          </button>
        )}
        {reset.error && (
          <div role="alert" className="mt-2 text-body text-sf-warn">
            恢复失败：{reset.error.message}
          </div>
        )}
      </Card>

      <div className="text-label text-sf-ink-3">
        口径与来源：规则存本地（modules.ai_skills 读写，人维护、改动即时生效、模型不得静默改写）；
        注入场景=AI 当日复盘 / 盘前计划 / 个股观察 / 研报摘要 / 决策解释等。规则只约束 AI 的分析方式、
        不代替输入数据，不含写死的行情数字。非投资建议。
      </div>
    </div>
  )
}

function SkillRow({
  skill,
  labels,
  toggling,
  open,
  onToggleOpen,
  onToggleEnabled,
  confirming,
  onAskDelete,
  onCancelDelete,
  onConfirmDelete,
}: {
  skill: Skill
  labels: Record<string, string>
  toggling: boolean
  open: boolean
  onToggleOpen: () => void
  onToggleEnabled: () => void
  confirming: boolean
  onAskDelete: () => void
  onCancelDelete: () => void
  onConfirmDelete: () => void
}) {
  return (
    <div className="rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <strong className="text-body text-sf-ink">{skill.name || '未命名规则'}</strong>
        {skill.builtin && (
          <span className="rounded-tile border border-sf-line px-1.5 py-0.5 text-label text-sf-ink-3">
            内置
          </span>
        )}
        <span className="text-label text-sf-ink-3">
          生效范围：{skill.scopes.map((k) => labels[k] ?? k).join('、') || '（未选择）'}
        </span>
        <div className="ml-auto flex items-center gap-2">
          <button
            type="button"
            onClick={onToggleEnabled}
            disabled={toggling}
            className={`rounded-tile border px-2.5 py-1 text-label disabled:opacity-50 ${
              skill.enabled
                ? 'border-sf-accent text-sf-ink'
                : 'border-sf-line text-sf-ink-3'
            }`}
          >
            {skill.enabled ? '启用中' : '已停用'}
          </button>
          <button
            type="button"
            onClick={onToggleOpen}
            className="rounded-tile border border-sf-line px-2.5 py-1 text-label text-sf-ink-3 hover:border-sf-accent"
          >
            {open ? '收起' : '查看规则'}
          </button>
          {confirming ? (
            <>
              <button
                type="button"
                onClick={onConfirmDelete}
                className="rounded-tile border border-sf-warn px-2.5 py-1 text-label text-sf-warn"
              >
                确认删除
              </button>
              <button
                type="button"
                onClick={onCancelDelete}
                className="rounded-tile border border-sf-line px-2.5 py-1 text-label text-sf-ink-3"
              >
                取消
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={onAskDelete}
              className="rounded-tile border border-sf-line px-2.5 py-1 text-label text-sf-ink-3 hover:border-sf-warn"
            >
              删除
            </button>
          )}
        </div>
      </div>
      {skill.desc && <div className="text-label text-sf-ink-3 mt-1">{skill.desc}</div>}
      {open && (
        <pre className="mt-2 max-h-52 overflow-auto rounded-tile border border-sf-line bg-sf-surface p-2 text-label text-sf-ink-2 whitespace-pre-wrap">
          {skill.instruction || '（空）'}
        </pre>
      )}
    </div>
  )
}
