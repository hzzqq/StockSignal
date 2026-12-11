import { describe, it, expect, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { DataTable } from './DataTable'
import type { DataTableColumn } from './DataTable'

interface Row {
  code: string
  name: string
  pnl: number
}

const columns: DataTableColumn<Row>[] = [
  { key: 'code', title: '代码', width: '30%' },
  { key: 'name', title: '名称', render: (row) => row.name },
  { key: 'pnl', title: '盈亏', align: 'right', render: (row) => String(row.pnl) },
]

const rows: Row[] = [
  { code: '600519', name: '甲', pnl: 12 },
  { code: '000001', name: '乙', pnl: -3 },
]

describe('DataTable · 统一样式 / 空态 / 行点击', () => {
  it('渲染列头（scope=col）与全部行，无 render 列按 key 取值', () => {
    const { container } = render(
      <DataTable columns={columns} rows={rows} rowKey={(row) => row.code} />,
    )
    const ths = container.querySelectorAll('thead th')
    expect(ths.length).toBe(3)
    ths.forEach((th) => expect(th.getAttribute('scope')).toBe('col'))
    expect(screen.getByText('代码')).toBeTruthy()
    expect(screen.getByText('名称')).toBeTruthy()
    expect(screen.getByText('盈亏')).toBeTruthy()
    expect(container.querySelectorAll('tbody tr').length).toBe(2)
    expect(screen.getByText('600519')).toBeTruthy()
    expect(screen.getByText('乙')).toBeTruthy()
  })

  it('caption 传入 → 表格有可访问名称（sr-only，读屏能报出表名）', () => {
    render(
      <DataTable columns={columns} rows={rows} rowKey={(row) => row.code} caption="融资明细" />,
    )
    expect(screen.getByRole('table', { name: '融资明细' })).toBeTruthy()
  })

  it('align=right 的列带 tabular-nums 与 text-right', () => {
    const { container } = render(
      <DataTable columns={columns} rows={rows} rowKey={(row) => row.code} />,
    )
    const cells = container.querySelectorAll('tbody tr')[0].querySelectorAll('td')
    expect(cells[2].className).toContain('text-right')
    expect(cells[2].className).toContain('tabular-nums')
    expect(cells[0].className).not.toContain('tabular-nums')
    expect(cells[0].className).toContain('px-3')
    expect(cells[0].className).toContain('py-2')
  })

  it('onRowClick 携带对应行数据触发', () => {
    const onRowClick = vi.fn()
    const { container } = render(
      <DataTable
        columns={columns}
        rows={rows}
        rowKey={(row) => row.code}
        onRowClick={onRowClick}
      />,
    )
    fireEvent.click(container.querySelectorAll('tbody tr')[1])
    expect(onRowClick).toHaveBeenCalledTimes(1)
    expect(onRowClick).toHaveBeenCalledWith(rows[1])
  })

  it('空数据渲染单行 colspan 与「暂无数据」，不补零', () => {
    const { container } = render(
      <DataTable columns={columns} rows={[]} rowKey={(row) => row.code} />,
    )
    expect(screen.getByText('暂无数据')).toBeTruthy()
    const td = container.querySelector('tbody td')!
    expect(td.getAttribute('colspan')).toBe('3')
    expect(container.textContent).not.toContain('0')
  })

  it('emptyText / className 可覆盖，宽度写入 style', () => {
    const { container } = render(
      <DataTable
        columns={columns}
        rows={[]}
        rowKey={(row) => row.code}
        emptyText="无匹配记录"
        className="mt-4"
      />,
    )
    expect(screen.getByText('无匹配记录')).toBeTruthy()
    expect(container.firstElementChild!.className).toContain('mt-4')
    expect((container.querySelector('thead th') as HTMLElement).style.width).toBe('30%')
  })
})

describe('DataTable · 排序（sortValue）', () => {
  interface NumRow {
    code: string
    pnl: number | null
  }
  const numRows: NumRow[] = [
    { code: 'A', pnl: 12 },
    { code: 'B', pnl: null },
    { code: 'C', pnl: -3 },
    { code: 'D', pnl: 5 },
  ]
  const numCols: DataTableColumn<NumRow>[] = [
    {
      key: 'pnl',
      title: '盈亏',
      align: 'right',
      render: (r) => (r.pnl === null ? '—' : String(r.pnl)),
      sortValue: (r) => r.pnl,
    },
    { key: 'code', title: '代码', render: (r) => r.code },
  ]
  const codes = (container: HTMLElement) =>
    Array.from(container.querySelectorAll('tbody tr')).map(
      (tr) => tr.querySelectorAll('td')[1].textContent,
    )

  it('只有提供 sortValue 的列可点；其余列表头保持纯文本', () => {
    const { container } = render(
      <DataTable columns={numCols} rows={numRows} rowKey={(r) => r.code} />,
    )
    const ths = container.querySelectorAll('thead th')
    expect(within(ths[0] as HTMLElement).queryByRole('button')).toBeTruthy()
    expect(within(ths[1] as HTMLElement).queryByRole('button')).toBeNull()
    // 不可排序列不写 aria-sort
    expect(ths[1].getAttribute('aria-sort')).toBeNull()
  })

  it('点击表头三态：升序 → 降序 → 取消（回原始顺序）', () => {
    const { container } = render(
      <DataTable columns={numCols} rows={numRows} rowKey={(r) => r.code} />,
    )
    const head = () => container.querySelectorAll('thead th')[0]
    fireEvent.click(within(head() as HTMLElement).getByRole('button'))
    // 升序：-3, 5, 12，缺失排最后
    expect(codes(container)).toEqual(['C', 'D', 'A', 'B'])
    expect(head().getAttribute('aria-sort')).toBe('ascending')

    fireEvent.click(within(head() as HTMLElement).getByRole('button'))
    // 降序：12, 5, -3，缺失仍排最后（不因降序跑到榜首）
    expect(codes(container)).toEqual(['A', 'D', 'C', 'B'])
    expect(head().getAttribute('aria-sort')).toBe('descending')

    fireEvent.click(within(head() as HTMLElement).getByRole('button'))
    // 取消：回原始顺序
    expect(codes(container)).toEqual(['A', 'B', 'C', 'D'])
    expect(head().getAttribute('aria-sort')).toBe('none')
  })

  it('缺失值（null）两个方向都排最后，且显示「—」不补 0', () => {
    const { container } = render(
      <DataTable columns={numCols} rows={numRows} rowKey={(r) => r.code} />,
    )
    const head = () => container.querySelectorAll('thead th')[0]
    fireEvent.click(within(head() as HTMLElement).getByRole('button'))
    let last = container.querySelectorAll('tbody tr')[3]
    expect(last.querySelectorAll('td')[0].textContent).toBe('—')
    expect(last.textContent).not.toContain('0')

    fireEvent.click(within(head() as HTMLElement).getByRole('button'))
    last = container.querySelectorAll('tbody tr')[3]
    expect(last.querySelectorAll('td')[0].textContent).toBe('—')
  })
})

describe('DataTable · 分页（pageSize）', () => {
  const many = Array.from({ length: 7 }, (_, i) => ({
    code: `c${i}`,
    name: `第${i}只`,
    pnl: i,
  }))

  it('不传 pageSize 不分页（旧行为）', () => {
    const { container } = render(
      <DataTable columns={columns} rows={many} rowKey={(r) => r.code} />,
    )
    expect(container.querySelectorAll('tbody tr').length).toBe(7)
    expect(container.textContent).not.toContain('页')
  })

  it('pageSize=3 只渲染 3 行并显示页码；下一页/上一页与边界禁用生效', () => {
    const { container } = render(
      <DataTable columns={columns} rows={many} rowKey={(r) => r.code} pageSize={3} />,
    )
    expect(container.querySelectorAll('tbody tr').length).toBe(3)
    expect(container.textContent).toContain('共 7 条 · 第 1/3 页')

    const prev = screen.getByRole('button', { name: '上一页' })
    const next = screen.getByRole('button', { name: '下一页' })
    expect((prev as HTMLButtonElement).disabled).toBe(true)
    expect((next as HTMLButtonElement).disabled).toBe(false)

    fireEvent.click(next)
    expect(container.textContent).toContain('第 2/3 页')
    fireEvent.click(next)
    expect(container.textContent).toContain('第 3/3 页')
    expect((next as HTMLButtonElement).disabled).toBe(true)
    expect(container.querySelectorAll('tbody tr').length).toBe(1)

    fireEvent.click(prev)
    expect(container.textContent).toContain('第 2/3 页')
  })

  it('排序后自动回到第 1 页（避免停在空页）', () => {
    const cols: DataTableColumn<(typeof many)[number]>[] = [
      { key: 'name', title: '名称', render: (r) => r.name },
      {
        key: 'pnl',
        title: '盈亏',
        align: 'right',
        render: (r) => String(r.pnl),
        sortValue: (r) => r.pnl,
      },
    ]
    const { container } = render(
      <DataTable columns={cols} rows={many} rowKey={(r) => r.code} pageSize={3} />,
    )
    fireEvent.click(screen.getByRole('button', { name: '下一页' }))
    expect(container.textContent).toContain('第 2/3 页')
    // 点排序表头（第 2 列）
    const pnlHead = container.querySelectorAll('thead th')[1]
    fireEvent.click(within(pnlHead as HTMLElement).getByRole('button'))
    expect(container.textContent).toContain('第 1/3 页')
    expect(container.querySelectorAll('tbody tr').length).toBe(3)
  })
})
