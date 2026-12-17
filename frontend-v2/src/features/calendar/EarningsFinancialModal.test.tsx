// @vitest-environment jsdom
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { setupServer } from 'msw/node'
import { handlers } from '@/mocks/handlers'
import { Providers } from '@/app/providers'
import { EarningsFinancialModal } from './EarningsFinancialModal'

/**
 * 财报弹窗 · 利润表趋势内嵌守卫（16 财报日历补齐项）。
 *
 * 数据全部走 MSW 默认夹具（600519 → financialsFull 两期 income；000002 → 指标全 null；
 * 000003 → rows 空），不触网。EChart 换轻量替身（jsdom 无 canvas）。
 * 诚实红线：指标无有效数值时不画图、只给提示；rows 空时不渲染趋势块。
 */
vi.mock('@/shared/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel?: string }) => (
    <div data-testid="echart" data-aria={ariaLabel ?? null} />
  ),
}))

const server = setupServer(...handlers)

beforeAll(() => server.listen({ onUnhandledRequest: 'bypass' }))
afterEach(() => {
  server.resetHandlers()
  cleanup()
})
afterAll(() => server.close())

const FIND = { timeout: 5000 }

function renderModal(code: string, name?: string) {
  return render(
    <Providers>
      <EarningsFinancialModal open onClose={() => {}} code={code} name={name} />
    </Providers>,
  )
}

describe('EarningsFinancialModal · 利润表趋势内嵌', () => {
  it('income 默认展示三指标与营业总收入趋势图', async () => {
    renderModal('600519', '贵州茅台')
    expect(await screen.findByTestId('income-trend', {}, FIND)).toBeTruthy()
    const group = screen.getByRole('radiogroup', { name: '选择趋势指标' })
    expect(within(group).getAllByRole('radio')).toHaveLength(3)
    expect(screen.getByTestId('trend-metric-营业总收入').getAttribute('aria-checked')).toBe('true')
    expect(await screen.findByTestId('echart', {}, FIND)).toBeTruthy()
  })

  it('切换指标后选中态跟随且图表仍在', async () => {
    renderModal('600519', '贵州茅台')
    await screen.findByTestId('income-trend', {}, FIND)
    fireEvent.click(screen.getByTestId('trend-metric-归母净利润'))
    expect(screen.getByTestId('trend-metric-归母净利润').getAttribute('aria-checked')).toBe('true')
    expect(screen.getByTestId('trend-metric-营业总收入').getAttribute('aria-checked')).toBe('false')
    expect(screen.getByTestId('echart')).toBeTruthy()
  })

  it('指标全 null → 不绘图，只给诚实提示', async () => {
    renderModal('000002')
    await screen.findByTestId('income-trend', {}, FIND)
    expect(screen.queryByTestId('echart')).toBeNull()
    expect(screen.getByText(/无有效数值/)).toBeTruthy()
  })

  it('rows 空 → 财报表空态，不渲染趋势块', async () => {
    renderModal('000003')
    await screen.findByText('暂无财报数据', {}, FIND)
    expect(screen.queryByTestId('income-trend')).toBeNull()
  })

  it('切到资产负债表 → 趋势块隐藏', async () => {
    renderModal('600519', '贵州茅台')
    await screen.findByTestId('income-trend', {}, FIND)
    fireEvent.click(screen.getByTestId('fin-tab-balance'))
    expect(screen.queryByTestId('income-trend')).toBeNull()
  })

  it('三表有数据 → 提供「导出三表 CSV」入口（T-1328，v1 三表页有导出）', async () => {
    renderModal('600519', '贵州茅台')
    const btn = await screen.findByRole('button', { name: '导出财报三表 CSV' }, FIND)
    expect(btn.tagName).toBe('BUTTON')
    // 导出按钮与表格同处内容区（折叠卡/空态之外的可见入口）
    expect(screen.getByText(/导出当前 \d+ 行/)).toBeTruthy()
  })

  it('rows 空 → 不渲染导出入口（不导出空文件）', async () => {
    renderModal('000003')
    await screen.findByText('暂无财报数据', {}, FIND)
    expect(screen.queryByRole('button', { name: '导出财报三表 CSV' })).toBeNull()
  })

  it('受控 report：外部传 balance 即落资产负债表，切 tab 只回调不自作主张（T-1340）', async () => {
    const onReportChange = vi.fn()
    render(
      <Providers>
        <EarningsFinancialModal
          open
          onClose={() => {}}
          code="600519"
          name="贵州茅台"
          report="balance"
          onReportChange={onReportChange}
        />
      </Providers>,
    )
    await screen.findByTestId('fin-tab-balance', {}, FIND)
    expect(screen.getByTestId('fin-tab-balance').getAttribute('aria-checked')).toBe('true')

    fireEvent.click(screen.getByTestId('fin-tab-cash'))
    expect(onReportChange).toHaveBeenCalledWith('cash')
    // 受控：父级未改 prop，内部不得擅自切换
    expect(screen.getByTestId('fin-tab-balance').getAttribute('aria-checked')).toBe('true')
  })
})
