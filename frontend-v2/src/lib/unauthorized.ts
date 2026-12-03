/**
 * 认证失效统一出口。
 *
 * providers 只负责「识别 unauthorized 并去重」，具体怎么清态、怎么跳登录
 * 由 main.tsx 注入——这样 providers 不必 import router / guards，
 * 避免测试里 mock 了 @tanstack/react-router 时被真实 router 模块拖崩。
 */

type UnauthorizedHandler = (from: string) => void

let handler: UnauthorizedHandler | null = null

/** 注册跳转实现；传 null 注销（测试复位用）。 */
export function setUnauthorizedHandler(next: UnauthorizedHandler | null): void {
  handler = next
}

/** 通知认证失效。未注册时静默 no-op：清态与跳转都交给已注册方。 */
export function notifyUnauthorized(from: string): void {
  handler?.(from)
}
