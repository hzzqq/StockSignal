// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { StockVideos, loadVideos, videoEmbedUrl } from './StockVideos'

function expand() {
  const region = screen.getByRole('region', { name: /相关视频/ })
  fireEvent.click(within(region).getByRole('button', { name: /展开/ }))
  return region
}

beforeEach(() => {
  sessionStorage.clear()
})

describe('StockVideos · 视频嵌入白名单', () => {
  it('videoEmbedUrl 仅转换 YouTube / B站 / 腾讯视频，非法/非 http(s) 返回 null', () => {
    expect(videoEmbedUrl('https://www.youtube.com/watch?v=abcd1234')).toBe(
      'https://www.youtube.com/embed/abcd1234',
    )
    expect(videoEmbedUrl('https://youtu.be/abcd1234')).toBe('https://www.youtube.com/embed/abcd1234')
    expect(videoEmbedUrl('https://www.bilibili.com/video/BV1xx411c7mD')).toBe(
      'https://player.bilibili.com/player.html?bvid=BV1xx411c7mD&autoplay=0&high_quality=1',
    )
    expect(videoEmbedUrl('https://v.qq.com/x/cover/abc123/xyz789.html')).toBe(
      'https://v.qq.com/txp/iframe/player.html?vid=xyz789',
    )
    expect(videoEmbedUrl('https://example.com/video/1')).toBeNull()
    expect(videoEmbedUrl('javascript:alert(1)')).toBeNull()
    expect(videoEmbedUrl('')).toBeNull()
  })

  it('展开后显示四平台搜索链接（关键词带股票名）', () => {
    render(<StockVideos code="600519" name="贵州茅台" />)
    expand()

    const bili = screen.getByRole('link', { name: /B站/ })
    expect(bili.getAttribute('href')).toContain('search.bilibili.com')
    expect(decodeURIComponent(bili.getAttribute('href') ?? '')).toContain('贵州茅台 股票分析')
    expect(screen.getByRole('link', { name: /百度视频/ }).getAttribute('href')).toContain('baidu.com')
    expect(screen.getByRole('link', { name: /YouTube/ }).getAttribute('href')).toContain('youtube.com')
    expect(screen.getByRole('link', { name: /抖音/ }).getAttribute('href')).toContain('douyin.com')
  })

  it('添加 B站链接 → 渲染白名单 iframe 并写入会话存储', () => {
    const { container } = render(<StockVideos code="600519" name="贵州茅台" />)
    expand()

    fireEvent.change(screen.getByPlaceholderText(/bilibili\.com/), {
      target: { value: 'https://www.bilibili.com/video/BV1xx411c7mD' },
    })
    fireEvent.click(screen.getByRole('button', { name: /添加到本股视频/ }))

    const iframe = container.querySelector('iframe')
    expect(iframe).toBeTruthy()
    expect(iframe?.getAttribute('src')).toBe(
      'https://player.bilibili.com/player.html?bvid=BV1xx411c7mD&autoplay=0&high_quality=1',
    )
    expect(loadVideos('600519')).toEqual([
      {
        src: 'https://player.bilibili.com/player.html?bvid=BV1xx411c7mD&autoplay=0&high_quality=1',
        raw: 'https://www.bilibili.com/video/BV1xx411c7mD',
      },
    ])
  })

  it('不支持的平台 → 保留原链接、不渲染 iframe，并给出诚实提示', () => {
    const { container } = render(<StockVideos code="600519" name="贵州茅台" />)
    expand()

    fireEvent.change(screen.getByPlaceholderText(/bilibili\.com/), {
      target: { value: 'https://example.com/video/1' },
    })
    fireEvent.click(screen.getByRole('button', { name: /添加到本股视频/ }))

    expect(container.querySelector('iframe')).toBeNull()
    expect(screen.getByRole('link', { name: 'https://example.com/video/1' })).toBeTruthy()
    expect(screen.getByText(/暂仅支持 YouTube \/ B站 \/ 腾讯视频/)).toBeTruthy()
  })

  it('javascript: 伪协议 → 纯文本展示，不生成可点击链接（XSS 防线）', () => {
    const { container } = render(<StockVideos code="600519" name="贵州茅台" />)
    expand()

    fireEvent.change(screen.getByPlaceholderText(/bilibili\.com/), {
      target: { value: 'javascript:alert(1)' },
    })
    fireEvent.click(screen.getByRole('button', { name: /添加到本股视频/ }))

    expect(container.querySelector('iframe')).toBeNull()
    expect(screen.getByText('javascript:alert(1)')).toBeTruthy()
    expect(container.querySelector('a[href^="javascript:"]')).toBeNull()
  })

  it('删除为二次确认：先点 ✕ 出现确认/取消，确认后才移除', () => {
    sessionStorage.setItem(
      'ss_stock_videos_600519',
      JSON.stringify([{ src: null, raw: 'https://example.com/video/1' }]),
    )
    render(<StockVideos code="600519" name="贵州茅台" />)
    expand()

    fireEvent.click(screen.getByRole('button', { name: '移除视频 1' }))
    expect(screen.getByRole('button', { name: '确认' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: '移除视频 1' })).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: '确认' }))
    expect(screen.getByText(/尚未添加视频/)).toBeTruthy()
    expect(loadVideos('600519')).toEqual([])
  })
})
