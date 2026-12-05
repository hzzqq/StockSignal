import { apiMutate, apiMutateForm } from './write'
import type { VoiceEntry } from './schemas/read'
import {
  VoiceClearResultSchema,
  VoiceToDbResultSchema,
  VoiceTranscribeSchema,
  type VoiceToDbResult,
  type VoiceTranscribe,
} from './schemas/read'

/**
 * 87 语音事件写层：上传音频（multipart）→ 转写/标注；清空历史；写入事件主表。
 * 所有请求经统一写层（Bearer + 401 单飞刷新 + 信封解包 + Zod 严格解析）。
 */

export function transcribeVoiceEvent(file: File): Promise<VoiceTranscribe> {
  const form = new FormData()
  form.append('file', file, file.name || 'audio.webm')
  return apiMutateForm('/v2/read/voice-events', form, VoiceTranscribeSchema)
}

export function clearVoiceEvents(): Promise<{ cleared: number }> {
  return apiMutate('/v2/read/voice-events', 'DELETE', undefined, VoiceClearResultSchema)
}

export function saveVoiceEventToDb(
  entry: VoiceEntry & { ticker: string },
): Promise<VoiceToDbResult> {
  return apiMutate(
    '/v2/read/voice-events/to-events',
    'POST',
    entry,
    VoiceToDbResultSchema,
  )
}
