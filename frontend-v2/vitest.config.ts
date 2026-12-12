import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// Node 版本硬闸（T-1287）：本仓依赖 undici 8.12（MSW 的拦截层），它在 Node 20 下
// 会在模块加载阶段抛 "Cannot read properties of undefined (reading 'bind')"，
// 表现为**全部 202 个测试文件加载失败**，报错完全指不到根因，很容易被误判成
// 「代码把测试搞挂了」。这里在配置加载阶段直接给出可执行的原因与修法。
// 本机正确版本在 WorkBuddy 自带目录（不要把版本号路径写进系统 PATH）：
//   C:\Users\Administrator\.workbuddy\binaries\node\versions\22.23.4-6
const NODE_MAJOR = Number(process.versions.node.split('.')[0])
if (Number.isFinite(NODE_MAJOR) && NODE_MAJOR < 22) {
  throw new Error(
    `[vitest] 当前 Node ${process.versions.node} 不满足要求（需 >= 22）。\n` +
    `原因：undici 8.12 在 Node 20 下会让全部测试文件报 ` +
    `"Cannot read properties of undefined (reading 'bind')"。\n` +
    `修法：用 WorkBuddy 自带的 Node 22 运行，例如\n` +
    `  powershell -File frontend-v2/scripts/with-node22.ps1 "npm --prefix frontend-v2 run test"\n` +
    `或临时把该目录放到 PATH 最前（node --version 应显示 v22）。`,
  )
}

// 测试专用配置：复用生产别名的 '@'，jsdom 环境跑 RTL；不加载 tailwindcss 插件
// （组件仅使用 className 字符串，测试不处理真实 CSS，避免插件副作用）。
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  test: {
    // P2-5：默认 forks 池每个测试文件都要新建一次 jsdom（179 文件约 390s 环境
    // 开销）。vmThreads 在同一线程的独立 VM 上下文里跑，仍保留每文件隔离，
    // 冷启动与上下文销毁明显更轻；若有文件依赖真实进程级状态再回退 forks。
    pool: 'vmThreads',
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    // 注意：tests/ 下为 e2e-fix 契约测试与 w4 各阶段 e2e/单元回归，
    // 必须显式纳入，否则默认 `vitest run` 收不到（此前仅含 src/** 导致 tests/ 全被排除）。
    include: ['src/**/*.{test,spec}.{ts,tsx}', 'tests/**/*.{test,spec}.{ts,tsx}'],
  },
})
