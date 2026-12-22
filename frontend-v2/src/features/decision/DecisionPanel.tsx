import { useDailySnapshot } from '@/lib/queries'
import { SnapshotView } from './SnapshotView'
import { AdvisorNotesPanel } from './AdvisorNotesPanel'
import { QueryState } from '@/shared/ui/States'
import { SectionTitle } from '@/shared/ui/EmphasisText'
import { AutoRefreshBar } from '@/shared/ui/AutoRefresh'

/** 54 今日决策面板：渲染后端算好的当日快照，前端不重算任何仓位规则（PLAN.md §5）。 */
export function DecisionPanel() {
  const q = useDailySnapshot()
  return (
    <div className="space-y-4">
      <SectionTitle as="h1">今日决策面板</SectionTitle>
      <AutoRefreshBar />
      <QueryState
        isLoading={q.isLoading}
        isError={q.isError}
        error={q.error}
        isEmpty={!q.data}
        onRetry={() => q.refetch()}
        retrying={q.isRefetching}
      >
        {q.data && <SnapshotView snapshot={q.data} />}
      </QueryState>
      <AdvisorNotesPanel />
    </div>
  )
}
