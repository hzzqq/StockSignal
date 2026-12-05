import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from '@tanstack/react-query'
import * as api from '@/api/read'
import * as writeApi from '@/api/voice'
import type {
  VoiceEntry,
  VoiceEventList,
  VoiceToDbResult,
  VoiceTranscribe,
} from '@/api/schemas/read'

/** 87 语音事件查询/写层；写成功后失效历史缓存，避免「存档了但列表还是旧的」。 */

const KEY = ['read', 'voice-events'] as const

export function useVoiceEvents(limit = 20): UseQueryResult<VoiceEventList> {
  return useQuery({
    queryKey: [...KEY, limit],
    queryFn: () => api.getVoiceEvents(limit),
    staleTime: 0,
    retry: false,
  })
}

export function useTranscribeVoiceEvent(): UseMutationResult<VoiceTranscribe, Error, File> {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: writeApi.transcribeVoiceEvent,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: [...KEY] })
    },
  })
}

export function useClearVoiceEvents(): UseMutationResult<{ cleared: number }, Error, void> {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: writeApi.clearVoiceEvents,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: [...KEY] })
    },
  })
}

export function useSaveVoiceToDb(): UseMutationResult<
  VoiceToDbResult,
  Error,
  VoiceEntry & { ticker: string }
> {
  return useMutation({ mutationFn: writeApi.saveVoiceEventToDb })
}
