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
        {/* 诚实说明：新闻/宏观/板块拆解在「五维综合评分」异步任务中给出，不在本页自动发起。 */}
        <p className="text-label text-sf-ink-3">
          新闻情绪 / 宏观 / 板块拆解由「五维综合评分」异步任务（analysis 引擎）给出；事件因子与事件驱动榜见 /events。
        </p>
      </div>
    </Card>
  )
}
