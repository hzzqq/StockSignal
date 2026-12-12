import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import type { ReactElement } from 'react'
import { GuideView } from './GuideView'

// GuideView 仅用 Link 做内部跳转，测试中不需要真实路由：透传 children。
vi.mock('@tanstack/react-router', () => ({
  Link: ({ children }: { children: ReactElement | string }) => <span>{children}</span>,
}))

const LS_KEY = 'ss_guide_steps'

beforeEach(() => {
  localStorage.clear()
})
afterEach(() => {
  localStorage.clear()
})

function renderView() {
  return render(<GuideView />)
}

describe('GuideView · 新手教程 · 静态引导 + localStorage 进度 + FAQ 筛选', () => {
  it('渲染全部引导区块（无动态行情数字）', () => {
    renderView()
    // 导航重排后「模块导览」会列出本页自身链接，与 <h2> 同名；
    // 按 role 精确定位标题，并显式断言两处共存（不放宽成 AllBy 了事）。
    expect(screen.getByRole('heading', { name: '新手教程' })).toBeTruthy()
    expect(screen.getAllByText('新手教程')).toHaveLength(2)
    expect(screen.getByText('四步上手')).toBeTruthy()
    expect(screen.getByText('差异化主线速览')).toBeTruthy()
    expect(screen.getByText('从文件到仓位：一条链路')).toBeTruthy()
    expect(screen.getByText('数据时效怎么分发')).toBeTruthy()
    expect(screen.getByText('每个源的截止日从哪来')).toBeTruthy()
    expect(screen.getByText('停更与陈旧了怎么修')).toBeTruthy()
    expect(screen.getByRole('heading', { name: '刷新后多久能看到变化' })).toBeTruthy()
    expect(screen.getByText('模块导览')).toBeTruthy()
    expect(screen.getByText('术语表')).toBeTruthy()
    expect(screen.getByText('常见误区')).toBeTruthy()
    expect(screen.getByText('常见问题')).toBeTruthy()
    // 诚实说明：进度只写本浏览器 localStorage
    expect(screen.getByText(/进度保存在此浏览器/)).toBeTruthy()
  })

  it('数据时效四档分发：判据、封顶后果与读不到时的诚实口径都写明（T-1288）', () => {
    renderView()
    const table = screen.getByRole('table', {
      name: '数据时效四档：状态、滞后天数判据与对建议仓位的影响',
    })
    const rows = Array.from(table.querySelectorAll('tbody tr')).map((tr) =>
      Array.from(tr.querySelectorAll('td')).map((td) => td.textContent),
    )
    expect(rows).toEqual([
      ['正常', '滞后 < 4 天', '不封顶，规则算出多少就是多少'],
      ['偏旧', '4 ≤ 滞后 < 8 天', '建议仓位最多 60%'],
      ['陈旧', '滞后 ≥ 8 天', '建议仓位最多 40%，并在决策面板显式告警'],
      ['未知', '读不到真实截止日', '不参与封顶，也绝不把整体写成「正常」'],
    ])
    // 阈值来源与整体口径必须讲清楚，否则用户只看得到颜色
    expect(screen.getByText(/周五收盘到周一查看是 3 个自然日/)).toBeTruthy()
    expect(screen.getByText(/整体状态取「最差的那一档」，不取平均/)).toBeTruthy()
    // 与 /diagnostics 的职责分界（T-1288）在教程里也要能查到
    expect(screen.getByText(/只回答「依赖能不能用、接口通不通」/)).toBeTruthy()
    expect(screen.getByText(/截止日读不到就显示「—」，不补 0/)).toBeTruthy()
  })

  it('逐源截止日取法：7 个源与运维页同名同序，取法逐条写明（T-1288）', () => {
    renderView()
    const table = screen.getByRole('table', { name: '各决策数据源的数据截止日取自哪里、怎么取' })
    const rows = Array.from(table.querySelectorAll('tbody tr')).map((tr) =>
      Array.from(tr.querySelectorAll('td')).map((td) => td.textContent),
    )
    expect(rows.map((r) => r[0])).toEqual([
      '牧羊人情绪',
      'P1 事件因子',
      '连板晋级率',
      '事件池',
      '市场温度缓存',
      '今日快照',
      '校准回测样本',
    ])
    // 关键取法：CSV 取末行、JSON 取内容最大日期、缓存库取列最大值（不用 mtime）
    expect(rows[0][2]).toBe('最后一行日期')
    expect(rows[2][2]).toBe('内容里的最大日期（日期键与记录 date 取最大）')
    expect(rows[4][2]).toBe('该表 date 列的最大值（不用文件修改时间）')
    expect(rows[6][2]).toBe('最近一次成功打分的日期')
    // 为什么不用 mtime、单源失败不连坐、校准证据源的含义都要交代
    expect(screen.getByText(/直接拿来判定会造出假新鲜/)).toBeTruthy()
    expect(screen.getByText(/单个源取不到日期只会让它自己变「未知」/)).toBeTruthy()
    expect(screen.getByText(/它陈旧说明「决策有没有在被验证」这件事停摆了/)).toBeTruthy()
    // FAQ 里也要能查到「今天写过却显示陈旧」这种最容易被误判为 bug 的情况
    expect(screen.getByText('文件今天刚写过，为什么某个源还显示「陈旧」？')).toBeTruthy()
    // 教程是前端页面：绝不出现本机绝对路径
    expect(document.body.textContent).not.toMatch(/E:\\|\\data\\|\/data\//)
  })

  it('停更与处置：两条判据、处置三步、三态诚实与决策联动都写明（T-1289）', () => {
    renderView()
    const card = screen.getByRole('region', { name: '停更与陈旧了怎么修' })
    // ① 两条判据：陈旧按滞后天数、停更按「截止日连续 5 天没推进」
    const text = card.textContent ?? ''
    expect(text).toContain('同一个截止日连续 5 个自然日没往前推进')
    expect(text).toContain('截止日距今 ≥ 8 天')
    // ② 处置三步是可执行的有序列表，不是一句空话
    const steps = Array.from(card.querySelectorAll('ol li')).map((li) => li.textContent ?? '')
    expect(steps).toHaveLength(3)
    expect(steps[1]).toContain('需联网')
    expect(steps[1]).toContain('跨仓数据')
    expect(steps[2]).toContain('点「重新检测」')
    // ③ 三态诚实：无需刷新 ≠ 不可得
    expect(text).toContain('没有陈旧源时显示「无需刷新」')
    expect(text).toContain('后端算不出刷新计划时显示「不可得」')
    // ④ 决策侧联动：封顶口径与横幅下一步
    expect(text).toContain('偏旧会让建议仓位最多 60%')
    expect(text).toContain('陈旧最多 40%')
    expect(text).toContain('页面只展示命令、不代跑')
  })

  it('刷新后的等待预期：三层时间线、三种不算失败与成功判据（T-1291）', () => {
    renderView()
    const card = screen.getByRole('region', { name: '刷新后多久能看到变化' })
    const rows = Array.from(card.querySelectorAll('tbody tr')).map((tr) =>
      Array.from(tr.querySelectorAll('td')).map((td) => td.textContent ?? ''),
    )
    expect(rows).toHaveLength(3)
    expect(rows[0][0]).toBe('命令执行完')
    expect(rows[1][1]).toBe('点「重新检测」后立即')
    expect(rows[2][1]).toBe('最长 5 分钟内')
    expect(rows[2][2]).toContain('每 60 秒自动重新检测一次')
    const text = card.textContent ?? ''
    // 三种「不算失败」的预期管理：非交易日 / 一条命令覆盖多源 / 别反复重跑
    expect(text).toContain('源端还没有当天收盘数据')
    expect(text).toContain('只看一个源容易漏')
    expect(text).toContain('不要反复重跑命令')
    // 成功判据必须落到可观察的事实上
    expect(text).toContain('不能证明你刚跑的那条命令已经成功')
  })

  it('时效链路总览：六步串起来，每步都能落到具体实现（T-1292）', () => {
    renderView()
    const card = screen.getByRole('region', { name: '从文件到仓位：一条链路' })
    const steps = Array.from(card.querySelectorAll('ol li')).map((li) => li.textContent ?? '')
    expect(steps).toHaveLength(6)
    expect(steps[0]).toContain('读文件')
    expect(steps[0]).toContain('不看文件修改时间')
    expect(steps[1]).toContain('不补 0、不拿今天冒充')
    expect(steps[2]).toContain('8 天及以上陈旧')
    expect(steps[2]).toContain('连续 5 天没推进会提前报警')
    expect(steps[3]).toContain('整体取最差那一档')
    expect(steps[3]).toContain('不会因为别的源新鲜就变成正常')
    expect(steps[4]).toContain('最多 60%')
    expect(steps[4]).toContain('最多 40%')
    expect(steps[5]).toContain('点「重新检测」复核')
  })

  it('初始进度 0/4 · 0%（无 localStorage）', () => {
    renderView()
    expect(screen.getByText(/0 \/ 4 · 0%/)).toBeTruthy()
  })

  it('勾选一项 → 进度 1/4 · 25% 且写回 localStorage', async () => {
    renderView()
    const box = screen.getByLabelText('看一遍今日决策面板') as HTMLInputElement
    expect(box.checked).toBe(false)
    fireEvent.click(box)
    await waitFor(() => {
      expect(screen.getByText(/1 \/ 4/)).toBeTruthy()
      expect(screen.getByText(/25%/)).toBeTruthy()
    })
    const stored = JSON.parse(localStorage.getItem(LS_KEY) ?? '[]') as unknown[]
    expect(stored).toContain('decision')
  })

  it('localStorage 损坏 JSON → 回落空进度（不崩溃、不谎报）', () => {
    localStorage.setItem(LS_KEY, 'not-json{')
    renderView()
    expect(screen.getByText(/0 \/ 4/)).toBeTruthy()
    const box = screen.getByLabelText('看一遍今日决策面板') as HTMLInputElement
    expect(box.checked).toBe(false)
  })

  it('FAQ 搜索命中 → 仅保留匹配项', () => {
    renderView()
    const input = screen.getByLabelText('搜索常见问题')
    fireEvent.change(input, { target: { value: '同步' } })
    expect(screen.getByText('设置会同步到我的账号吗？')).toBeTruthy()
    expect(screen.queryByText('v2 和 v1 是什么关系？')).toBeNull()
  })

  it('FAQ 搜索无命中 → 诚实空态', () => {
    renderView()
    const input = screen.getByLabelText('搜索常见问题')
    fireEvent.change(input, { target: { value: 'zzzqqq' } })
    expect(screen.getByText('没有匹配的问题，请换个关键词。')).toBeTruthy()
    expect(screen.queryByText('设置会同步到我的账号吗？')).toBeNull()
  })

  it('底部差异说明：整句逐字未变，localStorage 诚实短语用 brand-1 强调', () => {
    const FULL =
      '与 v1 的差异：教学视频与 Streamlit 原生快捷键说明未移植（React 单页应用不适用），不做假入口； 上手进度只写此浏览器的 localStorage，不跨设备、不写账号。'
    const PHRASE = '上手进度只写此浏览器的 localStorage，不跨设备、不写账号'
    renderView()
    // 整句被 strong 拆开，getByText 整句匹配不到，用锚点定位后核对整段 textContent
    const line = screen.getByText(/与 v1 的差异/)
    expect(line.textContent).toBe(FULL)
    const strong = screen.getByText(PHRASE)
    expect(strong.tagName).toBe('STRONG')
    expect(strong.textContent).toBe(PHRASE)
    expect(strong.className).toContain('font-bold')
    expect(strong.style.color).toContain('var(--color-brand-ink)')
  })
})
