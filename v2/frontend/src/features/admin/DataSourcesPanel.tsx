import { lazy, Suspense } from 'react';
import type { PipelineRun, QdcEodUpdateOptions, SchedulerRuntime } from '../../api/client';
import { AdminWorkspaceNav } from '../../components/admin/AdminWorkspaceNav';
import { DailyWorkflowLinks } from '../../components/admin/DailyWorkflowLinks';
import { EvidenceWorkspace } from '../../components/admin/EvidenceWorkspace';
import { OverseasFactsPanel } from '../../components/admin/OverseasFactsPanel';
import { PersonalBackupCard } from '../../components/admin/PersonalBackupCard';
import { QdcWatermarkPanel } from '../../components/admin/QdcWatermarkPanel';
import { useAdminNavigation, type AdminExternalSync } from '../../hooks/useAdminNavigation';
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
  isActive?: boolean;
  externalAdminSync?: AdminExternalSync;
  onAdminPageNavigate?: (page: string) => void;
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
  isActive = true,
  externalAdminSync,
  onAdminPageNavigate,
  pipelineRun,
  pipelineLoading,
  runtime,
  onStartPipeline,
  onStartQdcSync,
  onStartQdcEodUpdate,
}: DataSourcesPanelProps) {
  const [adminNavigation, updateAdminNavigation] = useAdminNavigation(
    isActive,
    onAdminPageNavigate,
    externalAdminSync,
  );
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
        {sourcePage === 'evidence' && (
          <div className="space-y-3">
            <div className="surface-2-card rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span style={{ color: 'var(--fg-secondary)' }}>
                新闻收件箱、手动精选盘后轻导航与对象影响已升级为独立一级业务页。
              </span>
              <a href="/?view=news" className="quiet-button compact">
                前往新闻情报中心 →
              </a>
            </div>
            <EvidenceWorkspace
              mode={evidenceWorkspace}
              onModeChange={(mode) => updateAdminNavigation({ evidenceWorkspace: mode })}
            />
          </div>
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
