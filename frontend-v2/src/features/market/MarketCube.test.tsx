// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import type { MarketCube as MarketCubeData } from '@/api/schemas/read'
import { MarketCube } from './MarketCube'

vi.mock('@/lib/queries', () => ({ useMarketCube: vi.fn() }))

import { useMarketCube } from '@/lib/queries'

const mocked = vi.mocked(useMarketCube)
const asState = (o: Record<string, unknown>) => o as unknown as ReturnType<typeof useMarketCube>

const data: MarketCubeData = {
  tab: 'global',
  available: true,
  reason: null,
  updated_at: '2026-03-01 15:00:00',
  sections: [
    {
      title: '全球经济数据',
      cards: [
        { label: '黄金盎司', value: '2,100.00', delta: '▲ 1.20%', delta_dir: 'up',
          meta: 'COMEX · 行情时间 15:00', status: 'ok' },
        { label: '恐慌指数', value: '—', delta: '暂无数据', delta_dir: 'flat',
          meta: 'VIX 源暂不可用', status: 'unavailable' },
      ],
    },
    {
      title: '全球产业数据',
      cards: [
        { label: '🔬 半导体', value: '-1.20%', delta: '▼ -1.20%', delta_dir: 'down',
          meta: '匹配板块：半导体', status: 'ok', tone: 'down' },
      ],
    },
  ],
  note: '行情为页面加载时点快照；单源失败显性标注。',
}

const unavailable: MarketCubeData = {
  ...data,
  available: false,
  reason: '当前 tab 所有数据源均不可用',
  sections: [{ title: '有色', cards: [
    { label: '铜', value: '—', delta: '暂无数据', delta_dir: 'flat', meta: '源不可用', status: 'unavailable' },
  ] }],
}

beforeEach(() => mocked.mockReset())

describe('MarketCube · 页面', () => {
  it('loading 显示占位', () => {
    mocked.mockReturnValue(asState({ isLoading: true }))
    render(<MarketCube />)
    expect(screen.getByRole('status')).toBeTruthy()
  })

  it('error 显示错误态', () => {
    mocked.mockReturnValue(asState({ isError: true, error: new Error('cube down') }))
    render(<MarketCube />)
    expect(screen.getByRole('alert').textContent).toContain('cube down')
  })

  it('ok 渲染区块/卡片/涨跌汇总，缺失卡显「—」', () => {
    mocked.mockReturnValue(asState({ data }))
    render(<MarketCube />)
    expect(screen.getByText('全球经济数据')).toBeTruthy()
    expect(screen.getByText('全球产业数据')).toBeTruthy()
    expect(screen.getByText('2,100.00')).toBeTruthy()
    expect(screen.getByText('▲ 1.20%')).toBeTruthy()
    expect(screen.getByText('VIX 源暂不可用')).toBeTruthy()
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
    // 汇总：上涨 1 / 下跌 1 / 缺失 1
    expect(screen.getByText('上涨')).toBeTruthy()
    expect(screen.getByText('数据缺失')).toBeTruthy()
  })

  it('available=false 仍展示卡片并给出诚实横幅', () => {
    mocked.mockReturnValue(asState({ data: unavailable }))
    render(<MarketCube />)
    expect(screen.getByText(/当前 tab 所有数据源均不可用/)).toBeTruthy()
    expect(screen.getByText('源不可用')).toBeTruthy()
  })

  it('设置 tab 渲染数据来源与免责声明（不触发新查询渲染）', () => {
    mocked.mockReturnValue(asState({ data }))
    render(<MarketCube />)
    fireEvent.click(screen.getByRole('button', { name: '⚙️ 设置' }))
    expect(screen.getByText(/数据来源：东财外盘商品实时/)).toBeTruthy()
    expect(screen.getByText(/不构成任何投资建议/)).toBeTruthy()
  })
})

/**
 * T-1341：五个 tab 原本只活在本机 useState，把「有色」发给别人落地永远是「全球」。
 * 这里把 tab 写进 URL：?tab= 入边还原，切 tab 回写，回默认 global 时清空。
 */
describe('MarketCube · tab 深链（T-1341）', () => {
  it('?tab=metals 打开即按有色取数并选中该档', () => {
    mocked.mockReturnValue(asState({ data }))
    render(<MarketCube search={{ tab: 'metals' }} />)
    expect(mocked).toHaveBeenCalledWith('metals')
    expect(screen.getByRole('button', { name: '⛏ 有色' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', { name: '🌍 全球' }).getAttribute('aria-pressed')).toBe('false')
  })

  it('切 tab 回写 URL；切回默认全球时写空 search（地址栏不留键）', () => {
    mocked.mockReturnValue(asState({ data }))
    const onChange = vi.fn()
    render(<MarketCube onSearchChange={onChange} />)

    fireEvent.click(screen.getByRole('button', { name: '🤖 AI' }))
    expect(onChange).toHaveBeenLastCalledWith({ tab: 'ai' })

    fireEvent.click(screen.getByRole('button', { name: '🌍 全球' }))
    expect(onChange).toHaveBeenLastCalledWith({})
  })

  it('设置 tab 也能分享（?tab=settings 入边即落在设置说明）', () => {
    mocked.mockReturnValue(asState({ data }))
    render(<MarketCube search={{ tab: 'settings' }} />)
    expect(screen.getByText(/数据来源：东财外盘商品实时/)).toBeTruthy()
    expect(screen.getByRole('button', { name: '⚙️ 设置' }).getAttribute('aria-pressed')).toBe('true')
  })
})
