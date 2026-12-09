import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import { DailyWorkflowLinks } from '../../components/admin/DailyWorkflowLinks';
import { Activity, Database, GitBranch, RefreshCw, Search } from 'lucide-react';
import type { AuditItem, DataSourceRecommendation, HistoryQualityOverview, QualityDomainStatus } from '../../api/client';
import { DailyUniverseUpdatePanel } from '../../components/DailyUniverseUpdatePanel';
import { DataGapLedgerPanel } from '../../components/DataGapLedgerPanel';
import { SourceCapabilityMatrixPanel } from '../../components/SourceCapabilityMatrixPanel';
import { HistoryStateBackfillPanel } from '../../components/admin/HistoryStateBackfillPanel';
import { DatahubcoNewsImportPanel } from '../../components/admin/DatahubcoNewsImportPanel';
import { EvidenceWorkspace } from '../../components/admin/EvidenceWorkspace';
import { OverseasFactsPanel } from '../../components/admin/OverseasFactsPanel';
import { QdcWatermarkPanel } from '../../components/admin/QdcWatermarkPanel';
import { MarketContextSourceBaselinePanel, MarketContextSourceProbePanel } from '../../components/admin/SourceGovernancePanels';
import { AdminWorkspaceNav } from '../../components/admin/AdminWorkspaceNav';
import { ResearchRoutesPanel } from './ResearchRoutesPanel';
import { AdminSubWorkspaceNav } from '../../components/admin/AdminSubWorkspaceNav';
import { QualityWorkspaceNav } from '../../components/admin/QualityWorkspaceNav';
import { useAdminNavigation, type AdminGovernanceWorkspace, type AdminOperationsWorkspace } from '../../hooks/useAdminNavigation';
import { historyDate, numberValue } from '../../utils/display';
import { categoryLabel, isActiveJob, jobStatusLabel, sourceItem, statusLabel } from './adminDisplay';

const DataBrowserPanel = lazy(() => import('../../components/DataBrowserPanel').then(({ DataBrowserPanel: Component }) => ({ default: Component })));
const FullMarketSectorPanel = lazy(() => import('../../components/FullMarketSectorPanel').then(({ FullMarketSectorPanel: Component }) => ({ default: Component })));
const SectorTaxonomyCrosswalkPanel = lazy(() => import('../../components/SectorTaxonomyCrosswalkPanel').then(({ SectorTaxonomyCrosswalkPanel: Component }) => ({ default: Component })));
export function DataSourcesPanel({ historyQualityPanel: HistoryQualityPanel, audit, job, quality, coverage, marketContextQuality, marketContextJobs, marketContextJobLoading, marketContextJobError, onCreateMarketContextAudit, onRerunMarketContextAudit, marketContextRepairJobs, marketContextRepairLoading, marketContextRepairError, onCreateMarketContextRepair, onRerunMarketContextRepair, sourceProbeCandidates, sourceProbeJobs, sourceProbeLoading, sourceProbeError, onCreateSourceProbe, onRerunSourceProbe, sourceBaselines, sourceBaselineLoading, sourceBaselineError, onApproveSourceBaselines, qualityLoading, qualityError, calendarFeedback, gapJobs, gapJobLoading, onRefreshCalendar, onCreateGapJob, onCreateFinancialGapJob, onRunGapJob, pipelineRun, pipelineLoading, dailyCloseoutRefreshToken, runtime, domains, selectedDomain, onSelectDomain, onRunAudit, onRefreshQuality, onStartPipeline, onStartQdcSync, onStartQdcEodUpdate, onLoadLegacyAdminData, onRetryPipelineRun, onStartThemePreview, onStartAnalysisSnapshot, onStartHistoricalThemeV2Batch, onStartHistoricalAnalysisMaterializationBatch, onToggleRuntime, universeCoverage, universeJobs, universeLoading, universeError, onRefreshUniverse, onCreateUniverseBackfill, onResumeUniverseJob, universeScope, universeScopeId, universeScopeLoading, onSelectUniverseScope, universeMarketMetric, universeMarketMetricLoading, universeMarketMetricSaving, onBuildUniverseMarketMetric, backtestReadiness, backtestReadinessLoading, onRefreshBacktestReadiness, replayReadiness, replayReadinessLoading, replayReadinessError, onCheckReplayReadiness, historyStateJobs, historyStateLoading, historyStateError, onRefreshHistoryStateJobs, onResumeHistoryStateJob, dailyUpdateJobs, dailyUpdateQuality, dailyUpdateScanJobs, dailyUpdateScanLoading, dailyUpdateScanError, dailyUpdateLoading, dailyUpdateError, onRefreshDailyUpdates, onStartDailyUpdate, onResumeDailyUpdate, onScanDailyQuality, onRetryDailyQualityScan, onRepairDataGap, onRepairCloseoutAction, historicalScoringLinkageReplay, onHistoricalScoringLinkageReplayChange, historicalResearchEventLinkage, onHistoricalResearchEventLinkageChange }: any) {
  const [adminNavigation, updateAdminNavigation] = useAdminNavigation();
  const { page: sourcePage, qualityWorkspace, operationsWorkspace, governanceWorkspace, evidenceWorkspace, knowledgeTool } = adminNavigation;
  const [legacyMaintenanceOpen, setLegacyMaintenanceOpen] = useState(false);

  useEffect(() => {
    if (sourcePage === 'quality' || sourcePage === 'governance' || sourcePage === 'ledger') {
      onLoadLegacyAdminData?.();
    }
  }, [sourcePage, onLoadLegacyAdminData]);

  useEffect(() => {
    if (legacyMaintenanceOpen) {
      onLoadLegacyAdminData?.();
    }
  }, [legacyMaintenanceOpen, onLoadLegacyAdminData]);
  const auditData = audit?.data;
  const recommendations: Record<string, DataSourceRecommendation> = auditData?.recommended_config ?? {};
  const auditItems = auditData?.items ?? [];
  const typedQuality = quality as HistoryQualityOverview | null;
  const activeJob = isActiveJob(job) ? job : null;
  const groupedItems = useMemo(() => {
    const groups = new Map<string, AuditItem[]>();
    for (const item of auditItems) {
      groups.set(item.category, [...(groups.get(item.category) ?? []), item]);
    }
    return Array.from(groups.entries());
  }, [auditItems]);
  const focusQualityDomainAction = (domain: QualityDomainStatus) => {
    const action = domain.recommended_action;
    if (action === 'create_financial_gap_job') {
      updateAdminNavigation({ qualityWorkspace: 'coverage' });
      onCreateFinancialGapJob();
      return;
    }
    if (action === 'create_coverage_gap_job') {
      updateAdminNavigation({ qualityWorkspace: 'coverage' });
      const row = typedQuality?.tables.stock_daily_v2;
      if (row?.start_date && row.end_date) {
        onCreateGapJob({ ...row, table_key: 'stock_daily_v2' });
      } else {
        document.getElementById('quality-coverage-matrix')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
      return;
    }
    if (action === 'create_universe_backfill_job') {
      updateAdminNavigation({ qualityWorkspace: 'coverage' });
      const missingDates = typedQuality?.quality_domains
        ?.find((item) => item.domain_id === 'universe_history')
        ?.missing_items ?? [];
      if (missingDates.length > 0) {
        onCreateUniverseBackfill(missingDates[0], missingDates[missingDates.length - 1]);
      } else {
        document.getElementById('quality-universe-coverage')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
      return;
    }
    if (action === 'rerun_target_day') {
      updateAdminNavigation({ qualityWorkspace: 'operations' });
      const targetDate = String(domain.latest_business_date ?? typedQuality?.summary?.latest_business_date ?? '').slice(0, 10);
      if (targetDate && window.confirm(`将以 ${historyDate(targetDate)} 为目标日执行一次核心每日更新，是否继续？`)) {
        onStartPipeline(targetDate);
      }
      return;
    }
    if (action === 'refresh_theme_snapshot') {
      updateAdminNavigation({ qualityWorkspace: 'analysis' });
      if (window.confirm('将对当前选择领域执行题材评分快照验收，是否继续？')) {
        onStartThemePreview();
      }
      return;
    }
    const target = action === 'refresh_theme_snapshot'
      ? 'quality-theme-preview'
      : action === 'create_universe_backfill_job'
        ? 'quality-universe-coverage'
        : action === 'create_financial_gap_job'
          ? 'quality-financial'
          : action === 'create_coverage_gap_job'
            ? 'quality-coverage-matrix'
            : action === 'rerun_target_day' || action === 'refresh_stock_master'
              ? 'source-daily-update'
              : 'source-governance';
    const targetPage: 'operations' | 'quality' | 'governance' = target === 'source-daily-update'
      ? 'operations'
      : target === 'source-governance'
        ? 'governance'
        : 'quality';
    if (targetPage === 'operations') updateAdminNavigation({ operationsWorkspace: 'daily_update' });
    if (targetPage === 'governance') updateAdminNavigation({ governanceWorkspace: 'source_probe' });
    if (targetPage === 'quality') {
      updateAdminNavigation({ qualityWorkspace: target === 'quality-theme-preview' ? 'analysis' : target === 'quality-universe-coverage' || target === 'quality-financial' || target === 'quality-coverage-matrix' ? 'coverage' : 'summary' });
    }
    if (sourcePage !== targetPage) updateAdminNavigation({ page: targetPage });
    window.setTimeout(() => {
      document.getElementById(target)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 0);
  };

  return (
    <section className="sources-layout admin-workspace-layout">
      <AdminWorkspaceNav activePage={sourcePage} onSelect={(page) => updateAdminNavigation({ page })} />
      <main id={`admin-workspace-panel-${sourcePage}`} className="admin-workspace-main" role='tabpanel' aria-labelledby={`admin-workspace-tab-${sourcePage}`}>
      {['operations','quality','evidence'].includes(sourcePage) && <DailyWorkflowLinks />}
      {sourcePage === 'routes' ? <ResearchRoutesPanel /> : sourcePage === 'evidence' ? <EvidenceWorkspace mode={evidenceWorkspace} tool={knowledgeTool}
        onModeChange={mode => updateAdminNavigation({ evidenceWorkspace: mode })}
        onToolChange={tool => updateAdminNavigation({ knowledgeTool: tool })} /> : sourcePage === 'browser' ? <Suspense fallback={<div className='panel-loading'>加载数据浏览模块中</div>}><DataBrowserPanel /></Suspense> : sourcePage === 'sectors' ? <Suspense fallback={<div className='panel-loading'>加载板块模块中</div>}><FullMarketSectorPanel /></Suspense> : sourcePage === 'crosswalk' ? <Suspense fallback={<div className='panel-loading'>加载口径对照模块中</div>}><SectorTaxonomyCrosswalkPanel /></Suspense> : sourcePage === 'ledger' ? <DataGapLedgerPanel quality={quality} coverage={coverage} gapJobs={gapJobs} loading={qualityLoading} onRefresh={onRefreshQuality} onAction={onRepairDataGap} pipelineRun={pipelineRun} pipelineLoading={pipelineLoading} /> : sourcePage === 'overseas' ? <OverseasFactsPanel pipelineRun={pipelineRun} pipelineLoading={pipelineLoading} error={pipelineRun?.error_message ?? null} onStartPipeline={onStartPipeline} /> : <>
      <nav className="source-page-nav" aria-label="系统管理页面导航">
        <strong className="source-page-nav-title">数据源工作台</strong>
        {sourcePage === 'operations' && <a href="#source-daily-update"><RefreshCw size={14} />运行工作区</a>}
        {sourcePage === 'governance' && <a href="#source-overview"><GitBranch size={14} />来源工作区</a>}
        {sourcePage === 'quality' && <a href="#source-quality"><Activity size={14} />质量工作区</a>}
      </nav>
      {sourcePage === 'operations' && <>
        <QdcWatermarkPanel
          pipelineRun={pipelineRun}
          pipelineLoading={pipelineLoading}
          runtime={runtime}
          onStartQdcSync={onStartQdcSync}
          onStartQdcEodUpdate={onStartQdcEodUpdate}
        />
        <details
          className="legacy-maintenance-fold"
          data-panel="legacy-maintenance"
          open={legacyMaintenanceOpen}
          onToggle={(event) => setLegacyMaintenanceOpen((event.currentTarget as HTMLDetailsElement).open)}
          style={{ marginTop: '14px', border: '1px solid rgba(148, 163, 184, 0.25)', borderRadius: '10px', padding: '10px 14px' }}
        >
          <summary style={{ cursor: 'pointer', fontWeight: 600 }}>
            历史维护（旧库多源补数、每日宇宙扫描与历史新闻导入，默认折叠）
          </summary>
          {legacyMaintenanceOpen && (
            <div style={{ marginTop: '12px' }}>
              <AdminSubWorkspaceNav
                title='旧库运行与补数'
                subtitle='仅用于历史旧库维护；常规 QDC 同步请使用上方 QDC 9 域看板'
                activeKey={operationsWorkspace}
                onSelect={(key) => updateAdminNavigation({ operationsWorkspace: key as AdminOperationsWorkspace })}
                panelIds={{ daily_update: 'source-daily-update', news_import: 'source-news-import' }}
                items={[
                  { key: 'daily_update', label: '旧每日宇宙更新', hint: '执行旧多源单日宇宙更新和滚动质量扫描', icon: RefreshCw },
                  { key: 'news_import', label: '旧新闻导入', hint: '导入 Datahubco 历史新闻事实', icon: Database },
                ]}
              />
              {operationsWorkspace === 'daily_update' && <div id="source-daily-update" className="source-section-block source-section-daily">
                <div className="source-section-heading"><RefreshCw size={16} /><span>每日宇宙更新（旧多源）</span><small>执行单日更新、查看任务进度和滚动质量扫描</small></div>
                <DailyUniverseUpdatePanel jobs={dailyUpdateJobs} quality={dailyUpdateQuality} scanJobs={dailyUpdateScanJobs} scanLoading={dailyUpdateScanLoading} scanError={dailyUpdateScanError} loading={dailyUpdateLoading} error={dailyUpdateError} onRefresh={onRefreshDailyUpdates} onStart={onStartDailyUpdate} onResume={onResumeDailyUpdate} onScan={onScanDailyQuality} onRetryScan={onRetryDailyQualityScan} />
              </div>}
              {operationsWorkspace === 'news_import' && <DatahubcoNewsImportPanel pipelineRun={pipelineRun} pipelineLoading={pipelineLoading} onStartPipeline={onStartPipeline} />}
            </div>
          )}
        </details>
      </>}
      {sourcePage === 'governance' && <>
        <AdminSubWorkspaceNav
          title='来源治理'
          subtitle='来源目录与只读验证分开处理'
          activeKey={governanceWorkspace}
          onSelect={(key) => updateAdminNavigation({ governanceWorkspace: key as AdminGovernanceWorkspace })}
          panelIds={{ source_overview: 'source-overview', source_probe: 'source-governance' }}
          items={[
            { key: 'source_overview', label: '来源总览', hint: '查看来源能力、推荐和审计结果', icon: Database },
            { key: 'source_probe', label: '只读探针与基线', hint: '执行第二来源探针并确认主源基线', icon: GitBranch },
          ]}
        />
        {governanceWorkspace === 'source_overview' && <div id="source-overview" className="source-section-block source-section-overview">
          <div className="source-section-heading"><Database size={16} /><span>数据源总览与审计</span><small>查看推荐来源、接口状态和审计明细</small></div>
          <SourceCapabilityMatrixPanel auditRunId={auditData?.run_id ?? null} />
          <article className="panel">
            <div className="panel-title split">
              <span><Database size={18} /><h2>数据源推荐</h2></span>
              <div className="action-row">
                {job && <span className={`job-state job-state-${job.status}`}>{jobStatusLabel(job.status)} · {job.mode}</span>}
                <button type="button" disabled={Boolean(activeJob)} onClick={() => onRunAudit('fast')}><RefreshCw size={15} />快速检查</button>
                <button type="button" disabled={Boolean(activeJob)} onClick={() => onRunAudit('full')}><RefreshCw size={15} />完整审计</button>
              </div>
            </div>
            <div className="recommendation-grid">
              {Object.entries(recommendations).map(([category, recommendation]) => {
                const primary = sourceItem(auditItems, recommendation.primary);
                return <article className="recommendation-card" key={category}><span>{categoryLabel(category)}</span><strong>{recommendation.primary ?? '暂无主源'}</strong><em className={`pill pill-${primary?.status ?? 'skipped'}`}>{primary ? statusLabel(primary.status) : '无记录'}</em><small>备选：{recommendation.fallback.length ? recommendation.fallback.join(', ') : '-'}</small></article>;
              })}
            </div>
          </article>
          <article className="panel">
            <div className="panel-title"><Activity size={18} /><h2>审计明细</h2></div>
            <div className="audit-list">
              {groupedItems.map(([category, items]) => <div className="audit-group" key={category}><h3>{categoryLabel(category)}</h3>{items.map((item) => <div className="audit-row" key={`${item.category}-${item.provider}-${item.endpoint}`}><strong>{item.provider}</strong><span>{item.endpoint ?? '-'}</span><em className={`pill pill-${item.status}`}>{statusLabel(item.status)}</em><span>{numberValue(item.source_score, 1)}</span><small>{item.error_message ?? item.latest_date ?? '-'}</small></div>)}</div>)}
            </div>
          </article>
        </div>}
        {governanceWorkspace === 'source_probe' && <div id="source-governance" className="source-section-block source-section-governance">
          <div className="source-section-heading"><GitBranch size={16} /><span>数据来源治理</span><small>执行第二数据源探针和主源基线确认</small></div>
          <MarketContextSourceProbePanel quality={marketContextQuality} candidates={sourceProbeCandidates} jobs={sourceProbeJobs} loading={sourceProbeLoading} error={sourceProbeError} onCreate={onCreateSourceProbe} onRerun={onRerunSourceProbe} />
          <MarketContextSourceBaselinePanel jobs={sourceProbeJobs} baselines={sourceBaselines} loading={sourceBaselineLoading} error={sourceBaselineError} onApprove={onApproveSourceBaselines} />
        </div>}
      </>}
      {sourcePage === 'quality' && <>
        <QualityWorkspaceNav activePage={qualityWorkspace} onSelect={(page) => updateAdminNavigation({ qualityWorkspace: page })} />
        <div id="source-quality" className="source-section-block source-section-quality">
        <div className="source-section-heading"><Activity size={16} /><span>历史数据质量</span><small>查看覆盖范围、数据新鲜度和质量缺口</small></div>
        <HistoryQualityPanel qualityWorkspace={qualityWorkspace} historicalScoringLinkageReplay={historicalScoringLinkageReplay} onHistoricalScoringLinkageReplayChange={onHistoricalScoringLinkageReplayChange} historicalResearchEventLinkage={historicalResearchEventLinkage} onHistoricalResearchEventLinkageChange={onHistoricalResearchEventLinkageChange} quality={quality} coverage={coverage} marketContextQuality={marketContextQuality} marketContextJobs={marketContextJobs} marketContextJobLoading={marketContextJobLoading} marketContextJobError={marketContextJobError} onCreateMarketContextAudit={onCreateMarketContextAudit} onRerunMarketContextAudit={onRerunMarketContextAudit} marketContextRepairJobs={marketContextRepairJobs} marketContextRepairLoading={marketContextRepairLoading} marketContextRepairError={marketContextRepairError} onCreateMarketContextRepair={onCreateMarketContextRepair} onRerunMarketContextRepair={onRerunMarketContextRepair} loading={qualityLoading} error={qualityError} calendarFeedback={calendarFeedback} gapJobs={gapJobs} gapJobLoading={gapJobLoading} onRefreshCalendar={onRefreshCalendar} onCreateGapJob={onCreateGapJob} onCreateFinancialGapJob={onCreateFinancialGapJob} onRunGapJob={onRunGapJob} pipelineRun={pipelineRun} pipelineLoading={pipelineLoading} runtime={runtime} domains={domains} themePreviewDomain={selectedDomain} onSelectThemePreviewDomain={onSelectDomain} onRefresh={onRefreshQuality} onStartPipeline={onStartPipeline} onRetryPipelineRun={onRetryPipelineRun} onStartThemePreview={onStartThemePreview} onStartAnalysisSnapshot={onStartAnalysisSnapshot} onStartHistoricalThemeV2Batch={onStartHistoricalThemeV2Batch} onStartHistoricalAnalysisMaterializationBatch={onStartHistoricalAnalysisMaterializationBatch} onRepairCloseoutAction={onRepairCloseoutAction} onToggleRuntime={onToggleRuntime} onRunQualityDomainAction={focusQualityDomainAction} universeCoverage={universeCoverage} universeJobs={universeJobs} universeLoading={universeLoading} universeError={universeError} onRefreshUniverse={onRefreshUniverse} onCreateUniverseBackfill={onCreateUniverseBackfill} onResumeUniverseJob={onResumeUniverseJob} universeScope={universeScope} universeScopeId={universeScopeId} universeScopeLoading={universeScopeLoading} onSelectUniverseScope={onSelectUniverseScope} universeMarketMetric={universeMarketMetric} universeMarketMetricLoading={universeMarketMetricLoading} universeMarketMetricSaving={universeMarketMetricSaving} onBuildUniverseMarketMetric={onBuildUniverseMarketMetric} backtestReadiness={backtestReadiness} backtestReadinessLoading={backtestReadinessLoading} onRefreshBacktestReadiness={onRefreshBacktestReadiness} replayReadiness={replayReadiness} replayReadinessLoading={replayReadinessLoading} replayReadinessError={replayReadinessError} onCheckReplayReadiness={onCheckReplayReadiness} />
      </div>
      {qualityWorkspace === 'backfill' && <div id="source-backfill" className="source-section-block source-section-backfill">
        <div className="source-section-heading"><Search size={16} /><span>历史状态回填任务</span><small>补齐历史状态并检查严格回测准入</small></div>
        <HistoryStateBackfillPanel jobs={historyStateJobs} loading={historyStateLoading} error={historyStateError} onRefresh={onRefreshHistoryStateJobs} onResume={onResumeHistoryStateJob} />
      </div>}
      </>}
      </>}
      </main>
    </section>
  );
}
