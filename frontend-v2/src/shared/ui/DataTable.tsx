import { useMemo, useState, type ReactNode } from 'react'
import { Button } from './Button'

/**
 * 精致层次档 · 统一数据表。
 *
 * 能力（全部可选，不传则行为与旧版完全一致）：
 *  - 排序：列提供 `sortValue` 即该列可点表头排序（升序 → 降序 → 取消）。
 *  - 分页：传 `pageSize` 才分页，默认不分页。
 *
 * 诚实红线：
 *  - 缺失数据只用 emptyText 标注（默认「暂无数据」），绝不补 0 / 不编造；
 *  - 排序时 `sortValue` 返回 null / undefined 一律排最后（**不当作 0 参与比较**），
 *    因此「缺失」不会冒充「最小值」挤到榜首或榜尾。
 */
export interface DataTableColumn<T> {
  key: string
  title: ReactNode
  align?: 'left' | 'right' | 'center'
  width?: string
  render?: (row: T) => ReactNode
  /** 提供后该列表头可点击排序；返回 null 表示该行此列缺失（排最后，不补 0）。 */
  sortValue?: (row: T) => number | string | null | undefined
}

export interface DataTableProps<T> {
  columns: DataTableColumn<T>[]
  rows: T[]
  rowKey: (row: T) => string
  emptyText?: string
  className?: string
  onRowClick?: (row: T) => void
  /** 每页条数；不传 = 不分页（默认，保持旧行为）。 */
  pageSize?: number
  /** 外层卡片边框/圆角/底色；嵌入已有 Card 时传 false 避免双层边框（默认 true）。 */
  bordered?: boolean
  /** 表格的可访问名称（读屏播报用，视觉隐藏）；不传则无名称。 */
  caption?: string
}

type SortDir = 'asc' | 'desc'

const cx = (...parts: Array<string | false | null | undefined>) =>
  parts.filter(Boolean).join(' ')

const alignClass = (align?: 'left' | 'right' | 'center') =>
  align === 'right'
    ? 'text-right tabular-nums'
    : align === 'center'
      ? 'text-center'
      : 'text-left'

/** 缺失值一律排最后；其余数字按数值、字符串按中文拼音序。 */
function compareRows(a: number | string, b: number | string): number {
  if (typeof a === 'number' && typeof b === 'number') return a - b
  return String(a).localeCompare(String(b), 'zh')
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  emptyText = '暂无数据',
  className = '',
  onRowClick,
  pageSize,
  bordered = true,
  caption,
}: DataTableProps<T>) {
  const [sortKey, setSortKey] = useState<string | null>(null)
  const [sortDir, setSortDir] = useState<SortDir>('asc')
  const [page, setPage] = useState(0)

  const sorted = useMemo(() => {
    if (!sortKey) return rows
    const col = columns.find((c) => c.key === sortKey)
    if (!col?.sortValue) return rows
    const value = col.sortValue
    const dir = sortDir === 'asc' ? 1 : -1
    return [...rows].sort((ra, rb) => {
      const va = value(ra)
      const vb = value(rb)
      // 缺失排最后（不受升降序影响），不补 0
      const aMissing = va === null || va === undefined || (typeof va === 'number' && !Number.isFinite(va))
      const bMissing = vb === null || vb === undefined || (typeof vb === 'number' && !Number.isFinite(vb))
      if (aMissing && bMissing) return 0
      if (aMissing) return 1
      if (bMissing) return -1
      return compareRows(va as number | string, vb as number | string) * dir
    })
  }, [rows, columns, sortKey, sortDir])

  const paged = useMemo(() => {
    if (!pageSize || pageSize <= 0) return sorted
    return sorted.slice(page * pageSize, page * pageSize + pageSize)
  }, [sorted, page, pageSize])

  const totalPages = pageSize && pageSize > 0 ? Math.max(1, Math.ceil(sorted.length / pageSize)) : 1
  // 排序 / 数据变化后页码可能越界：用当前页兜底，避免出现空白页
  const safePage = Math.min(page, totalPages - 1)

  function toggleSort(column: DataTableColumn<T>) {
    if (!column.sortValue) return
    setPage(0)
    if (sortKey !== column.key) {
      setSortKey(column.key)
      setSortDir('asc')
      return
    }
    if (sortDir === 'asc') {
      setSortDir('desc')
      return
    }
    // 第三次点击：取消排序，回到原始顺序
    setSortKey(null)
    setSortDir('asc')
  }

  return (
    <div
      className={cx(
        'w-full overflow-x-auto',
        bordered && 'rounded-card border border-sf-line bg-sf-surface',
        className,
      )}
    >
      <table className="w-full border-collapse">
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        <thead>
          <tr>
            {columns.map((column) => {
              const active = sortKey === column.key
              const ariaSort = active ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'
              return (
                <th
                  key={column.key}
                  scope="col"
                  aria-sort={column.sortValue ? ariaSort : undefined}
                  style={column.width ? { width: column.width } : undefined}
                  className={cx(
                    'bg-sf-surface-2 px-3 py-2 text-label font-medium text-sf-ink-3',
                    alignClass(column.align),
                  )}
                >
                  {column.sortValue ? (
                    <button
                      type="button"
                      onClick={() => toggleSort(column)}
                      className={cx(
                        'inline-flex items-center gap-1 rounded px-1 py-0.5 transition-colors hover:text-sf-ink',
                        active && 'text-sf-ink',
                      )}
                      title={`按${typeof column.title === 'string' ? column.title : '该列'}排序`}
                    >
                      <span>{column.title}</span>
                      <span aria-hidden="true" className="text-[10px] leading-none">
                        {active ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
                      </span>
                    </button>
                  ) : (
                    column.title
                  )}
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {paged.length === 0 ? (
            <tr>
              <td
                colSpan={columns.length}
                className="px-3 py-8 text-center text-body text-sf-ink-3"
              >
                {emptyText}
              </td>
            </tr>
          ) : (
            paged.map((row) => (
              <tr
                key={rowKey(row)}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={cx(
                  'border-b border-sf-line hover:bg-sf-surface-2',
                  onRowClick && 'cursor-pointer',
                )}
              >
                {columns.map((column) => {
                  const raw: unknown = column.render
                    ? column.render(row)
                    : (row as Record<string, unknown>)[column.key]
                  const cell: ReactNode =
                    raw === null || raw === undefined ? emptyText : (raw as ReactNode)
                  return (
                    <td
                      key={column.key}
                      className={cx('px-3 py-2 text-body text-sf-ink-2', alignClass(column.align))}
                    >
                      {cell}
                    </td>
                  )
                })}
              </tr>
            ))
          )}
        </tbody>
      </table>

      {pageSize && pageSize > 0 && sorted.length > pageSize && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-sf-line px-3 py-2 text-label text-sf-ink-3">
          <span>
            {`共 ${sorted.length} 条 · 第 ${safePage + 1}/${totalPages} 页`}
          </span>
          <span className="flex items-center gap-1.5">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={safePage === 0}
              onClick={() => setPage(Math.max(0, safePage - 1))}
            >
              上一页
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={safePage >= totalPages - 1}
              onClick={() => setPage(Math.min(totalPages - 1, safePage + 1))}
            >
              下一页
            </Button>
          </span>
        </div>
      )}
    </div>
  )
}
