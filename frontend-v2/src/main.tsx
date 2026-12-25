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

/**
 * 启动失败绝不能静默卡屏（真机教训 2026-12-25：老板浏览器残留旧 Service Worker，
 * bootstrap 卡死却只显示启动屏，无任何错误出口）。任何一环失败就把真实错误
 * 写到启动屏位置，给可操作建议；index.html 的 15s 看门狗兜住「卡住不报错」的情形。
 */
bootstrap().catch((err: unknown) => {
  const msg = err instanceof Error ? (err.stack || err.message) : String(err)
  // eslint-disable-next-line no-console
  console.error('[boot] 启动失败:', err)
  if (!rootEl) return
  rootEl.innerHTML = ''
  const card = document.createElement('div')
  card.setAttribute('role', 'alert')
  card.style.cssText =
    'position:fixed;inset:0;display:flex;align-items:center;justify-content:center;padding:24px;' +
    'background:light-dark(#f8fafc,#0b0d12);color:light-dark(#64748b,#94a3b8);' +
    'font:14px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif'
  card.innerHTML =
    '<div style="max-width:520px;border:1px solid light-dark(#e2e8f0,#2a3140);border-radius:12px;' +
    'padding:24px;background:light-dark(#ffffff,#12161f);color:inherit">' +
    '<h2 style="margin:0 0 10px;font-size:16px;color:inherit">启动失败：应用未能完成初始化</h2>' +
    '<p style="margin:0 0 10px">建议：点击浏览器地址栏的刷新按钮强制重载（Ctrl+F5）；' +
    '若反复出现，清除本站缓存或检查 5050 后端是否在运行，并可按 F12 查看控制台详情。</p>' +
    '<pre style="margin:0;white-space:pre-wrap;font-size:12px;user-select:auto;' +
    'color:light-dark(#b91c1c,#f87171)"></pre></div>'
  ;(card.querySelector('pre') as HTMLElement).textContent = msg
  rootEl.appendChild(card)
})
