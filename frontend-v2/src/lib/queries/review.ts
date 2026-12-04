import { useMutation, type UseMutationResult } from '@tanstack/react-query'
import { useWriteMutation } from '@/lib/mutations'
import * as api from '@/api/batchB'
import {
  ReviewNotesDataSchema,
  type ReviewNotesWrite,
  type ReviewNotesData,
  type ReviewImageUploadData,
} from '@/api/schemas/batchBWrite'

/**
 * 复盘笔记写层（P2-7：原 queriesBatchB 按领域拆分）。
 * 保存走统一 mutation 工厂；图片上传因 multipart 走专用 useMutation。
 */

const REVIEW_KEYS = {
  reviewNotes: ['review-notes'] as const,
}

/** 既有 read 读 key（写入后一并失效，让已有页面重取真实值）。 */
const LEGACY_REVIEW_NOTES_READ_KEY = ['read', 'review-notes'] as const

/** 复盘笔记保存：页面直接传 { date, content }。 */
export function useSaveReviewNotes(): UseMutationResult<
  ReviewNotesData,
  Error,
  ReviewNotesWrite
> {
  return useWriteMutation<ReviewNotesWrite, ReviewNotesData>({
    path: '/v2/read/review-notes',
    method: 'PUT',
    body: (vars) => vars,
    schema: ReviewNotesDataSchema,
    invalidateKeys: [REVIEW_KEYS.reviewNotes, LEGACY_REVIEW_NOTES_READ_KEY],
  })
}

/**
 * 复盘图片上传（POST multipart /api/v2/read/review-images，51 晨报 parity）。
 *
 * 不走 useWriteMutation：该工厂经 apiMutate 发请求，会把 body JSON.stringify 并强制
 * Content-Type: application/json，而 multipart 必须原样传 FormData（见 apiMutateForm 注释），
 * 故这里直接用 useMutation 调专用 api.uploadReviewImage。
 * 上传不产生任何读端点可感知的状态变化（图片无列表读接口，链接由笔记文本承载），
 * 故无 invalidateKeys；失败原样抛 Error，由页面内联展示（与保存笔记的错误呈现惯例一致）。
 */
export function useUploadReviewImage(): UseMutationResult<
  ReviewImageUploadData,
  Error,
  { file: File; date: string }
> {
  return useMutation<ReviewImageUploadData, Error, { file: File; date: string }>({
    mutationFn: ({ file, date }) => api.uploadReviewImage(file, date),
  })
}
