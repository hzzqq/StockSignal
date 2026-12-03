import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ApiError } from '@/api/client'
import { notifyUnauthorized } from '@/lib/unauthorized'
import { ToastProvider } from '@/shared/ui/Toast'
import {
  applyTheme,
  readPref,
  resolve,
  setPref as persistPref,
  type Theme,
  type ThemePref,
} from '@/lib/theme'

interface ThemeContextValue {
  pref: ThemePref
  theme: Theme
  setPref: (pref: ThemePref) => void
}

/** 从根元素 dataset 读当前生效主题（index.html 的 FOUC 脚本已写入），不重复 resolve。 */
function themeFromDom(): Theme {
  try {
    if (typeof document !== 'undefined' && document.documentElement?.dataset.theme === 'light') {
      return 'light'
    }
  } catch {
    /* SSR / 异常环境回落 dark */
  }
  return 'dark'
}

const noop = () => {}

/** 默认 context value：无 Provider 的渲染（如 renderToStaticMarkup）也不会因 useTheme 崩溃。 */
const defaultThemeContext: ThemeContextValue = {
  pref: 'dark',
  theme: themeFromDom(),
  setPref: noop,
}

export const ThemeContext = createContext<ThemeContextValue>(defaultThemeContext)

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext)
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [pref, setPrefState] = useState<ThemePref>(() => readPref())
  const [theme, setTheme] = useState<Theme>(() => themeFromDom())

  // 用户切换：落库 + resolve + applyTheme + 广播，返回生效主题回填 state。
  const setPref = useCallback((next: ThemePref) => {
    setPrefState(next)
    setTheme(persistPref(next))
  }, [])

  // 'system' 模式跟随系统偏好变化；无 matchMedia 的环境不注册监听。
  useEffect(() => {
    if (pref !== 'system') return
    try {
      if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
      const mq = window.matchMedia('(prefers-color-scheme: light)')
      const onChange = () => {
        const next = resolve('system')
        applyTheme(next)
        setTheme(next)
      }
      if (typeof mq.addEventListener === 'function') {
        mq.addEventListener('change', onChange)
        return () => mq.removeEventListener('change', onChange)
      }
      if (typeof mq.addListener === 'function') {
        mq.addListener(onChange)
        return () => mq.removeListener(onChange)
      }
    } catch {
      /* matchMedia 守卫 */
    }
  }, [pref])

  const value = useMemo<ThemeContextValue>(() => ({ pref, theme, setPref }), [pref, theme, setPref])

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

/** 全局 Providers：主题上下文包住 TanStack Query 客户端与全局 Toast（原有配置不变）。 */

/**
 * 401 兜底：refresh 也失败时 client.ts 会抛 `ApiError('unauthorized')`，
 * 此前没有任何全局处理，用户会停在原页面看满屏「登录已过期」而不回登录页。
 *
 * 这里在 Query/Mutation 缓存层统一拦截：
 *  - 只在「当前不在 /login」时跳转，避免登录页自身的 401 触发跳转循环；
 *  - 并发多个请求同时 401 时只跳一次（`unauthorizedRedirecting` 一次性闸门）；
 *  - 保留来源路径，登录后能回到原页面。
 */
let unauthorizedRedirecting = false

export function handleUnauthorized(from?: string): void {
  if (unauthorizedRedirecting) return
  const path = typeof window !== 'undefined' ? window.location.pathname : ''
  // 登录页自身的 401（账号密码错误）不应触发跳转，否则会形成跳转循环。
  if (path.startsWith('/login')) return
  unauthorizedRedirecting = true
  const target =
    from ?? (typeof window !== 'undefined' ? `${path}${window.location.search}` : '/')
  notifyUnauthorized(target)
  // 只抑制同一批并发 401；下一个宏任务放开，避免误伤后续真实失效。
  setTimeout(() => {
    unauthorizedRedirecting = false
  }, 0)
}

/** Query / Mutation 统一错误出口：只把认证失效接走，其余错误原样交给页面自己处理。 */
export function handleQueryError(error: unknown): void {
  if (error instanceof ApiError && error.code === 'unauthorized') handleUnauthorized()
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            // 与各 hook 的显式分层一致：默认取最保守的快照档 5min，
            // 避免后续新增查询意外用上 30s 短缓存（queries.ts §7）。
            staleTime: 5 * 60_000,
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
        queryCache: new QueryCache({ onError: handleQueryError }),
        mutationCache: new MutationCache({ onError: handleQueryError }),
      }),
  )

  return (
    <ThemeProvider>
      <QueryClientProvider client={client}>
        <ToastProvider>{children}</ToastProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}
