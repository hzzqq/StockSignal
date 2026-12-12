/**
 * Node 版本防线守卫（T-1287）。
 *
 * 真实故障：系统 PATH 里是 Node v20，而本仓依赖的 undici 8.12 在 v20 下会在
 * 模块加载阶段抛 "Cannot read properties of undefined (reading 'bind')"，
 * 表现为**全部 202 个测试文件加载失败**，报错完全指不到根因。
 *
 * 三道防线，本守卫逐条钉住，任何一道被删掉都会让那次事故重演：
 *  1. vitest.config.ts 里的版本闸 —— 让报错直接说清楚原因与修法；
 *  2. frontend-v2/scripts/with-node22.ps1 —— 用 WorkBuddy 自带 Node 22 跑，
 *     且必须是 UTF-8 **带 BOM**（PowerShell 5.1 读无 BOM 的 UTF-8 会把中文
 *     按 ANSI 解析而报语法错）；
 *  3. package.json 的 engines —— 声明式约束，给 npm/CI 一个信号。
 *
 * 注意：修法刻意**不是**改系统 PATH —— WorkBuddy 自带独立 Node，改全局会
 * 污染用户其它项目。
 */
import { describe, it, expect } from 'vitest'
import { readFileSync, existsSync } from 'node:fs'
import { resolve } from 'node:path'

const ROOT = resolve(process.cwd())

function read(rel: string): string {
  return readFileSync(resolve(ROOT, rel), 'utf-8')
}

describe('Node 版本防线（undici 8.12 需要 Node >= 22）', () => {
  it('vitest 配置里有版本闸，且说明 undici 根因与修法', () => {
    const cfg = read('vitest.config.ts')
    expect(cfg).toContain('NODE_MAJOR')
    expect(cfg).toContain('< 22')
    // 报错文案必须点出 undici / bind，否则又变成「指不到根因」的错误
    expect(cfg).toContain('undici')
    expect(cfg).toContain("reading 'bind'")
    expect(cfg).toContain('with-node22.ps1')
  })

  it('package.json 声明 engines.node >= 22', () => {
    const pkg = JSON.parse(read('package.json')) as { engines?: { node?: string } }
    expect(pkg.engines?.node, '未声明 engines.node，CI/新机器无从察觉').toBeTruthy()
    expect(pkg.engines?.node).toMatch(/>=\s*22/)
  })

  it('包装脚本存在，且含版本闸（低于 v22 直接拒绝）', () => {
    const p = resolve(ROOT, 'scripts/with-node22.ps1')
    expect(existsSync(p), '缺少 scripts/with-node22.ps1').toBe(true)
    const body = read('scripts/with-node22.ps1')
    expect(body).toContain('version')
    expect(body).toContain('22')
    // 只改本进程 PATH，绝不能写注册表
    expect(body).toContain('$env:PATH')
    expect(body).not.toContain('SetEnvironmentVariable')
  })

  it('★ 包装脚本必须是 UTF-8 with BOM（PS 5.1 否则中文乱码报语法错）', () => {
    const buf = readFileSync(resolve(ROOT, 'scripts/with-node22.ps1'))
    expect(buf[0]).toBe(0xef)
    expect(buf[1]).toBe(0xbb)
    expect(buf[2]).toBe(0xbf)
  })

  it('当前运行的 Node 主版本 >= 22（环境本身合规）', () => {
    const major = Number(process.versions.node.split('.')[0])
    expect(major).toBeGreaterThanOrEqual(22)
  })
})
