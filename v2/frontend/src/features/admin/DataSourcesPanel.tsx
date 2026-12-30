import { lazy, Suspense } from 'react';
import type { PipelineRun, QdcEodUpdateOptions, SchedulerRuntime } from '../../api/client';
import { AdminWorkspaceNav } from '../../components/admin/AdminWorkspaceNav';
import { PersonalBackupCard } from '../../components/admin/PersonalBackupCard';
import { QdcWatermarkPanel } from '../../components/admin/QdcWatermarkPanel';
import { useAdminNavigation, type AdminExternalSync } from '../../hooks/useAdminNavigation';
import { ResearchRoutesPanel } from './ResearchRoutesPanel';

const DataBrowserPanel = lazy(() =>
  import('../../components/DataBrowserPanel').then(({ DataBrowserPanel: Component }) => ({ default: Component })),
);

export type DataSourcesPanelProps = {
  isActive?: boolean;
  externalAdminSync?: AdminExternalSync;
  onAdminPageNavigate?: (page: string) => void;
  pipelineRun: PipelineRun | null;
  pipelineLoading: boolean;
  runtime: SchedulerRuntime | null;
  onStartPipeline?: (
    tradeDate?: string,
    profile?: 'core_daily' | 'daily_closeout' | 'legacy',
    tasks?: string[],
    endDate?: string,
  ) => void;
  onStartQdcSync: (domains?: string[]) => void;
  onStartQdcEodUpdate?: (options: QdcEodUpdateOptions) => void;
};

export function DataSourcesPanel({
  isActive = true,
  externalAdminSync,
  onAdminPageNavigate,
  pipelineRun,
  pipelineLoading,
  runtime,
  onStartQdcSync,
  onStartQdcEodUpdate,
}: DataSourcesPanelProps) {
  const [adminNavigation, updateAdminNavigation] = useAdminNavigation(
    isActive,
    onAdminPageNavigate,
    externalAdminSync,
  );
  const { page: sourcePage } = adminNavigation;

  return (
    <section className="sources-layout admin-workspace-layout">
      <AdminWorkspaceNav activePage={sourcePage} onSelect={(page) => updateAdminNavigation({ page })} />
      <main
        id={`admin-workspace-panel-${sourcePage}`}
        className="admin-workspace-main"
        role="tabpanel"
        aria-labelledby={`admin-workspace-tab-${sourcePage}`}
      >
        {sourcePage === 'operations' && (
          <div className="sp-bento-12" data-testid="admin-operations-bento">
            <div className="sp-col-8 min-w-0" data-testid="admin-watermark-col">
              <QdcWatermarkPanel
                pipelineRun={pipelineRun}
                pipelineLoading={pipelineLoading}
                runtime={runtime}
                onStartQdcSync={onStartQdcSync}
                onStartQdcEodUpdate={onStartQdcEodUpdate}
              />
            </div>
            <aside className="sp-col-4 sp-sticky-rail min-w-0" data-testid="admin-backup-rail">
              <PersonalBackupCard />
            </aside>
          </div>
        )}
        {sourcePage === 'routes' && <ResearchRoutesPanel />}
        {sourcePage === 'browser' && (
          <Suspense fallback={<div className="panel-loading">加载数据浏览模块中</div>}>
            <DataBrowserPanel />
          </Suspense>
        )}
      </main>
    </section>
  );
}
