import { apiFetch } from './client'
import { apiMutate } from './write'
import {
  NlExecuteResultSchema,
  NlPresetsListSchema,
  NlPresetSaveResultSchema,
  NlPresetClearResultSchema,
  type NlExecuteInput,
  type NlExecuteResult,
  type NlPresetsList,
  type NlPresetSaveResult,
  type NlPresetClearResult,
} from './schemas/nlExecute'

/**
 * 81 自然语言选股 · 执行（parity D）。POST 走统一写层 apiMutate（Bearer + 401 刷新 + 信封解包）。
 */
export function postNlScreenExecute(input: NlExecuteInput): Promise<NlExecuteResult> {
  return apiMutate('/v2/nl-screen/execute', 'POST', input, NlExecuteResultSchema)
}

// ───────── 选股方案保存/清空（B3 批次，对接 A4-T3 presets 端点）─────────
// 诚实红线（对齐后端 _GLOBAL_NOTE）：方案存档为**全局共享 JSON 文件，非账号隔离**，
// 三个端点响应 data 均带 global=true + note，UI 必须如实标注，绝不谎称按用户隔离。

/** GET /api/v2/nl-screen/presets?limit=N —— 读取已保存选股方案（全局共享）。limit 1~100，缺省 20。 */
export async function getNlScreenPresets(limit = 20): Promise<NlPresetsList> {
  const q = new URLSearchParams({ limit: String(limit) })
  return NlPresetsListSchema.parse(await apiFetch<unknown>(`/v2/nl-screen/presets?${q.toString()}`))
}

/**
 * POST /api/v2/nl-screen/presets —— 保存一条选股方案（全局共享）。
 * saved=false 表示后端落盘失败（200 + message 说明），调用方必须如实呈现，不得洗成成功。
 */
export function postNlScreenPreset(query: string): Promise<NlPresetSaveResult> {
  return apiMutate('/v2/nl-screen/presets', 'POST', { query }, NlPresetSaveResultSchema)
}

/**
 * DELETE /api/v2/nl-screen/presets —— 清空全部选股方案（全局共享，危险操作）。
 * cleared：真实清除条数 / 文件缺失 0 / 失败 -1。
 */
export function deleteNlScreenPresets(): Promise<NlPresetClearResult> {
  return apiMutate('/v2/nl-screen/presets', 'DELETE', undefined, NlPresetClearResultSchema)
}
