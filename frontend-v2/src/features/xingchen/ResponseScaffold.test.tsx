import { describe, it, expect } from 'vitest'
import { render } from '@testing-library/react'
import { ResponseScaffold } from './ResponseScaffold'

const meta = {
  topic: '600519',
  styleLabel: '快速研判',
  dimensions: [
    { label: '基本面', desc: '业绩' },
    { label: '技术面', desc: '趋势' },
  ],
}

describe('ResponseScaffold 三阶段步进器', () => {
  it('完成态：三阶段全部 done，「结论生成」不再是空心未完态', () => {
    const { container, getByText } = render(
      <ResponseScaffold meta={meta} streaming={false} completed={true} ratio={1} />,
    )
    // done 圆点：rounded-full bg-sf-accent text-white；active/pending 圆点：rounded-full border。
    // active 内层脉动点虽也带 bg-sf-accent，但无 text-white，故不会误计。
    expect(container.querySelectorAll('.rounded-full.bg-sf-accent.text-white').length).toBe(3)
    expect(container.querySelectorAll('.rounded-full.border').length).toBe(0)

    // 精确锁定「结论生成」这一阶段的圆点（标签的兄弟节点）。
    const dot = getByText('结论生成').parentElement?.firstElementChild
    expect(dot?.className).toContain('text-white')
  })

  it('streaming 态：按 ratio 推进，未完成阶段保持 active/pending（语义不被误伤）', () => {
    const { container } = render(
      <ResponseScaffold meta={meta} streaming={true} completed={false} ratio={0.5} />,
    )
    expect(container.querySelectorAll('.rounded-full.bg-sf-accent.text-white').length).toBe(1)
    expect(container.querySelectorAll('.rounded-full.border').length).toBe(2)
  })
})
