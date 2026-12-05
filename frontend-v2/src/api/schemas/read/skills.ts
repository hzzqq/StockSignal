import { z } from 'zod'

/** 83 分析规则库（GET /skills、GET /skills-preview、写端点同构返回 skills）。 */

export const SkillSchema = z.object({
  id: z.string(),
  name: z.string(),
  desc: z.string(),
  instruction: z.string(),
  scopes: z.array(z.string()),
  enabled: z.boolean(),
  builtin: z.boolean(),
})
export type Skill = z.infer<typeof SkillSchema>

export const SkillScopeSchema = z.object({
  key: z.string(),
  label: z.string(),
})
export type SkillScope = z.infer<typeof SkillScopeSchema>

export const SkillsListSchema = z.object({
  skills: z.array(SkillSchema),
})
export type SkillsList = z.infer<typeof SkillsListSchema>

export const SkillsResponseSchema = z.object({
  scopes: z.array(SkillScopeSchema),
  skills: z.array(SkillSchema),
  count: z.number(),
})
export type SkillsResponse = z.infer<typeof SkillsResponseSchema>

export const SkillsPreviewSchema = z.object({
  scope: z.string(),
  count: z.number(),
  prompt: z.string(),
})
export type SkillsPreview = z.infer<typeof SkillsPreviewSchema>

/** 新增规则请求体（与后端校验口径一致）。 */
export const SkillCreateSchema = z.object({
  name: z.string().min(1).max(100),
  desc: z.string().max(200),
  instruction: z.string().min(1).max(5000),
  scopes: z.array(z.string()).min(1),
})
export type SkillCreate = z.infer<typeof SkillCreateSchema>
