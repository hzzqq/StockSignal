import { useEffect, useMemo, useState } from 'react'
import { CollapsibleCard } from '@/shared/ui/CollapsibleCard'

/**
 * 20/24 深度分析 · 相关视频（2026-12-05 补）。
 *
 * 对齐 v1 `modules/stock_research.py::fragment_stock_videos`：
 *  - 按「股票名 + 股票分析」生成 B站/百度视频/YouTube/抖音搜索链接（新标签打开）；
 *  - 粘贴 YouTube / B站 / 腾讯视频分享链接 → 转 iframe 内联播放；
 *  - 其它平台保留原链接（可点击），不伪造可播放；
 *  - 每个标的的视频清单存 sessionStorage（等价 v1 session_state，刷新页面仍在本会话）；
 *  - 删除为二次确认。
 *
 * 安全：iframe src 只来自本文件 `videoEmbedUrl` 的白名单转换结果，绝不直接使用用户输入；
 * 原链接只在 http(s) 协议下渲染为 <a>，其余协议按纯文本显示（React 自动转义，无 XSS）。
 */

const STORAGE_PREFIX = 'ss_stock_videos_'

export interface VideoItem {
  /** 可安全嵌入的 iframe src；null = 平台不支持内联，仅保留原链接。 */
  src: string | null
  raw: string
}

/** 把分享链接转换为白名单平台的嵌入地址；不支持/非 http(s) 返回 null。 */
export function videoEmbedUrl(raw: string): string | null {
  const url = raw.trim()
  if (!/^https?:\/\//i.test(url)) return null
  let m = url.match(/(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/)([\w-]{6,})/)
  if (m) return `https://www.youtube.com/embed/${m[1]}`
  m = url.match(/bilibili\.com\/video\/(BV[\w]+)/)
  if (m) return `https://player.bilibili.com/player.html?bvid=${m[1]}&autoplay=0&high_quality=1`
  m = url.match(/v\.qq\.com\/x\/cover\/\w+\/([\w]+)\.html/)
  if (m) return `https://v.qq.com/txp/iframe/player.html?vid=${m[1]}`
  return null
}

function isHttpUrl(url: string): boolean {
  return /^https?:\/\//i.test(url.trim())
}

function storageKey(code: string): string {
  return `${STORAGE_PREFIX}${code}`
}

/** 读会话内视频清单：任何异常/脏数据都回空数组，不让页面崩。 */
export function loadVideos(code: string): VideoItem[] {
  try {
    const raw = sessionStorage.getItem(storageKey(code))
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter((v): v is Record<string, unknown> => typeof v === 'object' && v !== null)
      .map((v) => ({ src: typeof v.src === 'string' ? v.src : null, raw: String(v.raw ?? '') }))
      .filter((v) => v.raw.length > 0)
  } catch {
    return []
  }
}

function saveVideos(code: string, list: VideoItem[]): void {
  try {
    sessionStorage.setItem(storageKey(code), JSON.stringify(list))
  } catch {
    // 存储不可用仅失去会话记忆，不影响当前页播放（与 v1 session_state 行为等价）
  }
}

export function StockVideos({ code, name }: { code: string; name?: string | null }) {
  const [videos, setVideos] = useState<VideoItem[]>(() => loadVideos(code))
  const [input, setInput] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  const [confirmIdx, setConfirmIdx] = useState<number | null>(null)

  useEffect(() => {
    saveVideos(code, videos)
  }, [code, videos])

  const links = useMemo(() => {
    const q = `${name && name.trim() ? name : code} 股票分析`
    const kw = encodeURIComponent(q)
    return [
      { label: '🅑️ B站', href: `https://search.bilibili.com/all?keyword=${kw}` },
      { label: '🔍 百度视频', href: `https://www.baidu.com/s?tn=baiduvi&wd=${kw}` },
      { label: '▶️ YouTube', href: `https://www.youtube.com/results?search_query=${kw}` },
      { label: '🎵 抖音', href: `https://www.douyin.com/search/${kw}` },
    ]
  }, [code, name])

  const add = () => {
    const raw = input.trim()
    if (!raw) return
    const src = videoEmbedUrl(raw)
    setVideos((list) => [...list, { src, raw }])
    setNotice(
      src
        ? '已添加视频'
        : '暂仅支持 YouTube / B站 / 腾讯视频 内联嵌入；其它平台已为你保留原链接，可点击观看。',
    )
    setInput('')
  }

  return (
    <CollapsibleCard
      title="📺 相关视频（把互联网上的股票视频接入项目）"
      summary={`${name && name.trim() ? name : code} · 已添加 ${videos.length} 个视频`}
    >
      <div>
        <div className="text-label text-sf-ink-3">
          {`「${name && name.trim() ? name : code}」相关视频聚合（点击在新标签打开对应平台搜索结果）：`}
        </div>
        <div className="mt-2 grid grid-cols-2 md:grid-cols-4 gap-2">
          {links.map((l) => (
            <a
              key={l.label}
              href={l.href}
              target="_blank"
              rel="noreferrer"
              className="rounded-tile border border-sf-line bg-sf-surface-2 px-2 py-2 text-center text-label font-semibold text-sf-ink hover:border-sf-accent hover:text-sf-accent"
            >
              {l.label}
            </a>
          ))}
        </div>

        <div className="mt-4 border-t border-sf-line pt-3">
          <label className="block text-label text-sf-ink-3" htmlFor={`stock-video-input-${code}`}>
            粘贴视频地址，内联嵌入播放（支持 YouTube / B站 / 腾讯视频分享链接）
          </label>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <input
              id={`stock-video-input-${code}`}
              type="url"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') add()
              }}
              placeholder="例如 https://www.bilibili.com/video/BVxxxx"
              className="min-w-[260px] flex-1 rounded-tile border border-sf-line bg-sf-surface px-2 py-1.5 text-body text-sf-ink"
            />
            <button
              type="button"
              onClick={add}
              disabled={input.trim() === ''}
              className="rounded-tile bg-[var(--color-btn-bg)] px-3 py-1.5 text-label font-semibold text-[var(--color-btn-ink)] hover:opacity-90 disabled:opacity-50"
            >
              ➕ 添加到本股视频
            </button>
          </div>
          {notice !== null && (
            <p role="status" className="mt-1 text-label text-sf-ink-3">
              {notice}
            </p>
          )}
        </div>

        {videos.length === 0 ? (
          <div role="status" className="mt-3 rounded-tile border border-sf-line bg-sf-surface-2 px-3 py-3 text-body text-sf-ink-2">
            尚未添加视频。粘贴上方链接即可把网络视频接到本股票分析页内联播放。
          </div>
        ) : (
          <div className="mt-3 space-y-3">
            {videos.map((v, i) => (
              <div key={`${v.raw}-${i}`} className="rounded-tile border border-sf-line bg-sf-surface-2 p-2">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    {v.src ? (
                      <iframe
                        src={v.src}
                        title={`${name ?? code} 相关视频 ${i + 1}`}
                        loading="lazy"
                        allowFullScreen
                        referrerPolicy="strict-origin-when-cross-origin"
                        className="h-[380px] w-full rounded-tile border-0"
                      />
                    ) : isHttpUrl(v.raw) ? (
                      <a
                        href={v.raw}
                        target="_blank"
                        rel="noreferrer noopener"
                        className="break-all text-body text-sf-accent underline underline-offset-4"
                      >
                        {v.raw}
                      </a>
                    ) : (
                      <span className="break-all text-body text-sf-ink-2">{v.raw}</span>
                    )}
                  </div>
                  <div className="flex shrink-0 flex-col gap-1">
                    {confirmIdx === i ? (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            setVideos((list) => list.filter((_, idx) => idx !== i))
                            setConfirmIdx(null)
                          }}
                          className="rounded-tile border border-sf-danger px-2 py-0.5 text-label text-sf-danger"
                        >
                          确认
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmIdx(null)}
                          className="rounded-tile border border-sf-line px-2 py-0.5 text-label text-sf-ink-3"
                        >
                          取消
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        aria-label={`移除视频 ${i + 1}`}
                        onClick={() => setConfirmIdx(i)}
                        className="rounded-tile border border-sf-line px-2 py-0.5 text-label text-sf-ink-3 hover:border-sf-danger hover:text-sf-danger"
                      >
                        ✕
                      </button>
                    )}
                  </div>
                </div>
                {!v.src && (
                  <p className="mt-1 text-label text-sf-ink-3">
                    该平台不支持内联嵌入，已保留原链接；点上方链接在新标签观看。
                  </p>
                )}
              </div>
            ))}
          </div>
        )}

        <p className="mt-3 text-label text-sf-ink-3">
          视频来自第三方平台，内容与本站无关；若平台限制第三方嵌入，页面可能空白，请点原链接观看。
          清单仅保存在当前浏览器会话（sessionStorage），不上传服务器。
        </p>
      </div>
    </CollapsibleCard>
  )
}
