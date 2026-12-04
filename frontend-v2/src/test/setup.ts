import { afterEach } from 'vitest'
import { cleanup } from '@testing-library/react'
import {
  ReadableStream as NodeReadableStream,
  TransformStream as NodeTransformStream,
  WritableStream as NodeWritableStream,
} from 'node:stream/web'

// P2-5：vmThreads 池的 VM 沙箱不像 forks 池那样暴露 Node 的 Web Streams 全局量，
// 而 undici / MSW（Node 拦截层）依赖它们。这里补齐同一份实现，测试语义不变。
const g = globalThis as unknown as Record<string, unknown>
if (!g.ReadableStream) g.ReadableStream = NodeReadableStream
if (!g.TransformStream) g.TransformStream = NodeTransformStream
if (!g.WritableStream) g.WritableStream = NodeWritableStream

// 每个用例后卸载 React 树，避免跨用例 DOM 残留。
afterEach(() => {
  cleanup()
})
