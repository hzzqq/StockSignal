import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from '@tanstack/react-router'
import { Providers } from '@/app/providers'
import { clearAuth } from '@/app/guards'
import { applyPreferences } from '@/lib/preferences'
import { installGlobalErrorReporting } from '@/lib/errorReport'
import { setUnauthorizedHandler } from '@/lib/unauthorized'
import { restoreSession } from '@/api/client'
import { router } from '@/app/router'
import '@/styles/tokens.css'

const rootEl = document.getElementById('root')
if (!rootEl) throw new Error('root element not found')

/**
 * 启动引导：开发模式下默认启用 MSW（VITE_ENABLE_MOCKS=false 可关），
 * 先等 worker 就绪再渲染，确保首个请求即被拦截。生产构建不含 mocks。
 */
async function bootstrap() {
  if (!rootEl) return
  // 密度与主题同在挂载前落定：登录页不在 AppShell 下，否则会回落标准密度。
  applyPreferences()

  // 认证失效统一出口：providers 只识别 401，这里负责清态并回登录页（保留来源路径）。
  setUnauthorizedHandler((from) => {
    clearAuth()
    void router.navigate({ to: '/login', search: { from } })
  })

  // 未捕获异常 / Promise 拒绝统一上报（上报失败静默，绝不影响页面）
  installGlobalErrorReporting()
  const env = import.meta.env as Record<string, unknown>
  const enableMocks = import.meta.env.DEV && env['VITE_ENABLE_MOCKS'] !== 'false'
  if (enableMocks) {
    const mod = await import('@/mocks/browser')
    await mod.startMockWorker()
  }

  // 会话恢复必须在首帧前完成（P2-8）：access token 只在内存，刷新页面后
  // 靠 HttpOnly Cookie 换一枚新 token；否则路由守卫会把已登录用户误判为未登录。
  // 失败不抛错——守卫会正常跳 /login。
  await restoreSession()

  createRoot(rootEl).render(
    <StrictMode>
      <Providers>
        <RouterProvider router={router} />
      </Providers>
    </StrictMode>,
  )
}

void bootstrap()
