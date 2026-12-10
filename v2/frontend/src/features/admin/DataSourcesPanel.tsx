import { lazy, Suspense } from 'react';
import type { PipelineRun, QdcEodUpdateOptions, SchedulerRuntime } from '../../api/client';
import { AdminWorkspaceNav } from '../../components/admin/AdminWorkspaceNav';
import { DailyWorkflowLinks } from '../../components/admin/DailyWorkflowLinks';
import { EvidenceWorkspace } from '../../components/admin/EvidenceWorkspace';
import { OverseasFactsPanel } from '../../components/admin/OverseasFactsPanel';
import { QdcWatermarkPanel } from '../../components/admin/QdcWatermarkPanel';
import { useAdminNavigation } from '../../hooks/useAdminNavigation';
import { ResearchRoutesPanel } from './ResearchRoutesPanel';

const DataBrowserPanel = lazy(() =>
  import('../../components/DataBrowserPanel').then(({ DataBrowserPanel: Component }) => ({ default: Component })),
);
const FullMarketSectorPanel = lazy(() =>
  import('../../components/FullMarketSectorPanel').then(({ FullMarketSectorPanel: Component }) => ({
    default: Component,
  })),
);
const SectorTaxonomyCrosswalkPanel = lazy(() =>
  import('../../components/SectorTaxonomyCrosswalkPanel').then(({ SectorTaxonomyCrosswalkPanel: Component }) => ({
    default: Component,
  })),
);

export type DataSourcesPanelProps = {
  pipelineRun: PipelineRun | null;
  pipelineLoading: boolean;
  runtime: SchedulerRuntime | null;
  onStartPipeline: (
    tradeDate?: string,
    profile?: 'core_daily' | 'daily_closeout' | 'legacy',
    tasks?: string[],
    endDate?: string,
  ) => void;
  onStartQdcSync: (domains?: string[]) => void;
  onStartQdcEodUpdate?: (options: QdcEodUpdateOptions) => void;
};

export function DataSourcesPanel({
  pipelineRun,
  pipelineLoading,
  runtime,
  onStartPipeline,
  onStartQdcSync,
  onStartQdcEodUpdate,
}: DataSourcesPanelProps) {
  const [adminNavigation, updateAdminNavigation] = useAdminNavigation();
  const { page: sourcePage, evidenceWorkspace } = adminNavigation;

  return (
    <section className="sources-layout admin-workspace-layout">
      <AdminWorkspaceNav activePage={sourcePage} onSelect={(page) => updateAdminNavigation({ page })} />
      <main
        id={`admin-workspace-panel-${sourcePage}`}
        className="admin-workspace-main"
        role="tabpanel"
        aria-labelledby={`admin-workspace-tab-${sourcePage}`}
      >
        {(sourcePage === 'operations' || sourcePage === 'evidence') && <DailyWorkflowLinks />}
        {sourcePage === 'operations' && (
          <QdcWatermarkPanel
            pipelineRun={pipelineRun}
            pipelineLoading={pipelineLoading}
            runtime={runtime}
            onStartQdcSync={onStartQdcSync}
            onStartQdcEodUpdate={onStartQdcEodUpdate}
          />
        )}
        {sourcePage === 'routes' && <ResearchRoutesPanel />}
        {sourcePage === 'evidence' && (
          <EvidenceWorkspace
            mode={evidenceWorkspace}
            onModeChange={(mode) => updateAdminNavigation({ evidenceWorkspace: mode })}
          />
        )}
        {sourcePage === 'browser' && (
          <Suspense fallback={<div className="panel-loading">加载数据浏览模块中</div>}>
            <DataBrowserPanel />
          </Suspense>
        )}
        {sourcePage === 'sectors' && (
          <Suspense fallback={<div className="panel-loading">加载板块模块中</div>}>
            <FullMarketSectorPanel />
          </Suspense>
        )}
        {sourcePage === 'crosswalk' && (
          <Suspense fallback={<div className="panel-loading">加载口径对照模块中</div>}>
            <SectorTaxonomyCrosswalkPanel />
          </Suspense>
        )}
        {sourcePage === 'overseas' && (
          <OverseasFactsPanel
            pipelineRun={pipelineRun}
            pipelineLoading={pipelineLoading}
            error={pipelineRun?.error_message ?? null}
            onStartPipeline={onStartPipeline}
          />
        )}
      </main>
    </section>
  );
}
