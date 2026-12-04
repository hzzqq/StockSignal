import { Card } from '@/shared/ui/Card'
import { TechnicalScoreSection } from './TechnicalScoreSection'
import { SixDimSection } from './SixDimSection'
import { CompositeSection } from './CompositeSection'

export function ScoreZone({ code }: { code: string }) {
  return (
    <Card title="多维度评分">
      <div className="flow">
        <TechnicalScoreSection code={code} />
        <SixDimSection code={code} />
        <CompositeSection code={code} />
        {/* 诚实说明：以下三类评分为重型异步引擎能力，v2 未 API 化，不伪造。 */}
        <p className="text-label text-sf-ink-3">
          信号/事件/宏观板块评分依赖重型异步引擎，可走 /legacy 查看旧版
        </p>
      </div>
    </Card>
  )
}
