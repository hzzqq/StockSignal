import { useTheme } from '@/app/providers'
import type { ThemePref } from '@/lib/theme'

/** 三态主题切换：radiogroup + 原生 button（键盘可达），选中态只用 hairline 强调边框，不借涨跌色。 */
const OPTIONS: { value: ThemePref; label: string }[] = [
  { value: 'dark', label: '深色' },
  { value: 'light', label: '浅色' },
  { value: 'system', label: '跟随系统' },
]

export function ThemeToggle() {
  const { pref, setPref } = useTheme()
  const current = OPTIONS.find((o) => o.value === pref)?.label ?? '深色'
  const next: ThemePref = pref === 'dark' ? 'light' : pref === 'light' ? 'system' : 'dark'
  return (
    <>
      {/* 窄屏 / 平板竖屏（<1024px）：三枚文字按钮会把顶栏挤成多行（768px 实测「深色」都被拆两行），
          收成单按钮循环切换；宽屏才展开三态。 */}
      <button
        type="button"
        aria-label={`切换主题（当前：${current}）`}
        title={`当前主题：${current}`}
        onClick={() => setPref(next)}
        className="rounded-tile border border-sf-line bg-sf-surface-2 px-2 py-1 text-label text-sf-ink-2 transition-colors hover:text-sf-ink lg:hidden"
      >
        {current}
      </button>
      <div role="radiogroup" aria-label="主题" className="hidden items-center gap-1 lg:flex">
        {OPTIONS.map((o) => {
          const active = pref === o.value
          return (
            <button
              key={o.value}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => setPref(o.value)}
              className={[
                'px-2 py-1 rounded-tile text-label bg-sf-surface-2 border transition-colors',
                active ? 'text-sf-ink border-sf-line-strong' : 'text-sf-ink-2 border-sf-line',
              ].join(' ')}
            >
              {o.label}
            </button>
          )
        })}
      </div>
    </>
  )
}
