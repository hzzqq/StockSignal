import { useState, type FormEvent } from 'react'
import { useNavigate, useSearch } from '@tanstack/react-router'
import { login, register } from '@/api/endpoints'
import { setAccessToken } from '@/api/client'
import { clearAuth } from '@/app/guards'
import { NAV, UTILITY_PATHS } from '@/nav/nav'
import { MarketBriefing } from './MarketBriefing'
import { LoginWelcome } from './LoginWelcome'
import { Button } from '@/shared/ui/Button'

/**
 * 登录页（沿用第一版 v1 的双态设计）。
 *
 * 两态（老板 2026-11-08 拍板「欢迎页 + 分栏两态都要」）：
 *   1. **欢迎态**：v1 `modules/session.py::_render_login_gate()` 的品牌门禁页
 *      （Hero 渐变大标题 + 品牌卡 + 演示账号徽章 + 渐变主按钮 + 脚注）。
 *      → 见 `LoginWelcome.tsx`。
 *   2. **登录态**：v1 `pages/90_登录.py` 的「左行情台 ｜ 右表单」分栏。
 *      左栏 = 合并组件 `MarketBriefing`（品牌卡 + 资金温度 + 今日市场 +
 *      上证分时 + 今日推荐；2026-11-21 老板需求：三块合一 + 分时图 +
 *      「AI 信号」改「今日推荐」）；数据取三个公开摘要端点（无鉴权脱敏只读）。
 *      右栏 = 登录/注册双模式表单（2026-11-21 接入开放注册，后端
 *      POST /api/auth/register 早已存在）+ 演示账号一键填充。
 *
 * 排版重设计（2026-12-01 老板需求「要美观、好看」）：
 *   - 环境光晕装饰层（品牌色 radial 渐变，aria-hidden 不进读屏）；
 *   - 标题区改「品牌 chip + 一行式 h1（StockSignal 走 brand-grad-text 渐变字）」；
 *   - form p-7 space-y-5、inputs px-3.5 py-2.5 提升呼吸感；
 *   - 演示账号三按钮改 grid-cols-3 等宽单行，脚注收紧 mt-7。
 *
 * 注册语义（诚实红线）：
 *   - 注册成功**不自动登录**（后端不发 token）——回填用户名并提示「请登录」；
 *   - 角色固定 user（后端 register_user 硬编码，前端无提权入口）；
 *   - 验证码登录仍不做假功能（依赖短信网关，未接入即不显示假 Tab）。
 *
 * 缺陷修复（本轮附带）：
 *   - `KNOWN_PATHS` 从 NAV 派生（单一真理源，不再手抄）；
 *   - 表单可访问性：`<label>`、`autoComplete`、`aria-invalid` + `aria-describedby`。
 */
export function LoginPage() {
  const navigate = useNavigate()
  const search = useSearch({ from: '/login' })
  const rawFrom = typeof search.from === 'string' && search.from.startsWith('/') ? search.from : '/'
  // 单一真理源：从 NAV 派生全部合法路径（不再手抄子集）
  // NAV + 底部固定入口（UTILITY_PATHS 单一真理源）：漏一条就会把用户静默甩回首页。
  const knownPaths = new Set<string>([
    ...NAV.flatMap((g) => g.items.map((it) => it.to)),
    ...UTILITY_PATHS,
  ])
  const from = knownPaths.has(rawFrom) ? rawFrom : '/'

  const [stage, setStage] = useState<'welcome' | 'form'>('welcome')
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setNotice(null)

    if (!username || !password) {
      setError('请输入用户名和密码')
      return
    }

    setLoading(true)
    try {
      if (mode === 'register') {
        if (password !== confirm) {
          setError('两次输入的密码不一致')
          return
        }
        const user = await register(username, password, confirm)
        // 注册成功不自动登录（后端不发 token）：回填用户名 + 提示登录，绝不假装已登录。
        setMode('login')
        setConfirm('')
        setNotice(`注册成功（${user.username}），请登录`)
        setPassword('')
      } else {
        // 契约类型化登录（endpoints.login 内部用 LoginRequest/LoginData 严格校验）
        const result = await login(username, password)
        // P2-8：access token 只放内存；7 天刷新凭证由后端写入 HttpOnly Cookie。
        setAccessToken(result.access_token)
        // 持久化当前用户（含角色），供导航与页面门控；MSW 缺 user 时不报错。
        if (result.user) localStorage.setItem('ss_user', JSON.stringify(result.user))
        // 保留来源路由：登录后回到触发登录的页面（from 由守卫写入 search）
        navigate({ to: from as '/' })
      }
    } catch (err) {
      if (mode === 'login') clearAuth()
      setError(err instanceof Error ? err.message : mode === 'register' ? '注册失败' : '登录失败')
    } finally {
      setLoading(false)
    }
  }

  if (stage === 'welcome') {
    return <LoginWelcome onLogin={() => setStage('form')} />
  }

  const isRegister = mode === 'register'

  return (
    // ⚠️ 滚动容器必须是自己：tokens.css 全局 html/body overflow:hidden，全站滚动只走
    // app-main（AppShell 内），而 /login 挂 rootRoute 没有 app-main。此前 min-h-screen
    // 的 div 会随内容撑高、自身永不滚动 → 视口外内容（表单下方）永远看不到。
    // h-screen 固定 100vh + overflow-y-auto 才是真正的滚动边界。
    // 居中用 m-auto 而非 items-center：内容高于视口时 margin-auto 归零贴顶，
    // 完整可滚（flex 居中溢出会把顶部裁进不可达区）。
    <div className="relative h-screen overflow-y-auto flex bg-sf-bg px-6 py-10 text-sf-ink">
      {/* 环境光晕（纯装饰）：两块品牌色 radial 渐变营造氛围层次；fixed 定位不随滚动
          移动、pointer-events-none 不挡交互、aria-hidden 不进读屏。 */}
      <div
        aria-hidden="true"
        className="fixed inset-0 pointer-events-none"
        style={{
          background:
            'radial-gradient(600px 420px at 12% 8%, color-mix(in srgb, var(--color-brand-1) 9%, transparent) 0%, transparent 70%), radial-gradient(560px 400px at 88% 92%, color-mix(in srgb, var(--color-brand-2) 8%, transparent) 0%, transparent 70%)',
        }}
      />
      {/* 宽屏自适应（参考 FinPilot 全宽 Layout）：桌面总宽 1320px，左栏（行情台 Bento）53% 主导，
          右栏表单 520px 居中——此前 980/1200px 在 1920 宽屏下被老板判「太窄/畸形」。 */}
      <div className="relative m-auto w-full max-w-[1320px] grid grid-cols-1 lg:grid-cols-[0.53fr_0.47fr] gap-8 lg:gap-10">
        {/* ── 左栏：合并行情台（品牌 + 温度 + 市场 + 上证分时 + 今日推荐） ── */}
        <MarketBriefing />

        {/* ── 右栏：登录 / 注册表单 ── */}
        <div className="max-w-[520px] w-full mx-auto">
          <div className="text-center mb-6">
            {/* 品牌 chip：与左栏 hero 卡同款品牌语言，替代原先的 🔑 emoji 前缀 */}
            <span
              className="inline-flex items-center gap-1.5 text-label font-semibold rounded-full px-3 py-1 mb-3"
              style={{
                background: 'color-mix(in srgb, var(--color-brand-1) 12%, transparent)',
                color: 'var(--color-brand-1)',
                border: '1px solid color-mix(in srgb, var(--color-brand-1) 30%, transparent)',
              }}
            >
              📊 A股事件驱动投资分析平台
            </span>
            <h1 className="text-[2rem] font-black leading-tight mb-1.5">
              {isRegister ? '注册' : '登录'} <span className="brand-grad-text">StockSignal</span>
            </h1>
            <p className="text-[0.92rem] text-sf-ink-2 m-0 leading-relaxed">
              {isRegister
                ? '注册后使用新账号登录；新账号为普通用户角色'
                : '登录后解锁行情看板、个股分析、形态选股等全部功能'}
            </p>
          </div>

          {/* 登录 / 注册双模式切换 */}
          <div
            className="flex rounded-tile border border-sf-line bg-sf-surface-2 p-1 mb-4 max-w-[420px] mx-auto"
            role="tablist"
            aria-label="登录或注册"
          >
            {(['login', 'register'] as const).map((m) => (
              <Button
                key={m}
                variant="ghost"
                size="sm"
                type="button"
                role="tab"
                aria-selected={mode === m}
                onClick={() => {
                  setMode(m)
                  setError(null)
                  setNotice(null)
                }}
                className={`flex-1 py-1.5 rounded-tile border-0 cursor-pointer font-semibold ${
                  mode === m ? 'text-white' : 'text-sf-ink-2 bg-transparent hover:text-sf-ink'
                }`}
                style={
                  mode === m
                    ? { background: 'linear-gradient(90deg, var(--color-brand-1), var(--color-brand-2))' }
                    : undefined
                }
              >
                {m === 'login' ? '登录' : '注册'}
              </Button>
            ))}
          </div>

          <form
            onSubmit={onSubmit}
            className="rounded-card bg-sf-surface border border-sf-line p-7 space-y-5"
          >
            <div>
              <label htmlFor="login-username" className="block text-label text-sf-ink-2 mb-1.5">
                用户名
              </label>
              <input
                id="login-username"
                name="username"
                autoComplete="username"
                className="w-full px-3.5 py-2.5 rounded-tile bg-sf-surface-2 border border-sf-line outline-none focus:border-sf-accent"
                placeholder={isRegister ? '2-32 位：字母/数字/下划线/中文' : '请输入用户名'}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                aria-invalid={error ? true : undefined}
                aria-describedby={error ? 'login-error' : undefined}
              />
            </div>

            <div>
              <label htmlFor="login-password" className="block text-label text-sf-ink-2 mb-1.5">
                密码
              </label>
              <input
                id="login-password"
                name="password"
                type="password"
                autoComplete={isRegister ? 'new-password' : 'current-password'}
                className="w-full px-3.5 py-2.5 rounded-tile bg-sf-surface-2 border border-sf-line outline-none focus:border-sf-accent"
                placeholder={isRegister ? '至少 8 位' : '请输入密码'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-invalid={error ? true : undefined}
                aria-describedby={error ? 'login-error' : undefined}
              />
            </div>

            {isRegister && (
              <div>
                <label htmlFor="login-confirm" className="block text-label text-sf-ink-2 mb-1.5">
                  确认密码
                </label>
                <input
                  id="login-confirm"
                  name="confirm"
                  type="password"
                  autoComplete="new-password"
                  className="w-full px-3.5 py-2.5 rounded-tile bg-sf-surface-2 border border-sf-line outline-none focus:border-sf-accent"
                  placeholder="再输入一次密码"
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? 'login-error' : undefined}
                />
              </div>
            )}

            {error && (
              <p id="login-error" role="alert" className="text-sf-danger text-body">
                {error}
              </p>
            )}
            {notice && !error && (
              <p role="status" className="text-body" style={{ color: 'var(--color-ss-up)' }}>
                {notice}
              </p>
            )}

            <Button
              variant="primary"
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-tile font-bold text-white border-0 cursor-pointer disabled:opacity-50"
              style={{
                background: 'linear-gradient(90deg, var(--color-brand-1), var(--color-brand-2))',
              }}
            >
              {loading ? (isRegister ? '注册中…' : '登录中…') : isRegister ? '立即注册' : '立即登录'}
            </Button>
          </form>

          {/* 演示账号一键填充：**仅开发环境渲染**（import.meta.env.DEV）。
              明文演示/管理员账号绝不能进生产包——CI 构建后会扫 dist 断言无 Demo@123。
              「清空输入」无凭据，生产保留。 */}
          {!isRegister && (
            <div className={`grid gap-2 mt-3.5 ${import.meta.env.DEV ? 'grid-cols-3' : 'grid-cols-1'}`}>
              {import.meta.env.DEV && (
                <>
                  <Button
                    variant="secondary"
                    size="sm"
                    type="button"
                    onClick={() => {
                      setUsername('demo')
                      setPassword('Demo@123')
                      setError(null)
                    }}
                    className="rounded-tile px-3 py-1.5 text-label whitespace-nowrap border border-sf-line bg-sf-surface-2 text-sf-ink-2 hover:border-sf-accent"
                  >
                    🧪 一键填演示账号
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    type="button"
                    onClick={() => {
                      setUsername('admin')
                      setPassword('Admin@123')
                      setError(null)
                    }}
                    className="rounded-tile px-3 py-1.5 text-label whitespace-nowrap border border-sf-line bg-sf-surface-2 text-sf-ink-2 hover:border-sf-accent"
                  >
                    🔧 管理员
                  </Button>
                </>
              )}
              <Button
                variant="secondary"
                size="sm"
                type="button"
                onClick={() => {
                  setUsername('')
                  setPassword('')
                  setError(null)
                }}
                className="rounded-tile px-3 py-1.5 text-label whitespace-nowrap border border-sf-line bg-sf-surface-2 text-sf-ink-2 hover:border-sf-accent"
              >
                🧹 清空输入
              </Button>
            </div>
          )}

          <div className="text-center text-[0.75rem] text-sf-ink-2 mt-7">
            StockSignal · 仅供学习与研究所用，不构成投资建议
          </div>
        </div>
      </div>
    </div>
  )
}
