import { apiMutate } from './write'
import {
  ScreenerRunRequestSchema,
  ScreenerRunResultSchema,
  type ScreenerRunRequest,
  type ScreenerRunResult,
} from './schemas/read'

/**
 * 32 智能选股运行（POST /v2/read/screener-run）。
 * 计算型请求，经统一写层以保证鉴权/401 刷新/信封解包一致；不产生服务端状态。
 */
export function runSmartScreener(body: ScreenerRunRequest): Promise<ScreenerRunResult> {
  const parsed = ScreenerRunRequestSchema.parse(body)
  return apiMutate('/v2/read/screener-run', 'POST', parsed, ScreenerRunResultSchema)
}
