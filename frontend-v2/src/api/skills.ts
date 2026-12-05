import { apiMutate } from './write'
import { SkillsListSchema, type SkillCreate, type SkillsList } from './schemas/read'

/**
 * 83 分析规则库写层（全部经 apiMutate：Bearer + 401 单飞刷新 + 信封解包）。
 * 写端点只改规则库本身；PUT 仅切换启停，规则内容由人维护。
 */

export function createSkill(body: SkillCreate): Promise<SkillsList> {
  return apiMutate('/v2/read/skills', 'POST', body, SkillsListSchema)
}

export function setSkillEnabled(id: string, enabled: boolean): Promise<SkillsList> {
  return apiMutate(
    `/v2/read/skills/${encodeURIComponent(id)}`,
    'PUT',
    { enabled },
    SkillsListSchema,
  )
}

export function deleteSkill(id: string): Promise<SkillsList> {
  return apiMutate(
    `/v2/read/skills/${encodeURIComponent(id)}`,
    'DELETE',
    undefined,
    SkillsListSchema,
  )
}

export function resetSkills(): Promise<SkillsList> {
  return apiMutate('/v2/read/skills-reset', 'POST', undefined, SkillsListSchema)
}
