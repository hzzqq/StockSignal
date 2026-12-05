import { z } from 'zod'

/** 87 语音事件（GET/POST/DELETE /read/voice-events）。 */

export const VoiceHardLogicSchema = z
  .object({
    status: z.string().optional(),
    hard_logic: z.string().nullable().optional(),
    evidence: z.array(z.string()).optional(),
    reason: z.string().nullable().optional(),
  })
  .passthrough()

export const VoiceCardSchema = z.object({
  text: z.string(),
  factors: z
    .object({
      available: z.boolean(),
      reason: z.string().nullable().optional(),
      text: z.string().optional(),
      hard_logic: VoiceHardLogicSchema.nullable().optional(),
    })
    .passthrough(),
  urgency: z.object({
    level: z.string(),
    keywords: z.array(z.string()),
    label: z.string(),
  }),
  sentiment: z.object({
    lean: z.string(),
    keywords: z.array(z.string()),
    label: z.string(),
    pos: z.array(z.string()).optional(),
    neg: z.array(z.string()).optional(),
  }),
})
export type VoiceCard = z.infer<typeof VoiceCardSchema>

export const VoiceEntrySchema = z.object({
  ts: z.string().optional(),
  text: z.string(),
  event: z.string().optional(),
  urgency: z.string().optional(),
  sentiment: z.string().optional(),
  sentiment_lean: z.string().optional(),
})
export type VoiceEntry = z.infer<typeof VoiceEntrySchema>

export const VoiceEventListSchema = z.object({
  items: z.array(VoiceEntrySchema),
  count: z.number(),
})
export type VoiceEventList = z.infer<typeof VoiceEventListSchema>

export const VoiceTranscribeSchema = z.object({
  ok: z.boolean(),
  status: z.string().nullable().optional(),
  message: z.string(),
  saved: z.boolean(),
  text: z.string().nullable().optional(),
  card: VoiceCardSchema.nullable().optional(),
  entry: VoiceEntrySchema.nullable().optional(),
})
export type VoiceTranscribe = z.infer<typeof VoiceTranscribeSchema>

export const VoiceClearResultSchema = z.object({
  cleared: z.number(),
})

export const VoiceToDbResultSchema = z.object({
  ok: z.boolean(),
  message: z.string(),
})
export type VoiceToDbResult = z.infer<typeof VoiceToDbResultSchema>
