import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from '@tanstack/react-query'
import * as api from '@/api/read'
import * as writeApi from '@/api/skills'
import type {
  SkillCreate,
  SkillsList,
  SkillsPreview,
  SkillsResponse,
} from '@/api/schemas/read'

/**
 * 83 分析规则库查询/写层。
 * 读写共用 ['read','skills'] 缓存键；任何写成功都失效全量与各场景预览，
 * 避免「改完开关但预览还是旧规则」这类假成功。
 * 写请求统一落在 src/api/skills.ts（apiMutate），本层只负责缓存失效。
 */

const SKILLS_KEY = ['read', 'skills'] as const
const PREVIEW_KEY = ['read', 'skills-preview'] as const

export function useSkills(): UseQueryResult<SkillsResponse> {
  return useQuery({
    queryKey: SKILLS_KEY,
    queryFn: api.getSkills,
    staleTime: 0,
    retry: false,
  })
}

export function useSkillsPreview(scope: string, enabled = true): UseQueryResult<SkillsPreview> {
  return useQuery({
    queryKey: [...PREVIEW_KEY, scope],
    queryFn: () => api.getSkillsPreview(scope),
    staleTime: 0,
    retry: false,
    enabled,
  })
}

function useInvalidateSkills() {
  const qc = useQueryClient()
  return () => {
    void qc.invalidateQueries({ queryKey: [...SKILLS_KEY] })
    void qc.invalidateQueries({ queryKey: [...PREVIEW_KEY] })
  }
}

export function useCreateSkill(): UseMutationResult<SkillsList, Error, SkillCreate> {
  const invalidate = useInvalidateSkills()
  return useMutation({
    mutationFn: writeApi.createSkill,
    onSuccess: invalidate,
  })
}

export function useSetSkillEnabled(): UseMutationResult<
  SkillsList,
  Error,
  { id: string; enabled: boolean }
> {
  const invalidate = useInvalidateSkills()
  return useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      writeApi.setSkillEnabled(id, enabled),
    onSuccess: invalidate,
  })
}

export function useDeleteSkill(): UseMutationResult<SkillsList, Error, { id: string }> {
  const invalidate = useInvalidateSkills()
  return useMutation({
    mutationFn: ({ id }: { id: string }) => writeApi.deleteSkill(id),
    onSuccess: invalidate,
  })
}

export function useResetSkills(): UseMutationResult<SkillsList, Error, void> {
  const invalidate = useInvalidateSkills()
  return useMutation({
    mutationFn: writeApi.resetSkills,
    onSuccess: invalidate,
  })
}
