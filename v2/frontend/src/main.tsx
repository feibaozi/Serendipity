import React, { lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import ReactDOM from 'react-dom/client';
const VisualWorkbench = lazy(() => import('./pages/VisualWorkbench'));
const ResearchLab = lazy(() => import('./pages/ResearchLab'));
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  ChevronRight,
  Database,
  GitBranch,
  LineChart,
  Network,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Target,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react';
import {
  createAuditJob,
  createCoverageGapJob,
  createFinancialCoverageGapJob,
  fetchCoverageGapJobs,
  fetchResearchEvents,
  fetchResearchComparison,
  fetchResearchDomainComparison,
  fetchResearchRecognitionComparison,
  fetchResearchComparisonMatrix,
  fetchResearchEventComparison,
  fetchResearchStabilitySummary,
  fetchResearchEvent,
  fetchResearchEventChain,
  fetchResearchEventExplanation,
  fetchResearchReviewSummary,
  fetchResearchSimilarCases,
  fetchResearchObservationPoints,
  fetchResearchEventAiReport,
  generateResearchEventAiReport,
  submitResearchEventAiReportFeedback,
  fetchResearchSampleReadiness,
  createThemeResearchEvent,
  fetchAuditJob,
  fetchDomainOverview,
  fetchDomains,
  fetchDomainThemes,
  fetchChainOpportunities,
  fetchChainOpportunityFactCoverage,
  fetchHealth,
  fetchLatestAudit,
  fetchLatestAuditJob,
  fetchLatestMarketSnapshotEvidence,
  fetchLatestNewsPolicyEvidence,
  fetchLatestThemeBottleneckEvidence,
  createSchedulerRun,
  startQdcPlatformSync,
  startQdcEodUpdate,
  type QdcEodUpdateOptions,
  createDailyUniverseUpdateJob,
  createDailyUniverseQualityScanJob,
  fetchDailyUniverseUpdateJobs,
  fetchDailyUniverseUpdateQuality,
  fetchDailyUniverseQualityScanJobs,
  fetchHistoryQualityOverview,
  fetchMarketContextQuality,
  fetchMarketContextAuditJobs,
  fetchMarketContextRepairJobs,
  fetchMarketContextSourceProbeCandidates,
  fetchMarketContextSourceProbeJobs,
  fetchMarketContextSourceBaselines,
  fetchUniverseCoverage,
  fetchUniverseScope,
  fetchUniverseMarketMetric,
  fetchBacktestReadiness,
  fetchBacktestBenchmarkCoverage,
  fetchBacktestLimitFactCoverage,
  refreshBacktestLimitFacts as refreshBacktestLimitFactsApi,
  fetchBacktestOrderFacts,
  evaluateBacktestOrderFacts,
  fetchBacktestOrderSourceProbe,
  executeStaticBacktest,
  fetchStaticBacktests,
  fetchStaticBacktest,
  fetchBacktestAnalytics,
  fetchBacktestIndustryAttribution,
  fetchBacktestIndustryCurve,
  fetchBacktestBulkDailyBackfill,
  startBacktestBulkDailyBackfill,
  buildUniverseMarketMetric,
  fetchUniverseBackfillJobs,
  createUniverseBackfillJob,
  resumeUniverseBackfillJob,
  fetchHistoryStateBackfillJobs,
  resumeHistoryStateBackfillJob,
  resumeDailyUniverseUpdateJob,
  retryDailyUniverseQualityScanJob,
  refreshHistoryTradeCalendar,
  createMarketContextAuditJob,
  rerunMarketContextAuditJob,
  createMarketContextRepairJob,
  rerunMarketContextRepairJob,
  createMarketContextSourceProbeJob,
  rerunMarketContextSourceProbeJob,
  approveMarketContextSourceBaselines,
  runCoverageGapJob,
  repairHistoryQualityGap,
  fetchSchedulerRun,
  retrySchedulerRun,
  fetchHistoricalReplayReadiness,
  createHistoricalThemeV2BatchRun,
  createHistoricalAnalysisMaterializationBatchRun,
  settleResearchEvent as settleResearchEventReturns,
  repairSchedulerRun,
  fetchSchedulerStatus,
  updateSchedulerRuntime,
  fetchMarketSnapshot,
  fetchMarketEnvironment,
  fetchCatalystEvents,
  fetchNewsPolicyFeed,
  fetchStockProfile,
  fetchStockTradeSignal,
  fetchTradeSignalReviewCohorts,
  fetchTradeSignalReviewSummary,
  persistMarketSnapshotEvidence,
  persistNewsPolicyEvidence,
  persistThemeBottleneckEvidence,
  fetchThemeDetail,
  fetchThemeScoreHistory,
  fetchThemeStageHistory,
  persistThemeScoreSnapshot,
  type AuditJob,
  type AuditLatestResponse,
  type AuditMode,
  type DomainListItem,
  type DomainOverview,
  type HealthResponse,
  type CoverageGapJob,
  type HistoricalTableQuality,
  type HistoryQualityCoverage,
  type HistoryQualityOverview,
  type MarketContextQuality,
  type MarketContextAuditJob,
  type MarketContextRepairJob,
  type MarketContextSourceProbeCandidate,
  type MarketContextSourceProbeJob,
  type MarketContextSourceBaseline,
  type UniverseCoverage,
  type UniverseScope,
  type UniverseMarketMetric,
  type BacktestReadiness,
  type BacktestBenchmarkCoverage,
  type BacktestLimitFactCoverage,
  type BacktestOrderFactCollection,
  type BacktestOrderSourceProbe,
  type BacktestRun,
  type BacktestRunSummary,
  type BacktestAnalytics,
  type BacktestBulkDailyBackfillJob,
  type BacktestIndustryAttribution,
  type BacktestIndustryCurve,
  type UniverseBackfillJob,
  type HistoryStateBackfillJob,
  type DailyUniverseUpdateJob,
  type DailyUniverseUpdateQuality,
  type DailyUniverseQualityScanJob,
  type MarketSnapshot,
  type MarketEnvironmentData,
  type DailyResearchBrief,
  type ResearchEventPreview,
  type PipelineRun,
  type HistoricalReplayReadiness,
  type HistoricalScoringLinkageReplay,
  type HistoricalResearchEventLinkage,
  type SchedulerRuntime,
  type NewsPolicyFeed,
  type CatalystEventData,
  type CatalystEvent,
  type ResearchAttributionStock,
  type ResearchBasketStock,
  type ResearchBasketReturn,
  type ResearchEventDetail,
  type ResearchProjectChain,
  type ResearchEventExplanation,
  type ResearchDecisionChain,
  type ResearchDecisionChainCoverage,
  type ResearchConclusionReadiness,
  type ResearchEventConclusionReadiness,
  type ResearchCostSensitivity,
  type ResearchReviewSummary,
  type ResearchSimilarCasesData,
  type ResearchObservationPointsData,
  type ResearchEventAiReport,
  type ResearchSampleReadiness,
  type ResearchReturnCurvePoint,
  type ResearchEventSummary,
  type ResearchComparisonData,
  type ResearchDomainComparisonData,
  type ResearchRecognitionComparisonData,
  type ResearchComparisonMatrixData,
  type ResearchEventComparisonData,
  type ResearchEventComparisonEvent,
  type ResearchEventComparisonGroup,
  type ResearchStabilitySummary,
  type ScoreEvidenceDetail,
  type StockEvidenceData,
  type StockProfileData,
  type StockSearchItem,
  type StockScoreData,
  type StockFactScoreData,
  type StockAlphaData,
  type TradeSignalData,
  type TradeSignalReviewData,
  type TradeSignalReviewCohort,
  type TradeSignalReviewCohortData,
  type TradeSignalSummaryData,
  type ThemeDetail,
  type ThemeScoreHistory,
  type ThemeStageHistory,
  type ThemeStageSnapshot,
  type ThemeSummary,
  type ChainOpportunity,
  type FactCoverageSummary,
  type DailyBriefExplanationAction,
} from './api/client';
import { EvidencePanel } from './components/EvidencePanel';
import { DailyResearchBriefPanel } from './components/DailyResearchBriefPanel';
import { ThemeReviewContextPanel } from './components/ThemeReviewContextPanel';
import { ThemePreviewChatPanel } from './components/ThemePreviewChatPanel';
import { FactEvidencePanel } from './components/FactEvidencePanel';
import { StandardTargetImpacts, SharedMarketImpacts } from './components/StandardTargetImpacts';
import { StandardObjectImpacts } from './components/StandardObjectImpacts';
import { StandardObjectResearch } from './components/StandardObjectResearch';
import { AdminPage } from './pages/AdminPage';
import { DataSourcesPanel } from './features/admin/DataSourcesPanel';
import { HistoryQualityPanel } from './features/admin/HistoryQualityPanel';
import { WorkspacePage } from './features/workspace/WorkspacePage';
import { useDailyBriefState } from './features/workspace/useDailyBriefState';
import { DomainPage } from './features/domain/DomainPage';
import { ResearchPage } from './features/research/ResearchPage';
import { useStockResearchState, type StockResearchContext } from './features/research/useStockResearchState';
import { DiscoveryPage } from './features/discovery/DiscoveryPage';
import { BacktestPage } from './features/backtest/BacktestPage';
import { historyDate, numberValue, recordValue, textValue } from './utils/display';
import { isActiveJob } from './features/admin/adminDisplay';


type DataGapRepairAction = {
  category: 'source' | 'sector' | 'derived' | 'low_frequency';
  objectKey: string;
  objectLabel: string;
};
type DataGapRepairResult = {
  message: string;
  jobId?: string;
  jobType?: 'coverage' | 'sector' | 'scheduler' | 'immediate';
};
import './styles.css';

const BacktestPanel = lazy(() => import('./components/BacktestPanel').then(({ BacktestPanel: Component }) => ({ default: Component })));
const DomainConfigPanel = lazy(() => import('./components/DomainConfigPanel').then(({ DomainConfigPanel: Component }) => ({ default: Component })));
const MarketDiscoveryPanel = lazy(() => import('./components/MarketDiscoveryPanel').then(({ MarketDiscoveryPanel: Component }) => ({ default: Component })));

type ViewKey = 'workspace' | 'domain' | 'research' | 'discovery' | 'backtest' | 'admin';
type SectionKey =
  | 'overview'
  | 'market'
  | 'domain'
  | 'monitor'
  | 'themes'
  | 'config'
  | 'projects'
  | 'settlement'
  | 'comparison'
  | 'profile'
  | 'signals'
  | 'radar'
  | 'candidates'
  | 'run'
  | 'result'
  | 'attribution';
type SectionOption = { id: SectionKey; label: string; icon: React.ReactNode };
type BriefThemeTarget = DailyResearchBrief['domain']['top_themes'][number] | DailyResearchBrief['comparison']['theme_changes']['score_up'][number];
type BriefChainTarget = DailyResearchBrief['domain']['top_opportunities'][number] | DailyResearchBrief['comparison']['opportunity_changes']['score_up'][number];
type BriefCatalystTarget = DailyResearchBrief['comparison']['catalysts'][number];

const viewLabels: Record<ViewKey, string> = {
  workspace: '今日工作台',
  domain: '领域研究',
  research: '研究跟踪',
  discovery: '市场发现',
  backtest: '回测复盘',
  admin: '系统管理',
};

const sectionOptions: Record<ViewKey, SectionOption[]> = {
  workspace: [
    { id: 'overview', label: '今日总览', icon: <BarChart3 size={15} /> },
    { id: 'market', label: '市场状态', icon: <Activity size={15} /> },
    { id: 'domain', label: '领域观察', icon: <Network size={15} /> },
  ],
  domain: [
    { id: 'monitor', label: '领域监控', icon: <Network size={15} /> },
    { id: 'themes', label: '题材详情', icon: <Target size={15} /> },
    { id: 'config', label: '领域配置', icon: <SlidersHorizontal size={15} /> },
  ],
  research: [
    { id: 'projects', label: '研究项目', icon: <CalendarClock size={15} /> },
    { id: 'settlement', label: '结算处理', icon: <RefreshCw size={15} /> },
    { id: 'comparison', label: '横向比较', icon: <BarChart3 size={15} /> },
    { id: 'profile', label: '个股研究', icon: <Target size={15} /> },
    { id: 'signals', label: '信号归因', icon: <Activity size={15} /> },
  ],
  discovery: [
    { id: 'radar', label: '异动雷达', icon: <Activity size={15} /> },
    { id: 'candidates', label: '候选协同', icon: <Target size={15} /> },
  ],
  backtest: [
    { id: 'run', label: '回测运行', icon: <Play size={15} /> },
    { id: 'result', label: '结果分析', icon: <LineChart size={15} /> },
    { id: 'attribution', label: '归因约束', icon: <ShieldCheck size={15} /> },
  ],
  admin: [],
};

const defaultSections: Record<ViewKey, SectionKey> = {
  workspace: 'overview',
  domain: 'monitor',
  research: 'projects',
  discovery: 'radar',
  backtest: 'run',
  admin: 'overview',
};

function normalizeSection(view: ViewKey, value: string | null | undefined): SectionKey {
  const options = sectionOptions[view];
  if (!value || !options.some((option) => option.id === value)) return defaultSections[view];
  return value as SectionKey;
}

function readSectionFromUrl(view: ViewKey): SectionKey {
  return normalizeSection(view, new URLSearchParams(window.location.search).get('section'));
}

function SectionNav({ view, section, onChange }: { view: ViewKey; section: SectionKey; onChange: (section: SectionKey) => void }) {
  const options = sectionOptions[view];
  if (!options.length) return null;
  return (
    <nav className="section-nav" aria-label={`${viewLabels[view]}页面导航`} role="tablist">
      <span className="section-nav-caption">当前页面</span>
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          role="tab"
          aria-selected={section === option.id}
          className={section === option.id ? 'section-nav-item active' : 'section-nav-item'}
          onClick={() => onChange(option.id)}
        >
          {option.icon}
          <span>{option.label}</span>
        </button>
      ))}
    </nav>
  );
}

function PageContextBar({ view, section, domainName, contextDate, controls }: { view: ViewKey; section: SectionKey; domainName: string; contextDate?: string; controls?: React.ReactNode }) {
  const sectionLabel = sectionOptions[view].find((option) => option.id === section)?.label;
  const contextLabel = view === 'admin'
    ? '管理员视图'
    : view === 'discovery'
      ? '全市场板块'
      : domainName || '未选择领域';
  const dateLabel = view === 'backtest' ? '回测截止日' : view === 'research' ? '事件/观察日' : '分析日期';
  return (
    <div className="page-context-bar" aria-label="当前页面上下文">
      <div className="page-context-item">
        <span>当前页面</span>
        <strong>{sectionLabel || viewLabels[view]}</strong>
      </div>
      <div className="page-context-divider" aria-hidden="true" />
      <div className="page-context-item">
        <span>{view === 'admin' ? '运行范围' : '当前范围'}</span>
        <strong>{contextLabel}</strong>
      </div>
      {view !== 'admin' && view !== 'discovery' && (
        <>
          <div className="page-context-divider" aria-hidden="true" />
          <div className="page-context-item">
            <span>{dateLabel}</span>
            <strong>{contextDate || '未选择'}</strong>
          </div>
        </>
      )}
      {controls && <div className="page-context-controls">{controls}</div>}
    </div>
  );
}

function ResearchScopeBar({ filters, domains }: { filters: ResearchFilterState; domains: DomainListItem[] }) {
  const chips: string[] = [];
  if (filters.domainId) {
    const domainName = domains.find((domain) => domain.domain_id === filters.domainId)?.name;
    chips.push(`领域 ${domainName || filters.domainId}`);
  }
  if (filters.themeId) chips.push(`题材 ${filters.themeId}`);
  if (filters.actionLabel) chips.push(`动作 ${filters.actionLabel}`);
  if (filters.snapshotDate) chips.push(`信号日 ${filters.snapshotDate}`);
  if (filters.startDate || filters.endDate) chips.push(`事件区间 ${filters.startDate || '起点不限'} → ${filters.endDate || '终点不限'}`);
  if (filters.asOfDate) chips.push(`统计截止 ${filters.asOfDate}`);
  if (filters.horizonDays > 0) chips.push(`结算周期 T+${filters.horizonDays}`);
  if (!chips.length) return null;
  return (
    <div className="research-scope-bar" aria-label="当前研究筛选范围">
      <span className="research-scope-label">当前研究范围</span>
      <div className="research-scope-chips">
        {chips.map((chip) => <span className="research-scope-chip" key={chip}>{chip}</span>)}
      </div>
    </div>
  );
}

type ResearchFilterState = {
  domainId: string;
  themeId: string;
  actionLabel: string;
  snapshotDate: string;
  chainNodeId: string;
  recognitionMode: string;
  decisionChainStatus: string;
  startDate: string;
  endDate: string;
  asOfDate: string;
  horizonDays: number;
};

function readResearchFiltersFromUrl(): ResearchFilterState {
  const params = new URLSearchParams(window.location.search);
  const horizon = Number(params.get('horizon_days') || 5);
  return {
    domainId: params.get('domain_id') || '',
    themeId: params.get('theme_id') || '',
    actionLabel: params.get('action_label') || '',
    snapshotDate: params.get('snapshot_date') || '',
    chainNodeId: params.get('chain_node_id') || '',
    recognitionMode: params.get('recognition_mode') || '',
    decisionChainStatus: params.get('decision_chain_status') || '',
    startDate: params.get('start_date') || '',
    endDate: params.get('end_date') || '',
    asOfDate: params.get('as_of_date') || '',
    horizonDays: Number.isFinite(horizon) && horizon > 0 ? horizon : 5,
  };
}

function readStockResearchContextFromUrl(): StockResearchContext | null {
  if (researchViewFromUrl() !== 'research') return null;
  const filters = readResearchFiltersFromUrl();
  const params = new URLSearchParams(window.location.search);
  if (!filters.domainId && !filters.themeId && !filters.actionLabel && !filters.snapshotDate && !params.get('cohort_key')) return null;
  const contribution = Number(params.get('contribution_pct_points'));
  const forwardReturn = Number(params.get('forward_return_pct'));
  return {
    domainId: filters.domainId || undefined,
    themeId: filters.themeId || undefined,
    snapshotDate: filters.snapshotDate || undefined,
    actionLabel: filters.actionLabel || undefined,
    cohortKey: params.get('cohort_key') || undefined,
    contributionPctPoints: Number.isFinite(contribution) ? contribution : undefined,
    forwardReturnPct: Number.isFinite(forwardReturn) ? forwardReturn : undefined,
  };
}

function researchViewFromUrl(): ViewKey {
  const view = new URLSearchParams(window.location.search).get('view');
  return view && view in viewLabels ? view as ViewKey : 'workspace';
}

function syncResearchUrl(view: ViewKey, filters: ResearchFilterState, context?: StockResearchContext, section?: SectionKey) {
  const url = new URL(window.location.href);
  url.searchParams.delete('object_id');
  url.searchParams.delete('as_of');
  url.searchParams.set('view', view);
  const normalizedSection = normalizeSection(view, section);
  if (section && normalizedSection !== defaultSections[view]) url.searchParams.set('section', normalizedSection);
  else url.searchParams.delete('section');
  const values: Array<[string, string]> = [
    ['domain_id', filters.domainId],
    ['theme_id', filters.themeId],
    ['action_label', filters.actionLabel],
    ['snapshot_date', filters.snapshotDate],
    ['chain_node_id', filters.chainNodeId],
    ['recognition_mode', filters.recognitionMode],
    ['decision_chain_status', filters.decisionChainStatus],
    ['start_date', filters.startDate],
    ['end_date', filters.endDate],
    ['as_of_date', filters.asOfDate],
  ];
  values.forEach(([key, value]) => {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  });
  if (filters.horizonDays > 0) url.searchParams.set('horizon_days', String(filters.horizonDays));
  else url.searchParams.delete('horizon_days');
  const contextValues: Array<[string, string | undefined]> = [
    ['cohort_key', context?.cohortKey],
    ['contribution_pct_points', context?.contributionPctPoints === undefined || context?.contributionPctPoints === null ? undefined : String(context.contributionPctPoints)],
    ['forward_return_pct', context?.forwardReturnPct === undefined || context?.forwardReturnPct === null ? undefined : String(context.forwardReturnPct)],
  ];
  contextValues.forEach(([key, value]) => {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  });
  window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`);
}

function researchEventIdFromUrl() {
  return new URLSearchParams(window.location.search).get('research_event_id') || '';
}

function tradeConstraintStatusLabel(status: string | undefined) {
  return ({ passed: '已通过', partial: '部分核验', blocked: '已阻断', warning: '待核验', not_checked: '未检查' } as Record<string, string>)[status ?? ''] ?? '未知';
}

function constraintObservedText(value: unknown) {
  if (value === null || value === undefined || value === '') {
    return '无';
  }
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, item]) => `${key}=${textValue(item, '无')}`)
      .join('，');
  }
  return String(value);
}

function compactNumber(value: unknown) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) {
    return '-';
  }
  if (Math.abs(parsed) >= 100000000) {
    return `${(parsed / 100000000).toFixed(2)}亿`;
  }
  if (Math.abs(parsed) >= 10000) {
    return `${(parsed / 10000).toFixed(1)}万`;
  }
  return parsed.toFixed(0);
}

function researchStatusLabel(status: string) {
  if (status === 'settled') return '已结算';
  if (status === 'ongoing') return '进行中';
  if (status === 'insufficient_data') return '数据不足';
  if (status === 'active') return '跟踪中';
  return status || '-';
}

function percentValue(value: unknown, digits = 2) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? `${parsed.toFixed(digits)}%` : '-';
}

function scoreWeightMeta(score?: { source_quality?: Record<string, unknown> } | null) {
  const quality = score?.source_quality ?? {};
  const source = quality.weight_source === 'domain_config'
    ? '领域配置'
    : quality.weight_source === 'rule_default'
      ? '规则默认'
      : textValue(quality.weight_source, '未标注');
  const section = textValue(quality.weight_section, '');
  return `权重来源 ${source}${section ? ` · ${section}` : ''}`;
}

function todayDateValue() {
  return new Date().toISOString().slice(0, 10);
}

function researchEventTimeFromDate(value: string) {
  return value ? `${value}T09:30:00+08:00` : undefined;
}

function basketReasonText(reason: Record<string, unknown>) {
  const method = textValue(reason.method, 'theme_stock_mapping');
  const themeName = textValue(reason.theme_name, '题材映射');
  const bottleneck = numberValue(reason.bottleneck_score, 1);
  if (bottleneck !== '-') {
    return `${themeName} / ${method} / 瓶颈 ${bottleneck}`;
  }
  return `${themeName} / ${method}`;
}


function qualityScanRetryStatus(job: DailyUniverseQualityScanJob | null | undefined) {
  if (!job) return '';
  const retryExecution = job.summary?.retry_execution;
  if (!retryExecution || typeof retryExecution !== 'object') return '';
  return String((retryExecution as Record<string, unknown>).status ?? '');
}

function qualityScanActivityKey(job: DailyUniverseQualityScanJob) {
  return job.job_id + ':' + job.status + ':' + qualityScanRetryStatus(job);
}

function DataState({ loading, error, children }: { loading?: boolean; error?: string | null; children: React.ReactNode }) {
  if (loading) {
    return <div className="data-state">加载中</div>;
  }
  if (error) {
    return <div className="data-state data-state-error">{error}</div>;
  }
  return <>{children}</>;
}

function SourceBadges({ sources }: { sources?: Array<Record<string, unknown>> }) {
  const rows = sources ?? [];
  if (!rows.length) {
    return <span className="muted">暂无来源</span>;
  }
  return (
    <div className="source-badges">
      {rows.map((source, index) => (
        <span className={source.ok ? 'source-badge source-badge-ok' : 'source-badge source-badge-bad'} key={`${source.label}-${index}`}>
          {textValue(source.label)} · {textValue(source.source_id)}
        </span>
      ))}
    </div>
  );
}

function MarketSnapshotPanel({ snapshot, evidence, evidenceDetail, evidenceSaving, onPickStock, onPersistEvidence }: {
  snapshot: MarketSnapshot | null;
  evidence: StockEvidenceData | null;
  evidenceDetail: ScoreEvidenceDetail | null;
  evidenceSaving: boolean;
  onPickStock: (symbol: string) => void;
  onPersistEvidence: () => void;
}) {
  const breadth = snapshot?.market_breadth ?? {};
  const sectors = snapshot?.sector_leaders ?? [];
  const quotes = snapshot?.watch_quotes ?? [];
  const breadthSource = snapshot?.source_summary?.find((item) => item['label'] === 'market_breadth');
  const breadthSourceFlags = Array.isArray(breadthSource?.['quality_flags'])
    ? breadthSource['quality_flags'] as unknown[]
    : [];
  const sectorSourceId = snapshot?.sector_source_id === 'choice/sector' ? 'Choice 固定目录' : '系统默认口径';
  return (
    <section className="work-grid">
      <article className="panel hero-panel">
        <div className="panel-title split">
          <span>
            <BarChart3 size={18} />
            <h2>市场快照</h2>
            <span className={`state-chip state-${snapshot?.status ?? 'unknown'}`}>{snapshot?.status ?? '等待'}</span>
          </span>
          <div className="action-row">
            <button type="button" disabled={!snapshot || evidenceSaving} onClick={onPersistEvidence}>
              <Database size={15} />
              {evidenceSaving ? '保存中' : '保存快照证据'}
            </button>
          </div>
        </div>
        <div className="metric-grid four">
          <Metric label="上涨家数" value={textValue(breadth.up_count)} />
          <Metric label="下跌家数" value={textValue(breadth.down_count)} />
          <Metric label="涨停家数" value={textValue(breadth.limit_up_count)} />
          <Metric label="成交额" value={compactNumber(breadth.amount)} />
        </div>
        <div className="market-breadth-meta">
          <span>口径日期 {textValue(breadth.trade_date)}</span>
          <span>板块口径 {sectorSourceId}</span>
          <span>成交额单位 {textValue(breadth.amount_unit, 'CNY')}</span>
          <span>来源 {textValue(breadthSource?.source_id)}</span>
          <span>{breadthSourceFlags.includes('historical_local') ? '已读取历史快照' : '实时来源'}</span>
        </div>
        <SourceBadges sources={snapshot?.source_summary} />
        <EvidencePanel
          summary={evidence}
          detail={evidenceDetail}
          title="快照证据明细"
          emptyText="保存快照证据后可查看市场宽度、板块和行情来源。"
          maxRows={8}
          className="market-evidence-list"
          contributionMeta="provider"
        />
      </article>

      <article className="panel">
        <div className="panel-title">
          <LineChart size={18} />
          <h2>强势板块</h2>
        </div>
        <div className="rank-list">
          {sectors.slice(0, 6).map((sector, index) => (
            <div className="rank-row" key={`${sector.sector_name}-${index}`}>
              <span>{index + 1}</span>
              <strong>{textValue(sector.sector_name)}</strong>
              <em>{numberValue(sector.pct_change)}%</em>
            </div>
          ))}
          {!sectors.length && <p className="muted">暂无板块快照</p>}
        </div>
      </article>

      <article className="panel">
        <div className="panel-title">
          <Target size={18} />
          <h2>关注标的</h2>
        </div>
        <div className="quote-list">
          {quotes.map((quote, index) => (
            <button className="quote-row" key={`${quote.stock_code}-${index}`} type="button" onClick={() => onPickStock(textValue(quote.stock_code, ''))}>
              <span>{textValue(quote.stock_name)}</span>
              <strong>{textValue(quote.stock_code)}</strong>
              <em>{numberValue(quote.pct_change)}%</em>
            </button>
          ))}
          {!quotes.length && <p className="muted">暂无实时行情</p>}
        </div>
      </article>
    </section>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="metric-card">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function DomainSelector({ domains, selectedDomain, onSelect }: { domains: DomainListItem[]; selectedDomain: string; onSelect: (domainId: string) => void }) {
  return (
    <div className="domain-strip">
      {domains.map((domain) => (
        <button
          className={selectedDomain === domain.domain_id ? 'domain-tab active' : 'domain-tab'}
          key={domain.domain_id}
          type="button"
          onClick={() => onSelect(domain.domain_id)}
        >
          <strong>{domain.name}</strong>
          <span>{domain.domain_id}</span>
        </button>
      ))}
    </div>
  );
}

function DomainOverviewPanel({ overview }: { overview: DomainOverview | null }) {
  const summary = overview?.chain_summary ?? {};
  const domain = overview?.domain ?? {};
  const origin = (domain.origin ?? {}) as Record<string, unknown>;
  const preferences = (domain.research_preferences ?? {}) as Record<string, unknown>;
  const creationMode = String(domain.creation_mode ?? origin.type ?? 'direct_creation');
  const originLabel = creationMode === 'reverse_discovery' ? '异动反向发现' : '主动创建';
  const horizon = Array.isArray(preferences.horizon_days) ? preferences.horizon_days.map(String).join(' / ') : '';
  return (
    <article className="panel">
      <div className="panel-title">
        <Network size={18} />
        <h2>领域概览</h2>
      </div>
      <div className="metric-grid four">
        <Metric label="产业链层数" value={textValue(summary.layer_count)} />
        <Metric label="节点数" value={textValue(summary.node_count)} />
        <Metric label="映射节点" value={textValue(summary.mapped_node_count)} />
        <Metric label="映射个股" value={textValue(summary.mapped_stock_count)} />
      </div>
      <p className="panel-copy">{textValue(domain.description, '暂无领域说明')}</p>
      <div className="fact-coverage-meta" aria-label="领域来源与研究偏好">
        <span>创建来源 {originLabel}</span>
        {Boolean(origin.trigger_date) && <span>触发日 {String(origin.trigger_date)}</span>}
        {Boolean(origin.candidate_id) && <span>候选 {String(origin.candidate_id)}</span>}
        {horizon && <span>复盘周期 T+{horizon.split(' / ').join(' / T+')}</span>}
      </div>
    </article>
  );
}

function ThemeList({ themes, selectedThemeId, onSelect }: { themes: ThemeSummary[]; selectedThemeId: string; onSelect: (themeId: string) => void }) {
  return (
    <article className="panel theme-list-panel">
      <div className="panel-title">
        <GitBranch size={18} />
        <h2>题材节点</h2>
      </div>
      <div className="theme-list">
        {themes.map((theme) => {
          const mainline = theme.mainline_score?.total_score;
          const bottleneck = theme.bottleneck_score?.total_score;
          return (
            <button className={selectedThemeId === theme.theme_id ? 'theme-row active' : 'theme-row'} key={theme.theme_id} type="button" onClick={() => onSelect(theme.theme_id)}>
              <span>
                <strong>{theme.theme_name}</strong>
                <small>{theme.layer_name ?? `Layer ${theme.layer ?? '-'}`} / {theme.stock_count} 只股票</small>
              </span>
              <span className="theme-row-scores" aria-label={`${theme.theme_name}评分`}>
                <span className="theme-score-mini mainline"><small>主线</small><strong>{numberValue(mainline, 1)}</strong></span>
                <span className="theme-score-mini bottleneck"><small>瓶颈</small><strong>{numberValue(bottleneck, 1)}</strong></span>
              </span>
            </button>
          );
        })}
        {!themes.length && <p className="muted">暂无题材节点</p>}
      </div>
    </article>
  );
}



function FactCoverageSummaryPanel({
  summary,
  loading = false,
  error = null,
  title = '关联个股事实覆盖',
}: {
  summary?: FactCoverageSummary | null;
  loading?: boolean;
  error?: string | null;
  title?: string;
}) {
  return (
    <div className="fact-coverage-panel">
      <div className="fact-coverage-head">
        <strong>{title}</strong>
        {summary && <span className={`fact-coverage-status ${summary.status}`}>{textValue(summary.status, '未记录')}</span>}
      </div>
      {loading ? <p className="muted">读取事实覆盖中...</p> : error ? <p className="quality-error">{error}</p> : !summary ? <p className="muted">暂无关联个股事实覆盖。</p> : (
        <>
          <div className="fact-coverage-meta">
            <span>事实日 {summary.trade_date}</span>
            <span>完整覆盖 {summary.complete_stock_count}/{summary.stock_count}</span>
            <span>{numberValue(summary.coverage_pct, 1)}%</span>
            {summary.truncated && <span>已截取 {summary.total_mapped_count} 只映射中的前 {summary.stock_count} 只</span>}
          </div>
          <div className="fact-coverage-layers">
            {summary.layers.map((layer) => (
              <div className="fact-coverage-layer" key={layer.key}>
                <span>{layer.label}</span>
                <strong>{layer.covered_stock_count}/{layer.stock_count}</strong>
                <em className={layer.status}>{numberValue(layer.coverage_pct, 1)}%</em>
              </div>
            ))}
          </div>
          <details className="fact-coverage-policy">
            <summary>查看口径与缺口</summary>
            <p>{summary.source_policy}</p>
            {summary.incomplete_layers.length > 0 && <p>缺失层：{summary.incomplete_layers.join('、')}</p>}
          </details>
        </>
      )}
    </div>
  );
}


function ThemeFactScoreSummaryPanel({ summary }: { summary?: ThemeSummary['fact_score_summary'] }) {
  if (!summary) return null;
  return (
    <div className="theme-fact-score-summary">
      <div className="theme-fact-score-head">
        <strong>关联个股事实评分分布</strong>
        <span className={`fact-coverage-status ${summary.status}`}>{textValue(summary.status, '未记录')}</span>
      </div>
      <div className="theme-fact-score-meta">
        <span>事实日 {textValue(summary.trade_date, '-')}</span>
        <span>样本 {summary.scored_count}/{summary.sample_count}</span>
        <span>完整覆盖 {summary.complete_coverage_count}/{summary.scored_count}</span>
        <span>中位数 {numberValue(summary.median_score, 1)}</span>
        <span>均值 {numberValue(summary.average_score, 1)}</span>
        <span>区间 {numberValue(summary.min_score, 1)} - {numberValue(summary.max_score, 1)}</span>
      </div>
      {summary.mapped_count > summary.sample_count && <small className="theme-fact-score-note">当前仅展示详情页样本 {summary.sample_count} 只，领域共映射 {summary.mapped_count} 只。</small>}
      <div className="theme-fact-score-rows">
        {summary.scores.map((row) => (
          <div className="theme-fact-score-row" key={row.stock_code}>
            <span>{row.stock_code} {row.stock_name || ''}</span>
            <strong>{row.ok ? numberValue(row.total_score, 1) : '-'}</strong>
            <em className={row.quality_status === 'passed' ? 'passed' : 'partial'}>{textValue(row.quality_status, row.ok ? '未知' : '失败')}</em>
          </div>
        ))}
      </div>
      <small className="theme-fact-score-note">{summary.reason}</small>
    </div>
  );
}


function ThemeScoreComponentPanel({
  title,
  score,
}: {
  title: string;
  score?: ThemeSummary['industrial_logic_score'];
}) {
  if (!score) return null;
  const quality = score.quality_status ?? String(score.source_quality?.quality_status ?? 'unknown');
  return (
    <details className="theme-score-component" open>
      <summary>
        <span>{title}</span>
        <strong>{numberValue(score.total_score, 1)}</strong>
        <small>{textValue(score.score_version, '未标注')} · {quality} · {scoreWeightMeta(score)}</small>
      </summary>
      <div className="theme-score-component-body">
        {score.formula && <p><b>计算式：</b>{score.formula}</p>}
        {score.methodology && <p><b>分析口径：</b>{score.methodology}</p>}
        {score.analysis && <p className="theme-score-analysis"><b>当前分析：</b>{score.analysis}</p>}
        {!!score.missing_items?.length && <p className="theme-score-missing">缺失因子：{score.missing_items.join('、')}</p>}
        <FactorTable factors={score.factors ?? []} />
      </div>
    </details>
  );
}


function truncateGraphLabel(value: string, maxLength = 11) {
  return value.length > maxLength ? `${value.slice(0, maxLength)}…` : value;
}

const CHAIN_GRAPH_LANE_WIDTH = 220;
const CHAIN_GRAPH_LEFT = 36;
const CHAIN_GRAPH_TOP = 82;
const CHAIN_GRAPH_NODE_GAP = 78;
const CHAIN_GRAPH_LANE_INSET = 10;
type ChainGraphScope = 'global' | 'subchain' | 'node';


function ChainGraphView({
  opportunities,
  selectedNodeId,
  onSelect,
}: {
  opportunities: ChainOpportunity[];
  selectedNodeId: string;
  onSelect: (nodeId: string) => void;
}) {
  const [graphScope, setGraphScope] = useState<ChainGraphScope>('global');
  const [scopeNodeId, setScopeNodeId] = useState('');
  const nodeById = useMemo(
    () => new Map(opportunities.map((item) => [item.node_id, item])),
    [opportunities],
  );
  const childrenByParent = useMemo(() => {
    const children = new Map<string, string[]>();
    opportunities.forEach((item) => {
      if (!item.parent_node_id) return;
      children.set(item.parent_node_id, [...(children.get(item.parent_node_id) ?? []), item.node_id]);
    });
    return children;
  }, [opportunities]);
  const subchainNodes = useMemo(
    () => opportunities
      .filter((item) => Number(item.layer) === 1)
      .sort((left, right) => left.node_name.localeCompare(right.node_name)),
    [opportunities],
  );
  const selectableNodes = useMemo(
    () => opportunities
      .filter((item) => Number(item.layer) > 0)
      .sort((left, right) => (Number(left.layer) - Number(right.layer)) || left.node_name.localeCompare(right.node_name)),
    [opportunities],
  );

  useEffect(() => {
    if (graphScope === 'global') return;
    if (scopeNodeId && nodeById.has(scopeNodeId)) return;
    setGraphScope('global');
    setScopeNodeId('');
  }, [graphScope, nodeById, scopeNodeId]);

  const visibleNodes = useMemo(() => {
    if (graphScope === 'global' || !scopeNodeId) return opportunities;
    const visible = new Set<string>([scopeNodeId]);
    const visit = (nodeId: string) => {
      (childrenByParent.get(nodeId) ?? []).forEach((childId) => {
        if (visible.has(childId)) return;
        visible.add(childId);
        visit(childId);
      });
    };
    visit(scopeNodeId);
    return opportunities.filter((item) => visible.has(item.node_id));
  }, [childrenByParent, graphScope, opportunities, scopeNodeId]);

  const { positions, width, height, layers } = useMemo(() => {
    const grouped = new Map<number, ChainOpportunity[]>();
    visibleNodes.forEach((item) => {
      const layer = Number.isFinite(Number(item.layer)) ? Number(item.layer) : 0;
      grouped.set(layer, [...(grouped.get(layer) ?? []), item]);
    });
    const orderedLayers = Array.from(grouped.keys()).sort((left, right) => left - right);
    const laneWidth = CHAIN_GRAPH_LANE_WIDTH;
    const left = CHAIN_GRAPH_LEFT;
    const top = CHAIN_GRAPH_TOP;
    const nodeGap = CHAIN_GRAPH_NODE_GAP;
    const nextPositions = new Map<string, { x: number; y: number }>();
    let maxNodes = 1;
    orderedLayers.forEach((layer, layerIndex) => {
      const items = (grouped.get(layer) ?? []).slice().sort((leftItem, rightItem) => {
        const parentOrder = String(leftItem.parent_node_id ?? '').localeCompare(String(rightItem.parent_node_id ?? ''));
        return parentOrder || leftItem.node_id.localeCompare(rightItem.node_id);
      });
      maxNodes = Math.max(maxNodes, items.length);
      items.forEach((item, index) => {
        nextPositions.set(item.node_id, {
          x: left + layerIndex * laneWidth + laneWidth / 2,
          y: top + index * nodeGap,
        });
      });
    });
    return {
      positions: nextPositions,
      width: Math.max(920, left * 2 + orderedLayers.length * laneWidth),
      height: Math.max(360, top + maxNodes * nodeGap + 46),
      layers: orderedLayers,
    };
  }, [visibleNodes]);

  const focusedNode = graphScope === 'global' ? null : nodeById.get(scopeNodeId);
  const parentNode = focusedNode?.parent_node_id ? nodeById.get(focusedNode.parent_node_id) : null;
  const scopeTrail = useMemo(() => {
    if (!focusedNode) return ['全局产业链'];
    const trail: string[] = [];
    const visited = new Set<string>();
    let current: ChainOpportunity | undefined = focusedNode;
    while (current && !visited.has(current.node_id)) {
      visited.add(current.node_id);
      trail.unshift(current.node_name);
      current = current.parent_node_id ? nodeById.get(current.parent_node_id) : undefined;
    }
    return ['全局产业链', ...trail];
  }, [focusedNode, nodeById]);
  const edges = visibleNodes.filter((item) => {
    return item.parent_node_id && positions.has(item.parent_node_id) && positions.has(item.node_id);
  });

  function selectScope(scope: ChainGraphScope, nodeId = '') {
    setGraphScope(scope);
    setScopeNodeId(nodeId);
    if (nodeId) onSelect(nodeId);
  }

  function selectParent() {
    if (!parentNode) {
      selectScope('global');
      return;
    }
    const parentLayer = Number(parentNode.layer);
    selectScope(parentLayer === 1 ? 'subchain' : parentLayer > 0 ? 'node' : 'global', parentLayer > 0 ? parentNode.node_id : '');
  }

  return (
    <div className="chain-graph-workspace">
      <div className="chain-graph-toolbar">
        <div>
          <strong>{focusedNode ? `当前视角：${focusedNode.node_name}` : '当前视角：全局产业链'}</strong>
          <small className="chain-graph-breadcrumb">{scopeTrail.join(' / ')}</small>
          <small>{visibleNodes.length} 个节点 · 当前节点视角基于现有产业链节点数据</small>
        </div>
        <div className="chain-graph-actions">
          <button
            className="chain-graph-action"
            type="button"
            disabled={graphScope === 'global'}
            onClick={() => selectScope('global')}
          >
            全局视角
          </button>
          <button
            className="chain-graph-action"
            type="button"
            disabled={!parentNode}
            onClick={selectParent}
          >
            返回上级
          </button>
        </div>
      </div>
      <div className="chain-graph-scope-nav" aria-label="产业链层级导航">
        <button
          className={graphScope === 'global' ? 'active' : ''}
          type="button"
          onClick={() => selectScope('global')}
        >
          全局产业链
        </button>
        <label>
          <span>一级子产业链</span>
          <select
            value={graphScope === 'subchain' ? scopeNodeId : ''}
            disabled={!subchainNodes.length}
            onChange={(event) => selectScope('subchain', event.target.value)}
          >
            <option value="">选择子产业链</option>
            {subchainNodes.map((item) => <option key={item.node_id} value={item.node_id}>{item.node_name}</option>)}
          </select>
        </label>
        <label>
          <span>当前节点视角</span>
          <select
            value={graphScope === 'node' ? scopeNodeId : ''}
            disabled={!selectableNodes.length}
            onChange={(event) => selectScope('node', event.target.value)}
          >
            <option value="">选择节点</option>
            {selectableNodes.map((item) => <option key={item.node_id} value={item.node_id}>{item.node_name}</option>)}
          </select>
        </label>
      </div>
      <div className="chain-graph-frame">
        <svg
          className="chain-graph-svg"
          viewBox={`0 0 ${width} ${height}`}
          style={{ width: `${width}px`, height: `${height}px` }}
          role="img"
          aria-label="产业链分层关系图谱"
        >
          <g className="chain-graph-lanes">
            {layers.map((layer, index) => (
              <g key={layer}>
                <rect
                  className="chain-graph-lane"
                  x={CHAIN_GRAPH_LEFT + index * CHAIN_GRAPH_LANE_WIDTH}
                  y="26"
                  width={CHAIN_GRAPH_LANE_WIDTH - CHAIN_GRAPH_LANE_INSET * 2}
                  height={height - 52}
                  rx="8"
                />
                <text
                  className="chain-graph-layer-label"
                  x={CHAIN_GRAPH_LEFT + index * CHAIN_GRAPH_LANE_WIDTH + CHAIN_GRAPH_LANE_WIDTH / 2}
                  y="51"
                  textAnchor="middle"
                >
                  {truncateGraphLabel(visibleNodes.find((item) => Number(item.layer) === layer)?.layer_name || `第 ${layer} 层`, 14)}
                </text>
              </g>
            ))}
          </g>
          <g className="chain-graph-edges" aria-hidden="true">
            {edges.map((item) => {
              const parent = positions.get(item.parent_node_id as string);
              const child = positions.get(item.node_id);
              if (!parent || !child) return null;
              const midX = (parent.x + child.x) / 2;
              return (
                <path
                  className="chain-graph-edge"
                  d={`M ${parent.x + 78} ${parent.y} C ${midX} ${parent.y}, ${midX} ${child.y}, ${child.x - 78} ${child.y}`}
                  key={`${item.parent_node_id}-${item.node_id}`}
                />
              );
            })}
          </g>
          <g className="chain-graph-nodes">
            {visibleNodes.map((item) => {
              const position = positions.get(item.node_id);
              if (!position) return null;
              const isSelected = selectedNodeId === item.node_id;
              const isFocused = scopeNodeId === item.node_id && graphScope !== 'global';
              const hasChildren = (childrenByParent.get(item.node_id) ?? []).length > 0;
              return (
                <g
                  className={`chain-graph-node${isSelected ? ' selected' : ''}${isFocused ? ' focused' : ''}`}
                  key={item.node_id}
                  role="button"
                  tabIndex={0}
                  aria-label={`${item.node_name}，评分 ${numberValue(item.total_score, 1)}`}
                  onClick={() => {
                    onSelect(item.node_id);
                    if (hasChildren && Number(item.layer) === 1) selectScope('subchain', item.node_id);
                    else if (hasChildren && Number(item.layer) > 0) selectScope('node', item.node_id);
                  }}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault();
                      onSelect(item.node_id);
                      if (hasChildren && Number(item.layer) === 1) selectScope('subchain', item.node_id);
                      else if (hasChildren && Number(item.layer) > 0) selectScope('node', item.node_id);
                    }
                  }}
                >
                  <rect x={position.x - 78} y={position.y - 28} width="156" height="56" rx="8" />
                  <text className="chain-graph-node-name" x={position.x} y={position.y - 7} textAnchor="middle">
                    {truncateGraphLabel(item.node_name)}
                  </text>
                  <text className="chain-graph-node-score" x={position.x} y={position.y + 18} textAnchor="middle">
                    {numberValue(item.total_score, 1)}{item.quality_status === 'partial' ? ' · 部分' : ''}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>
      </div>
    </div>
  );
}


function ChainOpportunityPanel({
  domainId,
  opportunities,
  loading,
  error,
  selectedNodeId,
  onSelect,
}: {
  domainId: string;
  opportunities: ChainOpportunity[];
  loading: boolean;
  error: string | null;
  selectedNodeId: string;
  onSelect: (nodeId: string) => void;
}) {
  const [viewMode, setViewMode] = useState<'graph' | 'scores'>('graph');
  const selected = opportunities.find((item) => item.node_id === selectedNodeId) ?? opportunities[0] ?? null;
  const [factCoverage, setFactCoverage] = useState<FactCoverageSummary | null>(null);
  const [factCoverageLoading, setFactCoverageLoading] = useState(false);
  const [factCoverageError, setFactCoverageError] = useState<string | null>(null);
  const [showQuantDetail, setShowQuantDetail] = useState(false);
  const groups = useMemo(() => {
    const grouped = new Map<string, ChainOpportunity[]>();
    opportunities.forEach((item) => {
      const label = item.layer_name || `第 ${item.layer ?? '-'} 层`;
      grouped.set(label, [...(grouped.get(label) ?? []), item]);
    });
    return Array.from(grouped.entries());
  }, [opportunities]);
  useEffect(() => {
    if (!showQuantDetail || !domainId || !selected?.node_id) {
      setFactCoverage(null);
      return;
    }
    let active = true;
    setFactCoverageLoading(true);
    setFactCoverageError(null);
    fetchChainOpportunityFactCoverage(domainId, selected.node_id, selected.snapshot_date)
      .then((result) => {
        if (!active) return;
        if (!result.ok || !result.data) throw new Error(result.error || '读取关联个股事实覆盖失败');
        setFactCoverage(result.data.fact_coverage);
      })
      .catch((err: Error) => {
        if (active) {
          setFactCoverage(null);
          setFactCoverageError(err.message);
        }
      })
      .finally(() => {
        if (active) setFactCoverageLoading(false);
      });
    return () => { active = false; };
  }, [showQuantDetail, domainId, selected?.node_id, selected?.snapshot_date]);

  return (
    <section className="panel chain-opportunity-panel">
      <div className="panel-title split">
        <span>
          <Network size={18} />
          <h2>产业链机会评分</h2>
        </span>
        <span className="panel-title-note">节点级 · 可解释 · 允许部分数据</span>
      </div>
      <div className="chain-opportunity-view-switch" role="tablist" aria-label="产业链视图">
        <button
          className={viewMode === 'graph' ? 'active' : ''}
          type="button"
          role="tab"
          aria-selected={viewMode === 'graph'}
          onClick={() => setViewMode('graph')}
        >
          关系图谱
        </button>
        <button
          className={viewMode === 'scores' ? 'active' : ''}
          type="button"
          role="tab"
          aria-selected={viewMode === 'scores'}
          onClick={() => setViewMode('scores')}
        >
          节点评分
        </button>
      </div>
      <DataState loading={loading} error={error}>
        {!opportunities.length ? (
          <p className="muted">当前领域还没有可计算的产业链节点。</p>
        ) : (
          <div className="chain-opportunity-layout">
            <div className="chain-opportunity-map">
              {viewMode === 'graph' ? (
                <ChainGraphView opportunities={opportunities} selectedNodeId={selectedNodeId} onSelect={onSelect} />
              ) : (
                <>
              {groups.map(([layer, items]) => (
                <div className="chain-opportunity-layer" key={layer}>
                  <div className="chain-opportunity-layer-title">{layer}</div>
                  <div className="chain-opportunity-nodes">
                    {items.map((item) => (
                      <button
                        className={selected?.node_id === item.node_id ? 'chain-opportunity-node active' : 'chain-opportunity-node'}
                        key={item.node_id}
                        type="button"
                        onClick={() => onSelect(item.node_id)}
                      >
                        <span className="chain-opportunity-node-name">{item.node_name}</span>
                        <strong className="chain-opportunity-node-score">{numberValue(item.total_score, 1)}</strong>
                        {item.quality_status === 'partial' && <small className="chain-opportunity-node-quality">部分</small>}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
                </>
              )}
            </div>
            <div className="chain-opportunity-detail">
              {selected ? (
                <>
                  <div className="chain-opportunity-detail-head">
                    <div>
                      <span className="eyebrow">当前节点</span>
                      <h3>{selected.node_name}</h3>
                    </div>
                    <strong className="score-emphasis">{numberValue(selected.total_score, 1)}</strong>
                  </div>
                  <div className="chain-opportunity-meta">
                    <span>评级：{textValue(selected.rating)}</span>
                    <span>质量：{selected.quality_status === 'partial' ? '部分可用' : '通过'}</span>
                    <span>映射：{selected.a_share_tickers?.length ?? 0} 只</span>
                    <span>{scoreWeightMeta(selected)}</span>
                  </div>
                  <StandardObjectImpacts
                    domainId={domainId}
                    nodeId={selected.node_id}
                  />
                  <details className="node-quant-details" open={showQuantDetail}
                    onToggle={event => setShowQuantDetail(event.currentTarget.open)}><summary>量化因子与事实覆盖</summary>
                  <FactCoverageSummaryPanel summary={factCoverage} loading={factCoverageLoading} error={factCoverageError} />
                  <div className="chain-opportunity-factors">
                    {(selected.factors ?? []).map((factor) => (
                      <div className="chain-opportunity-factor" key={factor.factor_id}>
                        <div>
                          <strong>{textValue(factor.label, factor.factor_id)}</strong>
                          <small>{textValue(factor.source_field)}</small>
                        </div>
                        <span>{numberValue(factor.score, 1)}</span>
                        <em>{percentValue(Number(factor.weight ?? 0) * 100, 0)}</em>
                      </div>
                    ))}
                  </div>
                  {selected.quality_status === 'partial' && (
                    <p className="chain-opportunity-disclaimer">评分输入尚有缺项：{(selected.missing_items ?? []).join('、') || '请查看因子详情'}。</p>
                  )}
                  <p className="panel-copy">{textValue(selected.methodology, '评分由瓶颈、利润传导、价格弹性、替代空间和 A 股映射构成。')}</p>
                  </details>
                </>
              ) : (
                <p className="muted">选择节点查看评分依据。</p>
              )}
            </div>
          </div>
        )}
      </DataState>
    </section>
  );
}


function ThemeScoreHistoryPanel({ history }: { history: ThemeScoreHistory | null }) {
  const snapshots = history?.snapshots ?? [];
  if (!snapshots.length) {
    return (
      <section className="theme-score-history-panel">
        <div className="theme-score-history-head">
          <span><LineChart size={16} /> <strong>主线评分趋势</strong></span>
        </div>
        <p className="muted">暂无已保存的动态评分。点击“计算并保存动态评分”后会产生日快照。</p>
      </section>
    );
  }
  const width = 720;
  const height = 250;
  const padding = { left: 36, right: 16, top: 18, bottom: 34 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const xFor = (index: number) => padding.left + (snapshots.length === 1 ? plotWidth / 2 : (index / (snapshots.length - 1)) * plotWidth);
  const yFor = (value: number | null) => value === null
    ? null
    : padding.top + (1 - Math.max(0, Math.min(100, value)) / 100) * plotHeight;
  const scoreFor = (snapshot: typeof snapshots[number], axis: 'mainline' | 'industrial_logic' | 'market_confirmation') => {
    const value = snapshot.score_axes?.[axis]?.score;
    if (value === null || value === undefined) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  };
  const series = {
    mainline: snapshots.map((snapshot, index) => ({
      x: xFor(index),
      y: yFor(scoreFor(snapshot, 'mainline')),
      score: scoreFor(snapshot, 'mainline'),
    })),
    industrial: snapshots.map((snapshot, index) => ({
      x: xFor(index),
      y: yFor(scoreFor(snapshot, 'industrial_logic')),
      score: scoreFor(snapshot, 'industrial_logic'),
    })),
    market: snapshots.map((snapshot, index) => ({
      x: xFor(index),
      y: yFor(scoreFor(snapshot, 'market_confirmation')),
      score: scoreFor(snapshot, 'market_confirmation'),
    })),
  };
  const latest = snapshots[snapshots.length - 1];
  const latestQuadrant = latest.quadrant;
  const quadrantLabels: Record<string, string> = {
    confirmed_mainline: '双高：主线确认',
    logic_ahead: '产业领先：等待市场确认',
    market_ahead: '市场先行：核验产业逻辑',
    weak: '双低：暂不优先',
    insufficient_data: '数据不足',
  };
  const quadrantCounts = snapshots.reduce<Record<string, number>>((counts, snapshot) => {
    const key = snapshot.quadrant?.key || 'insufficient_data';
    counts[key] = (counts[key] || 0) + 1;
    return counts;
  }, {});
  const threshold = latestQuadrant?.threshold ?? 60;
  const axisValue = (axis: 'mainline' | 'industrial_logic' | 'market_confirmation') => numberValue(scoreFor(latest, axis), 1);
  const renderPoints = (points: typeof series.mainline, className: string) => points.map((point, index) => (
    point.y === null ? null : <circle className={`theme-score-point ${className}`} key={`${snapshots[index].snapshot_id}-${className}`} cx={point.x} cy={point.y} r="3.5" />
  ));
  const renderQuadrantCount = (key: string) => (
    <div className={`theme-score-quadrant-count quadrant-${key}`} key={key}>
      <span>{quadrantLabels[key]}</span>
      <strong>{quadrantCounts[key] || 0}</strong>
    </div>
  );
  return (
    <section className="theme-score-history-panel">
      <div className="theme-score-history-head">
        <span><LineChart size={16} /> <strong>三轴评分趋势与主线象限</strong></span>
        <small>{snapshots.length} 个日快照 · 最新 {latest.snapshot_date}</small>
      </div>
      <div className="theme-score-history-legend">
        <span><i className="legend-line mainline" />综合主线 {axisValue('mainline')}</span>
        <span><i className="legend-line industrial" />产业链逻辑 {axisValue('industrial_logic')}</span>
        <span><i className="legend-line market" />市场验证 {axisValue('market_confirmation')}</span>
      </div>
      <svg className="theme-score-history-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="题材综合主线、产业链逻辑和市场验证历史趋势">
        <line className="theme-score-grid-line" x1={padding.left} y1={padding.top} x2={width - padding.right} y2={padding.top} />
        <line className="theme-score-grid-line" x1={padding.left} y1={padding.top + plotHeight / 2} x2={width - padding.right} y2={padding.top + plotHeight / 2} />
        <line className="theme-score-grid-line" x1={padding.left} y1={padding.top + plotHeight} x2={width - padding.right} y2={padding.top + plotHeight} />
        <text className="theme-score-axis-label" x="8" y={padding.top + 4}>100</text>
        <text className="theme-score-axis-label" x="16" y={padding.top + plotHeight / 2 + 4}>50</text>
        <text className="theme-score-axis-label" x="22" y={padding.top + plotHeight + 4}>0</text>
        <path className="theme-score-line mainline" d={chartPathWithGaps(series.mainline)} />
        <path className="theme-score-line industrial" d={chartPathWithGaps(series.industrial)} />
        <path className="theme-score-line market" d={chartPathWithGaps(series.market)} />
        {renderPoints(series.mainline, 'mainline')}
        {renderPoints(series.industrial, 'industrial')}
        {renderPoints(series.market, 'market')}
      </svg>
      <div className="theme-score-history-foot">
        <span>分数范围 0-100 · 象限分界线 {numberValue(threshold, 0)}</span>
        <span>评分版本 {latest.score_version}</span>
      </div>
      <div className="theme-score-history-analysis">
        <div className="theme-score-history-current">
          <span>最新判断</span>
          <strong className={`quadrant-badge quadrant-${latestQuadrant?.key || 'insufficient_data'}`}>
            {latestQuadrant?.label || '数据不足'}
          </strong>
          <small>产业链逻辑回答“为什么值得研究”，市场验证回答“市场是否正在确认”。</small>
        </div>
        <div className="theme-score-quadrant-grid">
          {renderQuadrantCount('confirmed_mainline')}
          {renderQuadrantCount('logic_ahead')}
          {renderQuadrantCount('market_ahead')}
          {renderQuadrantCount('weak')}
          {renderQuadrantCount('insufficient_data')}
        </div>
      </div>
      <details className="theme-score-history-rules">
        <summary>查看三轴与象限口径</summary>
        <p>综合主线分 = 产业链逻辑分 × 45% + 市场验证分 × 55%。两条子分均按历史快照原值展示，缺失时不补今天的数据。</p>
        <p>象限以 {numberValue(threshold, 0)} 分为中性线：双高代表主线确认；产业领先代表逻辑先行；市场先行需要回查产业逻辑；双低暂不优先。</p>
      </details>
    </section>
  );
}


function ThemeStagePanel({ history }: { history: ThemeStageHistory | null }) {
  const snapshots = history?.snapshots ?? [];
  const latest = history?.latest ?? snapshots[snapshots.length - 1];
  const features = latest?.features ?? {};
  const quality = latest?.source_quality ?? {};
  const rules = Array.isArray(features.rules) ? features.rules as Array<Record<string, unknown>> : [];
  if (!latest) {
    return (
      <section className="theme-stage-panel">
        <div className="theme-stage-head"><span><Activity size={16} /> <strong>题材阶段</strong></span></div>
        <p className="muted">暂无阶段快照。运行“生成每日分析快照”后，这里显示阶段、趋势和判断依据。</p>
      </section>
    );
  }
  const stageClass = latest.stage_label === '主线' || latest.stage_label === '启动' || latest.stage_label === '高潮'
    ? 'positive'
    : latest.stage_label === '分歧' || latest.stage_label === '退潮' ? 'negative' : 'neutral';
  return (
    <section className="theme-stage-panel">
      <div className="theme-stage-head">
        <span><Activity size={16} /> <strong>题材阶段</strong></span>
        <small>{snapshots.length} 个日快照 · 规则 {latest.stage_version}</small>
      </div>
      <div className="theme-stage-summary">
        <span className={`theme-stage-badge ${stageClass}`}>{latest.stage_label}</span>
        <div><small>阶段分</small><strong>{numberValue(latest.stage_score, 1)}</strong></div>
        <div><small>置信度</small><strong>{numberValue(latest.confidence, 0)}%</strong></div>
        <div><small>最新日期</small><strong>{latest.snapshot_date}</strong></div>
      </div>
      <div className="theme-stage-factors">
        <div><span>5日评分变化</span><strong className={signedClass(features.momentum_5d)}>{numberValue(features.momentum_5d, 1)}</strong></div>
        <div><span>20日评分变化</span><strong className={signedClass(features.momentum_20d)}>{numberValue(features.momentum_20d, 1)}</strong></div>
        <div><span>7日催化净影响</span><strong className={signedClass(features.catalyst_net_7d)}>{numberValue(features.catalyst_net_7d, 1)}</strong></div>
        <div><span>数据状态</span><strong>{textValue(quality.quality_status, 'unknown')}</strong></div>
      </div>
      <div className="theme-stage-timeline">
        {snapshots.slice(-10).map((snapshot: ThemeStageSnapshot) => (
          <div className={snapshot.stage_changed ? 'theme-stage-timeline-row changed' : 'theme-stage-timeline-row'} key={snapshot.stage_snapshot_id}>
            <span>{snapshot.snapshot_date}</span>
            <strong>{snapshot.stage_label}</strong>
            <em>{numberValue(snapshot.stage_score, 1)}</em>
          </div>
        ))}
      </div>
      <details className="theme-stage-rules">
        <summary>查看阶段判定依据</summary>
        <div className="theme-stage-rule-list">
          {rules.map((rule, index) => (
            <div className={rule.status === 'hit' ? 'theme-stage-rule hit' : 'theme-stage-rule'} key={`${rule.rule_id}-${index}`}>
              <span>{rule.status === 'hit' ? '命中' : '未命中'}</span>
              <strong>{textValue(rule.label)}</strong>
              <small>{textValue(rule.threshold)}</small>
              <em>观测 {textValue(rule.observed)}</em>
            </div>
          ))}
        </div>
      </details>
    </section>
  );
}


function ThemeDetailPanel({ domainId, detail, evidence, evidenceDetail, evidenceSaving, dynamicLoading, scoreHistory, stageHistory, researchSaving, researchEventDate, onResearchEventDateChange, onPickStock, onPersistEvidence, onRefreshDynamicScore, onCreateResearch, onOpenResearch, onOpenResearchEvent }: {
  domainId: string;
  detail: ThemeDetail | null;
  evidence: StockEvidenceData | null;
  evidenceDetail: ScoreEvidenceDetail | null;
  evidenceSaving: boolean;
  dynamicLoading: boolean;
  scoreHistory: ThemeScoreHistory | null;
  stageHistory: ThemeStageHistory | null;
  researchSaving: boolean;
  researchEventDate: string;
  onResearchEventDateChange: (value: string) => void;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
  onPersistEvidence: () => void;
  onRefreshDynamicScore: () => void;
  onCreateResearch: () => void;
  onOpenResearch: () => void;
  onOpenResearchEvent: (researchEventId: string, context?: { domainId?: string; themeId?: string; snapshotDate?: string }) => void;
}) {
  const theme = detail?.theme;
  const hasMainlineScore = Boolean(theme?.mainline_score);
  const hasBottleneckScore = Boolean(theme?.bottleneck_score);
  return (
    <article className="panel theme-detail-panel">
      <div className="panel-title split">
        <span>
          <SlidersHorizontal size={18} />
          <h2>题材详情</h2>
          <span className="score-chip">综合主线 {numberValue(theme?.mainline_score?.total_score, 1)}</span>
          {theme?.industrial_logic_score && <span className="score-chip industrial">产业逻辑 {numberValue(theme.industrial_logic_score.total_score, 1)}</span>}
          {theme?.market_confirmation_score && <span className="score-chip market">市场验证 {numberValue(theme.market_confirmation_score.total_score, 1)}</span>}
        </span>
        <div className="action-row">
          <label className="date-action">
            <span>事件日期</span>
            <input
              type="date"
              value={researchEventDate}
              max={todayDateValue()}
              onChange={(event) => onResearchEventDateChange(event.target.value)}
            />
          </label>
          <button type="button" disabled={!theme || dynamicLoading} onClick={onRefreshDynamicScore}>
            <RefreshCw size={15} />
            {dynamicLoading ? '更新中' : '重新计算评分'}
          </button>
          <button type="button" disabled={!theme?.bottleneck_score || evidenceSaving} onClick={onPersistEvidence}>
            <Database size={15} />
            {evidenceSaving ? '保存中' : '保存瓶颈证据'}
          </button>
          <button type="button" disabled={!theme || !theme.stocks.length || researchSaving} onClick={onCreateResearch}>
            <CalendarClock size={15} />
            {researchSaving ? '推送中' : '推送研究'}
          </button>
          <button type="button" disabled={!theme} onClick={onOpenResearch}>
            <CalendarClock size={15} />
            查看信号复盘
          </button>
        </div>
      </div>
      {!theme ? (
        <p className="muted">请选择一个题材节点</p>
      ) : (
        <>
          <h3>{theme.theme_name}</h3>
          <p className="panel-copy">{theme.description || '暂无说明'}</p>
          <ThemePreviewChatPanel domainId={domainId} themeId={theme.theme_id} themeName={theme.theme_name} />
          <div className="path-line">
            {(detail?.parent_path ?? []).map((node, index) => (
              <React.Fragment key={`${node.node_id}-${index}`}>
                <span>{textValue(node.name)}</span>
                <ChevronRight size={14} />
              </React.Fragment>
            ))}
            <strong>{theme.theme_name}</strong>
          </div>
          <div className="stock-chip-list">
            {theme.stocks.map((stock) => (
              <button key={stock.stock_code} type="button" onClick={() => onPickStock(stock.stock_code)}>
                {stock.stock_code} {stock.stock_name ?? ''}
              </button>
            ))}
          </div>
          <FactCoverageSummaryPanel summary={theme.fact_coverage} title="关联个股事实覆盖" />
          <ThemeFactScoreSummaryPanel summary={theme.fact_score_summary} />
          {!hasMainlineScore && !hasBottleneckScore && <p className="muted score-missing-note">当前题材没有可用评分，请先检查产业链配置和题材评分快照。</p>}
          {hasMainlineScore && (
            <details className="theme-score-explanation" open>
              <summary>主线评分口径与证据</summary>
              <div className="theme-score-explanation-body">
                <div className="theme-score-explanation-meta">
                  <span>版本 {textValue(theme.mainline_score?.score_version, '未标注')}</span>
                  <span>质量 {textValue(theme.mainline_score?.quality_status, textValue(theme.mainline_score?.source_quality?.quality_status, 'unknown'))}</span>
                  <span>{scoreWeightMeta(theme.mainline_score)}</span>
                  {theme.mainline_score?.as_of && <span>截至 {theme.mainline_score.as_of}</span>}
                </div>
                {theme.mainline_score?.formula && <p><b>计算式：</b>{theme.mainline_score.formula}</p>}
                {theme.mainline_score?.methodology && <p><b>方法：</b>{theme.mainline_score.methodology}</p>}
                {!!theme.mainline_score?.missing_items?.length && <p className="theme-score-missing">缺失因子：{theme.mainline_score.missing_items.join('、')}</p>}
              </div>
            </details>
          )}
          <ThemeScoreComponentPanel title="产业链逻辑分：为什么值得研究" score={theme.industrial_logic_score} />
          <ThemeScoreComponentPanel title="市场验证分：市场是否正在确认" score={theme.market_confirmation_score} />
          <div className="theme-score-subsection">
            <h4>综合主线分组成</h4>
            <FactorTable factors={theme.mainline_score?.factors ?? []} compact />
          </div>
          <div className="theme-score-subsection">
            <h4>底层瓶颈评分明细</h4>
            <FactorTable factors={theme.bottleneck_score?.factors ?? []} />
          </div>
           <ThemeScoreHistoryPanel history={scoreHistory} />
           <ThemeReviewContextPanel
             context={detail?.review_context}
             onOpenResearchEvent={onOpenResearchEvent}
             onPickStock={onPickStock}
           />
           <ThemeStagePanel history={stageHistory} />
          <EvidencePanel
            summary={evidence}
            detail={evidenceDetail}
            title="瓶颈证据明细"
            emptyText="保存瓶颈证据后可查看每个因子的来源与贡献。"
          />
        </>
      )}
    </article>
  );
}


function ReturnStatusChip({ row }: { row: ResearchBasketReturn }) {
  return <span className={`return-status return-status-${row.status}`}>{researchStatusLabel(row.status)}</span>;
}


function chartNumber(value: unknown) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function chartPath(points: Array<{ x: number; y: number }>) {
  return points.map((point, index) => `${index === 0 ? 'M' : 'L'} ${point.x.toFixed(2)} ${point.y.toFixed(2)}`).join(' ');
}

function chartPathWithGaps(points: Array<{ x: number; y: number | null }>) {
  let path = '';
  let connected = false;
  points.forEach((point) => {
    if (point.y === null) {
      connected = false;
      return;
    }
    path += `${connected ? 'L' : 'M'} ${point.x.toFixed(2)} ${point.y.toFixed(2)} `;
    connected = true;
  });
  return path.trim();
}

function signedClass(value: unknown) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return '';
  return parsed > 0 ? 'positive' : parsed < 0 ? 'negative' : '';
}



function explanationSeverityClass(severity?: string) {
  if (severity === 'positive') return ' positive';
  if (severity === 'negative') return ' negative';
  if (severity === 'warning') return ' warning';
  return '';
}

function ResearchExplanationPanel({ row }: { row: ResearchBasketReturn | null }) {
  const review = row?.detail?.review;
  const structured = review?.structured ?? {};
  const blockKeys = ['conclusion', 'return_diagnosis', 'benchmark_diagnosis', 'contribution_diagnosis', 'risk_diagnosis', 'coverage_diagnosis', 'action_hint'];
  const blocks = blockKeys.map((key) => structured[key]).filter(Boolean);
  const rules = review?.rules ?? [];
  return (
    <div className="research-explanation-panel">
      <div className="research-explanation-head">
        <div>
          <h3>复盘解释</h3>
          <p>{row ? `T+${row.horizon_days} 规则结论与计算证据` : '暂无可用复盘解释'}</p>
        </div>
        <span>{textValue(review?.method, 'equal_weight_basket_vs_hs300_index')}</span>
      </div>
      {blocks.length ? (
        <div className="explanation-grid">
          {blocks.map((block, index) => (
            <div className={`explanation-card${explanationSeverityClass(block?.severity)}`} key={`${block?.code ?? block?.title}-${index}`}>
              <span>{textValue(block?.title)}</span>
              <strong>{textValue(block?.value)}</strong>
              <p>{textValue(block?.detail)}</p>
            </div>
          ))}
        </div>
      ) : (
        <div className="review-box">
          <strong>{textValue(review?.verdict, '暂无结论')}</strong>
          <span>{textValue(review?.summary, '等待更多交易日数据后生成复盘解释。')}</span>
        </div>
      )}
      <div className="rule-evidence-panel">
        <div className="rule-evidence-head">
          <strong>规则命中证据</strong>
          <span>展示阈值、观测值和判断原因</span>
        </div>
        {rules.length ? (
          <div className="rule-evidence-list">
            {rules.map((rule) => (
              <div className={rule.status === 'hit' ? 'rule-row hit' : 'rule-row miss'} key={rule.rule_id}>
                <span>{rule.status === 'hit' ? '命中' : '未命中'}</span>
                <strong>{textValue(rule.label)}</strong>
                <small>{textValue(rule.threshold)}</small>
                <em>{textValue(rule.observed)}</em>
                <p>{textValue(rule.rationale)}</p>
              </div>
            ))}
          </div>
        ) : (
          <p className="muted">暂无规则证据。</p>
        )}
      </div>
    </div>
  );
}

function eventExplanationStatusLabel(value?: string | null) {
  return ({
    available: '已保存',
    complete: '完整',
    insufficient: '不足',
    passed: '通过',
    partial: '部分可用',
    insufficient_data: '数据不足',
    unavailable: '暂无数据',
    pending: '待结算',
    settled: '已结算',
  } as Record<string, string>)[value ?? ''] ?? textValue(value, '未记录');
}

function eventExplanationSeverity(value?: string | null) {
  if (value === 'negative') return 'negative';
  if (value === 'warning' || value === 'partial' || value === 'pending' || value === 'insufficient_data') return 'warning';
  if (value === 'positive' || value === 'passed' || value === 'settled') return 'positive';
  return '';
}

function conclusionRobustnessStatusLabel(value?: string | null) {
  return ({
    complete: '全部周期已判定',
    partial: '部分周期已判定',
    insufficient_data: '暂无足够数据',
    robust_positive: '成本后仍为正向',
    robust_negative: '成本后仍为负向',
    cost_sensitive: '对交易摩擦敏感',
    neutral: '毛超额接近持平',
  } as Record<string, string>)[value ?? ''] ?? textValue(value, '未判定');
}

function returnOutcomeLabel(row: ResearchBasketReturn | null) {
  if (!row) return '暂无结算';
  if (row.status !== 'settled') return researchStatusLabel(row.status);
  const excess = chartNumber(row.excess_return_pct);
  if (excess === null) return '缺少基准';
  if (excess > 5) return '显著跑赢';
  if (excess > 0) return '小幅跑赢';
  if (excess < -5) return '显著跑输';
  if (excess < 0) return '小幅跑输';
  return '持平基准';
}

function ResearchCostSensitivityPanel({ sensitivityByHorizon }: { sensitivityByHorizon?: Record<string, ResearchCostSensitivity> }) {
  const horizons = Object.keys(sensitivityByHorizon ?? {})
    .map(Number)
    .filter((value) => Number.isFinite(value))
    .sort((a, b) => a - b);
  const first = horizons.map((horizon) => sensitivityByHorizon?.[String(horizon)]).find(Boolean);
  if (!first || !first.scenarios.length) return null;
  const policy = first.policy;
  return (
    <details className="research-cost-sensitivity">
      <summary>成本 / 滑点敏感性</summary>
      <div className="research-cost-sensitivity-body">
        <p>只读派生结果：保留原始毛收益，按一次买入、一次卖出扣除估算成本；基准收益不扣成本。</p>
        <div className="research-cost-sensitivity-table">
          <div className="research-cost-sensitivity-row header">
            <span>周期</span>
            {first.scenarios.map((scenario) => <span key={scenario.scenario_id}>滑点 {numberValue(scenario.slippage_bps_per_side, 1)} bps/边</span>)}
          </div>
          {horizons.map((horizon) => (
            <div className="research-cost-sensitivity-row" key={horizon}>
              <strong>T+{horizon}</strong>
              {(sensitivityByHorizon?.[String(horizon)]?.scenarios ?? []).map((scenario) => (
                <span key={scenario.scenario_id} className={signedClass(scenario.net_excess_return_pct)}>
                  净超额 {percentValue(scenario.net_excess_return_pct)}
                  <small>净收益 {percentValue(scenario.net_return_pct)}</small>
                </span>
              ))}
            </div>
          ))}
        </div>
        <small className="research-cost-sensitivity-note">
          参数：佣金 {numberValue(policy.commission_bps_per_side, 1)} bps/边 · 卖出印花税 {numberValue(policy.stamp_duty_bps_sell, 1)} bps · 过户费 {numberValue(policy.transfer_fee_bps_per_side, 1)} bps/边 · 来源 {first.formula.source}
        </small>
      </div>
    </details>
  );
}

function ResearchConclusionRobustnessPanel({ robustness }: { robustness?: ResearchReviewSummary['conclusion_robustness'] }) {
  if (!robustness) return null;
  const rows = Object.values(robustness.horizons ?? {}).sort((a, b) => a.horizon_days - b.horizon_days);
  return (
    <details className={`research-conclusion-robustness ${robustness.status}`}>
      <summary>结论稳健性 · {conclusionRobustnessStatusLabel(robustness.status)}</summary>
      <div className="research-conclusion-robustness-body">
        <p>只检查原始毛超额收益在固定成本 / 滑点场景下是否保持方向，不改变原始收益、结论门槛或交易建议。</p>
        <div className="research-conclusion-robustness-summary">
          <div><span>已结算周期</span><strong>{robustness.settled_horizon_count}</strong></div>
          <div><span>已完成判定</span><strong>{robustness.available_horizon_count}</strong></div>
          <div><span>方向保持</span><strong>{robustness.robust_horizon_count}</strong></div>
          <div><span>成本敏感</span><strong>{robustness.sensitive_horizon_count}</strong></div>
        </div>
        <div className="research-conclusion-robustness-list">
          {rows.map((row) => (
            <div className={`research-conclusion-robustness-row ${row.status}`} key={row.horizon_days}>
              <strong>T+{row.horizon_days}</strong>
              <span>{conclusionRobustnessStatusLabel(row.status)}</span>
              <em>{row.gross_direction_label || '不可用'} · {row.same_direction_count}/{row.scenario_count} 场景保持方向</em>
              <p>{row.reason}</p>
            </div>
          ))}
        </div>
        <small>{robustness.reason} {robustness.quality_policy || ''}</small>
      </div>
    </details>
  );
}

function ResearchDecisionSummaryPanel({ event, basket, returns, explanation, reviewSummary, linkedSignalCount, onPickStock, onJumpTo }: {
  event: ResearchEventSummary;
  basket: ResearchBasketStock[];
  returns: ResearchBasketReturn[];
  explanation: ResearchEventExplanation | null;
  reviewSummary?: ResearchReviewSummary | null;
  linkedSignalCount: number;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
  onJumpTo: (targetId: string) => void;
}) {
  const settled = returns.filter((row) => row.status === 'settled');
  const summaryHorizons = reviewSummary?.horizons ?? [];
  const comparable = settled.filter((row) => chartNumber(row.excess_return_pct) !== null);
  const best = comparable.length
    ? [...comparable].sort((a, b) => Number(b.excess_return_pct) - Number(a.excess_return_pct))[0]
    : null;
  const worst = comparable.length
    ? [...comparable].sort((a, b) => Number(a.excess_return_pct) - Number(b.excess_return_pct))[0]
    : null;
  const longest = settled.length
    ? [...settled].sort((a, b) => b.horizon_days - a.horizon_days)[0]
    : null;
  const topStock = summaryHorizons
    .map((row) => row.top_contributor)
    .filter((row): row is ResearchAttributionStock => Boolean(row))
    .sort((a, b) => Math.abs(Number(b.contribution_pct ?? 0)) - Math.abs(Number(a.contribution_pct ?? 0)))[0]
    ?? explanation?.return_validation?.horizons
    ?.flatMap((row) => row.detail?.attribution?.top_contributors ?? [])
    .sort((a, b) => Math.abs(Number(b.contribution_pct ?? 0)) - Math.abs(Number(a.contribution_pct ?? 0)))[0]
    ?? returns.flatMap((row) => row.detail?.attribution?.top_contributors ?? [])
      .sort((a, b) => Math.abs(Number(b.contribution_pct ?? 0)) - Math.abs(Number(a.contribution_pct ?? 0)))[0]
    ?? null;
  const maxDrawdown = (summaryHorizons.length ? summaryHorizons : returns)
    .map((row) => chartNumber(row.max_drawdown_pct))
    .filter((value): value is number => value !== null)
    .sort((a, b) => a - b)[0] ?? null;
  const settledText = settled.length
    ? settled.map((row) => `T+${row.horizon_days}`).join(' / ')
    : '暂无';
  const qualityStatus = reviewSummary?.quality_status ?? explanation?.conclusion?.quality_status ?? (returns.some((row) => row.status === 'insufficient_data') ? 'insufficient_data' : event.scope_status);
  const conclusionLabel = reviewSummary?.conclusion?.label ?? explanation?.conclusion?.label ?? returnOutcomeLabel(longest);
  const conclusionReason = reviewSummary?.conclusion?.reason ?? explanation?.conclusion?.reason
    ?? (longest ? `最长已结算周期 T+${longest.horizon_days}，超额收益 ${percentValue(longest.excess_return_pct)}。` : '等待收益结算后形成复盘结论。');
  const riskCount = reviewSummary?.risk_flags?.length ?? explanation?.risk_flags?.length ?? returns.filter((row) => row.status !== 'settled').length;
  const sourceNote = event.event_type === 'historical_signal_confirmed'
    ? '历史信号确认'
    : event.event_type === 'theme_push'
      ? '题材推送'
      : event.event_type;
  const actionContext = reviewSummary?.action_context;
  const hasCurve = returns.some((row) => (row.detail?.curve ?? []).length > 1);

  return (
    <section className="research-decision-summary">
      <div className="decision-summary-main">
        <div>
          <span>复盘结论</span>
          <strong>{conclusionLabel}</strong>
          <p>{conclusionReason}</p>
        </div>
        <div className={`decision-quality ${eventExplanationSeverity(qualityStatus)}`}>
          <small>数据质量</small>
          <b>{eventExplanationStatusLabel(qualityStatus)}</b>
          <em>可信度 {textValue(explanation?.conclusion?.confidence, settled.length >= 2 ? 'medium' : 'low')}</em>
        </div>
      </div>
      <div className="decision-summary-grid">
        <div>
          <span>最佳周期</span>
          <strong>{best ? `T+${best.horizon_days} ${percentValue(best.excess_return_pct)}` : '-'}</strong>
          <small>{returnOutcomeLabel(best)}</small>
        </div>
        <div>
          <span>最弱周期</span>
          <strong>{worst ? `T+${worst.horizon_days} ${percentValue(worst.excess_return_pct)}` : '-'}</strong>
          <small>{returnOutcomeLabel(worst)}</small>
        </div>
        <div>
          <span>最大回撤</span>
          <strong className={signedClass(maxDrawdown)}>{percentValue(maxDrawdown)}</strong>
          <small>取所有已记录周期最深回撤</small>
        </div>
        <div>
          <span>主要贡献</span>
          <strong>{topStock ? `${textValue(topStock.stock_code)} ${textValue(topStock.stock_name, '')}` : '-'}</strong>
          <small>贡献 {percentValue(topStock?.contribution_pct)}</small>
        </div>
        <div>
          <span>结算覆盖</span>
          <strong>{settled.length}/{returns.length || 0}</strong>
          <small>{settledText}</small>
        </div>
        <div>
          <span>篮子规模</span>
          <strong>{basket.length} 只</strong>
          <small>{sourceNote} · {textValue(event.universe_snapshot_id, 'scope_missing')}</small>
        </div>
      </div>
      <div className="decision-action-row">
        <span><ChevronRight size={14} /> 从结论进入证据</span>
        <div>
          <button
            type="button"
            className="decision-action"
            disabled={!topStock?.stock_code}
            onClick={() => topStock?.stock_code && onPickStock(topStock.stock_code, {
              domainId: event.domain_id,
              themeId: event.theme_id,
              snapshotDate: actionContext?.event_date ?? event.event_time.slice(0, 10),
              contributionPctPoints: topStock.contribution_pct,
              forwardReturnPct: topStock.return_pct,
            })}
          >
            <Target size={14} /> 主要贡献股
          </button>
          <button type="button" className="decision-action" disabled={!hasCurve} onClick={() => onJumpTo('research-curve-panel')}>
            <LineChart size={14} /> 收益曲线
          </button>
          <button type="button" className="decision-action" disabled={!explanation} onClick={() => onJumpTo('research-event-explanation-panel')}>
            <ShieldCheck size={14} /> 规则证据
          </button>
          <button
            type="button"
            className={linkedSignalCount ? 'decision-action' : 'decision-action decision-action-empty'}
            title={linkedSignalCount ? '查看当前事件对应的信号日组合' : '当前事件暂无同领域、同题材、同日期的信号组合，点击查看原因'}
            onClick={() => onJumpTo('research-linked-signal')}
          >
            <GitBranch size={14} /> {linkedSignalCount ? '对应信号' : '查看信号区'}
          </button>
        </div>
      </div>
      <ResearchCostSensitivityPanel sensitivityByHorizon={reviewSummary?.cost_sensitivity} />
      <ResearchConclusionRobustnessPanel robustness={reviewSummary?.conclusion_robustness} />
      {riskCount > 0 && (
        <details className="decision-risk-details">
          <summary>查看风险与边界（{riskCount} 项）</summary>
          {explanation?.risk_flags?.length ? (
            explanation.risk_flags.map((flag) => (
              <p key={flag.code}><b>{flag.label}</b>：{flag.detail}</p>
            ))
          ) : (
            returns.filter((row) => row.status !== 'settled').map((row) => (
              <p key={row.horizon_days}><b>T+{row.horizon_days}</b>：{researchStatusLabel(row.status)}</p>
            ))
          )}
          <small>该区域只解释已保存研究事件和收益事实，不生成买卖指令。</small>
        </details>
      )}
    </section>
  );
}

function ResearchStabilityCostSensitivityPanel({ data, horizons }: { data: ResearchStabilitySummary | null; horizons: number[] }) {
  const summary = data?.horizon_summary ?? {};
  const first = horizons.map((horizon) => summary[String(horizon)]?.cost_sensitivity).find(Boolean);
  if (!first || !first.scenarios.length) return null;
  return (
    <section className="research-stability-cost-sensitivity">
      <div className="research-stability-groups-head">
        <strong>成本 / 滑点敏感性</strong>
        <small>对每个已结算事件按统一成本假设重算，观察平均净超额是否仍保持方向；不改变原始统计和稳定性门槛。</small>
      </div>
      <div className="research-stability-cost-table">
        <div className="research-stability-cost-row header">
          <span>场景</span><span>双边成本</span>
          {horizons.map((horizon) => <span key={horizon}>T+{horizon} 平均净超额</span>)}
        </div>
        {first.scenarios.map((scenario) => (
          <div className="research-stability-cost-row" key={scenario.scenario_id}>
            <strong>{numberValue(scenario.slippage_bps_per_side, 1)} bps/边</strong>
            <span>{numberValue(scenario.total_cost_bps, 1)} bps</span>
            {horizons.map((horizon) => {
              const item = summary[String(horizon)]?.cost_sensitivity?.scenarios.find((candidate) => candidate.scenario_id === scenario.scenario_id);
              return <span key={horizon} className={signedClass(item?.average_net_excess_return_pct)}>{percentValue(item?.average_net_excess_return_pct)}</span>;
            })}
          </div>
        ))}
      </div>
      <small className="research-cost-sensitivity-note">该表的成本规则、来源和公式可在任一研究事件详情中展开查看。</small>
    </section>
  );
}

function ResearchTrackingPanel({ tracking }: { tracking?: ResearchReviewSummary['tracking'] }) {
  if (!tracking) return null;
  const statusLabels: Record<string, string> = {
    completed: '已完成',
    partial: '部分完成',
    awaiting_settlement: '等待结算',
    insufficient_data: '数据不足',
    created: '已创建研究',
  };
  const nextAction: Record<string, string> = {
    completed: '三个标准周期均已结算，可查看完整收益归因。',
    partial: '继续补齐未完成周期，未完成周期不进入最终正负结论。',
    awaiting_settlement: '已有收益记录，等待后续交易日或再次显式结算。',
    insufficient_data: '先补齐对应行情覆盖，再重新执行显式结算。',
    created: '研究事件已建立，点击右上角结算按钮生成标准周期结果。',
  };
  const horizons = tracking.standard_horizons ?? [5, 10, 20];
  return (
    <section className={`research-tracking-panel tracking-${tracking.status}`} aria-label="研究跟踪状态">
      <div className="research-tracking-head">
        <div>
          <strong>当前研究跟踪</strong>
          <small>{tracking.reason || '状态由已保存的收益事实派生。'}</small>
        </div>
        <span>{statusLabels[tracking.status || ''] || tracking.label || '待观察'}</span>
      </div>
      <div className="research-tracking-horizons">
        {horizons.map((horizon) => {
          const item = tracking.horizon_status?.[String(horizon)];
          const status = item?.status || 'missing';
          return (
            <div className={`research-tracking-horizon tracking-horizon-${status}`} key={horizon}>
              <strong>T+{horizon}</strong>
              <span>{item?.label || (status === 'missing' ? '未生成' : status)}</span>
              <small>{item?.recorded ? '已有记录' : '等待记录'}</small>
            </div>
          );
        })}
      </div>
      <p className="research-tracking-next">下一步：{nextAction[tracking.status || ''] || '继续查看已保存事实与规则证据。'}</p>
    </section>
  );
}

function ResearchEventConclusionReadinessPanel({ readiness }: { readiness?: ResearchEventConclusionReadiness | null }) {
  if (!readiness) return null;
  const statusLabels: Record<string, string> = {
    ready: '完整结论可用',
    partial: '部分可用',
    insufficient: '暂不可用',
  };
  const decisionStatusLabels: Record<string, string> = {
    complete: '证据齐全',
    partial: '证据不完整',
    insufficient: '暂无证据',
  };
  return (
    <section className={`research-event-conclusion-readiness readiness-${readiness.status}`} aria-label="研究结论可用性">
      <div className="research-event-readiness-head">
        <div>
          <strong>结论可用性</strong>
          <small>只有事件日证据完整且 T+5/T+10/T+20 均有可比收益，才形成完整结论。</small>
        </div>
        <span>{statusLabels[readiness.status] || readiness.label}</span>
      </div>
      <div className="research-event-readiness-facts">
        <div>
          <span>决策证据</span>
          <strong>{readiness.decision_evidence_available_count}/{readiness.decision_evidence_required_count}</strong>
          <small>{decisionStatusLabels[readiness.decision_evidence_status] || readiness.decision_evidence_status}</small>
        </div>
        <div>
          <span>可比结算</span>
          <strong>{readiness.comparable_horizon_count}/{readiness.horizons.length}</strong>
          <small>{readiness.full_horizon_settlement ? '三个周期齐全' : '标准周期未齐全'}</small>
        </div>
        {readiness.horizons.map((horizon) => (
          <div className={`research-event-readiness-horizon ${horizon.comparable ? 'is-ready' : 'is-missing'}`} key={horizon.horizon_days}>
            <span>T+{horizon.horizon_days}</span>
            <strong>{horizon.comparable ? '可比' : horizon.label}</strong>
            <small>{horizon.excess_return_available ? '有超额收益' : '缺少可比收益'}</small>
          </div>
        ))}
      </div>
      {readiness.missing_decision_nodes.length > 0 && (
        <p className="research-event-readiness-gap">缺少证据：{readiness.missing_decision_nodes.join('、')}</p>
      )}
      {readiness.missing_horizons.length > 0 && (
        <p className="research-event-readiness-gap">缺少结算：{readiness.missing_horizons.map((horizon) => `T+${horizon}`).join('、')}</p>
      )}
      <p className="research-event-readiness-reason">{readiness.reason}</p>
      <p className="research-event-readiness-next">下一步：{readiness.next_action}</p>
      <details className="research-event-readiness-policy">
        <summary>查看判定口径</summary>
        <p>{readiness.quality_policy || '该状态只读取已保存的事件日证据和结算事实，不改变收益统计。'}</p>
      </details>
    </section>
  );
}

function ResearchProjectChainPanel({ event, data, loading, error }: {
  event?: ResearchEventSummary;
  data: ResearchProjectChain | null;
  loading: boolean;
  error: string | null;
}) {
  const [selectedNodeId, setSelectedNodeId] = useState('');
  useEffect(() => {
    setSelectedNodeId(data?.source_node_id || data?.nodes[0]?.node_id || '');
  }, [data?.research_event_id, data?.source_node_id, data?.nodes]);

  if (!event) return null;
  const selectedNode = data?.nodes.find((node) => node.node_id === selectedNodeId) ?? data?.nodes[0] ?? null;
  const qualityLabel = data?.quality.status === 'passed'
    ? '完整'
    : data?.quality.status === 'partial'
      ? '部分可用'
      : '存在缺口';
  const mappingRows = (selectedNode?.a_share_tickers ?? []).map((ticker, index) => {
    const name = selectedNode?.a_share_names?.[index];
    return name ? `${ticker} ${name}` : ticker;
  });

  return (
    <section className="research-project-chain-panel" aria-label="研究项目产业链">
      <div className="research-project-chain-head">
        <div>
          <div className="panel-title-inline">
            <Network size={17} />
            <h3>研究项目产业链</h3>
          </div>
          <p>以事件日为锚点，读取事件节点及其上下游结构；不重新生成产业链，也不使用当前数据补造历史评分。</p>
        </div>
        {data && <span className={`state-chip state-${data.quality.status}`}>{qualityLabel}</span>}
      </div>
      <DataState loading={loading} error={error}>
        {!data ? (
          <p className="muted">暂无研究项目产业链数据。</p>
        ) : (
          <>
            <div className="research-project-chain-summary">
              <span>事件日 <strong>{textValue(data.event_date, event.event_time.slice(0, 10))}</strong></span>
              <span>来源节点 <strong>{textValue(data.source_node_path[data.source_node_path.length - 1]?.node_name, '未定位')}</strong></span>
              <span>结构节点 <strong>{data.node_count} 个</strong></span>
              <span>评分覆盖 <strong>{data.scored_node_count}/{data.node_count}</strong></span>
              <span>宇宙作用域 <strong>{textValue(data.universe_snapshot_id, '未记录')}</strong></span>
            </div>
            {data.quality.blocking_reasons.length > 0 && (
              <p className="research-project-chain-quality">
                数据质量：{data.quality.blocking_reasons.join('、')}。这里只提示历史输入缺口，不替换为最新评分。
              </p>
            )}
            {!data.nodes.length ? (
              <p className="muted">事件未能匹配领域产业链节点，暂不绘制推测性结构。</p>
            ) : (
              <div className="research-project-chain-layout">
                <div className="research-project-chain-map">
                  <div className="research-project-chain-path">
                    <span>事件节点路径</span>
                    <strong>{data.source_node_path.map((node) => node.node_name).join(' / ') || '未定位'}</strong>
                  </div>
                  <ChainGraphView
                    opportunities={data.nodes}
                    selectedNodeId={selectedNodeId}
                    onSelect={setSelectedNodeId}
                  />
                </div>
                <div className="research-project-chain-detail">
                  {selectedNode ? (
                    <>
                      <div className="research-project-chain-detail-head">
                        <div>
                          <span>{textValue(selectedNode.layer_name, `第 ${selectedNode.layer ?? 0} 层`)}</span>
                          <h4>{selectedNode.node_name}</h4>
                        </div>
                        <strong>{numberValue(selectedNode.total_score, 1)}</strong>
                      </div>
                      <p className="panel-copy">{textValue(selectedNode.description, '暂无节点说明。')}</p>
                      <div className="research-project-chain-facts">
                        <span>评分状态 <strong>{selectedNode.score_status === 'available' ? '事件日可用' : '事件日缺失'}</strong></span>
                        <span>评分质量 <strong>{textValue(selectedNode.quality_status, 'missing')}</strong></span>
                        <span>节点类型 <strong>{textValue(selectedNode.node_type, '未标注')}</strong></span>
                        <span>映射来源 <strong>{textValue(selectedNode.mapping_source, '未记录')}</strong></span>
                      </div>
                      <div className="research-project-chain-mapping">
                        <span>A 股映射</span>
                        {mappingRows.length ? (
                          <div className="stock-chip-list">
                            {mappingRows.map((item) => <span key={item}>{item}</span>)}
                          </div>
                        ) : <p className="muted">暂无节点 A 股映射。</p>}
                      </div>
                      {selectedNode.missing_items?.length ? (
                        <p className="research-project-chain-quality">缺失因子：{selectedNode.missing_items.join('、')}</p>
                      ) : null}
                      <details className="research-project-chain-policy">
                        <summary>查看数据口径</summary>
                        <p>{textValue(selectedNode.methodology, '读取事件日已保存的产业链机会评分。')}</p>
                        <small>{textValue(selectedNode.formula, '未记录计算式')} · {textValue(selectedNode.snapshot_date, data.event_date || '未记录')}</small>
                      </details>
                    </>
                  ) : <p className="muted">请选择一个产业链节点。</p>}
                </div>
              </div>
            )}
          </>
        )}
      </DataState>
    </section>
  );
}

function ResearchEventExplanationPanel({ explanation, reviewSummary, observationPoints, onSelectRelatedEvent, loading, error }: {
  explanation: ResearchEventExplanation | null;
  reviewSummary?: ResearchReviewSummary | null;
  observationPoints?: ResearchObservationPointsData | null;
  onSelectRelatedEvent?: (researchEventId: string) => void;
  loading: boolean;
  error: string | null;
}) {
  if (loading) {
    return <section id="research-event-explanation-panel" className="research-event-explanation-panel"><p className="muted">正在整理事件证据链…</p></section>;
  }
  if (error) {
    return <section id="research-event-explanation-panel" className="research-event-explanation-panel"><p className="quality-error">事件解释加载失败：{error}</p></section>;
  }
  if (!explanation) {
    return <section id="research-event-explanation-panel" className="research-event-explanation-panel"><p className="muted">暂无事件解释数据。</p></section>;
  }
  const thesis = explanation.thesis ?? {};
  const scoreRange = recordValue(thesis.score_range) ?? {};
  const validation = explanation.return_validation ?? {};
  const timeline = explanation.score_timeline ?? [];
  const evidence = reviewSummary?.evidence;
  const decisionChain = explanation.decision_chain;
  return (
    <section id="research-event-explanation-panel" className="research-event-explanation-panel">
      <div className="research-event-explanation-head">
        <div>
          <h3>事件解释</h3>
          <p>把当时可见的评分、阶段、动作和后续收益放在同一条证据链上。</p>
        </div>
        <span>规则版本 {textValue(explanation.version)}</span>
      </div>
      <div className={`event-conclusion ${eventExplanationSeverity(explanation.conclusion?.quality_status)}`}>
        <div>
          <small>当前结论</small>
          <strong>{textValue(explanation.conclusion?.label, '待观察')}</strong>
        </div>
        <p>{textValue(explanation.conclusion?.reason, '暂无结论原因。')}</p>
        <span>可信度 {textValue(explanation.conclusion?.confidence, 'low')} · 数据质量 {eventExplanationStatusLabel(explanation.conclusion?.quality_status)}</span>
      </div>
      <div className="event-explanation-grid">
        {explanation.evidence_chain.map((item) => (
          <div className={`event-evidence-card ${eventExplanationSeverity(item.status)}`} key={item.key}>
            <span>{item.label}</span>
            <strong>{textValue(item.value, eventExplanationStatusLabel(item.status))}</strong>
            <p>{textValue(item.detail, '没有记录对应证据。')}</p>
          </div>
        ))}
      </div>
      {decisionChain && (
        <section className={`event-decision-chain ${decisionChain.status ?? ''}`} aria-label="评分阶段动作决策链">
          <div className="event-decision-chain-head">
            <div>
              <strong>评分-阶段-动作链</strong>
              <span>把事件日的产业逻辑、市场验证、题材阶段和动作信号逐项对齐。</span>
            </div>
            <em>{eventExplanationStatusLabel(decisionChain.status)} · {decisionChain.available_count ?? 0}/{decisionChain.required_count ?? 4} 项有证据</em>
          </div>
          <div className="event-decision-chain-grid">
            {decisionChain.nodes.map((node) => {
              const nodeStatus = node.status === 'available' ? 'positive' : eventExplanationSeverity(node.status);
              const source = node.source;
              const rule = node.rule;
              const value = node.key === 'theme_stage' || node.key === 'action_signal'
                ? textValue(node.value, eventExplanationStatusLabel(node.status))
                : numberValue(node.value, 2);
              return (
                <article className={`event-decision-node ${nodeStatus}`} key={node.key}>
                  <div className="event-decision-node-head">
                    <strong>{node.label}</strong>
                    <span>{eventExplanationStatusLabel(node.status)}</span>
                  </div>
                  <b>{value}</b>
                  {node.score !== null && node.score !== undefined && (node.key === 'theme_stage' || node.key === 'action_signal') && (
                    <small>评分 {numberValue(node.score)}</small>
                  )}
                  <p>{textValue(node.detail, '事件日没有保存对应事实。')}</p>
                  {source && (
                    <div className="event-decision-source">
                      <span>来源表：{textValue(source.table)}</span>
                      <span>日期：{textValue(source.snapshot_date)}</span>
                      <span>版本：{textValue(source.version)}</span>
                      {source.stock_code && <span>个股：{source.stock_code}</span>}
                    </div>
                  )}
                  {rule && (
                    <details className="event-decision-rule">
                      <summary>查看评分规则</summary>
                      <p>{textValue(rule.formula, '未记录公式。')}</p>
                      <span>{textValue(rule.methodology, '未记录方法说明。')}</span>
                      {rule.weights && Object.keys(rule.weights).length > 0 && (
                        <small>权重：{Object.entries(rule.weights).map(([key, weight]) => `${key} ${Number(weight) * 100}%`).join(' · ')}</small>
                      )}
                    </details>
                  )}
                </article>
              );
            })}
          </div>
          <small className="event-decision-chain-policy">{decisionChain.policy || '只使用事件日已保存证据，不用当前数据补造历史结论。'}</small>
        </section>
      )}
      <div className="event-thesis-grid">
        <div><span>首个信号日</span><strong>{textValue(thesis.first_signal_date)}</strong></div>
        <div><span>最后信号日</span><strong>{textValue(thesis.last_signal_date)}</strong></div>
        <div><span>活跃天数</span><strong>{textValue(thesis.active_days, '0')}</strong></div>
        <div><span>当前动作</span><strong>{textValue(thesis.current_action_label)}</strong></div>
        <div><span>峰值动作</span><strong>{textValue(thesis.peak_action_label)}</strong></div>
        <div><span>评分范围</span><strong>{textValue(scoreRange.theme_score_min, '-')} - {textValue(scoreRange.theme_score_max, '-')}</strong></div>
        <div><span>收益结算</span><strong>{eventExplanationStatusLabel(validation.settlement_status)}</strong></div>
        <div><span>已结算周期</span><strong>{validation.settled_horizons?.length ? validation.settled_horizons.map((horizon) => `T+${horizon}`).join(' / ') : '暂无'}</strong></div>
      </div>
      {explanation.risk_flags.length > 0 && (
        <div className="event-risk-list">
          <strong>需要注意</strong>
          {explanation.risk_flags.map((flag) => (
            <div className={`event-risk-item ${eventExplanationSeverity(flag.severity)}`} key={flag.code}>
              <span>{flag.label}</span>
              <p>{flag.detail}</p>
            </div>
          ))}
        </div>
      )}
      {observationPoints && (
        <section className="event-observation-evidence" aria-label="后续观察证据">
          <div className="event-observation-evidence-head">
            <div>
              <strong>后续观察证据</strong>
              <span>规则化观察点已接入解释层 · 截止 {observationPoints.as_of_date || '未标注'}</span>
            </div>
            <em>{observationPoints.available_horizon_count}/3 个周期达到样本门槛</em>
          </div>
          <div className="event-observation-evidence-grid">
            {observationPoints.points.map((point) => (
              <div className={`event-observation-evidence-card ${point.status}`} key={point.point_id}>
                <div>
                  <strong>T+{point.horizon_days} · {point.label}</strong>
                  <span>样本 {point.observed.settled_case_count} · 超额 {percentValue(point.observed.average_excess_return_pct)} · 胜率 {percentValue(point.observed.win_rate_pct, 1)}</span>
                </div>
                <p>{point.reason}</p>
                <div className="event-observation-source-list">
                  <small>来源事件</small>
                  {point.observed.source_event_ids.length ? point.observed.source_event_ids.map((sourceEventId) => (
                    <button
                      type="button"
                      key={sourceEventId}
                      onClick={() => onSelectRelatedEvent?.(sourceEventId)}
                      disabled={!onSelectRelatedEvent}
                    >
                      {sourceEventId}
                    </button>
                  )) : <span>暂无已结算来源</span>}
                </div>
              </div>
            ))}
          </div>
          <details className="event-observation-policy">
            <summary>查看观察规则与数据边界</summary>
            <p>每周期至少需要 2 条已结算相似案例；平均超额达到 +3% 且胜率不低于 50% 为偏强，平均超额不高于 -3% 且胜率低于 50% 为偏弱，其余不作方向判断。</p>
            <span>{observationPoints.policy.disclaimer || '观察点只用于研究排序和后续核验，不是买卖指令。'}</span>
          </details>
        </section>
      )}
      <details className="event-timeline-details">
        <summary>查看评分时间线与来源（{timeline.length} 个交易日）</summary>
        {timeline.length ? (
          <div className="event-timeline-table">
            <div className="event-timeline-row event-timeline-head"><span>日期</span><span>题材</span><span>阶段</span><span>产业链</span><span>动作</span><span>质量</span></div>
            {timeline.map((point, index) => (
              <div className="event-timeline-row" key={`${textValue(point.trade_date)}-${index}`}>
                <span>{textValue(point.trade_date)}</span>
                <span>{numberValue(point.theme_score)}</span>
                <span>{textValue(point.stage_label)}</span>
                <span>{numberValue(point.chain_score)}</span>
                <span>{textValue(point.action_label)}</span>
                <span>{eventExplanationStatusLabel(textValue(point.quality_status, 'unknown'))}</span>
              </div>
            ))}
          </div>
        ) : <p className="muted">该事件没有保存评分时间线，通常表示它不是历史回放确认事件。</p>}
        <p className="event-source-note">来源：{explanation.sources.length ? explanation.sources.join('、') : '未记录'} · 未来数据引用：{explanation.future_data_used === true ? '是' : explanation.future_data_used === false ? '否' : '未记录'}</p>
        {reviewSummary && (
          <div className="event-source-context">
            <strong>统一结论来源</strong>
            <span>观察日期：{evidence?.observation_dates?.join('、') || '未记录'}</span>
            <span>结算日期：{evidence?.settlement_dates?.join('、') || '未记录'}</span>
            <span>来源表：{evidence?.source_tables?.join('、') || '未记录'}</span>
            <span>版本链：{evidence?.version_chain || '未记录'} · 宇宙作用域：{evidence?.universe_snapshot_id || '未记录'}</span>
          </div>
        )}
      </details>
    </section>
  );
}

function ResearchEventAiReportPanel({ report, loading, error, generating, onGenerate, feedbackSaving, feedbackError, onFeedback }: {
  report: ResearchEventAiReport | null;
  loading: boolean;
  error: string | null;
  generating: boolean;
  onGenerate: () => void;
  feedbackSaving: boolean;
  feedbackError: string | null;
  onFeedback: (rating: 'helpful' | 'needs_revision', comment: string) => void;
}) {
  const [feedbackComment, setFeedbackComment] = useState(report?.feedback?.comment ?? '');
  const sections = report?.sections ?? {};
  const sectionEntries = ['复盘结论', '主要驱动', '贡献个股', '风险与数据缺口', '后续观察']
    .map((title) => ({ title, content: sections[title] ?? '' }))
    .filter((item) => item.content);
  useEffect(() => {
    setFeedbackComment(report?.feedback?.comment ?? '');
  }, [report?.report_id, report?.feedback?.comment]);
  return (
    <section id="research-event-ai-report" className="research-event-ai-report">
      <div className="research-event-ai-report-head">
        <div>
          <h3>AI 复盘报告</h3>
          <p>只基于已保存的事件解释、篮子结算和个股归因生成，不改变系统评分或收益结果。</p>
        </div>
        <button type="button" className="decision-action" onClick={onGenerate} disabled={generating || loading}>
          <RefreshCw size={14} />
          {generating ? '生成中' : report ? '刷新报告' : '生成复盘报告'}
        </button>
      </div>
      {loading && <p className="muted">正在读取已保存报告…</p>}
      {error && <p className="quality-error">复盘报告加载失败：{error}</p>}
      {!loading && !error && !report && <p className="muted">尚未生成报告。点击按钮后才会调用 LLM，生成结果会按事件结算状态保存。</p>}
      {report && (
        <>
          <div className="research-event-ai-report-meta">
            <span>数据质量：{eventExplanationStatusLabel(report.input_quality_status)}</span>
            <span>收益状态：{eventExplanationStatusLabel(report.settlement_status)}</span>
            <span>{report.cache_source === 'database' ? '已从数据库复用' : '本次生成'}</span>
          </div>
          <div className="research-event-ai-report-sections">
            {sectionEntries.length ? sectionEntries.map((section) => (
              <article key={section.title}>
                <h4>{section.title}</h4>
                <p>{section.content}</p>
              </article>
            )) : <p>{report.content}</p>}
          </div>
          <details className="research-event-ai-report-sources">
            <summary>查看报告来源与版本</summary>
            <p>版本 {report.report_version} · 输入签名 {report.input_signature.slice(0, 16)}…</p>
            <p>来源表：{report.source_tables.join('、') || '未记录'}</p>
            <p>来源日期：{report.source_dates.join('、') || '未记录'}</p>
            {(() => {
              const chain = recordValue(report.facts?.decision_chain);
              if (!chain) return null;
              const missing = Array.isArray(chain.missing_nodes) ? chain.missing_nodes.map(String) : [];
              return (
                <p>
                  决策链：{eventExplanationStatusLabel(String(chain.status || ''))} · {numberValue(chain.available_count, 0)}/{numberValue(chain.required_count, 0)} 项有证据
                  {missing.length ? ` · 缺少 ${missing.join('、')}` : ''}
                </p>
              );
            })()}
            <p>{report.caption || '未记录模型路由信息'}</p>
          </details>
          <div className="research-event-ai-report-feedback">
            <div className="research-event-ai-report-feedback-head">
              <div>
                <strong>报告质量反馈</strong>
                <small>只评价这份报告是否有助于复盘，不会改变评分、收益或研究事件。</small>
              </div>
              {report.feedback && <span>{report.feedback.rating === 'helpful' ? '已标记有帮助' : '已标记需修正'}</span>}
            </div>
            <textarea
              value={feedbackComment}
              maxLength={500}
              onChange={(event) => setFeedbackComment(event.target.value)}
              placeholder="可选：补充事实错误、遗漏证据或希望改进的地方"
              rows={2}
              disabled={feedbackSaving}
            />
            <div className="research-event-ai-report-feedback-actions">
              <button type="button" onClick={() => onFeedback('helpful', feedbackComment)} disabled={feedbackSaving}>
                <ThumbsUp size={13} />
                {feedbackSaving ? '提交中' : '有帮助'}
              </button>
              <button type="button" onClick={() => onFeedback('needs_revision', feedbackComment)} disabled={feedbackSaving}>
                <ThumbsDown size={13} />
                {feedbackSaving ? '提交中' : '需修正'}
              </button>
            </div>
            {feedbackError && <p className="quality-error">反馈提交失败：{feedbackError}</p>}
          </div>
        </>
      )}
    </section>
  );
}

function ResearchCurvePanel({ rows }: { rows: ResearchBasketReturn[] }) {
  const curveRows = useMemo(
    () => rows
      .filter((item) => (item.detail?.curve ?? []).length > 1)
      .sort((left, right) => left.horizon_days - right.horizon_days),
    [rows],
  );
  const [selectedHorizon, setSelectedHorizon] = useState<number | null>(null);
  useEffect(() => {
    setSelectedHorizon((current) => {
      if (!curveRows.length) return null;
      return current !== null && curveRows.some((item) => item.horizon_days === current)
        ? current
        : (curveRows.filter((item) => item.status === 'settled').slice(-1)[0] ?? curveRows[curveRows.length - 1]).horizon_days;
    });
  }, [curveRows]);
  const row = curveRows.find((item) => item.horizon_days === selectedHorizon)
    ?? curveRows.filter((item) => item.status === 'settled').slice(-1)[0]
    ?? curveRows[curveRows.length - 1]
    ?? null;
  const curve = row?.detail?.curve ?? [];
  const review = row?.detail?.review;
  const benchmark = row?.detail?.benchmark ?? null;
  const width = 720;
  const height = 260;
  const padding = { top: 18, right: 28, bottom: 32, left: 44 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const values = curve.flatMap((point) => [point.basket_return_pct, point.benchmark_return_pct, point.excess_return_pct].map(chartNumber)).filter((value): value is number => value !== null);
  const minValue = values.length ? Math.min(...values, 0) : -1;
  const maxValue = values.length ? Math.max(...values, 0) : 1;
  const span = Math.max(1, maxValue - minValue);
  const yMin = minValue - span * 0.15;
  const yMax = maxValue + span * 0.15;
  const xFor = (index: number) => padding.left + (curve.length <= 1 ? 0 : (index / (curve.length - 1)) * plotWidth);
  const yFor = (value: number) => padding.top + ((yMax - value) / (yMax - yMin)) * plotHeight;
  const makeSeries = (field: keyof ResearchReturnCurvePoint) => curve
    .map((point, index) => ({ value: chartNumber(point[field]), x: xFor(index) }))
    .filter((point): point is { value: number; x: number } => point.value !== null)
    .map((point) => ({ x: point.x, y: yFor(point.value) }));
  const basketPath = chartPath(makeSeries('basket_return_pct'));
  const benchmarkPath = chartPath(makeSeries('benchmark_return_pct'));
  const excessPath = chartPath(makeSeries('excess_return_pct'));
  const zeroY = yFor(0);
  const firstDate = curve[0]?.trade_date ?? '-';
  const lastDate = curve[curve.length - 1]?.trade_date ?? '-';
  return (
    <div id="research-curve-panel" className="research-curve-panel">
      <div className="research-curve-head">
        <div>
          <h3>收益曲线</h3>
          <p>{row ? `T+${row.horizon_days} · ${firstDate} → ${lastDate}` : '暂无可用曲线'}</p>
        </div>
        <div className="curve-head-tools">
          {curveRows.length > 1 && (
            <div className="curve-horizon-switch" role="tablist" aria-label="收益曲线周期">
              {curveRows.map((item) => (
                <button
                  type="button"
                  role="tab"
                  aria-selected={item.horizon_days === row?.horizon_days}
                  className={item.horizon_days === row?.horizon_days ? 'active' : ''}
                  key={item.horizon_days}
                  onClick={() => setSelectedHorizon(item.horizon_days)}
                >
                  T+{item.horizon_days}
                </button>
              ))}
            </div>
          )}
          <div className="curve-legend">
            <span><i className="legend-basket" />篮子</span>
            <span><i className="legend-benchmark" />{textValue(benchmark?.name, '沪深300')}</span>
            <span><i className="legend-excess" />超额</span>
          </div>
        </div>
      </div>
      {curve.length > 1 ? (
        <svg className="return-curve" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="研究复盘收益曲线">
          <line x1={padding.left} x2={width - padding.right} y1={zeroY} y2={zeroY} className="curve-zero" />
          <line x1={padding.left} x2={padding.left} y1={padding.top} y2={height - padding.bottom} className="curve-axis" />
          <line x1={padding.left} x2={width - padding.right} y1={height - padding.bottom} y2={height - padding.bottom} className="curve-axis" />
          {basketPath && <path d={basketPath} className="curve-line curve-basket" />}
          {benchmarkPath && <path d={benchmarkPath} className="curve-line curve-benchmark" />}
          {excessPath && <path d={excessPath} className="curve-line curve-excess" />}
          <text x={padding.left} y={height - 10}>{firstDate}</text>
          <text x={width - padding.right - 72} y={height - 10}>{lastDate}</text>
          <text x={8} y={zeroY - 4}>0%</text>
          <text x={8} y={padding.top + 8}>{maxValue.toFixed(1)}%</text>
          <text x={8} y={height - padding.bottom}>{minValue.toFixed(1)}%</text>
        </svg>
      ) : (
        <p className="muted">当前复盘没有足够连续行情生成收益曲线。</p>
      )}
      <div className="review-box">
        <strong>{textValue(review?.verdict, '暂无结论')}</strong>
        <span>{textValue(review?.summary, '等待更多交易日数据后生成复盘解释。')}</span>
      </div>
    </div>
  );
}


function ResearchAttributionPanel({ row, context, onPickStock }: { row: ResearchBasketReturn | null; context: StockResearchContext; onPickStock: (symbol: string, context?: StockResearchContext) => void }) {
  const stocks = (row?.detail?.attribution?.stocks ?? []) as ResearchAttributionStock[];
  const concentration = row?.detail?.attribution?.top1_abs_concentration_pct;
  return (
    <div id="research-attribution-panel" className="attribution-panel">
      <div className="attribution-head">
        <div>
          <h3>个股贡献归因</h3>
          <p>{row ? `T+${row.horizon_days} ? 贡献值 = 个股收益率 ? 篮子权重` : '暂无可用归因'}</p>
        </div>
        <span>最大单票贡献集中度 {percentValue(concentration)}</span>
      </div>
      {stocks.length ? (
        <div className="attribution-table">
          <div className="attribution-table-head">
            <span>股票</span>
            <span>权重</span>
            <span>个股收益</span>
            <span>贡献值</span>
            <span>最大回撤</span>
            <span>区间</span>
            <span>操作</span>
          </div>
          {stocks.map((stock) => (
            <div className="attribution-table-row" key={`${row?.horizon_days}-${stock.stock_code}`}>
              <strong>{textValue(stock.stock_code)} {textValue(stock.stock_name, '')}</strong>
              <span>{percentValue(Number(stock.weight) * 100, 2)}</span>
              <span className={signedClass(stock.return_pct)}>{percentValue(stock.return_pct)}</span>
              <span className={signedClass(stock.contribution_pct)}>{percentValue(stock.contribution_pct)}</span>
              <span className={signedClass(stock.max_drawdown_pct)}>{percentValue(stock.max_drawdown_pct)}</span>
              <small>{textValue(stock.entry_trade_date)} / {textValue(stock.exit_trade_date)}</small>
              <button
                type="button"
                onClick={() => stock.stock_code && onPickStock(stock.stock_code, {
                  ...context,
                  contributionPctPoints: stock.contribution_pct,
                  forwardReturnPct: stock.return_pct,
                })}
              >
                查看个股
              </button>
            </div>
          ))}
        </div>
      ) : (
        <p className="muted">当前复盘还没有可用的个股贡献归因。</p>
      )}
    </div>
  );
}


function researchEventComparisonQualityLabel(value?: string | null) {
  return ({ passed: '完整', partial: '部分可用', insufficient: '数据不足' } as Record<string, string>)[value ?? ''] ?? '未记录';
}

function researchPhaseDirectionLabel(value?: string | null) {
  return ({ rising: '评分上升', falling: '评分下降', flat: '评分持平', not_recorded: '评分未记录' } as Record<string, string>)[value ?? ''] ?? '未记录';
}

function ResearchEventComparisonSection({ data, selectedEventId, onSelect }: { data: ResearchEventComparisonData | null; selectedEventId: string; onSelect: (eventId: string) => void }) {
  if (!data) return null;
  const renderHorizon = (event: ResearchEventComparisonEvent, horizon: number) => {
    const row = event.horizons[String(horizon)];
    if (!row) return <span className="event-comparison-return muted">-</span>;
    return (
      <span className={`event-comparison-return ${signedClass(row.excess_return_pct)}`}>
        <strong>{row.status === 'settled' ? percentValue(row.excess_return_pct) : researchStatusLabel(row.status)}</strong>
        {row.status === 'settled' && <small>篮子 {percentValue(row.basket_return_pct)}</small>}
      </span>
    );
  };
  return (
    <section className="research-event-comparison-section">
      <div className="research-event-comparison-head">
        <div>
          <strong>同题材事件对比</strong>
          <small>逐条比较同一题材的研究事件，判断是否可重复、是否由单票驱动；不改变原收益口径。</small>
        </div>
        <span>{data.group_count} 个题材 · {data.event_count} 个事件</span>
      </div>
      <div className="research-event-comparison-groups">
        {data.groups.map((group: ResearchEventComparisonGroup) => {
          const primary = group.horizon_summary['5'] ?? group.horizon_summary['10'] ?? group.horizon_summary['20'];
          return (
            <details className="research-event-comparison-group" key={group.key} open={group.event_count > 1}>
              <summary>
                <strong>{group.theme_name}</strong>
                <span>{group.event_count} 次事件 · {group.repeatability.label} · {group.driver_pattern.label}</span>
              </summary>
              <div className="research-event-comparison-summary">
                <div><span>可比事件</span><strong>{group.repeatability.observed_event_count ?? 0}</strong></div>
                <div><span>T+5 覆盖</span><strong>{percentValue(primary?.coverage_pct)}</strong></div>
                <div><span>平均超额</span><strong className={signedClass(primary?.average_excess_return_pct)}>{percentValue(primary?.average_excess_return_pct)}</strong></div>
                <div><span>胜率</span><strong>{percentValue(primary?.win_rate_pct)}</strong></div>
                <div><span>可重复性</span><strong>{group.repeatability.label}</strong><small>{group.repeatability.reason}</small></div>
                <div><span>驱动形态</span><strong>{group.driver_pattern.label}</strong><small>{group.driver_pattern.reason}</small></div>
              </div>
              <div className="research-phase-analysis">
                <div className="research-phase-analysis-head">
                  <div>
                    <strong>阶段变化与评分趋势</strong>
                    <small>{group.phase_summary.reason}</small>
                  </div>
                  <span>{researchEventComparisonQualityLabel(group.phase_summary.quality_status)}</span>
                </div>
                <div className="research-phase-summary">
                  <div><span>阶段路径</span><strong>{group.phase_summary.stage_path.length ? group.phase_summary.stage_path.join(' → ') : '未记录'}</strong></div>
                  <div><span>评分变化</span><strong className={signedClass(group.phase_summary.score_delta)}>{numberValue(group.phase_summary.score_start)} → {numberValue(group.phase_summary.score_end)}</strong><small>{researchPhaseDirectionLabel(group.phase_summary.score_direction)} · {group.phase_summary.transition_count} 次阶段变化</small></div>
                  <div><span>变化后收益覆盖</span><strong>{percentValue(group.phase_summary.post_transition_outcome.coverage_pct)}</strong><small>{group.phase_summary.post_transition_outcome.settled_event_count}/{group.phase_summary.post_transition_outcome.event_count} 个阶段变化事件</small></div>
                  <div><span>变化后平均超额</span><strong className={signedClass(group.phase_summary.post_transition_outcome.average_excess_return_pct)}>{percentValue(group.phase_summary.post_transition_outcome.average_excess_return_pct)}</strong><small>胜率 {percentValue(group.phase_summary.post_transition_outcome.win_rate_pct)}</small></div>
                </div>
                <div className="research-phase-timeline">
                  <div className="research-phase-timeline-row header">
                    <span>事件日期</span><span>阶段变化</span><span>评分变化</span><span>间隔</span><span>变化后收益</span>
                  </div>
                  {group.phase_timeline.map((point) => {
                    const outcome = point.post_transition_outcome;
                    return (
                      <button
                        type="button"
                        className={selectedEventId === point.research_event_id ? 'research-phase-timeline-row active' : 'research-phase-timeline-row'}
                        key={point.research_event_id}
                        onClick={() => onSelect(point.research_event_id)}
                      >
                        <span><strong>{point.event_date}</strong><small>{textValue(point.theme_stage, '阶段未记录')}</small></span>
                        <span>{point.stage_transition_label}</span>
                        <span className={signedClass(point.score_delta)}><strong>{point.score_delta == null ? '-' : `${point.score_delta > 0 ? '+' : ''}${point.score_delta.toFixed(2)}`}</strong><small>{researchPhaseDirectionLabel(point.score_direction)}</small></span>
                        <span>{point.days_since_previous == null ? '-' : `${point.days_since_previous} 天`}</span>
                        <span className={signedClass(outcome?.excess_return_pct)}>{outcome?.status === 'settled' ? percentValue(outcome.excess_return_pct) : outcome ? researchStatusLabel(outcome.status || '') : '-'}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="research-event-comparison-table">
                <div className="research-event-comparison-row header">
                  <span>事件日期</span><span>评分 / 阶段</span><span>篮子</span><span>T+5</span><span>T+10</span><span>T+20</span><span>主要贡献</span><span>质量</span>
                </div>
                {group.events.map((event) => {
                  const top = event.preferred_outcome?.top_contributor;
                  return (
                    <button
                      type="button"
                      className={selectedEventId === event.research_event_id ? 'research-event-comparison-row active' : 'research-event-comparison-row'}
                      key={event.research_event_id}
                      onClick={() => onSelect(event.research_event_id)}
                    >
                      <span><strong>{event.event_date}</strong><small>{event.event_type || '-'}</small></span>
                      <span><strong>{numberValue(event.theme_score)}</strong><small>{textValue(event.theme_stage, '阶段未记录')}</small></span>
                      <span>{event.basket_size} 只</span>
                      {data.horizons.map((horizon) => <React.Fragment key={horizon}>{renderHorizon(event, horizon)}</React.Fragment>)}
                      <span><strong>{textValue(top?.stock_code, '-')}</strong><small>{textValue(top?.stock_name, '')}</small></span>
                      <span>{researchEventComparisonQualityLabel(event.input_quality_status)}</span>
                    </button>
                  );
                })}
              </div>
            </details>
          );
        })}
        {!data.groups.length && <p className="muted">当前筛选条件下没有可对比的研究事件。</p>}
      </div>
      <small className="comparison-note">可重复性至少需要两个有可比收益的事件；阶段、评分和贡献只读取事件当时已保存的数据。</small>
    </section>
  );
}

function ResearchDomainComparisonSection({ data, domains }: { data: ResearchDomainComparisonData | null; domains: DomainListItem[] }) {
  const status = data?.conclusion?.quality_status ?? 'insufficient';
  const domainNames = useMemo(() => new Map(domains.map((domain) => [domain.domain_id, domain.name])), [domains]);
  return (
    <section className={`research-domain-comparison ${status}`}>
      <div className="research-domain-comparison-head">
        <div>
          <strong>领域横向比较 · T+{data?.horizon_days ?? 5}</strong>
          <small>跨全部已保存领域汇总研究事件；只使用已结算篮子收益，不把样本不足的领域纳入结论。</small>
        </div>
        <span>{data?.domain_count ?? 0} 个领域 · 可比较 {data?.comparable_domain_count ?? 0} 个</span>
      </div>
      {data?.conclusion && (
        <div className={`research-domain-conclusion ${status}`}>
          <span>{data.conclusion.label}</span>
          <p>{data.conclusion.reason}</p>
        </div>
      )}
      <div className="research-domain-comparison-table">
        <div className="research-domain-comparison-row header">
          <span>领域</span><span>事件 / 题材</span><span>结算覆盖</span><span>平均收益</span><span>平均超额</span><span>基准胜率</span><span>代表题材</span><span>质量</span>
        </div>
        {data?.rows.map((row) => {
          const metrics = row.metrics;
          const bestTheme = row.best_theme;
          return (
            <div className="research-domain-comparison-row" key={row.domain_id}>
              <strong title={row.domain_id}>{domainNames.get(row.domain_id) || row.domain_name}</strong>
              <span>{metrics.settled_event_count ?? 0}/{metrics.event_count ?? 0} · {row.theme_count} 个</span>
              <span>{percentValue(metrics.settlement_coverage_pct)}</span>
              <span className={signedClass(metrics.average_basket_return_pct)}>{percentValue(metrics.average_basket_return_pct)}</span>
              <span className={signedClass(metrics.average_excess_return_pct)}>{percentValue(metrics.average_excess_return_pct)}</span>
              <span>{percentValue(metrics.benchmark_win_rate_pct)}</span>
              <span title={bestTheme?.theme_id || undefined}>{bestTheme ? `${bestTheme.theme_name} · ${percentValue(bestTheme.average_excess_return_pct)}` : '-'}</span>
              <small>{metrics.status === 'passed' ? '完整' : metrics.status === 'partial' ? '部分' : '数据不足'}</small>
            </div>
          );
        })}
        {!data && <p className="muted">正在读取领域横向比较…</p>}
        {data && !data.rows.length && <p className="muted">当前筛选条件下没有跨领域研究结算样本。</p>}
      </div>
      <small className="comparison-note">“可比较”要求单个领域至少有 2 条已结算事件；领域排名只作复盘统计，不代表交易建议。</small>
    </section>
  );
}

function ResearchRecognitionComparisonSection({ data }: { data: ResearchRecognitionComparisonData | null }) {
  if (!data) return null;
  const modes = ['first_signal', 'lagged', 'unclassified'];
  const modeRows = modes
    .map((mode) => data.modes.find((item) => item.mode === mode))
    .filter((item): item is ResearchRecognitionComparisonData['modes'][number] => Boolean(item));
  return (
    <section className="research-recognition-comparison">
      <div className="research-recognition-comparison-head">
        <div>
          <strong>首发识别 vs 滞后识别</strong>
          <small>只比较历史回填事件；收益读取已保存结算事实，不重新计算评分或行情。</small>
        </div>
        <span>{data.historical_backfill_event_count} 条已标记样本 · 未标记 {data.unclassified_event_count} 条</span>
      </div>
      <div className="research-recognition-comparison-gate">
        <strong>比较口径</strong>
        <span>每个识别模式至少 {data.minimum_settled_events_per_mode} 条已结算事件，才升级为强比较。</span>
        <span>当前只展示可观察差异，不代表统计结论。</span>
      </div>
      <div className="research-recognition-comparison-table">
        <div className="research-recognition-comparison-row header">
          <span>识别模式</span><span>事件数</span><span>平均滞后</span><span>T+5</span><span>T+10</span><span>T+20</span>
        </div>
        {modeRows.map((mode) => (
          <div className="research-recognition-comparison-row" key={mode.mode}>
            <strong>{mode.label}</strong>
            <span>{mode.event_count}</span>
            <span>{mode.average_lag_days == null ? '-' : `${numberValue(mode.average_lag_days, 1)} 天`}</span>
            {[5, 10, 20].map((horizon) => {
              const metrics = mode.horizons[String(horizon)];
              return (
                <span key={horizon} className={signedClass(metrics?.average_excess_return_pct)}>
                  <strong>{metrics?.settled_event_count ?? 0}/{metrics?.event_count ?? 0}</strong>
                  <small>{metrics?.average_excess_return_pct == null ? researchStatusLabel(metrics?.status || '') : `超额 ${percentValue(metrics.average_excess_return_pct)}`}</small>
                </span>
              );
            })}
          </div>
        ))}
      </div>
      <div className="research-recognition-comparison-conclusions">
        {[5, 10, 20].map((horizon) => {
          const conclusion = data.conclusions[String(horizon)];
          return (
            <div key={horizon} className={`research-recognition-comparison-conclusion ${conclusion?.quality_status || 'insufficient'}`}>
              <strong>T+{horizon} · {conclusion?.label || '样本不足'}</strong>
              <span>{conclusion?.reason || '暂无可比较的首发与滞后结算样本。'}</span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function ResearchSimilarCasesPanel({ data, loading, error, onSelect }: {
  data: ResearchSimilarCasesData | null;
  loading: boolean;
  error: string | null;
  onSelect: (researchEventId: string) => void;
}) {
  if (loading) return <section className="research-similar-cases"><p className="muted">正在查找结构化历史相似案例…</p></section>;
  if (error) return <section className="research-similar-cases"><p className="quality-error">历史相似案例读取失败：{error}</p></section>;
  if (!data) return null;
  return (
    <section className="research-similar-cases">
      <div className="research-similar-cases-head">
        <div>
          <strong>历史相似案例</strong>
          <small>按领域、题材、产业链节点、事件类型和篮子重合度匹配；不调用当前行情，也不构成交易建议。</small>
        </div>
        <span>{data.cases.length} 条 · 门槛 {numberValue(data.minimum_similarity_score, 0)} 分</span>
      </div>
      {data.cases.length ? (
        <div className="research-similar-cases-list">
          {data.cases.map((item) => (
            <button
              type="button"
              className="research-similar-case"
              key={item.research_event_id}
              onClick={() => onSelect(item.research_event_id)}
            >
              <span className="research-similar-case-title">
                <strong>{textValue(item.theme_name, item.theme_id)}</strong>
                <em>{numberValue(item.similarity_score, 0)} 分</em>
              </span>
              <span className="research-similar-case-meta">
                {item.domain_id} · {item.event_date} · {item.recognition_mode === 'first_signal' ? '首发识别' : item.recognition_mode === 'lagged' ? '滞后识别' : '未标记'}
              </span>
              <span className="research-similar-case-reasons">
                {item.match_reasons.map((reason) => (
                  <small key={reason.code}>{reason.label} +{numberValue(reason.points, 0)}</small>
                ))}
              </span>
              <span className="research-similar-case-horizons">
                {[5, 10, 20].map((horizon) => {
                  const cell = item.horizon_summary[String(horizon)];
                  return (
                    <small key={horizon} className={signedClass(cell?.excess_return_pct)}>
                      T+{horizon} {cell?.status === 'settled' ? percentValue(cell.excess_return_pct) : researchStatusLabel(cell?.status || 'missing')}
                    </small>
                  );
                })}
              </span>
            </button>
          ))}
        </div>
      ) : (
        <p className="muted">当前没有达到结构化相似度门槛的历史事件。</p>
      )}
      <details className="research-similar-cases-policy">
        <summary>查看相似度规则</summary>
        <p>同领域 30 分；同题材 35 分；同产业链节点 20 分；同事件类型 5 分；同识别模式 5 分；篮子重合度按 Jaccard 比例计 0–10 分。只展示总分不低于门槛的案例。</p>
      </details>
    </section>
  );
}

function ResearchObservationPointsPanel({ data, loading, error }: {
  data: ResearchObservationPointsData | null;
  loading: boolean;
  error: string | null;
}) {
  if (loading) return <section className="research-observation-points"><p className="muted">正在整理相似案例观察点…</p></section>;
  if (error) return <section className="research-observation-points"><p className="quality-error">观察点读取失败：{error}</p></section>;
  if (!data) return null;
  const statusLabels: Record<string, string> = {
    positive: '偏强',
    negative: '偏弱',
    neutral: '无明确方向',
    insufficient: '样本不足',
  };
  return (
    <section className="research-observation-points">
      <div className="research-observation-points-head">
        <div>
          <strong>规则化观察点</strong>
          <small>由历史相似案例的已结算结果派生，只作为后续核验提示。</small>
        </div>
        <span>{data.available_horizon_count}/3 个周期达到样本门槛</span>
      </div>
      <div className="research-observation-point-grid">
        {data.points.map((point) => (
          <article className={`research-observation-point ${point.status}`} key={point.point_id}>
            <div className="research-observation-point-title">
              <strong>T+{point.horizon_days} · {point.label}</strong>
              <span>{statusLabels[point.status] || point.status}</span>
            </div>
            <div className="research-observation-point-metrics">
              <span>样本 <b>{point.observed.settled_case_count}</b></span>
              <span>平均超额 <b>{percentValue(point.observed.average_excess_return_pct)}</b></span>
              <span>胜率 <b>{percentValue(point.observed.win_rate_pct, 1)}</b></span>
            </div>
            <p>{point.reason}</p>
            <small>来源事件 {point.observed.source_event_ids.length ? point.observed.source_event_ids.join('、') : '暂无'}</small>
          </article>
        ))}
      </div>
      <small className="research-observation-points-note">{data.policy.disclaimer || '观察点只用于研究排序和后续核验，不是买卖指令。'}</small>
    </section>
  );
}

function stabilityStatusLabel(status?: string) {
  return ({ strong: '达到参考门槛', observation: '初步观察', insufficient: '样本不足' } as Record<string, string>)[status ?? ''] ?? '待计算';
}

function uncertaintyStatusLabel(status?: string) {
  return ({ reference: '参考样本', observation: '初步观察', insufficient: '样本不足' } as Record<string, string>)[status ?? ''] ?? '待计算';
}

function statisticalInferenceLabel(status?: string) {
  return ({
    significant_positive: '观察到正向统计差异',
    significant_negative: '观察到负向统计差异',
    not_significant: '校正后证据不足',
    insufficient: '样本不足，未检验',
    exploratory: '探索性检验',
    reference: '参考性检验',
  } as Record<string, string>)[status ?? ''] ?? '未执行';
}

function statisticalOriginLabel(origin?: string) {
  return ({
    historical_reconstructed: '历史重构样本',
    live_observed: '实际观察样本',
    mixed: '历史重构与实际观察混合',
    unknown: '来源未标记',
  } as Record<string, string>)[origin ?? ''] ?? '来源未标记';
}

function statisticalPValue(value?: number | null) {
  if (value === null || value === undefined) return '-';
  if (value < 0.0001) return '<0.0001';
  return numberValue(value, 4);
}

function decisionChainSummaryLabel(chain?: ResearchDecisionChain | null) {
  if (!chain) return '未读取';
  return `${eventExplanationStatusLabel(chain.status)} ${chain.available_count ?? 0}/${chain.required_count ?? 4}`;
}

function ResearchDecisionChainCoveragePanel({ coverage }: { coverage?: ResearchDecisionChainCoverage | null }) {
  if (!coverage) return null;
  return (
    <section className={`research-stability-decision-coverage ${coverage.status}`}>
      <div className="research-stability-decision-coverage-head">
        <div>
          <strong>决策证据覆盖</strong>
          <small>只判断当前事件样本的产业逻辑、市场验证、题材阶段和动作信号是否有保存证据。</small>
        </div>
        <span>{eventExplanationStatusLabel(coverage.status)} · 完整 {coverage.complete_event_count}/{coverage.event_count}</span>
      </div>
      <div className="research-stability-decision-coverage-grid">
        <div>
          <span>四项齐全</span>
          <strong>{coverage.complete_event_count}/{coverage.event_count}</strong>
          <small>{percentValue(coverage.complete_coverage_pct)} 覆盖</small>
        </div>
        {coverage.nodes.map((node) => (
          <div key={node.key}>
            <span>{node.label}</span>
            <strong>{node.available_event_count}/{node.event_count}</strong>
            <small>{percentValue(node.coverage_pct)} 覆盖</small>
          </div>
        ))}
      </div>
      <small className="research-stability-decision-coverage-note">{coverage.quality_policy || '该指标只用于判断证据完整度，不改变收益统计或稳定性门槛。'}</small>
    </section>
  );
}

function ResearchConclusionReadinessPanel({ readiness }: { readiness?: ResearchConclusionReadiness | null }) {
  if (!readiness) return null;
  const statusLabels: Record<string, string> = {
    ready: '可形成完整结论',
    partial: '部分可用',
    insufficient: '暂不可用',
  };
  return (
    <section className={`research-conclusion-readiness ${readiness.status}`}>
      <div className="research-conclusion-readiness-head">
        <div>
          <strong>结论可用性</strong>
          <small>同时检查事件日决策证据和 T+5/T+10/T+20 的可比收益，不把单一已结算周期当作完整结论。</small>
        </div>
        <span>{statusLabels[readiness.status] || '未判定'} · {readiness.ready_event_count}/{readiness.event_count}</span>
      </div>
      <div className="research-conclusion-readiness-grid">
        <div>
          <span>完整结论</span>
          <strong>{readiness.ready_event_count}/{readiness.event_count}</strong>
          <small>{percentValue(readiness.ready_coverage_pct)} 覆盖</small>
        </div>
        <div>
          <span>决策证据</span>
          <strong>{readiness.decision_chain_complete_event_count}/{readiness.event_count}</strong>
          <small>四项齐全</small>
        </div>
        <div>
          <span>三周期结算</span>
          <strong>{readiness.full_horizon_settled_event_count}/{readiness.event_count}</strong>
          <small>T+5/T+10/T+20</small>
        </div>
        {readiness.horizons.map((horizon) => (
          <div key={horizon.horizon_days}>
            <span>T+{horizon.horizon_days} 可用</span>
            <strong>{horizon.ready_event_count}/{horizon.event_count}</strong>
            <small>{percentValue(horizon.ready_coverage_pct)} 覆盖</small>
          </div>
        ))}
      </div>
      <small className="research-conclusion-readiness-note">{readiness.reason} {readiness.quality_policy || ''}</small>
    </section>
  );
}

function ResearchStabilityPanel({ data, filters, chainNodes, onChangeFilters, onSelect }: { data: ResearchStabilitySummary | null; filters: ResearchFilterState; chainNodes: ChainOpportunity[]; onChangeFilters: (patch: Partial<ResearchFilterState>) => void; onSelect: (eventId: string) => void }) {
  const summary = data?.horizon_summary ?? {};
  const status = data?.status ?? 'insufficient';
  const groups = data?.groups ?? [];
  const highlightButton = (highlight?: { research_event_id?: string | null; event_date?: string | null } | null) => {
    if (!highlight?.research_event_id) return null;
    return (
      <button type="button" className="research-stability-event-link" onClick={() => onSelect(String(highlight.research_event_id))}>
        {highlight.event_date || '查看事件'} <ChevronRight size={13} />
      </button>
    );
  };
  return (
    <section className={`research-stability-section ${status}`}>
      <div className="research-stability-head">
        <div>
          <strong>多事件稳定性汇总</strong>
          <small>将同一筛选范围内的研究事件放在一起观察，平均值、分位数、波动和基准胜率均只使用已结算结果。</small>
          <small>正式统计只包含用户实际确认的研究事件；开发阶段历史重构样本仅用于验收和回看{data?.sample_policy?.excluded_event_count ? `，本次已排除 ${data.sample_policy.excluded_event_count} 条` : ''}。</small>
        </div>
        <span className={`research-stability-status ${status}`}>{stabilityStatusLabel(data?.status)}</span>
      </div>
      <div className="research-stability-filters">
        <span className="research-stability-filter-context">
          当前范围：{filters.domainId || '全部领域'} · {filters.themeId || '全部题材'} · {filters.actionLabel || '全部动作'}
        </span>
        <label>
          <span>产业链节点</span>
          <select value={filters.chainNodeId} onChange={(event) => onChangeFilters({ chainNodeId: event.target.value })}>
            <option value="">全部节点</option>
            {chainNodes.map((node) => <option key={node.node_id} value={node.node_id}>{node.node_name}</option>)}
          </select>
        </label>
        <label>
          <span>识别模式</span>
          <select value={filters.recognitionMode} onChange={(event) => onChangeFilters({ recognitionMode: event.target.value })}>
            <option value="">全部模式</option>
            <option value="first_signal">首发识别</option>
            <option value="lagged">滞后识别</option>
            <option value="unclassified">未标记</option>
          </select>
        </label>
        <label>
          <span>决策证据</span>
          <select value={filters.decisionChainStatus} onChange={(event) => onChangeFilters({ decisionChainStatus: event.target.value })}>
            <option value="">全部证据</option>
            <option value="complete">完整 4/4</option>
            <option value="partial">部分可用</option>
            <option value="insufficient">不足</option>
          </select>
        </label>
        <label>
          <span>起始日期</span>
          <input type="date" value={filters.startDate} onChange={(event) => onChangeFilters({ startDate: event.target.value })} />
        </label>
        <label>
          <span>结束日期</span>
          <input type="date" value={filters.endDate} onChange={(event) => onChangeFilters({ endDate: event.target.value })} />
        </label>
        <label>
          <span>统计截止日</span>
          <input type="date" value={filters.asOfDate} onChange={(event) => onChangeFilters({ asOfDate: event.target.value })} />
        </label>
        {(filters.chainNodeId || filters.recognitionMode || filters.decisionChainStatus || filters.startDate || filters.endDate || filters.asOfDate) && (
          <button type="button" className="quiet-button" onClick={() => onChangeFilters({ chainNodeId: '', recognitionMode: '', decisionChainStatus: '', startDate: '', endDate: '', asOfDate: '' })}>清空范围</button>
        )}
      </div>
      {data ? (
        <>
          <div className="research-stability-summary">
            <div><span>事件样本</span><strong>{data.event_count}</strong></div>
            <div><span>三周期完整</span><strong>{data.complete_event_count}</strong></div>
            <div><span>题材分组</span><strong>{data.group_count}</strong></div>
            <div><span>判断边界</span><strong>{data.reason}</strong></div>
          </div>
          <ResearchDecisionChainCoveragePanel coverage={data.decision_chain_coverage} />
          <ResearchConclusionReadinessPanel readiness={data.conclusion_readiness} />
          <div className="research-stability-horizons">
            {data.horizons.map((horizon) => {
              const item = summary[String(horizon)];
              const inference = data.statistical_inference?.horizons[String(horizon)];
              return (
                <article className={`research-stability-horizon ${item?.status ?? 'insufficient'}`} key={horizon}>
                  <div className="research-stability-horizon-head">
                    <strong>T+{horizon}</strong>
                    <span>{stabilityStatusLabel(item?.status)}</span>
                  </div>
                  <div className="research-stability-metrics">
                    <span>已结算 <b>{item?.settled_event_count ?? 0}/{item?.event_count ?? 0}</b></span>
                    <span>平均收益 <b className={signedClass(item?.average_basket_return_pct)}>{percentValue(item?.average_basket_return_pct)}</b></span>
                    <span>中位收益 <b className={signedClass(item?.median_basket_return_pct)}>{percentValue(item?.median_basket_return_pct)}</b></span>
                    <span>平均超额 <b className={signedClass(item?.average_excess_return_pct)}>{percentValue(item?.average_excess_return_pct)}</b></span>
                    <span>基准胜率 <b>{percentValue(item?.benchmark_win_rate_pct)}</b></span>
                    <span>收益波动 <b>{percentValue(item?.return_stddev_pct)}</b></span>
                    <span>平均回撤 <b className={signedClass(item?.average_max_drawdown_pct)}>{percentValue(item?.average_max_drawdown_pct)}</b></span>
                    <span title="已结算事件中，成本场景仍保持原始超额方向的比例">成本后保持 <b>{item?.conclusion_robustness?.robust_rate_pct == null ? '-' : `${numberValue(item.conclusion_robustness.robust_rate_pct, 1)}%`}</b></span>
                  </div>
                  <div className="research-stability-range">
                    <span>超额范围 {percentValue(item?.min_excess_return_pct)} → {percentValue(item?.max_excess_return_pct)}</span>
                    <span>{item?.label ?? '样本不足'}</span>
                  </div>
                  <div className={`research-stability-uncertainty ${item?.uncertainty_summary?.status ?? 'insufficient'}`}>
                    <div className="research-stability-uncertainty-head">
                      <span>收益不确定性观察</span>
                      <b>{uncertaintyStatusLabel(item?.uncertainty_summary?.status)}</b>
                    </div>
                    <div className="research-stability-uncertainty-metrics">
                      <span>可比样本 <b>{item?.uncertainty_summary?.sample_count ?? 0}</b></span>
                      <span>均值 <b className={signedClass(item?.uncertainty_summary?.mean_excess_return_pct)}>{percentValue(item?.uncertainty_summary?.mean_excess_return_pct)}</b></span>
                      <span>95%近似区间 <b>{item?.uncertainty_summary?.interval_lower_pct == null || item?.uncertainty_summary?.interval_upper_pct == null ? '-' : `${percentValue(item.uncertainty_summary.interval_lower_pct)} → ${percentValue(item.uncertainty_summary.interval_upper_pct)}`}</b></span>
                      <span>区间跨零 <b>{item?.uncertainty_summary?.interval_crosses_zero == null ? '-' : item.uncertainty_summary.interval_crosses_zero ? '是' : '否'}</b></span>
                    </div>
                    <small>{item?.uncertainty_summary?.reason || '暂无可比较的已结算超额收益。'}</small>
                  </div>
                  <details className={`research-stability-inference ${inference?.status ?? 'insufficient'}`}>
                    <summary>
                      <span>统计检验（探索性）</span>
                      <b>{statisticalInferenceLabel(inference?.significance_status)}</b>
                    </summary>
                    <div className="research-stability-inference-metrics">
                      <span>检验样本 <b>{inference?.sample_count ?? 0}</b></span>
                      <span>均值 <b className={signedClass(inference?.mean_excess_return_pct)}>{percentValue(inference?.mean_excess_return_pct)}</b></span>
                      <span>t 值 <b>{numberValue(inference?.t_statistic, 4)}</b></span>
                      <span>Holm p 值 <b>{statisticalPValue(inference?.p_value_holm)}</b></span>
                      <span>95% 区间 <b>{inference?.confidence_interval_lower_pct == null || inference?.confidence_interval_upper_pct == null ? '-' : `${percentValue(inference.confidence_interval_lower_pct)} → ${percentValue(inference.confidence_interval_upper_pct)}`}</b></span>
                      <span>样本来源 <b>{statisticalOriginLabel(inference?.sample_origin)}</b></span>
                    </div>
                    <small>{inference?.reason || '当前没有达到统计检验的最低样本门槛。'}</small>
                    <small>截止 {data.statistical_inference?.as_of_date || filters.asOfDate || '今天'} · 双侧单样本 t 检验 · Holm 校正 · 结果不改变评分或动作信号</small>
                  </details>
                  <div className="research-stability-highlights">
                    <span>最佳 {highlightButton(item?.best_event) || '暂无'}</span>
                    <span>最差 {highlightButton(item?.worst_event) || '暂无'}</span>
                  </div>
                  <div className="research-stability-distribution">
                    <div className="research-stability-distribution-head"><span>超额收益分布</span><small>按已结算事件</small></div>
                    {(item?.excess_return_distribution ?? []).map((bucket) => (
                      <div className="research-stability-distribution-row" key={bucket.label}>
                        <span>{bucket.label}</span>
                        <div className="research-stability-distribution-track"><i style={{ width: `${bucket.share_pct}%` }} /></div>
                        <b>{bucket.count}</b>
                      </div>
                    ))}
                  </div>
                </article>
              );
            })}
          </div>
          <ResearchStabilityCostSensitivityPanel data={data} horizons={data.horizons} />
          <div className="research-stability-groups">
            <div className="research-stability-groups-head">
              <strong>题材分组</strong>
              <small>每组单独计算门槛，避免总体样本掩盖某个题材的数据不足。</small>
            </div>
            <div className="research-stability-group-table">
              <div className="research-stability-group-row header">
                <span>题材</span><span>事件</span><span>T+5 超额</span><span>T+10 超额</span><span>T+20 超额</span><span>状态</span>
              </div>
              {groups.map((group) => (
                <div className="research-stability-group-row" key={group.key}>
                  <strong title={`${group.domain_id} / ${group.theme_id}`}>{group.theme_name}</strong>
                  <span>{group.event_count}</span>
                  {[5, 10, 20].map((horizon) => {
                    const item = group.horizons[String(horizon)];
                    return <span key={horizon} className={signedClass(item?.average_excess_return_pct)}>{percentValue(item?.average_excess_return_pct)}</span>;
                  })}
                  <small>{stabilityStatusLabel(group.status)}</small>
                </div>
              ))}
              {!groups.length && <p className="muted">当前筛选条件下暂无研究事件。</p>}
            </div>
          </div>
          <div className="research-stability-events">
            <div className="research-stability-groups-head">
              <strong>事件明细</strong>
              <small>点击事件可回到已有研究详情；收益列显示基准超额，未结算周期保留状态。</small>
            </div>
            <div className="research-stability-event-table">
              <div className="research-stability-event-row header"><span>事件日期 / 题材</span><span>识别模式</span><span>决策链</span><span>T+5</span><span>T+10</span><span>T+20</span><span>状态</span></div>
              {groups.flatMap((group) => group.events ?? []).slice(0, 40).map((event) => (
                <button type="button" className="research-stability-event-row" key={event.research_event_id} onClick={() => onSelect(event.research_event_id)}>
                  <span><strong>{event.event_date}</strong> · {event.theme_name || event.theme_id}</span>
                  <span>{event.recognition_mode === 'first_signal' ? '首发识别' : event.recognition_mode === 'lagged' ? '滞后识别' : '未标记'}</span>
                  <span
                    className={`research-stability-decision-chain ${event.decision_chain?.status ?? 'missing'}`}
                    title={event.decision_chain?.missing_nodes?.length ? `缺少：${event.decision_chain.missing_nodes.join('、')}` : '产业逻辑、市场验证、题材阶段、动作信号均有事件日证据'}
                  >
                    {decisionChainSummaryLabel(event.decision_chain)}
                  </span>
                  {[5, 10, 20].map((horizon) => {
                    const outcome = event.horizons[String(horizon)];
                    const value = outcome?.status === 'settled' ? percentValue(outcome.excess_return_pct) : outcome?.status === 'ongoing' ? '进行中' : outcome?.status === 'insufficient_data' ? '数据不足' : '未生成';
                    return <span key={horizon} className={outcome?.status === 'settled' ? signedClass(outcome.excess_return_pct) : ''}>{value}</span>;
                  })}
                  <small>{event.input_quality_status === 'passed' ? '输入完整' : event.input_quality_status === 'partial' ? '输入部分' : '输入不足'}</small>
                </button>
              ))}
              {!groups.some((group) => group.events?.length) && <p className="muted">当前筛选条件下暂无事件明细。</p>}
            </div>
          </div>
          <small className="comparison-note">门槛：每个周期至少 2 条已结算事件才进入初步观察，至少 5 条才达到参考门槛；这里不生成买卖建议，也不改变原有评分和收益结算。</small>
        </>
      ) : <p className="muted">正在读取多事件稳定性汇总…</p>}
    </section>
  );
}

function ResearchComparisonPanel({ events, domains, comparison, domainComparison, recognitionComparison, matrix, eventComparison, stability, filters, chainNodes, onChangeFilters, selectedEventId, onSelect }: { events: ResearchEventSummary[]; domains: DomainListItem[]; comparison: ResearchComparisonData | null; domainComparison: ResearchDomainComparisonData | null; recognitionComparison: ResearchRecognitionComparisonData | null; matrix: ResearchComparisonMatrixData | null; eventComparison: ResearchEventComparisonData | null; stability: ResearchStabilitySummary | null; filters: ResearchFilterState; chainNodes: ChainOpportunity[]; onChangeFilters: (patch: Partial<ResearchFilterState>) => void; selectedEventId: string; onSelect: (eventId: string) => void }) {
  const rows = comparison?.rows ?? [];
  return (
    <div className="comparison-panel">
      <div className="comparison-head">
        <div>
          <h3>题材横向比较 · T+{comparison?.horizon_days ?? 5}</h3>
          <p>并排查看研究篮子与同题材动作信号；主统计只使用已结算样本，动作筛选只作用于信号侧。</p>
        </div>
        <span className="comparison-sample-meta">
          研究事件 {comparison?.event_count ?? 0} · 信号复盘 {comparison?.signal_review_count ?? 0}
        </span>
      </div>
      {comparison?.overall && (
        <div className="comparison-summary-metrics">
          <div><span>研究结算覆盖</span><strong>{percentValue(comparison.overall.research?.settlement_coverage_pct)}</strong></div>
          <div><span>研究平均收益</span><strong className={signedClass(comparison.overall.research?.average_basket_return_pct)}>{percentValue(comparison.overall.research?.average_basket_return_pct)}</strong></div>
          <div><span>研究平均超额</span><strong className={signedClass(comparison.overall.research?.average_excess_return_pct)}>{percentValue(comparison.overall.research?.average_excess_return_pct)}</strong></div>
          <div><span>信号结算覆盖</span><strong>{percentValue(comparison.overall.signal?.coverage_pct)}</strong></div>
          <div><span>信号平均收益</span><strong className={signedClass(comparison.overall.signal?.average_forward_return_pct)}>{percentValue(comparison.overall.signal?.average_forward_return_pct)}</strong></div>
          <div><span>信号平均超额</span><strong className={signedClass(comparison.overall.signal?.average_excess_return_pct)}>{percentValue(comparison.overall.signal?.average_excess_return_pct)}</strong></div>
        </div>
      )}
      <ResearchStabilityPanel data={stability} filters={filters} chainNodes={chainNodes} onChangeFilters={onChangeFilters} onSelect={onSelect} />
      <div className="comparison-table">
        <div className="comparison-table-head">
          <span>题材</span>
          <span>研究事件</span>
          <span>研究收益</span>
          <span>研究超额</span>
          <span>信号复盘</span>
          <span>信号收益</span>
          <span>状态</span>
        </div>
        {rows.map((row) => {
          const research = row.research;
          const signal = row.signal;
          const event = events.find((item) => research?.event_ids?.includes(item.research_event_id));
          return (
            <button
              className={event && selectedEventId === event.research_event_id ? 'comparison-row active' : 'comparison-row'}
              type="button"
              key={row.key}
              onClick={() => event && onSelect(event.research_event_id)}
              disabled={!event}
            >
              <strong title={`${row.domain_id} / ${row.theme_id}`}>{row.theme_name}</strong>
              <span>{research ? `${research.settled_event_count ?? 0}/${research.event_count ?? 0}` : '-'}</span>
              <span className={signedClass(research?.average_basket_return_pct)}>{percentValue(research?.average_basket_return_pct)}</span>
              <span className={signedClass(research?.average_excess_return_pct)}>{percentValue(research?.average_excess_return_pct)}</span>
              <span>{signal ? `${signal.settled_count ?? 0}/${signal.review_count ?? 0}` : '-'}</span>
              <span className={signedClass(signal?.average_forward_return_pct)}>{percentValue(signal?.average_forward_return_pct)}</span>
              <small>{row.status === 'passed' ? '完整' : row.status === 'partial' ? '部分' : '数据不足'}</small>
            </button>
          );
        })}
        {!comparison && <p className="muted">正在读取横向比较…</p>}
        {comparison && !rows.length && <p className="muted">当前筛选条件下暂无可比较数据。</p>}
      </div>
      {matrix && (
        <section className="comparison-matrix-section">
          <div className="comparison-matrix-head">
            <div>
              <strong>多周期稳定性</strong>
              <small>同一题材同时比较 T+5、T+10、T+20；缺少周期时只标记部分，不自动判定为稳定趋势。</small>
            </div>
            <span>{matrix.rows.length} 个题材</span>
          </div>
          <div className="comparison-matrix-table">
            <div className="comparison-matrix-row header">
              <span>题材</span>
              <span>T+5</span>
              <span>T+10</span>
              <span>T+20</span>
              <span>综合判断</span>
            </div>
            {matrix.rows.map((row) => {
              const event = events.find((item) => Object.values(row.horizons).some((cell) => cell?.research?.event_ids?.includes(item.research_event_id)));
              const horizonCell = (horizon: number) => {
                const cell = row.horizons[String(horizon)];
                const researchExcess = cell?.research?.average_excess_return_pct;
                const signalExcess = cell?.signal?.average_excess_return_pct;
                const primaryExcess = researchExcess ?? signalExcess;
                const sourceLabel = researchExcess != null && signalExcess != null
                  ? `研究 ${percentValue(researchExcess)} · 信号 ${percentValue(signalExcess)}`
                  : researchExcess != null
                    ? `研究 ${percentValue(researchExcess)}`
                    : signalExcess != null
                      ? `信号 ${percentValue(signalExcess)}`
                      : '暂无已结算超额收益';
                return (
                  <span className={signedClass(primaryExcess)} title={sourceLabel}>
                    <strong>{percentValue(primaryExcess)}</strong>
                    <small>{cell ? sourceLabel : '该周期暂无记录'}</small>
                  </span>
                );
              };
              const active = event && selectedEventId === event.research_event_id;
              return (
                <button
                  className={active ? 'comparison-matrix-row active' : 'comparison-matrix-row'}
                  type="button"
                  key={row.key}
                  onClick={() => event && onSelect(event.research_event_id)}
                  disabled={!event}
                >
                  <strong title={`${row.domain_id ?? '-'} / ${row.theme_id ?? '-'}`}>{row.theme_name || row.theme_id || '-'}</strong>
                  {matrix.horizons.map((horizon) => <React.Fragment key={horizon}>{horizonCell(horizon)}</React.Fragment>)}
                  <span title={row.combined_pattern.reason}>
                    <strong>{row.combined_pattern.label}</strong>
                    <small>{row.combined_pattern.quality_status === 'passed' ? '完整周期' : row.combined_pattern.quality_status === 'partial' ? '部分周期' : '数据不足'}</small>
                  </span>
                </button>
              );
            })}
            {!matrix.rows.length && <p className="muted">当前筛选条件下暂无多周期数据。</p>}
          </div>
          <small className="comparison-note">周期形态只用于研究排序与复盘解释，不代表交易建议；收益优先展示研究篮子，信号口径作为辅助对照。</small>
        </section>
      )}
      <ResearchDomainComparisonSection data={domainComparison} domains={domains} />
      <ResearchRecognitionComparisonSection data={recognitionComparison} />
      <ResearchEventComparisonSection data={eventComparison} selectedEventId={selectedEventId} onSelect={onSelect} />
      <small className="comparison-note">进行中和数据不足样本保留在分母与状态中，不进入平均收益、超额收益和胜率。</small>
    </div>
  );
}

function sampleReadinessStatusLabel(status?: string) {
  return ({ ready: '可以评估', partial: '部分积累', blocked: '尚无样本' } as Record<string, string>)[status ?? ''] ?? '待观察';
}

function sampleRuleStatusLabel(status?: string) {
  return ({ hit: '已满足', partial: '部分满足', blocked: '未满足' } as Record<string, string>)[status ?? ''] ?? '待检查';
}

const RESEARCH_SETTLEMENT_HORIZONS = [5, 10, 20] as const;

function researchConclusionReadinessLabel(status?: string) {
  return ({
    ready: '完整结论可用',
    partial: '部分可用',
    insufficient: '暂不可用',
  } as Record<string, string>)[status ?? ''] ?? '未生成';
}

function researchEvidenceCoverageLabel(readiness?: ResearchEventConclusionReadiness | null) {
  if (!readiness) return '未读取';
  return `${readiness.decision_evidence_available_count}/${readiness.decision_evidence_required_count} 项证据`;
}

function ResearchSampleLedger({ events, domains, onSelectEvent }: {
  events: ResearchEventSummary[];
  domains: DomainListItem[];
  onSelectEvent: (eventId: string) => void;
}) {
  const eligibleEvents = events
    .filter((event) => ['theme_push', 'historical_signal_confirmed'].includes(event.event_type))
    .slice()
    .sort((left, right) => right.event_time.localeCompare(left.event_time));
  const [expanded, setExpanded] = useState(false);
  if (!eligibleEvents.length) return null;

  return (
    <details className="research-sample-ledger" open={expanded} onToggle={(event) => setExpanded(event.currentTarget.open)}>
      <summary>
        <span>研究样本台账</span>
        <small>{eligibleEvents.length} 条已加载事件 · 证据、结算与结论状态</small>
      </summary>
      <div className="research-sample-ledger-note">
        只读展示当前已加载的研究事件；结论必须同时满足事件日决策证据和 T+5/T+10/T+20 可比结算，不会因部分完成而改变收益或评分。
      </div>
      <div className="research-sample-ledger-table" role="table" aria-label="研究样本台账">
        <div className="research-sample-ledger-row header" role="row">
          <span>事件</span>
          <span>事件日证据</span>
          <span>T+5</span>
          <span>T+10</span>
          <span>T+20</span>
          <span>结论</span>
          <span>查看</span>
        </div>
        {eligibleEvents.map((event) => {
          const summary = event.review_summary;
          const readiness = summary?.conclusion_readiness;
          const domainName = domains.find((domain) => domain.domain_id === event.domain_id)?.name || event.domain_id;
          const horizonCell = (horizonDays: number) => {
            const horizon = summary?.horizons?.find((item) => item.horizon_days === horizonDays);
            const status = horizon?.status || 'missing';
            const label = horizon?.label || ({ settled: '已结算', ongoing: '进行中', insufficient_data: '数据不足', missing: '未生成' } as Record<string, string>)[status] || '未记录';
            const settlementDate = horizon?.settlement_date ? ` · ${horizon.settlement_date}` : '';
            return <span className={`sample-ledger-horizon ${status}`} title={`${label}${settlementDate}`}>{label}{settlementDate}</span>;
          };
          return (
            <div className="research-sample-ledger-row" role="row" key={event.research_event_id}>
              <div className="sample-ledger-event">
                <strong>{textValue(event.metadata?.theme_name, event.theme_id)}</strong>
                <small>{domainName} · {event.event_time.slice(0, 10)}</small>
              </div>
              <span className={`sample-ledger-evidence ${readiness?.decision_evidence_ready ? 'ready' : 'partial'}`}>
                {researchEvidenceCoverageLabel(readiness)}
              </span>
              {horizonCell(5)}
              {horizonCell(10)}
              {horizonCell(20)}
              <span className={`sample-ledger-conclusion ${readiness?.status || 'missing'}`}>
                {researchConclusionReadinessLabel(readiness?.status)}
              </span>
              <button type="button" className="sample-settlement-link" onClick={() => onSelectEvent(event.research_event_id)}>
                查看事件 <ChevronRight size={14} />
              </button>
            </div>
          );
        })}
      </div>
      <small className="research-sample-ledger-footnote">已加载事件可能受列表上限影响；顶部领域汇总仍以服务端全量样本准入结果为准。</small>
    </details>
  );
}

type ResearchSettlementBatchProgress = {
  total: number;
  completed: number;
  settled: number;
  stillIncomplete: number;
  failed: number;
  activeEventId: string | null;
  running: boolean;
};

function researchSettlementHorizonMeta(event: ResearchEventSummary, horizon: number) {
  const status = event.review_summary?.horizons?.find((item) => item.horizon_days === horizon)?.status;
  const labels: Record<string, string> = {
    settled: '已结算',
    insufficient_data: '数据不足',
    ongoing: '进行中',
    missing: '未生成',
  };
  const normalizedStatus = status && labels[status] ? status : 'missing';
  return { status: normalizedStatus, label: labels[normalizedStatus] };
}

function researchSettlementTodoMeta(event: ResearchEventSummary) {
  const horizons = RESEARCH_SETTLEMENT_HORIZONS.map((horizon) => researchSettlementHorizonMeta(event, horizon));
  const unresolved = horizons.filter((item) => item.status !== 'settled');
  if (!unresolved.length) {
    return {
      status: 'complete' as const,
      label: '已完成',
      detail: 'T+5、T+10、T+20 均已结算。',
      horizons,
    };
  }
  const recalculable = unresolved.filter((item) => item.status === 'missing' || item.status === 'insufficient_data');
  if (recalculable.length) {
    return {
      status: 'recalculate' as const,
      label: '可重新结算',
      detail: `${recalculable.length} 个周期可用当前已保存行情重新计算。`,
      horizons,
    };
  }
  return {
    status: 'waiting' as const,
    label: '等待行情成熟',
    detail: '已有前向行情记录，但仍有周期未完整到位。',
    horizons,
  };
}

function ResearchSampleReadinessPanel({ readiness, domains, events, loading, error, onRefresh, onSelectEvent, onOpenDomain, onBatchSettle, batchSettlementProgress, settlementLoading }: {
  readiness: ResearchSampleReadiness | null;
  domains: DomainListItem[];
  events: ResearchEventSummary[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onSelectEvent: (eventId: string) => void;
  onOpenDomain: (domainId: string) => void;
  onBatchSettle: (eventIds: string[]) => void;
  batchSettlementProgress: ResearchSettlementBatchProgress | null;
  settlementLoading: boolean;
}) {
  const status = readiness?.status ?? 'blocked';
  const [showAllPendingEvents, setShowAllPendingEvents] = useState(false);
  const eligibleEvents = events.filter((event) => ['theme_push', 'historical_signal_confirmed'].includes(event.event_type));
  const settlementEvents = eligibleEvents.map((event) => ({ event, todo: researchSettlementTodoMeta(event) }));
  const completedEvents = settlementEvents.filter((item) => item.todo.status === 'complete');
  const recalculableEvents = settlementEvents.filter((item) => item.todo.status === 'recalculate');
  const waitingEvents = settlementEvents.filter((item) => item.todo.status === 'waiting');
  const pendingEvents = [...recalculableEvents, ...waitingEvents];
  const visiblePendingEvents = showAllPendingEvents ? pendingEvents : pendingEvents.slice(0, 6);
  return (
    <section className={`panel research-sample-readiness ${status}`}>
      <div className="research-sample-head">
        <div>
          <div className="panel-kicker">Phase D 前置观察</div>
          <h2>真实结算样本</h2>
          <p>只读取已保存的研究事件和收益记录，用于判断是否具备交易成本、成交约束等升级条件。</p>
        </div>
        <div className="action-row">
          <span className={`sample-readiness-status ${status}`}>{sampleReadinessStatusLabel(status)}</span>
          <button type="button" onClick={onRefresh} disabled={loading}>
            <RefreshCw size={15} />
            {loading ? '读取中' : '刷新观察'}
          </button>
        </div>
      </div>
      {error && <p className="quality-error">{error}</p>}
      {loading && !readiness ? (
        <p className="muted">正在读取研究事件样本…</p>
      ) : readiness ? (
        <>
          <div className="research-sample-metrics">
            <Metric label="研究事件" value={String(readiness.event_count)} />
            <Metric label="题材数" value={String(readiness.theme_count)} />
            <Metric label="事件跨度" value={`${readiness.span_days} 天`} />
            <Metric label="事件日期" value={`${textValue(readiness.earliest_event_date)} → ${textValue(readiness.latest_event_date)}`} />
            <Metric label="最近结算" value={textValue(readiness.latest_settlement_date)} />
          </div>
          <div className="research-sample-horizons">
            {readiness.horizons.map((horizon) => (
              <div className="research-sample-horizon" key={horizon.horizon_days}>
                <strong>T+{horizon.horizon_days}</strong>
                <span>已记录 {horizon.recorded_event_count} 条</span>
                <span>已结算 {horizon.settled_event_count} 条</span>
                <span>基准覆盖 {percentValue(horizon.benchmark_coverage_pct, 1)}</span>
                <span>归因覆盖 {percentValue(horizon.attribution_coverage_pct, 1)}</span>
              </div>
            ))}
          </div>
          <div className="research-sample-todo-summary">
            <div className="research-sample-todo-intro">
              <strong>结算处理台</strong>
              <small>
                {readiness.event_count > events.length
                  ? `当前按已加载的最近 ${events.length} 条事件统计；总事件数 ${readiness.event_count}。`
                  : '只根据已保存的周期状态分流，不用今天的数据补造历史结果。'}
              </small>
            </div>
            <div className="research-sample-todo-stat recalculate">
              <span>可重新结算</span>
              <strong>{recalculableEvents.length}</strong>
            </div>
            <div className="research-sample-todo-stat waiting">
              <span>等待行情成熟</span>
              <strong>{waitingEvents.length}</strong>
            </div>
            <div className="research-sample-todo-stat complete">
              <span>已完成</span>
              <strong>{completedEvents.length}</strong>
            </div>
          </div>
          {recalculableEvents.length > 0 && (
            <div className="research-sample-batch-action">
              <div>
                <strong>批量处理可重算事件</strong>
                <small>按当前加载列表逐条调用已有结算接口，仍然不足的周期不会被补造。</small>
              </div>
              <button
                type="button"
                onClick={() => onBatchSettle(recalculableEvents.map((item) => item.event.research_event_id))}
                disabled={Boolean(batchSettlementProgress?.running) || settlementLoading}
              >
                <RefreshCw size={15} />
                {batchSettlementProgress?.running ? '批量结算中' : `批量重新结算 ${recalculableEvents.length} 条`}
              </button>
            </div>
          )}
          {batchSettlementProgress && (
            <div className={`research-sample-batch-progress ${batchSettlementProgress.running ? 'running' : 'finished'}`}>
              <div className="research-sample-batch-progress-head">
                <strong>{batchSettlementProgress.running ? '批量结算进行中' : '批量结算已结束'}</strong>
                <span>{batchSettlementProgress.completed}/{batchSettlementProgress.total}</span>
              </div>
              <div className="research-sample-progress-track" aria-label="批量结算进度">
                <span style={{ width: `${batchSettlementProgress.total ? (batchSettlementProgress.completed / batchSettlementProgress.total) * 100 : 0}%` }} />
              </div>
              <small>
                已完成 {batchSettlementProgress.settled} · 仍然不足 {batchSettlementProgress.stillIncomplete} · 失败 {batchSettlementProgress.failed}
                {batchSettlementProgress.activeEventId ? ` · 当前 ${batchSettlementProgress.activeEventId}` : ''}
              </small>
            </div>
          )}
          <div className={`research-sample-comparison-gate ${readiness.comparison_gate.status}`}>
            <div>
              <strong>{readiness.comparison_gate.label}</strong>
              <span>{readiness.comparison_gate.reason}</span>
            </div>
            <small>
              可观察领域 {readiness.comparison_gate.observed_domain_count} · 强比较领域 {readiness.comparison_gate.qualifying_domain_count}/{readiness.comparison_gate.minimum_domains}
            </small>
          </div>
          {readiness.domain_readiness.length > 0 && (
            <div className="research-sample-domains">
              {readiness.domain_readiness.map((domain) => (
                <article className={`research-sample-domain ${domain.status}`} key={domain.domain_id}>
                  <div className="research-sample-domain-head">
                    <div>
                      <strong>{domains.find((item) => item.domain_id === domain.domain_id)?.name || domain.domain_id}</strong>
                      <small>{domain.domain_id}</small>
                    </div>
                    <span>{domain.strong_comparison_ready ? '强比较可用' : domain.observation_ready ? '可观察样本' : '样本积累中'}</span>
                  </div>
                  <div className="research-sample-domain-meta">
                    <span>事件 {domain.event_count}/{readiness.comparison_gate.minimum_events_per_domain}</span>
                    <span>待办 {settlementEvents.filter((item) => item.event.domain_id === domain.domain_id && item.todo.status !== 'complete').length}</span>
                    {domain.horizons.map((horizon) => (
                      <span key={horizon.horizon_days}>T+{horizon.horizon_days} {horizon.settled_event_count}/{readiness.comparison_gate.minimum_settled_per_horizon}</span>
                    ))}
                  </div>
                  <div className="research-sample-domain-footer">
                    <p>{domain.next_action}</p>
                    <button type="button" className="sample-settlement-link" onClick={() => onOpenDomain(domain.domain_id)}>
                      进入领域简报 <ChevronRight size={14} />
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
          {pendingEvents.length > 0 && (
            <div className="research-sample-pending">
              <div className="research-sample-pending-head">
                <div>
                  <strong>结算待办</strong>
                  <small>“可重新结算”进入事件详情手动重算；“等待行情成熟”暂不下结论。</small>
                </div>
                <div className="research-sample-pending-head-actions">
                  <span>{pendingEvents.length} 条</span>
                  {pendingEvents.length > 6 && (
                    <button
                      type="button"
                      className="sample-settlement-link sample-expand-action"
                      onClick={() => setShowAllPendingEvents((previous) => !previous)}
                      aria-expanded={showAllPendingEvents}
                    >
                      {showAllPendingEvents ? '收起' : `展开全部 ${pendingEvents.length} 条`}
                      <ChevronRight size={14} className={showAllPendingEvents ? 'sample-expand-icon expanded' : 'sample-expand-icon'} />
                    </button>
                  )}
                </div>
              </div>
              <div className="research-sample-pending-list">
                {visiblePendingEvents.map((item) => (
                  <div className="research-sample-pending-row" key={item.event.research_event_id}>
                    <div className="research-sample-pending-title">
                      <strong>{textValue(item.event.metadata?.theme_name, item.event.theme_id)}</strong>
                      <small>{item.event.domain_id} · {item.event.event_time.slice(0, 10)} · {item.todo.detail}</small>
                    </div>
                    <span className={`settlement-todo-badge ${item.todo.status}`}>{item.todo.label}</span>
                    <div className="research-sample-pending-horizons">
                      {RESEARCH_SETTLEMENT_HORIZONS.map((horizon, index) => (
                        <span className={item.todo.horizons[index].status === 'settled' ? 'settlement-chip settled' : `settlement-chip ${item.todo.horizons[index].status}`} key={horizon}>
                          T+{horizon} {item.todo.horizons[index].label}
                        </span>
                      ))}
                    </div>
                    <button type="button" className="sample-settlement-link" onClick={() => onSelectEvent(item.event.research_event_id)}>
                      {item.todo.status === 'recalculate' ? '查看并重算' : '查看事件'} <ChevronRight size={14} />
                    </button>
                  </div>
                ))}
              </div>
              {pendingEvents.length > 6 && !showAllPendingEvents && <small className="research-sample-pending-more">默认仅展示前 6 条；批量按钮会处理全部当前加载的待办事件。</small>}
            </div>
          )}
          <ResearchSampleLedger events={events} domains={domains} onSelectEvent={onSelectEvent} />
          <details className="research-sample-rules" open={status !== 'ready'}>
            <summary>{readiness.phase_d_label}</summary>
            <div className="research-sample-rule-list">
              {readiness.rule_checks.map((rule) => (
                <div className={`research-sample-rule ${rule.status}`} key={rule.rule_id}>
                  <span>{sampleRuleStatusLabel(rule.status)}</span>
                  <strong>{rule.label}</strong>
                  <small>{rule.threshold}</small>
                  <em>{rule.observed}</em>
                  <p>{rule.rationale}</p>
                </div>
              ))}
            </div>
          </details>
          <p className="research-sample-note">范围：{readiness.sample_scope} · 写入：{readiness.writes_performed ? '是' : '否'} · 未来数据：{readiness.future_data_used ? '是' : '否'}</p>
        </>
      ) : (
        <p className="muted">暂无研究样本。</p>
      )}
    </section>
  );
}


function ResearchPanel({ events, domains, comparison, domainComparison, recognitionComparison, matrix, eventComparison, stability, filters, chainNodes, onChangeFilters, selectedEventId, detail, explanation, reviewSummary, reviewSummaryLoading, reviewSummaryError, similarCases, similarCasesLoading, similarCasesError, observationPoints, observationPointsLoading, observationPointsError, explanationLoading, explanationError, aiReport, aiReportLoading, aiReportError, aiReportGenerating, onGenerateAiReport, aiReportFeedbackSaving, aiReportFeedbackError, onSubmitAiReportFeedback, signalCohorts, projectChain, projectChainLoading, projectChainError, loading, error, onSelect, onRefresh, onPickStock, onSettle, settlementLoading, settlementError, showComparison }: {
  events: ResearchEventSummary[];
  domains: DomainListItem[];
  comparison: ResearchComparisonData | null;
  domainComparison: ResearchDomainComparisonData | null;
  recognitionComparison: ResearchRecognitionComparisonData | null;
  matrix: ResearchComparisonMatrixData | null;
  eventComparison: ResearchEventComparisonData | null;
  stability: ResearchStabilitySummary | null;
  filters: ResearchFilterState;
  chainNodes: ChainOpportunity[];
  onChangeFilters: (patch: Partial<ResearchFilterState>) => void;
  selectedEventId: string;
  detail: ResearchEventDetail | null;
  explanation: ResearchEventExplanation | null;
  reviewSummary: ResearchReviewSummary | null;
  reviewSummaryLoading: boolean;
  reviewSummaryError: string | null;
  similarCases: ResearchSimilarCasesData | null;
  similarCasesLoading: boolean;
  similarCasesError: string | null;
  observationPoints: ResearchObservationPointsData | null;
  observationPointsLoading: boolean;
  observationPointsError: string | null;
  projectChain: ResearchProjectChain | null;
  projectChainLoading: boolean;
  projectChainError: string | null;
  explanationLoading: boolean;
  explanationError: string | null;
  aiReport: ResearchEventAiReport | null;
  aiReportLoading: boolean;
  aiReportError: string | null;
  aiReportGenerating: boolean;
  onGenerateAiReport: () => void;
  aiReportFeedbackSaving: boolean;
  aiReportFeedbackError: string | null;
  onSubmitAiReportFeedback: (rating: 'helpful' | 'needs_revision', comment: string) => void;
  signalCohorts: TradeSignalReviewCohort[];
  loading: boolean;
  error: string | null;
  onSelect: (eventId: string) => void;
  onRefresh: () => void;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
  onSettle: (eventId: string) => void;
  settlementLoading: boolean;
  settlementError: string | null;
  showComparison: boolean;
}) {
  const event = detail?.event;
  const basket = detail?.basket ?? [];
  const returns = detail?.returns ?? [];
  const sourceContext = recordValue(event?.metadata?.source_context);
  const sourceType = textValue(sourceContext?.source_type || event?.event_type, '未记录');
  const sourceLabel = sourceType === 'daily_brief'
    ? '每日投研决策简报'
    : event?.event_type === 'historical_signal_confirmed'
      ? '历史信号回放确认'
      : event?.event_type === 'theme_push'
        ? '题材详情推送'
        : sourceType;
  const actionContext = reviewSummary?.action_context;
  const eventDate = actionContext?.event_date ?? event?.event_time.slice(0, 10) ?? '';
  const signalFilter = actionContext?.signal_filter;
  const settledHorizons = returns
    .filter((row) => row.status === 'settled')
    .map((row) => `T+${row.horizon_days}`)
    .join('、');
  const linkedSignalCohorts = useMemo(() => {
    if (!event) return [];
    const snapshotDate = eventDate;
    return signalCohorts
      .filter((cohort) => cohort.domain_id === event.domain_id && cohort.theme_id === event.theme_id && cohort.snapshot_date === snapshotDate)
      .sort((a, b) => a.horizon_days - b.horizon_days);
  }, [event, eventDate, signalCohorts]);
  const historicalSignalPreview = useMemo(() => {
    if (!event || event.event_type !== 'historical_signal_confirmed') return null;
    const metadata = event.metadata ?? {};
    const timeline = Array.isArray(metadata.timeline) ? metadata.timeline : [];
    const snapshotDate = eventDate;
    const point = timeline
      .map((item) => recordValue(item))
      .find((item) => item?.trade_date === snapshotDate);
    if (!point) return null;
    const stock = basket[0];
    const stockCode = textValue(metadata.stock_code, stock?.stock_code || '');
    if (!stockCode) return null;
    return {
      stockCode,
      stockName: textValue(metadata.stock_name, stock?.stock_name || stockCode),
      actionLabel: textValue(point.action_label, '-'),
      actionScore: point.action_score,
      qualityStatus: textValue(point.quality_status, textValue(point.status, 'unknown')),
      missingComponents: Array.isArray(point.missing_components) ? point.missing_components : [],
      proxyFactorIds: Array.isArray(point.proxy_factor_ids) ? point.proxy_factor_ids : [],
      snapshotDate,
    };
  }, [event, eventDate, basket]);
  const hasLinkedSignalEvidence = linkedSignalCohorts.length > 0 || Boolean(historicalSignalPreview);
  const relatedSignalDates = useMemo(() => {
    if (!event) return [];
    return Array.from(new Set(
      signalCohorts
        .filter((cohort) => cohort.domain_id === event.domain_id && cohort.theme_id === event.theme_id)
        .map((cohort) => cohort.snapshot_date)
        .filter((date): date is string => Boolean(date)),
    )).sort((a, b) => b.localeCompare(a)).slice(0, 5);
  }, [event, signalCohorts]);
  const curveReturn = useMemo(() => {
    const withCurves = [...returns].filter((row) => (row.detail?.curve ?? []).length > 1);
    return withCurves.filter((row) => row.status === 'settled').sort((a, b) => b.horizon_days - a.horizon_days)[0]
      ?? withCurves.sort((a, b) => b.horizon_days - a.horizon_days)[0]
      ?? null;
  }, [returns]);
  const jumpToResearchSection = (targetId: string) => {
    window.requestAnimationFrame(() => {
      const target = document.getElementById(targetId);
      const fold = target?.closest('details');
      if (fold instanceof HTMLDetailsElement) fold.open = true;
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  };
  return (
    <section className="research-layout">
      <article className="panel research-list-panel">
        <div className="panel-title split">
          <span>
            <CalendarClock size={18} />
            <h2>研究事件</h2>
          </span>
          <div className="action-row">
            <button type="button" onClick={onRefresh}>
              <RefreshCw size={15} />
              刷新
            </button>
          </div>
        </div>
        {showComparison && <ResearchComparisonPanel events={events} domains={domains} comparison={comparison} domainComparison={domainComparison} recognitionComparison={recognitionComparison} matrix={matrix} eventComparison={eventComparison} stability={stability} filters={filters} chainNodes={chainNodes} onChangeFilters={onChangeFilters} selectedEventId={selectedEventId} onSelect={onSelect} />}
        <div className="research-event-list">
          {events.map((item) => (
            <button
              className={selectedEventId === item.research_event_id ? 'research-event-row active' : 'research-event-row'}
              key={item.research_event_id}
              type="button"
              onClick={() => onSelect(item.research_event_id)}
            >
              <strong>{textValue(item.metadata?.theme_name, item.theme_id)}</strong>
              <span>{item.domain_id} / {item.theme_id}</span>
              <small>{item.event_time} · {item.basket_size} 只股票</small>
            </button>
          ))}
          {!events.length && <p className="muted">暂无研究事件。可在题材详情中点击“推送研究”创建。</p>}
        </div>
      </article>

      <DataState loading={loading} error={error}>
        <article className="panel research-detail-panel" id="research-detail-panel">
          <div className="panel-title split">
            <span>
              <BarChart3 size={18} />
              <h2>收益复盘</h2>
            </span>
            {event && ['theme_push', 'historical_signal_confirmed'].includes(event.event_type) && (
              <div className="action-row">
                <button
                  type="button"
                  onClick={() => onSettle(event.research_event_id)}
                  disabled={settlementLoading}
                  title="只使用当前已保存行情重新计算；后续交易日不足时仍显示数据不足"
                >
                  <RefreshCw size={15} />
                  {settlementLoading ? '结算中' : returns.some((row) => [5, 10, 20].includes(row.horizon_days)) ? '重新结算 T+5/T+10/T+20' : '结算 T+5/T+10/T+20'}
                </button>
              </div>
            )}
          </div>
          {!event ? (
            <p className="muted">请选择一条研究事件</p>
          ) : (
            <>
              <section className="research-origin-card" aria-label="研究事件来源">
                <div>
                  <span>事件来源</span>
                  <strong>{sourceLabel}</strong>
                  <small>{event.research_event_id}</small>
                </div>
                <div>
                  <span>决策日期</span>
                  <strong>{textValue(sourceContext?.brief_date, event.event_time.slice(0, 10))}</strong>
                  <small>{textValue(sourceContext?.entry_point, event.event_type)}</small>
                </div>
                <div>
                  <span>题材线索</span>
                  <strong>{textValue(event.metadata?.theme_name, event.theme_id)}</strong>
                  <small>评分 {numberValue(sourceContext?.theme_score, 1)} · 阶段 {textValue(sourceContext?.theme_stage, '-')}</small>
                </div>
                <div>
                  <span>篮子与结算</span>
                  <strong>{basket.length} 只股票</strong>
                  <small>{settledHorizons || '暂无已结算周期'}</small>
                </div>
              </section>
              <ResearchTrackingPanel tracking={reviewSummary?.tracking} />
              <ResearchEventConclusionReadinessPanel readiness={reviewSummary?.conclusion_readiness} />
              <ResearchProjectChainPanel
                event={event}
                data={projectChain}
                loading={projectChainLoading}
                error={projectChainError}
              />
              <div className="research-header-grid">
                <Metric label="题材" value={textValue(event.metadata?.theme_name, event.theme_id)} />
                <Metric label="领域" value={event.domain_id} />
                <Metric label="事件时间" value={event.event_time.slice(0, 10)} />
                <Metric label={'\u5b87\u5b99\u4f5c\u7528\u57df'} value={event.universe_snapshot_id ?? 'scope_missing'} />
                <Metric label="状态" value={researchStatusLabel(event.status)} />
              </div>
              {settlementError && <p className="quality-error">{settlementError}</p>}
              {event.event_type === 'historical_signal_confirmed' && !returns.length && (
                <p className="panel-copy">这是历史信号确认事件，收益不会在打开详情时自动请求；点击上方按钮后才会按交易日计算 T+5、T+10、T+20。</p>
              )}
              {event.user_note && <p className="panel-copy">备注：{event.user_note}</p>}
              <ResearchDecisionSummaryPanel
                event={event}
                basket={basket}
                returns={returns}
                explanation={explanation}
                reviewSummary={reviewSummary}
                linkedSignalCount={hasLinkedSignalEvidence ? 1 : 0}
                onPickStock={onPickStock}
                onJumpTo={jumpToResearchSection}
              />
              <details className="research-secondary-fold">
                <summary>
                  <span>深入复盘证据</span>
                  <small>相似案例 · 观察点 · 评分解释 · AI 报告 · 对应信号日组合</small>
                </summary>
                <div className="research-secondary-fold-body">
                  <ResearchSimilarCasesPanel
                    data={similarCases}
                    loading={similarCasesLoading}
                    error={similarCasesError}
                    onSelect={onSelect}
                  />
                  <ResearchObservationPointsPanel
                    data={observationPoints}
                    loading={observationPointsLoading}
                    error={observationPointsError}
                  />
                  <ResearchEventExplanationPanel
                    explanation={explanation}
                    reviewSummary={reviewSummary}
                    observationPoints={observationPoints}
                    onSelectRelatedEvent={onSelect}
                    loading={explanationLoading}
                    error={explanationError}
                  />
                  {reviewSummaryLoading && <p className="panel-copy">正在读取统一复盘结论…</p>}
                  {reviewSummaryError && <p className="quality-error">统一复盘结论读取失败：{reviewSummaryError}</p>}
                  <ResearchEventAiReportPanel
                    report={aiReport}
                    loading={aiReportLoading}
                    error={aiReportError}
                    generating={aiReportGenerating}
                    onGenerate={onGenerateAiReport}
                    feedbackSaving={aiReportFeedbackSaving}
                    feedbackError={aiReportFeedbackError}
                    onFeedback={onSubmitAiReportFeedback}
                  />
                  <section id="research-linked-signal" className="research-linked-signal">
                    <div className="research-linked-signal-head">
                      <strong>对应信号日组合</strong>
                      <small>
                        按领域、题材和事件日期精确匹配：{signalFilter?.domain_id || event.domain_id} · {signalFilter?.theme_id || event.theme_id} · {signalFilter?.snapshot_date || eventDate}
                        {signalFilter?.action_label ? ` · 动作 ${signalFilter.action_label}` : ''}
                      </small>
                    </div>
                    {linkedSignalCohorts.length ? (
                      <div className="research-linked-signal-list">
                        {linkedSignalCohorts.map((cohort) => {
                          const top = cohort.top_contributors[0];
                          return (
                            <div className="research-linked-signal-row" key={cohort.cohort_key}>
                              <span>T+{cohort.horizon_days} · {textValue(cohort.action_label)} · {cohort.settled_count}/{cohort.member_count} 已结算</span>
                              <span className={signedClass(cohort.portfolio_return_pct)}>组合 {percentValue(cohort.portfolio_return_pct)}</span>
                              {top ? (
                                <button
                                  type="button"
                                  className="text-action"
                                  onClick={() => onPickStock(top.stock_code, {
                                    domainId: cohort.domain_id ?? event.domain_id,
                                    themeId: cohort.theme_id ?? event.theme_id,
                                    snapshotDate: cohort.snapshot_date ?? eventDate,
                                    actionLabel: cohort.action_label ?? undefined,
                                    cohortKey: cohort.cohort_key,
                                    contributionPctPoints: top.contribution_pct_points,
                                    forwardReturnPct: top.forward_return_pct,
                                  })}
                                >
                                  主要贡献 {top.stock_code} {textValue(top.stock_name, '')}
                                </button>
                              ) : <small className="muted">暂无贡献个股</small>}
                            </div>
                          );
                        })}
                      </div>
                    ) : historicalSignalPreview ? (
                      <div className="research-linked-signal-list">
                        <div className="research-linked-signal-row historical-signal-preview-row">
                          <span>
                            历史联动信号 · {historicalSignalPreview.snapshotDate} · {historicalSignalPreview.actionLabel} · {numberValue(historicalSignalPreview.actionScore, 2)}
                          </span>
                          <span>质量 {historicalSignalPreview.qualityStatus}</span>
                          <button
                            type="button"
                            className="text-action"
                            onClick={() => onPickStock(historicalSignalPreview.stockCode, {
                              domainId: event.domain_id,
                              themeId: event.theme_id,
                              snapshotDate: historicalSignalPreview.snapshotDate,
                              actionLabel: historicalSignalPreview.actionLabel,
                            })}
                          >
                            查看 {historicalSignalPreview.stockCode} {historicalSignalPreview.stockName}
                          </button>
                        </div>
                        <small className="research-linked-signal-preview-note">
                          来源为历史评分联动预览随事件保存的证据；它尚未进入正式动作信号复盘队列，不参与信号复盘统计。
                          {historicalSignalPreview.missingComponents.length ? ` 缺失：${historicalSignalPreview.missingComponents.join('、')}。` : ''}
                          {historicalSignalPreview.proxyFactorIds.length ? ` 代理因子：${historicalSignalPreview.proxyFactorIds.join('、')}。` : ''}
                        </small>
                      </div>
                    ) : (
                      <div className="research-linked-signal-empty">
                        <strong>未找到同领域、同题材、同信号日的动作组合</strong>
                        <span>研究事件日期为 {eventDate}，当前没有该日期的动作信号记录；这不代表研究事件本身失败。</span>
                        {relatedSignalDates.length ? (
                          <span>该题材已有其他信号日：{relatedSignalDates.join('、')}。这些日期不会自动替代事件日组合。</span>
                        ) : (
                          <span>当前还没有可用的同领域、同题材动作信号记录。</span>
                        )}
                      </div>
                    )}
                  </section>
                </div>
              </details>
              <div className="return-grid">
                {returns.map((row) => (
                  <div className="return-card" key={row.horizon_days}>
                    <span>T+{row.horizon_days}</span>
                    <strong>{percentValue(row.excess_return_pct)}</strong>
                    <div className="return-metrics">
                      <small>篮子 {percentValue(row.basket_return_pct)}</small>
                      <small>基准 {percentValue(row.benchmark_return_pct)}</small>
                      <small>超额 {percentValue(row.excess_return_pct)}</small>
                    </div>
                    <ReturnStatusChip row={row} />
                    <small>{textValue(row.detail?.settled_count, '0')} / {textValue(row.detail?.stock_count, String(basket.length))} 已结算</small>
                  </div>
                ))}
                {!returns.length && <p className="muted">暂无收益复盘数据</p>}
              </div>
              <ResearchExplanationPanel row={curveReturn} />
              <ResearchCurvePanel rows={returns} />
              <ResearchAttributionPanel
                row={curveReturn}
                context={{ domainId: event.domain_id, themeId: event.theme_id, snapshotDate: eventDate }}
                onPickStock={onPickStock}
              />
              <div className="research-table">
                <div className="research-table-head">
                  <span>股票</span>
                  <span>权重</span>
                  <span>入场日</span>
                  <span>入场价</span>
                  <span>入选原因</span>
                  <span>操作</span>
                </div>
                {basket.map((stock) => (
                  <div className="research-table-row" key={`${event.research_event_id}-${stock.stock_code}`}>
                    <strong>{stock.stock_code} {stock.stock_name ?? ''}</strong>
                    <span>{percentValue(Number(stock.weight) * 100, 2)}</span>
                    <span>{stock.entry_trade_date}</span>
                    <span>{numberValue(stock.entry_price, 2)}</span>
                    <small className="basket-reason" title={basketReasonText(stock.selection_reason)}>{basketReasonText(stock.selection_reason)}</small>
                    <button type="button" onClick={() => onPickStock(stock.stock_code, { domainId: event.domain_id, themeId: event.theme_id, snapshotDate: eventDate })}>查看个股</button>
                  </div>
                ))}
              </div>
            </>
          )}
        </article>
      </DataState>
    </section>
  );
}

function StockPanel({ nodeOptions, chainNodeId, onChainNodeChange, symbol, profile, score, factScore, alphaScore, tradeSignal, tradeReview, researchContext, observationDate, observationDateLocked, evidence, evidenceDetail, evidenceSaving, loading, error, searchCandidates, searchLoading, searchError, stockSelected, onSymbolChange, onSelectCandidate, onObservationDateChange, onSearch, onPersistEvidence, onBackToResearch, section }: {
  nodeOptions: Array<{ node_id: string; name: string }>;
  chainNodeId: string;
  onChainNodeChange: (value: string) => void;
  symbol: string;
  profile: StockProfileData | null;
  score: StockScoreData | null;
  factScore: StockFactScoreData | null;
  alphaScore: StockAlphaData | null;
  tradeSignal: TradeSignalData | null;
  tradeReview: TradeSignalReviewData | null;
  researchContext?: StockResearchContext | null;
  observationDate: string;
  observationDateLocked: boolean;
  evidence: StockEvidenceData | null;
  evidenceDetail: ScoreEvidenceDetail | null;
  evidenceSaving: boolean;
  loading: boolean;
  error: string | null;
  searchCandidates: StockSearchItem[];
  searchLoading: boolean;
  searchError: string | null;
  stockSelected: boolean;
  onSymbolChange: (value: string) => void;
  onSelectCandidate: (candidate: StockSearchItem) => void;
  onObservationDateChange: (value: string) => void;
  onSearch: () => void;
  onPersistEvidence: () => void;
  onBackToResearch: () => void;
  section: 'profile' | 'signals';
}) {
  const identity = profile?.identity ?? {};
  const quote = profile?.quote ?? {};
  const daily = profile?.daily_summary ?? {};
  const coverage = daily.observation_coverage as Record<string, unknown> | undefined;
  const dailyProduct = daily.product as Record<string, unknown> | undefined;
  const missingObservationDays = Array.isArray(coverage?.missing_observation_days) ? coverage.missing_observation_days : [];
  const unknownCalendarDays = Array.isArray(coverage?.unknown_calendar_days) ? coverage.unknown_calendar_days : [];
  const coverageLabels: Record<string, string> = { observed_complete: '窗口行情观测齐全', partial: '窗口行情观测不完整',
    calendar_unknown: '窗口日历不完整', calendar_unverified: '尚未核对日历', no_confirmed_open_days: '窗口无已确认开市日' };
  const financial = profile?.financial_summary ?? {};
  const financialBoundary = profile?.financial_boundary;
  const qdcDomains = profile?.qdc_five_domains ?? factScore?.score?.qdc_five_domains ?? null;
  const qdcPrice = (qdcDomains?.price_liquidity ?? null) as Record<string, unknown> | null;
  const qdcValuation = (qdcDomains?.valuation ?? null) as Record<string, unknown> | null;
  const qdcMainflow = (qdcDomains?.mainflow ?? null) as Record<string, unknown> | null;
  const qdcFinancial = (qdcDomains?.financial_current ?? null) as Record<string, unknown> | null;
  const qdcRisk = (qdcDomains?.trading_risk ?? null) as Record<string, unknown> | null;
  const formatCnyYuan = (value: unknown): string => {
    const num = Number(value);
    if (value == null || value === '' || !Number.isFinite(num)) return '-';
    const abs = Math.abs(num);
    if (abs >= 1e8) return `${(num / 1e8).toFixed(2)} 亿元`;
    if (abs >= 1e4) return `${(num / 1e4).toFixed(2)} 万元`;
    return `${num.toFixed(0)} 元`;
  };
  const qdcRiskLabel = (status: unknown): string => {
    if (status === 'restricted') return '受限（停牌/跌停）';
    if (status === 'warning') return '关注（ST/涨停）';
    if (status === 'normal') return '正常交易';
    return textValue(status, '-');
  };
  return (
    <section className="stock-layout">
      <article className="panel stock-search-panel">
        <div className="panel-title">
          <Search size={18} />
          <h2>个股研究</h2>
        </div>
        <div className="search-box stock-search-box">
          <div className="stock-search-combobox">
            <input
              value={symbol}
              onChange={(event) => onSymbolChange(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  event.preventDefault();
                  if (!stockSelected && searchCandidates.length === 1) onSelectCandidate(searchCandidates[0]);
                }
              }}
              placeholder="输入股票代码或名称，如 000001 / 平安银行"
              autoComplete="off"
              role="combobox"
              aria-expanded={!stockSelected && symbol.trim().length > 0}
              aria-autocomplete="list"
            />
            {!stockSelected && symbol.trim().length > 0 && (
              <div className="stock-search-options" role="listbox">
                {searchLoading && <div className="stock-search-empty">正在搜索库内股票…</div>}
                {!searchLoading && searchCandidates.map((candidate) => (
                  <button
                    type="button"
                    role="option"
                    key={candidate.stock_code}
                    onClick={() => onSelectCandidate(candidate)}
                  >
                    <strong>{candidate.stock_code} {candidate.stock_name || ''}</strong>
                    <small>{candidate.market || candidate.industry || 'A 股标的'}</small>
                  </button>
                ))}
                {!searchLoading && !searchCandidates.length && (
                  <div className="stock-search-empty">库内未找到匹配股票，请修改代码或名称。</div>
                )}
              </div>
            )}
          </div>
          <button type="button" disabled={!stockSelected || loading} onClick={onSearch}>
            <Search size={16} />
            查询
          </button>
        </div>
        <div className="stock-observation-control">
          <div className="stock-observation-control-head">
            <label htmlFor="stock-observation-date">证据观察日</label>
            <span>{observationDateLocked ? '信号日已锁定' : '可切换历史日期'}</span>
          </div>
          <input
            id="stock-observation-date"
            type="date"
            value={observationDate}
            disabled={observationDateLocked}
            onChange={(event) => onObservationDateChange(event.target.value)}
          />
          <small>
            观察日与行情基准日分别显示；所有评分使用同一观察截点。
          </small>
        </div>
        {nodeOptions.length > 0 && <label>研究节点
          <select value={chainNodeId} onChange={(event) => onChainNodeChange(event.target.value)}>
            <option value="">请选择研究节点</option>
            {nodeOptions.map((node) => <option key={node.node_id} value={node.node_id}>{node.name}</option>)}
          </select>
        </label>}
        {stockSelected ? (
          <small className="stock-search-hint">已选择库内股票，可查看个股评分与研究数据。</small>
        ) : symbol.trim() ? (
          <small className="stock-search-hint">请从下拉候选中选择库内股票后再查询。</small>
        ) : (
          <small className="stock-search-hint">仅支持库内股票代码或名称，不会按任意文本生成个股页面。</small>
        )}
        {searchError && <small className="quality-error">股票候选搜索失败：{searchError}</small>}
        {error && <small className="quality-error">{profile ? '评分暂不可用：' : '个股查询失败：'}{error}</small>}
      </article>
      {researchContext && (researchContext.domainId || researchContext.themeId || researchContext.snapshotDate) && (
        <article className="panel stock-research-context">
          <div className="panel-title split">
            <span>
              <CalendarClock size={17} />
              <h2>来自信号日组合</h2>
            </span>
            <button type="button" className="quiet-button" onClick={onBackToResearch}>
              <CalendarClock size={14} />
              返回信号复盘
            </button>
          </div>
          <div className="scope-inline-meta">
            <span>领域 {textValue(researchContext.domainId)}</span>
            <span>题材 {textValue(researchContext.themeId)}</span>
            <span>信号日 {historyDate(researchContext.snapshotDate)}</span>
            {researchContext.actionLabel && <span>动作 {researchContext.actionLabel}</span>}
            {researchContext.cohortKey && <small>组合 {researchContext.cohortKey}</small>}
          </div>
          {(researchContext.contributionPctPoints !== undefined || researchContext.forwardReturnPct !== undefined) && (
            <p className="quality-coverage-note">
              贡献 {percentValue(researchContext.contributionPctPoints)} · 信号后收益 {percentValue(researchContext.forwardReturnPct)}
            </p>
          )}
        </article>
      )}
      {section === 'profile' && stockSelected && (
        <StandardTargetImpacts targetType="stock" targetId={symbol} />
      )}
      <DataState loading={loading} error={profile ? null : error}>
        {section === 'profile' && <>
        <article className="panel stock-main-panel">
          <div className="stock-header">
            <div>
              <span className="muted">{textValue(profile?.symbol)}</span>
              <h2>{textValue(identity.stock_name, textValue(quote.stock_name, symbol))}</h2>
            </div>
            <div className="score-large">
              <span>个股事实评分</span>
              <strong>{numberValue(score?.score.total_score, 1)}</strong>
              <em>{score?.score.rating ?? '-'}</em>
            </div>
          </div>
          <div className="metric-grid four">
            <Metric label="最新价" value={numberValue(quote.price, 2)} />
            <Metric label={daily.latest_volume_unit === 'shares' ? '日成交量（股）' : '日成交量（原单位）'} value={numberValue(daily.latest_volume, 0)} />
            <Metric label="涨跌幅" value={`${numberValue(quote.pct_change, 2)}%`} />
            <Metric label="20日收益" value={`${numberValue(daily.return_20d, 2)}%`} />
            <Metric label="ROE" value={`${numberValue(financial.roe, 2)}%`} />
          </div>
          {coverage ? <p className="quality-coverage-note">
            {coverageLabels[String(coverage.status)]}；已观察 {numberValue(coverage.observed_day_count, 0)} 日，
            从窗口起点连续观测至 {textValue(coverage.continuous_observed_through)}。
            {missingObservationDays.length > 0 ? ` 缺观测：${missingObservationDays.join('、')}。` : ''}
            {unknownCalendarDays.length > 0 ? ` 日历未核：${unknownCalendarDays.length}日。` : ''}
            {' 此项仅核行情行是否存在，不证明可交易或其他字段完整。'}
          </p> : null}
          {dailyProduct?.pause_reason ? <p className="quality-coverage-note">
            产品暂停推进，保留最后可信发布：{textValue(dailyProduct.pause_reason)}
          </p> : null}
          <SourceBadges sources={profile?.source_summary} />
          <div className="scope-inline-meta">
            <strong>{'\u5b87\u5b99\u4f5c\u7528\u57df'}</strong>
            <span>{universeScopeStatusLabel(score?.scope_status ?? undefined)}</span>
            <small>{score?.universe_snapshot_id ?? 'scope_missing'}</small>
          </div>
        </article>
        {financialBoundary?.is_boundary && (
          <article className="panel stock-boundary-panel" aria-label="个股财务数据边界">
            <div className="panel-title split">
              <span>
                <ShieldAlert size={18} />
                <h2>个股财务数据边界</h2>
              </span>
              <span className="panel-title-note">不参与评分</span>
            </div>
            <p className="quality-coverage-note">
              已确认 {financialBoundary.cell_count} 个字段单元属于该股票的数据边界，本次不生成伪造分数，也不影响其他股票的聚合结果。
            </p>
            <div className="stock-boundary-cells">
              {financialBoundary.cells.map((cell, index) => (
                <div className="scope-inline-meta" key={`${cell.report_period}-${cell.field}-${index}`}>
                  <strong>{cell.report_period || '-'}</strong>
                  <span>{cell.field || '-'}</span>
                  <small>核验 {String(cell.last_checked_at || cell.evidence?.verified_at || '-')}</small>
                </div>
              ))}
            </div>
          </article>
        )}
        {qdcDomains && (
          <article className="panel stock-qdc-five-domains-panel" aria-label="QDC 5 域原生事实">
            <div className="panel-title split">
              <span>
                <Database size={18} />
                <h2>QDC 5 域原生事实</h2>
              </span>
              <span className="panel-title-note">
                {factScore?.score.score_version ?? 'stock_fact_rule_v3'} · {textValue(factScore?.score.time_mode, 'current_revision')}
              </span>
            </div>
            <div className="scope-inline-meta">
              <strong>行情交易日</strong>
              <span>{textValue(factScore?.score.trade_date ?? quote.trade_date, '-')}</span>
              <strong>平台更新水位</strong>
              <span>{textValue(factScore?.score.platform_updated_at, '-')}</span>
              {factScore?.score.weights_renormalized && (
                <span>ADR-02 局部缺失已重归一化（{factScore.score.available_dimension_count ?? '-'}/{factScore.score.total_dimension_count ?? 4} 维，不填 0）</span>
              )}
              <small>估值/主力/财务均为当前修订版（current_revision），非历史公告时点版；新文本影响不改量化总分。</small>
            </div>
            <div className="metric-grid four">
              <Metric label="收盘价 / 复权因子" value={`${numberValue(qdcPrice?.close, 2)} / ${numberValue(qdcPrice?.hfq_factor, 4)}`} />
              <Metric label="当日成交额（元）" value={formatCnyYuan(qdcPrice?.amount_yuan)} />
              <Metric label="5日/20日/60日(后复权)" value={`${numberValue(qdcPrice?.return_5d_hfq_pct, 2)}% / ${numberValue(qdcPrice?.return_20d_hfq_pct, 2)}% / ${numberValue(qdcPrice?.return_60d_hfq_pct, 2)}%`} />
              <Metric label="20日年化波动率" value={`${numberValue(qdcPrice?.volatility_20d_pct, 2)}%`} />
            </div>
            <div className="metric-grid four">
              <Metric label="PE_TTM / PB（current_revision）" value={`${numberValue(qdcValuation?.pe_ttm, 2)} / ${numberValue(qdcValuation?.pb, 2)}`} />
              <Metric label="流通市值" value={formatCnyYuan(qdcValuation?.circulating_market_cap)} />
              <Metric label="自算流通换手率" value={`${numberValue(qdcValuation?.circulating_turnover_pct, 2)}%`} />
              <Metric label="主力净流入（超大+大单）" value={`${formatCnyYuan(qdcMainflow?.main_net_amount)} (${numberValue(qdcMainflow?.main_net_ratio, 2)}%)`} />
            </div>
            <div className="metric-grid four">
              <Metric label="近5日主力净流入" value={`${formatCnyYuan(qdcMainflow?.main_net_amount_5d_sum)} (均 ${numberValue(qdcMainflow?.main_net_ratio_5d_avg, 2)}%)`} />
              <Metric label="财务报告期 / 公告日" value={`${textValue(qdcFinancial?.report_period, '-')} / ${textValue(qdcFinancial?.notice_date, '-')}`} />
              <Metric label="加权ROE / 毛利率 / 净利率" value={`${numberValue(qdcFinancial?.weighted_roe_pct, 2)}% / ${numberValue(qdcFinancial?.sales_gross_margin_pct, 2)}% / ${numberValue(qdcFinancial?.sales_net_margin_pct, 2)}%`} />
              <Metric label="营收同比 / 归母净利同比 / 负债率" value={`${numberValue(qdcFinancial?.total_operating_revenue_yoy_pct, 2)}% / ${numberValue(qdcFinancial?.parent_netprofit_yoy_pct, 2)}% / ${numberValue(qdcFinancial?.debt_to_assets_pct, 2)}%`} />
            </div>
            <div className="scope-inline-meta">
              <strong>交易约束与风险状态</strong>
              <span>{qdcRiskLabel(qdcRisk?.risk_status)}</span>
              <span>ST：{qdcRisk?.is_st ? '是' : '否'}</span>
              <span>停牌：{qdcRisk?.is_suspended ? '是' : '否'}</span>
              <span>涨停/跌停：{qdcRisk?.close_limit_up ? '涨停' : qdcRisk?.close_limit_down ? '跌停' : '否'}</span>
              {Array.isArray(qdcRisk?.risk_flags) && qdcRisk.risk_flags.length > 0 && (
                <small>风险标记：{(qdcRisk.risk_flags as string[]).join('、')}</small>
              )}
            </div>
          </article>
        )}
        {!qdcDomains && (
          <FactEvidencePanel
            stockCode={textValue(profile?.symbol, symbol)}
            tradeDate={observationDate || researchContext?.snapshotDate}
            initialData={factScore?.fact_evidence ?? null}
            loadWhenMissing={false}
          />
        )}
        <article className="panel stock-fact-score-panel">
          <div className="panel-title split">
            <span>
              <CheckCircle2 size={18} />
              <h2>事实融合评分</h2>
            </span>
            <span className="panel-title-note">{factScore?.score.score_version ?? '未计算'}</span>
          </div>
          {factScore?.score ? (
            <>
              <div className="metric-grid four">
                <Metric label="事实融合分" value={numberValue(factScore.score.total_score, 1)} />
                <Metric label="评级" value={textValue(factScore.score.rating)} />
                <Metric label="质量" value={textValue(factScore.score.source_quality?.quality_status ?? factScore.score.quality_status, '-')} />
                <Metric label="事实日" value={textValue(factScore.fact_evidence?.trade_date ?? factScore.score.trade_date, '-')} />
              </div>
              {factScore.score.formula && <p className="panel-copy"><b>计算公式：</b>{factScore.score.formula}</p>}
              {factScore.score.methodology && <p className="panel-copy"><b>口径：</b>{factScore.score.methodology}</p>}
              <FactCoverageSummaryPanel
                summary={(factScore.score.source_quality?.fact_coverage as FactCoverageSummary | undefined) ?? null}
                title="评分使用的事实覆盖"
              />
              <FactorTable factors={factScore.score.factors ?? []} />
              {factScore.score.missing_items?.length ? (
                <p className="quality-coverage-note">缺失因子：{factScore.score.missing_items.join('、')}。公司行动与海外事实目前只作为上下文证据，不改变总分。</p>
              ) : (
                <p className="quality-coverage-note">当前版本只使用有明确规则的历史事实；公司行动与海外事实已保留在上下文中，待映射和变化窗口完善后再参与评分。</p>
              )}
            </>
          ) : (
            <p className="muted">事实融合评分暂不可用。</p>
          )}
        </article>
        <article className="panel">
          <div className="panel-title split">
            <span>
              <ShieldCheck size={18} />
              <h2>评分解释</h2>
            </span>
            <div className="action-row">
              <button type="button" disabled={!score || score.score.total_score == null || evidenceSaving} onClick={onPersistEvidence}>
                <Database size={15} />
                {evidenceSaving ? '保存中' : '保存证据链'}
              </button>
            </div>
          </div>
          <FactorTable factors={score?.score.factors ?? []} />
          <EvidencePanel
            summary={evidence}
            detail={evidenceDetail}
            title="证据明细"
            emptyText="保存证据链后可查看每个因子的来源与贡献。"
          />
        </article>
        <article className="panel stock-alpha-panel">
          <div className="panel-title split">
            <span>
              <Activity size={18} />
              <h2>研究适配分（规则）</h2>
            </span>
            <span className="panel-title-note">L4 · {alphaScore?.score.score_version ?? '未计算'}</span>
          </div>
          {alphaScore ? (
            <>
              <div className="metric-grid four">
                <Metric label="研究适配分" value={numberValue(alphaScore.score.total_score, 1)} />
                <Metric label="评级" value={textValue(alphaScore.score.rating)} />
                <Metric label="质量" value={textValue(alphaScore.score.source_quality?.quality_status, '-')} />
                <Metric label="产业链节点" value={textValue(alphaScore.context?.chain_node_name, '未匹配')} />
              </div>
              <FactorTable factors={alphaScore.score.factors ?? []} />
              {alphaScore.score.missing_items?.length ? (
                <p className="quality-coverage-note">缺失项：{alphaScore.score.missing_items.join('、')}。当前分数只适合研究排序，不等同于交易信号。</p>
              ) : null}
            </>
          ) : (
            <p className="muted">请选择已映射的研究节点，且确保当日输入可用。</p>
          )}
        </article>
        </>}
        {section === 'signals' && <article className="panel stock-signal-panel">
          <div className="panel-title split">
            <span>
              <Target size={18} />
              <h2>交易可执行性</h2>
            </span>
            <span className="panel-title-note">L5 · 研究提示</span>
          </div>
          {tradeSignal ? (
            <>
              <div className="metric-grid four">
                <Metric label="执行性总分" value={numberValue(tradeSignal.signal.total_score, 1)} />
                <Metric label="行动标签" value={textValue(tradeSignal.signal.action_label, '-')} />
                <Metric label="数据质量" value={textValue(tradeSignal.signal.quality_status, '-')} />
                <Metric label="版本" value={textValue(tradeSignal.signal.score_version, '-')} />
              </div>
              <p className="quality-coverage-note">{textValue(tradeSignal.signal.action_reason, '暂无行动建议')}。该标签只用于研究分层，不是买卖指令。</p>
              <FactorTable factors={tradeSignal.signal.factors ?? []} />
          {tradeSignal.signal.missing_items?.length ? (
                <p className="quality-coverage-note">缺失因子：{tradeSignal.signal.missing_items.join('、')}。</p>
              ) : null}
              {(() => {
                const constraints = tradeSignal.constraints ?? tradeSignal.signal.constraints;
                if (!constraints) {
                  return <p className="quality-coverage-note">交易约束检查尚未返回。</p>;
                }
                return (
                  <div className="trade-constraints-panel">
                    <div className="trade-constraints-header">
                      <strong>交易约束检查</strong>
                      <span className={`constraint-status ${constraints.status}`}>
                        {constraints.is_executable === true ? '可执行' : constraints.is_executable === false ? '不可执行' : '待核验'} · {tradeConstraintStatusLabel(constraints.status)}
                      </span>
                    </div>
                    <div className="constraint-check-list">
                      {constraints.checks.map((check) => (
                        <div className={`constraint-check-row ${check.status}`} key={check.check_id}>
                          <span>{check.label}</span>
                          <strong>{tradeConstraintStatusLabel(check.status)}</strong>
                          <small>观测：{constraintObservedText(check.observed)} · 规则：{check.rule}</small>
                        </div>
                      ))}
                    </div>
                    <p className="quality-coverage-note">{constraints.disclaimer}</p>
                  </div>
                );
              })()}
              {tradeReview ? (
                <TradeSignalReviewPanel review={tradeReview} />
              ) : (
                <p className="quality-coverage-note">暂无动作历史复盘数据。</p>
              )}
            </>
          ) : (
            <p className="muted">当前暂无交易可执行性结果。</p>
          )}
        </article>}
      </DataState>
    </section>
  );
}

function FactorTable({ factors, compact = false }: { factors: Array<Record<string, unknown> | import('./api/client').ScoreFactorV2>; compact?: boolean }) {
  if (!factors.length) {
    return <p className="muted">暂无评分因子</p>;
  }
  return (
    <div className={compact ? 'factor-table compact' : 'factor-table'}>
      {factors.map((factor, index) => {
        const meta = compact
          ? `权重 ${percentValue(Number(factor.weight) * 100, 1)}`
          : `权重 ${percentValue(Number(factor.weight) * 100, 1)} / 贡献 ${numberValue(factor.contribution, 2)} / 来源 ${textValue(factor.source_field)}`;
        return (
          <div className="factor-row" key={`${factor.factor_id}-${index}`}>
            <span>{textValue(factor.label ?? factor.factor_id)}</span>
            <strong>{numberValue(factor.normalized_score ?? factor.score, 1)}</strong>
            <small>{meta}</small>
            {!compact && <em>{textValue(factor.rule)}</em>}
          </div>
        );
      })}
    </div>
  );
}


function NewsPolicyPanel({ feed, catalysts, evidence, evidenceDetail, loading, saving, onRefresh, onPersistEvidence }: {
  feed: NewsPolicyFeed | null;
  catalysts: CatalystEventData | null;
  evidence: StockEvidenceData | null;
  evidenceDetail: ScoreEvidenceDetail | null;
  loading: boolean;
  saving: boolean;
  onRefresh: () => void;
  onPersistEvidence: () => void;
}) {
  const articles = feed?.articles ?? [];
  const catalystEvents = catalysts?.events ?? [];
  const catalystTypeLabels: Record<string, string> = {
    policy: '政策',
    order: '订单',
    earnings: '业绩',
    supply_disruption: '供给',
    price: '价格',
    technology: '技术',
    capital: '资本',
    risk: '风险',
    unknown: '待分类',
  };
  return (
    <article className="panel news-policy-panel" id="workspace-news-policy-panel">
      <div className="panel-title split">
        <span>
          <Activity size={18} />
          <h2>新闻政策</h2>
          <span className="score-chip">{feed?.article_count ?? 0} 条</span>
          {feed?.domain_id && <small className="panel-context-label">当前领域：{feed.domain_id}</small>}
        </span>
        <div className="action-row">
          <button type="button" disabled={loading} onClick={onRefresh}>
            <RefreshCw size={15} />
            {loading ? '刷新中' : '刷新'}
          </button>
          <button type="button" disabled={!feed || saving} onClick={onPersistEvidence}>
            <Database size={15} />
            {saving ? '保存中' : '保存新闻证据'}
          </button>
        </div>
      </div>
      <SourceBadges sources={feed?.source_summary} />
      {!!feed?.raw_article_count && feed.raw_article_count > (feed.relevant_article_count ?? feed.article_count) && (
        <div className="news-relation-note">
          原始新闻源 {feed.raw_article_count} 条，当前领域匹配 {feed.relevant_article_count ?? feed.article_count} 条；未匹配公告不会作为领域催化展示。
        </div>
      )}
      <div className="news-list">
        {articles.slice(0, 6).map((article, index) => (
          <div className="news-row" key={`${article.title}-${index}`}>
            <strong>{article.title || '未命名新闻'}</strong>
            <span>{article.source} · {article.published_at ?? '-'}</span>
            <small>{article.summary || (article.content ? `${article.content.slice(0, 180)}${article.content.length > 180 ? '…' : ''}` : '暂无摘要')}</small>
            {article.content ? (
              <details className="news-row-body">
                <summary>查看原文正文</summary>
                <p>{article.content}</p>
              </details>
            ) : null}
            <em>{article.matched_terms?.length ? article.matched_terms.join(' / ') : '未匹配关键词'}</em>
          </div>
        ))}
        {!articles.length && feed?.raw_article_count ? (
          <p className="muted">当前领域暂无匹配的新闻政策，原始新闻源仍有 {feed.raw_article_count} 条。</p>
        ) : !articles.length ? <p className="muted">暂无新闻政策数据</p> : null}
      </div>
      <div className="catalyst-event-block">
        <div className="catalyst-event-head">
          <strong>结构化催化</strong>
          <small>{catalystEvents.length ? `已识别 ${catalystEvents.length} 条` : '尚未生成'}</small>
        </div>
        <div className="catalyst-event-list">
          {catalystEvents.slice(0, 5).map((event: CatalystEvent) => (
            <div className="catalyst-event-row" key={event.event_id}>
              <div>
                <span className={`catalyst-direction catalyst-${event.direction}`}>{event.direction === 'positive' ? '正向' : event.direction === 'negative' ? '负向' : event.direction === 'mixed' ? '混合' : '中性'}</span>
                <strong>{event.title || '未命名事件'}</strong>
              </div>
              <small>{catalystTypeLabels[event.event_type] || event.event_type} · {event.event_date} · 影响 {numberValue(event.impact_score, 1)}</small>
              <em>{event.theme_id || event.domain_id || '待关联'} · 置信度 {numberValue(event.confidence, 0)}%</em>
            </div>
          ))}
          {!catalystEvents.length && <p className="muted">点击“生成每日分析快照”后，这里显示事件类型、方向、影响分和关联对象。</p>}
        </div>
      </div>
      <EvidencePanel
        summary={evidence}
        detail={evidenceDetail}
        title="新闻政策证据明细"
        emptyText="保存新闻证据后可查看来源、发布时间、匹配关键词和领域关联。"
        maxRows={8}
      />
    </article>
  );
}


function TradeSignalReviewPanel({ review }: { review: TradeSignalReviewData }) {
  const latest = review.snapshots.slice(-6).reverse();
  const averageFor = (bucket: TradeSignalReviewData['by_action'][number], horizon: number, field: 'average_forward_return_pct' | 'average_max_drawdown_pct' | 'average_excess_return_pct' | 'benchmark_win_rate_pct') =>
    bucket.horizons[String(horizon)]?.[field];
  return (
    <div className="trade-review-panel">
      <div className="trade-constraints-header">
        <strong>动作历史复盘</strong>
        <span className={`constraint-status ${review.coverage_status}`}>{review.settled_count}/{review.review_count} 已结算</span>
      </div>
      {review.by_action.length ? (
        <div className="trade-review-summary">
          {review.by_action.map((bucket) => (
            <div className="trade-review-summary-row" key={bucket.action_label}>
              <strong>{bucket.action_label}</strong>
              <span>{bucket.snapshot_count} 次</span>
              <small>T+5 {numberValue(averageFor(bucket, 5, 'average_forward_return_pct'))}% · T+5 超额 {numberValue(averageFor(bucket, 5, 'average_excess_return_pct'))}% · 胜率 {numberValue(averageFor(bucket, 5, 'benchmark_win_rate_pct'))}%</small>
            </div>
          ))}
        </div>
      ) : null}
      <div className="trade-review-list">
        <div className="trade-review-row header"><span>信号日</span><span>动作</span><span>T+5</span><span>T+10</span><span>T+20</span></div>
        {latest.map((snapshot) => (
          <div className="trade-review-row" key={snapshot.snapshot_id}>
            <span>{snapshot.snapshot_date}</span>
            <strong>{textValue(snapshot.action_label, '-')}</strong>
            {[5, 10, 20].map((horizon) => {
              const row = snapshot.horizons.find((item) => item.horizon_days === horizon);
              return <span key={horizon}>{row?.forward_return_pct == null ? '待结算' : `${numberValue(row.forward_return_pct)}%`}</span>;
            })}
          </div>
        ))}
      </div>
      <p className="quality-coverage-note">收益按信号日后的首个有效开盘价入场，使用原始价格；未结算周期不计入平均收益。</p>
    </div>
  );
}

function TradeSignalSummaryPanel({ summary, cohorts, domains, themes, filters, onChangeFilters, onPickStock }: {
  summary: TradeSignalSummaryData | null;
  cohorts: TradeSignalReviewCohortData | null;
  domains: DomainListItem[];
  themes: ThemeSummary[];
  filters: ResearchFilterState;
  onChangeFilters: (patch: Partial<ResearchFilterState>) => void;
  onPickStock: (symbol: string, context?: StockResearchContext) => void;
}) {
  const availableHorizons = summary?.horizon_days ?? [];
  const horizon = filters.horizonDays || availableHorizons[0] || 5;
  const data = summary?.by_horizon[String(horizon)];
  const cohortRows = (cohorts?.cohorts ?? []).filter((row) => row.horizon_days === horizon).slice(0, 8);
  const groups = [
    { title: '按动作', rows: data?.by_action ?? [] },
    { title: '按领域', rows: data?.by_domain ?? [] },
    { title: '按题材', rows: data?.by_theme ?? [] },
    { title: '按个股', rows: data?.by_stock ?? [] },
  ];
  return (
    <article className="panel trade-signal-summary-panel">
      <div className="trade-signal-filter-bar">
        <label>
          <span>领域</span>
          <select value={filters.domainId} onChange={(event) => onChangeFilters({ domainId: event.target.value, themeId: '', chainNodeId: '' })}>
            <option value="">全部领域</option>
            {domains.map((domain) => <option key={domain.domain_id} value={domain.domain_id}>{domain.name}</option>)}
          </select>
        </label>
        <label>
          <span>题材</span>
          <select value={filters.themeId} onChange={(event) => onChangeFilters({ themeId: event.target.value })}>
            <option value="">全部题材</option>
            {themes.map((theme) => <option key={theme.theme_id} value={theme.theme_id}>{theme.theme_name}</option>)}
          </select>
        </label>
        <label>
          <span>动作</span>
          <select value={filters.actionLabel} onChange={(event) => onChangeFilters({ actionLabel: event.target.value })}>
            <option value="">全部动作</option>
            {['observe', 'track', 'research', 'candidate', 'avoid'].map((label) => <option key={label} value={label}>{label}</option>)}
          </select>
        </label>
        <label>
          <span>信号日</span>
          <input type="date" value={filters.snapshotDate} onChange={(event) => onChangeFilters({ snapshotDate: event.target.value })} />
        </label>
        <label>
          <span>复盘周期</span>
          <select value={horizon} onChange={(event) => onChangeFilters({ horizonDays: Number(event.target.value) })}>
            {(availableHorizons.length ? availableHorizons : [5, 10, 20]).map((item) => <option key={item} value={item}>T+{item}</option>)}
          </select>
        </label>
        {(filters.domainId || filters.themeId || filters.actionLabel || filters.snapshotDate || filters.chainNodeId || filters.recognitionMode || filters.startDate || filters.endDate) && (
          <button type="button" className="quiet-button" onClick={() => onChangeFilters({ domainId: '', themeId: '', actionLabel: '', snapshotDate: '', chainNodeId: '', recognitionMode: '', startDate: '', endDate: '' })}>清空筛选</button>
        )}
      </div>
      <div className="panel-title split">
        <span>
          <Target size={18} />
          <h2>组合级动作信号统计 · T+{horizon}</h2>
        </span>
      </div>
      {!summary || !data || data.overall.review_count === 0 ? (
        <p className="muted">T+{horizon} 暂无已落库的动作复盘。完成该周期的个股复盘后，这里会按领域、题材和个股汇总。</p>
      ) : (
        <>
          <div className="metric-grid four trade-signal-summary-metrics">
            <Metric label="复盘行数" value={String(data.overall.review_count)} />
            <Metric label="结算覆盖" value={`${data.overall.settled_count}/${data.overall.review_count} · ${percentValue(data.overall.coverage_pct)}`} />
            <Metric label="平均收益" value={percentValue(data.overall.average_forward_return_pct)} />
            <Metric label="平均超额" value={percentValue(data.overall.average_excess_return_pct)} />
          </div>
          <div className="trade-signal-summary-groups">
            {groups.map((group) => (
              <section key={group.title} className="trade-signal-summary-group">
                <strong>{group.title}</strong>
                {group.rows.slice(0, 6).map((row) => (
                  <div className="trade-signal-summary-row" key={row.key}>
                    <span title={row.key}>{row.label}</span>
                    <small>{row.settled_count}/{row.review_count} · 收益 {percentValue(row.average_forward_return_pct)} · 超额 {percentValue(row.average_excess_return_pct)}</small>
                  </div>
                ))}
                {!group.rows.length && <small className="muted">暂无数据</small>}
              </section>
            ))}
          </div>
          <section className="trade-signal-cohort-section">
            <div className="trade-signal-cohort-title">
              <strong>T+{horizon} 信号日组合复盘</strong>
              <small>未结算成员保留现金，贡献按目标成员数计算</small>
            </div>
            {cohortRows.length ? (
              <div className="trade-signal-cohort-list">
                <div className="trade-signal-cohort-row header">
                  <span>信号日 / 题材</span>
                  <span>状态</span>
                  <span>组合收益</span>
                  <span>超额</span>
                  <span>主要贡献</span>
                </div>
                {cohortRows.map((row) => {
                  const top = row.top_contributors[0];
                  const explanation = row.explanation;
                  return (
                    <React.Fragment key={row.cohort_key}>
                      <div className="trade-signal-cohort-row">
                        <span title={`${row.domain_id} / ${row.theme_id}`}>
                          <strong>{row.snapshot_date}</strong> · {textValue(row.theme_id)} / {textValue(row.action_label)}
                        </span>
                        <span>{row.settled_count}/{row.member_count} · {row.status}</span>
                        <span className={signedClass(row.portfolio_return_pct)}>{percentValue(row.portfolio_return_pct)}</span>
                        <span className={signedClass(row.excess_return_pct)}>{percentValue(row.excess_return_pct)}</span>
                        <span title={top ? `${top.stock_code} ${top.stock_name ?? ''}` : undefined}>
                          {top ? (
                            <button
                              type="button"
                              className="text-action"
                              onClick={() => onPickStock(top.stock_code, {
                                domainId: row.domain_id ?? undefined,
                                themeId: row.theme_id ?? undefined,
                                snapshotDate: row.snapshot_date ?? undefined,
                                actionLabel: row.action_label ?? undefined,
                                cohortKey: row.cohort_key,
                                contributionPctPoints: top.contribution_pct_points,
                                forwardReturnPct: top.forward_return_pct,
                              })}
                            >
                              {top.stock_code} {textValue(top.stock_name, '')}
                            </button>
                          ) : '-'}
                        </span>
                      </div>
                      {explanation && (
                        <details className="trade-signal-explanation">
                          <summary>
                            <span className={`explanation-severity ${explanation.verdict.severity}`}>{explanation.verdict.label}</span>
                            <span>{explanation.verdict.summary}</span>
                          </summary>
                          <div className="trade-signal-explanation-body">
                            <div className="trade-signal-rule-list">
                              {explanation.rules.map((rule) => (
                                <div className="trade-signal-rule" key={rule.rule_id}>
                                  <strong>{rule.label}</strong>
                                  <span>{rule.status === 'hit' ? '命中' : rule.status === 'not_hit' ? '未命中' : '不可用'}</span>
                                  <small>阈值：{rule.threshold} · 观测：{textValue(rule.observed, '暂无')} · {rule.rationale}</small>
                                </div>
                              ))}
                            </div>
                            {explanation.risk_flags.length > 0 && (
                              <div className="trade-signal-risk-list">
                                <strong>风险提示</strong>
                                {explanation.risk_flags.map((flag) => <small key={flag.rule_id}>{flag.label}：{flag.rationale}</small>)}
                              </div>
                            )}
                          </div>
                        </details>
                      )}
                    </React.Fragment>
                  );
                })}
              </div>
            ) : <p className="muted">当前周期暂无信号日组合记录。</p>}
          </section>
          <p className="quality-coverage-note">仅统计已落库的动作复盘；未结算行不进入收益均值，超额和胜率仅在基准可比时计算。</p>
        </>
      )}
    </article>
  );
}

function MarketEnvironmentPanel({ data }: { data: MarketEnvironmentData | null }) {
  const latest = data?.latest;
  const factors = latest?.factor_breakdown ?? [];
  const missingCount = factors.filter((factor) => factor.missing).length;
  return (
    <article className="panel market-environment-panel">
      <div className="panel-title split">
        <span>
          <ShieldCheck size={18} />
          <h2>市场环境判断</h2>
          <span className={`state-chip state-${latest?.quality_status ?? 'unknown'}`}>
            {latest?.quality_status === 'passed' ? '完整' : latest ? '部分数据' : '等待快照'}
          </span>
        </span>
        <div className="market-environment-head-meta">
          <span>{latest?.trade_date ?? '暂无日期'}</span>
          <span>{latest?.score_version ?? '未生成'}</span>
        </div>
      </div>
      {!latest ? (
        <p className="muted">完成一次每日分析快照后，这里会显示市场风险偏好、可交易环境和缺失数据。</p>
      ) : (
        <>
          <div className="market-environment-summary">
            <div>
              <small>当前环境</small>
              <strong>{latest.regime_label}</strong>
            </div>
            <div>
              <small>综合评分</small>
              <strong>{numberValue(latest.total_score, 1)}<em>/100</em></strong>
            </div>
            <div>
              <small>数据置信度</small>
              <strong>{numberValue(latest.confidence, 0)}<em>%</em></strong>
            </div>
            <div>
              <small>待补数据</small>
              <strong>{missingCount}<em> 个维度</em></strong>
            </div>
          </div>
          <div className="market-environment-factor-grid">
            {factors.map((factor) => (
              <details className={factor.missing ? 'market-environment-factor is-missing' : 'market-environment-factor'} key={factor.factor_id}>
                <summary>
                  <span>{factor.label ?? factor.factor_id}</span>
                  <strong>{numberValue(factor.score, 1)}</strong>
                </summary>
                <div>
                  <span>权重 {numberValue((factor.weight ?? 0) * 100, 0)}%</span>
                  <span>贡献 {numberValue(factor.contribution, 1)}</span>
                  <span>{factor.missing ? '当前缺少必要数据，暂按中性分记录' : '已纳入当前判断'}</span>
                </div>
              </details>
            ))}
          </div>
          <p className="market-environment-note">
            评分只用于研究排序和风险提示；指数趋势缺失时不会用其他数据冒充，后续信号生成会尊重该质量状态。
          </p>
        </>
      )}
    </article>
  );
}



function universeScopeStatusLabel(status: string | undefined) {
  if (status === 'scope_missing') return '\u672a\u7ed1\u5b9a';
  if (status === 'scope_not_found') return '\u5feb\u7167\u4e0d\u5b58\u5728';
  if (status === 'scope_not_completed') return '\u5feb\u7167\u672a\u5b8c\u6210';
  if (status === 'resolved') return '\u5df2\u89e3\u6790';
  return status || '-';
}




function App() {
  const [objectResearch] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    return {id: params.get('object_id'), asOf: params.get('as_of') || new Date().toISOString()};
  });
  const [view, setView] = useState<ViewKey>(() => researchViewFromUrl());
  const [section, setSection] = useState<SectionKey>(() => readSectionFromUrl(researchViewFromUrl()));
  const [researchFilters, setResearchFilters] = useState<ResearchFilterState>(() => readResearchFiltersFromUrl());
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [audit, setAudit] = useState<AuditLatestResponse | null>(null);
  const [job, setJob] = useState<AuditJob | null>(null);
  const [historyQuality, setHistoryQuality] = useState<HistoryQualityOverview | null>(null);
  const [historyCoverage, setHistoryCoverage] = useState<HistoryQualityCoverage | null>(null);
  const [marketContextQuality, setMarketContextQuality] = useState<MarketContextQuality | null>(null);
  const [marketContextJobs, setMarketContextJobs] = useState<MarketContextAuditJob[]>([]);
  const [marketContextJobLoading, setMarketContextJobLoading] = useState(false);
  const [marketContextJobError, setMarketContextJobError] = useState<string | null>(null);
  const [marketContextRepairJobs, setMarketContextRepairJobs] = useState<MarketContextRepairJob[]>([]);
  const [marketContextRepairLoading, setMarketContextRepairLoading] = useState(false);
  const [marketContextRepairError, setMarketContextRepairError] = useState<string | null>(null);
  const [sourceProbeCandidates, setSourceProbeCandidates] = useState<MarketContextSourceProbeCandidate[]>([]);
  const [sourceProbeJobs, setSourceProbeJobs] = useState<MarketContextSourceProbeJob[]>([]);
  const [sourceProbeLoading, setSourceProbeLoading] = useState(false);
  const [sourceProbeError, setSourceProbeError] = useState<string | null>(null);
  const [sourceBaselines, setSourceBaselines] = useState<MarketContextSourceBaseline[]>([]);
  const [sourceBaselineLoading, setSourceBaselineLoading] = useState(false);
  const [sourceBaselineError, setSourceBaselineError] = useState<string | null>(null);
  const [universeCoverage, setUniverseCoverage] = useState<UniverseCoverage | null>(null);
  const [universeJobs, setUniverseJobs] = useState<UniverseBackfillJob[]>([]);
  const [universeLoading, setUniverseLoading] = useState(false);
  const [universeError, setUniverseError] = useState<string | null>(null);
  const [historyStateJobs, setHistoryStateJobs] = useState<HistoryStateBackfillJob[]>([]);
  const [historyStateLoading, setHistoryStateLoading] = useState(false);
  const [historyStateError, setHistoryStateError] = useState<string | null>(null);
  const [dailyUpdateJobs, setDailyUpdateJobs] = useState<DailyUniverseUpdateJob[]>([]);
  const [dailyUpdateQuality, setDailyUpdateQuality] = useState<DailyUniverseUpdateQuality | null>(null);
  const [dailyUpdateScanJobs, setDailyUpdateScanJobs] = useState<DailyUniverseQualityScanJob[]>([]);
  const [dailyUpdateScanLoading, setDailyUpdateScanLoading] = useState(false);
  const [dailyUpdateScanError, setDailyUpdateScanError] = useState<string | null>(null);
  const [dailyUpdateLoading, setDailyUpdateLoading] = useState(false);
  const [dailyUpdateError, setDailyUpdateError] = useState<string | null>(null);
  const [universeScopeId, setUniverseScopeId] = useState('');
  const [universeScope, setUniverseScope] = useState<UniverseScope | null>(null);
  const [universeScopeLoading, setUniverseScopeLoading] = useState(false);
  const [universeMarketMetric, setUniverseMarketMetric] = useState<UniverseMarketMetric | null>(null);
  const [universeMarketMetricLoading, setUniverseMarketMetricLoading] = useState(false);
  const [universeMarketMetricSaving, setUniverseMarketMetricSaving] = useState(false);
  const [backtestReadiness, setBacktestReadiness] = useState<BacktestReadiness | null>(null);
  const [backtestReadinessLoading, setBacktestReadinessLoading] = useState(false);
  const [backtestBenchmarkCoverage, setBacktestBenchmarkCoverage] = useState<BacktestBenchmarkCoverage | null>(null);
  const [backtestBenchmarkCoverageLoading, setBacktestBenchmarkCoverageLoading] = useState(false);
  const [backtestBenchmarkCoverageError, setBacktestBenchmarkCoverageError] = useState<string | null>(null);
  const [backtestLimitFactCoverage, setBacktestLimitFactCoverage] = useState<BacktestLimitFactCoverage | null>(null);
  const [backtestLimitFactLoading, setBacktestLimitFactLoading] = useState(false);
  const [backtestLimitFactError, setBacktestLimitFactError] = useState<string | null>(null);
  const [backtestOrderFacts, setBacktestOrderFacts] = useState<BacktestOrderFactCollection | null>(null);
  const [backtestOrderFactLoading, setBacktestOrderFactLoading] = useState(false);
  const [backtestOrderFactError, setBacktestOrderFactError] = useState<string | null>(null);
  const [backtestOrderSourceProbe, setBacktestOrderSourceProbe] = useState<BacktestOrderSourceProbe | null>(null);
  const [backtestOrderSourceProbeLoading, setBacktestOrderSourceProbeLoading] = useState(false);
  const [backtestOrderSourceProbeError, setBacktestOrderSourceProbeError] = useState<string | null>(null);
  const [backtestRun, setBacktestRun] = useState<BacktestRun | null>(null);
  const [backtestHistoricalRuns, setBacktestHistoricalRuns] = useState<BacktestRunSummary[]>([]);
  const [backtestHistoricalRunsLoading, setBacktestHistoricalRunsLoading] = useState(false);
  const [backtestHistoricalRunsError, setBacktestHistoricalRunsError] = useState<string | null>(null);
  const [backtestBulkBackfillJob, setBacktestBulkBackfillJob] = useState<BacktestBulkDailyBackfillJob | null>(null);
  const [backtestBulkBackfillLoading, setBacktestBulkBackfillLoading] = useState(false);
  const [backtestBulkBackfillError, setBacktestBulkBackfillError] = useState<string | null>(null);
  const [selectedBacktestRunId, setSelectedBacktestRunId] = useState('');
  const [backtestAnalytics, setBacktestAnalytics] = useState<BacktestAnalytics | null>(null);
  const [backtestAnalyticsLoading, setBacktestAnalyticsLoading] = useState(false);
  const [backtestAnalyticsError, setBacktestAnalyticsError] = useState<string | null>(null);
  const [backtestIndustryAttribution, setBacktestIndustryAttribution] = useState<BacktestIndustryAttribution | null>(null);
  const [backtestIndustryAttributionLoading, setBacktestIndustryAttributionLoading] = useState(false);
  const [backtestIndustryAttributionError, setBacktestIndustryAttributionError] = useState<string | null>(null);
  const [backtestIndustryCurve, setBacktestIndustryCurve] = useState<BacktestIndustryCurve | null>(null);
  const [backtestIndustryCurveLoading, setBacktestIndustryCurveLoading] = useState(false);
  const [backtestIndustryCurveError, setBacktestIndustryCurveError] = useState<string | null>(null);
  const [backtestLoading, setBacktestLoading] = useState(false);
  const [backtestError, setBacktestError] = useState<string | null>(null);
  const [backtestEntryDate, setBacktestEntryDate] = useState('2026-06-15');
  const [backtestEndDate, setBacktestEndDate] = useState('2026-07-15');
  const [backtestPricingMode, setBacktestPricingMode] = useState<'hfq' | 'raw'>('hfq');
  const [backtestBenchmarkCode, setBacktestBenchmarkCode] = useState('000300.XSHG');
  const [backtestSymbolsText, setBacktestSymbolsText] = useState('600519,000001');
  const [backtestCostModel, setBacktestCostModel] = useState<'zero' | 'simple_bps_v1'>('zero');
  const [backtestBuyCostBps, setBacktestBuyCostBps] = useState(0);
  const [backtestSellCostBps, setBacktestSellCostBps] = useState(0);
  const [backtestSlippageBps, setBacktestSlippageBps] = useState(0);
  const [backtestExecutionConstraintModel, setBacktestExecutionConstraintModel] = useState<'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2'>('a_share_fact_check_v2');
  const [historyQualityLoading, setHistoryQualityLoading] = useState(false);
  const historyQualityRequest = useRef({ running: false, revision: 0 });
  const [historyQualityError, setHistoryQualityError] = useState<string | null>(null);
  const [replayReadiness, setReplayReadiness] = useState<HistoricalReplayReadiness | null>(null);
  const [replayReadinessLoading, setReplayReadinessLoading] = useState(false);
  const [replayReadinessError, setReplayReadinessError] = useState<string | null>(null);
  const [historicalScoringLinkageReplay, setHistoricalScoringLinkageReplay] = useState<HistoricalScoringLinkageReplay | null>(null);
  const [historicalResearchEventLinkage, setHistoricalResearchEventLinkage] = useState<HistoricalResearchEventLinkage | null>(null);
  const [historyCalendarFeedback, setHistoryCalendarFeedback] = useState<string | null>(null);
  const [coverageGapJobs, setCoverageGapJobs] = useState<CoverageGapJob[]>([]);
  const [coverageGapLoading, setCoverageGapLoading] = useState(false);
  const [pipelineRun, setPipelineRun] = useState<PipelineRun | null>(null);
  const [pipelineLoading, setPipelineLoading] = useState(false);
  const [dailyCloseoutRefreshToken, setDailyCloseoutRefreshToken] = useState(0);
  const [schedulerRuntime, setSchedulerRuntime] = useState<SchedulerRuntime | null>(null);
  const [snapshot, setSnapshot] = useState<MarketSnapshot | null>(null);
  const [marketEnvironment, setMarketEnvironment] = useState<MarketEnvironmentData | null>(null);
  const [marketEvidence, setMarketEvidence] = useState<StockEvidenceData | null>(null);
  const [marketEvidenceDetail, setMarketEvidenceDetail] = useState<ScoreEvidenceDetail | null>(null);
  const [marketEvidenceSaving, setMarketEvidenceSaving] = useState(false);
  const [newsFeed, setNewsFeed] = useState<NewsPolicyFeed | null>(null);
  const newsRequestSeq = useRef(0);
  const [catalystEvents, setCatalystEvents] = useState<CatalystEventData | null>(null);
  const [newsEvidence, setNewsEvidence] = useState<StockEvidenceData | null>(null);
  const [newsEvidenceDetail, setNewsEvidenceDetail] = useState<ScoreEvidenceDetail | null>(null);
  const [newsLoading, setNewsLoading] = useState(false);
  const [newsEvidenceSaving, setNewsEvidenceSaving] = useState(false);
  const [domains, setDomains] = useState<DomainListItem[]>([]);
  const [selectedDomain, updateSelectedDomain] = useState('');
  const [domainError, setDomainError] = useState<string | null>(null);
  const [overview, setOverview] = useState<DomainOverview | null>(null);
  const domainOverviewRequestSeq = useRef(0);
  const [themes, setThemes] = useState<ThemeSummary[]>([]);
  const [chainOpportunities, setChainOpportunities] = useState<ChainOpportunity[]>([]);
  const [chainOpportunityError, setChainOpportunityError] = useState<string | null>(null);
  const [chainOpportunityLoading, setChainOpportunityLoading] = useState(false);
  const [selectedChainNode, setSelectedChainNode] = useState('');
  const [selectedTheme, setSelectedTheme] = useState('');
  const [themeDetail, setThemeDetail] = useState<ThemeDetail | null>(null);
  const [themeError, setThemeError] = useState<string | null>(null);
  const [themeEvidence, setThemeEvidence] = useState<StockEvidenceData | null>(null);
  const [themeEvidenceDetail, setThemeEvidenceDetail] = useState<ScoreEvidenceDetail | null>(null);
  const [themeEvidenceSaving, setThemeEvidenceSaving] = useState(false);
  const [themeDynamicLoading, setThemeDynamicLoading] = useState(false);
  const [themeScoreHistory, setThemeScoreHistory] = useState<ThemeScoreHistory | null>(null);
  const [themeStageHistory, setThemeStageHistory] = useState<ThemeStageHistory | null>(null);
  const themeDetailRequestSeq = useRef(0);
  const [researchEvents, setResearchEvents] = useState<ResearchEventSummary[]>([]);
  const [selectedResearchEvent, setSelectedResearchEvent] = useState(() => researchEventIdFromUrl());
  const [researchDetail, setResearchDetail] = useState<ResearchEventDetail | null>(null);
  const [researchProjectChain, setResearchProjectChain] = useState<ResearchProjectChain | null>(null);
  const [researchProjectChainLoading, setResearchProjectChainLoading] = useState(false);
  const [researchProjectChainError, setResearchProjectChainError] = useState<string | null>(null);
  const [researchExplanation, setResearchExplanation] = useState<ResearchEventExplanation | null>(null);
  const [researchReviewSummary, setResearchReviewSummary] = useState<ResearchReviewSummary | null>(null);
  const [researchReviewSummaryLoading, setResearchReviewSummaryLoading] = useState(false);
  const [researchReviewSummaryError, setResearchReviewSummaryError] = useState<string | null>(null);
  const [researchSimilarCases, setResearchSimilarCases] = useState<ResearchSimilarCasesData | null>(null);
  const [researchSimilarCasesLoading, setResearchSimilarCasesLoading] = useState(false);
  const [researchSimilarCasesError, setResearchSimilarCasesError] = useState<string | null>(null);
  const [researchObservationPoints, setResearchObservationPoints] = useState<ResearchObservationPointsData | null>(null);
  const [researchObservationPointsLoading, setResearchObservationPointsLoading] = useState(false);
  const [researchObservationPointsError, setResearchObservationPointsError] = useState<string | null>(null);
  const [researchExplanationLoading, setResearchExplanationLoading] = useState(false);
  const [researchExplanationError, setResearchExplanationError] = useState<string | null>(null);
  const [researchAiReport, setResearchAiReport] = useState<ResearchEventAiReport | null>(null);
  const [researchAiReportLoading, setResearchAiReportLoading] = useState(false);
  const [researchAiReportError, setResearchAiReportError] = useState<string | null>(null);
  const [researchAiReportGenerating, setResearchAiReportGenerating] = useState(false);
  const [researchAiReportFeedbackSaving, setResearchAiReportFeedbackSaving] = useState(false);
  const [researchAiReportFeedbackError, setResearchAiReportFeedbackError] = useState<string | null>(null);
  const [researchSampleReadiness, setResearchSampleReadiness] = useState<ResearchSampleReadiness | null>(null);
  const [researchSampleReadinessLoading, setResearchSampleReadinessLoading] = useState(false);
  const [researchSampleReadinessError, setResearchSampleReadinessError] = useState<string | null>(null);
  const [researchLoading, setResearchLoading] = useState(false);
  const [researchError, setResearchError] = useState<string | null>(null);
  const [researchComparison, setResearchComparison] = useState<ResearchComparisonData | null>(null);
  const [researchDomainComparison, setResearchDomainComparison] = useState<ResearchDomainComparisonData | null>(null);
  const [researchRecognitionComparison, setResearchRecognitionComparison] = useState<ResearchRecognitionComparisonData | null>(null);
  const [researchComparisonMatrix, setResearchComparisonMatrix] = useState<ResearchComparisonMatrixData | null>(null);
  const [researchEventComparison, setResearchEventComparison] = useState<ResearchEventComparisonData | null>(null);
  const [researchStability, setResearchStability] = useState<ResearchStabilitySummary | null>(null);
  const [tradeSignalSummary, setTradeSignalSummary] = useState<TradeSignalSummaryData | null>(null);
  const [tradeSignalCohorts, setTradeSignalCohorts] = useState<TradeSignalReviewCohortData | null>(null);
  const [tradeSignalLinkCohorts, setTradeSignalLinkCohorts] = useState<TradeSignalReviewCohort[]>([]);
  const [researchSaving, setResearchSaving] = useState(false);
  const [researchSettlementLoading, setResearchSettlementLoading] = useState(false);
  const [researchSettlementError, setResearchSettlementError] = useState<string | null>(null);
  const [researchSettlementBatchProgress, setResearchSettlementBatchProgress] = useState<ResearchSettlementBatchProgress | null>(null);
  const [researchEventDate, setResearchEventDate] = useState(todayDateValue());
  const [loading, setLoading] = useState({ boot: true, domain: false, theme: false, stock: false });
  const [error, setError] = useState<string | null>(null);
  const handleStockLoadingChange = useCallback((nextLoading: boolean) => {
    setLoading((prev) => ({ ...prev, stock: nextLoading }));
  }, []);
  const {
    dailyBrief,
    dailyBriefDate,
    dailyBriefLoading,
    dailyBriefError,
    setDailyBriefError,
    dailyBriefComment,
    dailyBriefCommentLoading,
    dailyBriefCommentError,
    dailyBriefResearchPreview,
    dailyBriefResearchPreviewLoading,
    dailyBriefResearchPreviewError,
    loadDailyBrief,
    refreshDailyBrief,
    selectDailyBriefDate,
    generateDailyBriefComment,
    previewResearchFromDailyBrief,
  } = useDailyBriefState({
    selectedDomain,
    universeScopeId,
    researchEventTimeFromDate,
  });
  const initialStockContext = useMemo(() => readStockResearchContextFromUrl(), []);
  const {
    stockSymbol,
    setStockSymbol,
    stockSelectedCode,
    setStockSelectedCode,
    stockSearchCandidates,
    setStockSearchCandidates,
    stockSearchLoading,
    stockSearchError,
    setStockSearchError,
    stockError,
    setStockError,
    stockProfile,
    stockChainNodeId,
    stockNodeOptions,
    stockScore,
    stockFactScore,
    stockAlphaScore,
    stockTradeSignal,
    stockTradeReview,
    stockResearchContext,
    setStockResearchContext,
    stockObservationDate,
    setStockObservationDate,
    stockEvidence,
    stockEvidenceDetail,
    evidenceSaving,
    loadStock,
    changeStockChainNode,
    changeStockInput,
    changeStockObservationDate,
    saveStockEvidence,
  } = useStockResearchState({
    selectedDomain,
    universeScopeId,
    initialContext: initialStockContext,
    todayDateValue,
    onStockLoadingChange: handleStockLoadingChange,
    onGlobalError: setError,
  });

  function refreshTradeSignalLinkCohorts() {
    fetchTradeSignalReviewCohorts()
      .then((result) => setTradeSignalLinkCohorts(result.data?.cohorts ?? []))
      .catch(() => setTradeSignalLinkCohorts([]));
  }

  function refreshBacktestHistory() {
    setBacktestHistoricalRunsLoading(true);
    setBacktestHistoricalRunsError(null);
    fetchStaticBacktests({ limit: 50 })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取历史回测列表失败');
        }
        setBacktestHistoricalRuns(result.data.runs ?? []);
      })
      .catch((err: Error) => setBacktestHistoricalRunsError(err.message))
      .finally(() => setBacktestHistoricalRunsLoading(false));
  }

  useEffect(() => {
    let active = true;
    fetchHealth().then(result => { if (active) setHealth(result); })
      .catch((err: Error) => { if (active) setError(err.message); });
    fetchDomains()
      .then((domainsResult) => {
        if (!active) return;
        if (!domainsResult.ok) throw new Error(domainsResult.error || '读取领域列表失败');
        const domainRows = domainsResult.data ?? [];
        setDomains(domainRows);
        const preferredDomain = researchFilters.domainId && domainRows.some((domain) => domain.domain_id === researchFilters.domainId)
          ? researchFilters.domainId
          : domainRows[0]?.domain_id;
        if (preferredDomain) {
          setSelectedDomain(preferredDomain);
        }
      })
      .catch((err: Error) => { if (active) setError(err.message); })
      .finally(() => { if (active) setLoading((prev) => ({ ...prev, boot: false })); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    const failed = (err: Error) => { if (active) setError(err.message); };
    fetchMarketSnapshot(undefined, 'choice/sector').then(result => { if (active) setSnapshot(result.data); }).catch(failed);
    fetchMarketEnvironment().then(result => { if (active) setMarketEnvironment(result.data); }).catch(failed);
    fetchLatestMarketSnapshotEvidence().then(result => { if (active) setMarketEvidenceDetail(result.data); }).catch(failed);
    fetchResearchEvents(100).then(result => {
      if (!active) return;
      const rows = result.data?.events ?? [];
      setResearchEvents(rows);
      if (rows[0]?.research_event_id) setSelectedResearchEvent(rows[0].research_event_id);
    }).catch(failed);
    return () => { active = false; };
  }, []);

  const legacyAdminLoadedRef = useRef(false);
  const loadLegacyAdminData = useCallback(() => {
    if (legacyAdminLoadedRef.current) return;
    legacyAdminLoadedRef.current = true;
    const failed = (err: Error) => setHistoryQualityError(err.message);
    fetchLatestAudit().then((result) => setAudit(result)).catch(failed);
    fetchLatestAuditJob().then((result) => setJob(result.data)).catch(failed);
    fetchCoverageGapJobs(20).then((result) => setCoverageGapJobs(result.data?.jobs ?? [])).catch(failed);
    refreshMarketContextAuditJobs();
    refreshMarketContextRepairJobs();
    refreshSourceProbeCandidates();
    refreshSourceProbeJobs();
    refreshSourceBaselines();
    refreshUniverseCoverage();
    refreshHistoryStateJobs();
    refreshDailyUpdates();
    refreshDailyQualityScans();
  }, []);

  function startQdcSync(domains?: string[]) {
    if (pipelineLoading) return;
    setPipelineLoading(true);
    setError(null);
    startQdcPlatformSync({ domains })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '触发 QDC 增量同步失败');
        }
        setPipelineRun(result.data);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setPipelineLoading(false));
  }

  function startQdcEod(options: QdcEodUpdateOptions) {
    if (pipelineLoading) return;
    setPipelineLoading(true);
    setError(null);
    startQdcEodUpdate(options)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '触发今日盘后一键更新失败');
        }
        setPipelineRun(result.data);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setPipelineLoading(false));
  }

  useEffect(() => {
    if (view !== 'admin') return;
    let active = true;
    const failed = (err: Error) => { if (active) setHistoryQualityError(err.message); };
    fetchSchedulerStatus().then(result => {
      if (!active) return;
      setPipelineRun(result.data?.active_run ?? result.data?.latest_run ?? null);
      setSchedulerRuntime(result.data?.runtime ?? null);
    }).catch(failed);
    return () => { active = false; };
  }, [view]);

  useEffect(() => {
    refreshBacktestHistory();
  }, []);

  useEffect(() => {
    refreshResearchSampleReadiness();
  }, []);

  useEffect(() => {
    refreshUniverseScope('');
  }, []);

  useEffect(() => {
    const activeJob = isActiveJob(job) ? job : null;
    if (!activeJob) return undefined;
    const timer = window.setInterval(() => {
      fetchAuditJob(activeJob.job_id)
        .then((jobResult) => {
          setJob(jobResult.data);
          if (jobResult.data?.status === 'succeeded') {
            fetchLatestAudit().then((auditResult) => setAudit(auditResult));
          }
        })
        .catch((err: Error) => setError(err.message));
    }, 2500);
    return () => window.clearInterval(timer);
  }, [job?.job_id, job?.status]);

  useEffect(() => {
    const activeGapJob = coverageGapJobs.some((job) => job.status === 'queued' || job.status === 'running');
    if (!activeGapJob) return undefined;
    const timer = window.setInterval(() => {
      fetchCoverageGapJobs(20)
        .then((result) => {
          const nextJobs = result.data?.jobs ?? [];
          setCoverageGapJobs(nextJobs);
          if (!nextJobs.some((job) => job.status === 'queued' || job.status === 'running')) {
            invalidateHistoryQuality();
            fetchMarketEnvironment().then((environmentResult) => setMarketEnvironment(environmentResult.data)).catch(() => undefined);
          }
        })
        .catch((err: Error) => setHistoryQualityError(err.message));
    }, 2500);
    return () => window.clearInterval(timer);
  }, [coverageGapJobs.map((job) => job.job_id + ':' + job.status).join('|')]);

  useEffect(() => {
    const activeUniverseJob = universeJobs.some((job) => job.status === 'queued' || job.status === 'running');
    if (!activeUniverseJob) return undefined;
    const timer = window.setInterval(() => {
      refreshUniverseCoverage();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [universeJobs.map((job) => job.job_id + ':' + job.status).join('|')]);

  useEffect(() => {
    const activeHistoryStateJob = historyStateJobs.some((job) => job.status === 'queued' || job.status === 'running');
    if (!activeHistoryStateJob) return undefined;
    const timer = window.setInterval(() => {
      refreshHistoryStateJobs();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [historyStateJobs.map((job) => job.job_id + ':' + job.status).join('|')]);

  useEffect(() => {
    const activeDailyJob = dailyUpdateJobs.some((job) => job.status === 'queued' || job.status === 'running');
    if (!activeDailyJob) return undefined;
    const timer = window.setInterval(() => {
      refreshDailyUpdates();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [dailyUpdateJobs.map((job) => job.job_id + ':' + job.status).join('|')]);

  useEffect(() => {
    const activeMarketContextJob = marketContextJobs.some((job) => job.status === 'queued' || job.status === 'running');
    if (!activeMarketContextJob) return undefined;
    const timer = window.setInterval(() => {
      refreshMarketContextAuditJobs();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [marketContextJobs.map((job) => job.job_id + ':' + job.status).join('|')]);

  useEffect(() => {
    const activeMarketContextRepairJob = marketContextRepairJobs.some((job) => job.status === 'queued' || job.status === 'running');
    if (!activeMarketContextRepairJob) return undefined;
    const timer = window.setInterval(() => {
      refreshMarketContextRepairJobs();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [marketContextRepairJobs.map((job) => job.job_id + ':' + job.status).join('|')]);

  useEffect(() => {
    const activeSourceProbeJob = sourceProbeJobs.some((job) => job.status === 'queued' || job.status === 'running');
    if (!activeSourceProbeJob) return undefined;
    const timer = window.setInterval(() => {
      refreshSourceProbeJobs();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [sourceProbeJobs.map((job) => job.job_id + ':' + job.status).join('|')]);

  useEffect(() => {
    const activeScanJob = dailyUpdateScanJobs.some((job) => (
      job.status === 'queued' ||
      job.status === 'running' ||
      ['queued', 'running'].includes(qualityScanRetryStatus(job))
    ));
    if (!activeScanJob) return undefined;
    const timer = window.setInterval(() => {
      refreshDailyQualityScans();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [dailyUpdateScanJobs.map(qualityScanActivityKey).join('|')]);

  useEffect(() => {
    const activeRun = pipelineRun?.status === 'queued' || pipelineRun?.status === 'running';
    if (!pipelineRun?.run_id || !activeRun) return undefined;
    const timer = window.setInterval(() => {
      fetchSchedulerRun(pipelineRun.run_id)
        .then((result) => {
          setPipelineRun(result.data);
          if (result.data && !['queued', 'running'].includes(result.data.status)) {
            invalidateHistoryQuality();
            if (String(result.data.config?.profile ?? '') === 'historical_replay') {
              refreshTradeSignalLinkCohorts();
              loadResearchEvents(false);
            }
            if (String(result.data.config?.profile ?? '') === 'daily_closeout') {
              loadDailyBrief();
              setDailyCloseoutRefreshToken((current) => current + 1);
            }
          }
        })
        .catch((err: Error) => setError(err.message));
    }, 2500);
    return () => window.clearInterval(timer);
  }, [pipelineRun?.run_id, pipelineRun?.status]);

  useEffect(() => {
    const requestSeq = ++domainOverviewRequestSeq.current;
    setOverview(null);
    setThemes([]);
    setSelectedTheme('');
    setChainOpportunities([]);
    setSelectedChainNode('');
    setDomainError(null);
    setChainOpportunityError(null);
    if (!selectedDomain) {
      setLoading((prev) => ({ ...prev, domain: false }));
      setChainOpportunityLoading(false);
      return;
    }
    setLoading((prev) => ({ ...prev, domain: true }));
    setChainOpportunityLoading(true);
    Promise.all([
      fetchDomainOverview(selectedDomain),
      fetchDomainThemes(selectedDomain),
      fetchChainOpportunities(selectedDomain, 200),
    ])
      .then(([overviewResult, themesResult, opportunityResult]) => {
        if (requestSeq !== domainOverviewRequestSeq.current) return;
        setOverview(overviewResult.data);
        const nextThemes = themesResult.data?.themes ?? [];
        setThemes(nextThemes);
        setSelectedTheme((current) => nextThemes.some((theme) => theme.theme_id === current) ? current : nextThemes[0]?.theme_id ?? '');
        if (!opportunityResult.ok) {
          throw new Error(opportunityResult.error || '读取产业链机会评分失败');
        }
        const nextOpportunities = opportunityResult.data?.opportunities ?? [];
        setChainOpportunities(nextOpportunities);
        setSelectedChainNode((current) => nextOpportunities.some((item) => item.node_id === current) ? current : nextOpportunities[0]?.node_id ?? '');
        setResearchFilters((current) => {
          if (current.domainId !== selectedDomain) return current;
          const themeValid = !current.themeId || nextThemes.some((theme) => theme.theme_id === current.themeId);
          const nodeValid = !current.chainNodeId || nextOpportunities.some((item) => item.node_id === current.chainNodeId);
          if (themeValid && nodeValid) return current;
          return {
            ...current,
            themeId: themeValid ? current.themeId : '',
            chainNodeId: nodeValid ? current.chainNodeId : '',
          };
        });
      })
      .catch((err: Error) => {
        if (requestSeq !== domainOverviewRequestSeq.current) return;
        setDomainError(err.message);
        setChainOpportunityError(err.message);
        setError(err.message);
      })
      .finally(() => {
        if (requestSeq !== domainOverviewRequestSeq.current) return;
        setLoading((prev) => ({ ...prev, domain: false }));
        setChainOpportunityLoading(false);
      });
    return () => { domainOverviewRequestSeq.current++; };
  }, [selectedDomain]);

  useEffect(() => {
    const requestSeq = ++themeDetailRequestSeq.current;
    if (!selectedDomain || !selectedTheme) {
      setThemeDetail(null);
      setThemeEvidence(null);
      setThemeEvidenceDetail(null);
      setThemeError(null);
      return;
    }
    setLoading((prev) => ({ ...prev, theme: true }));
    setThemeError(null);
    setThemeDetail(null);
    setThemeEvidence(null);
    setThemeEvidenceDetail(null);
    setThemeScoreHistory(null);
    setThemeStageHistory(null);
    Promise.all([
      fetchThemeDetail(selectedDomain, selectedTheme, false, false, true, dailyBriefDate || undefined),
      fetchLatestThemeBottleneckEvidence(selectedDomain, selectedTheme),
      fetchThemeScoreHistory(selectedDomain, selectedTheme, 90, universeScopeId || undefined),
      fetchThemeStageHistory(selectedDomain, selectedTheme, 90, universeScopeId || undefined),
    ])
      .then(([detailResult, evidenceResult, historyResult, stageResult]) => {
        if (requestSeq !== themeDetailRequestSeq.current) return;
        setThemeDetail(detailResult.data);
        setThemeEvidenceDetail(evidenceResult.data);
        setThemeScoreHistory(historyResult.data);
        setThemeStageHistory(stageResult.data);
      })
      .catch((err: Error) => {
        if (requestSeq === themeDetailRequestSeq.current) setError(err.message);
      })
      .finally(() => {
        if (requestSeq === themeDetailRequestSeq.current) {
          setLoading((prev) => ({ ...prev, theme: false }));
        }
      });
  }, [selectedDomain, selectedTheme, universeScopeId, dailyBriefDate]);

  useEffect(() => {
    const url = new URL(window.location.href);
    if (view === 'research' && selectedResearchEvent) {
      url.searchParams.set('research_event_id', selectedResearchEvent);
    } else {
      url.searchParams.delete('research_event_id');
    }
    window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`);
  }, [view, selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchDetail(null);
      setResearchProjectChain(null);
      setResearchProjectChainError(null);
      setResearchExplanation(null);
      setResearchReviewSummary(null);
      setResearchReviewSummaryError(null);
      setResearchAiReport(null);
      setResearchAiReportFeedbackError(null);
      return;
    }
    setResearchLoading(true);
    setResearchError(null);
    fetchResearchEvent(selectedResearchEvent)
      .then((result) => setResearchDetail(result.data))
      .catch((err: Error) => setResearchError(err.message))
      .finally(() => setResearchLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchProjectChain(null);
      setResearchProjectChainError(null);
      return;
    }
    let active = true;
    setResearchProjectChainLoading(true);
    setResearchProjectChainError(null);
    fetchResearchEventChain(selectedResearchEvent)
      .then((result) => {
        if (!active) return;
        if (!result.ok || !result.data) throw new Error(result.error || '读取研究项目产业链失败');
        setResearchProjectChain(result.data);
      })
      .catch((err: Error) => {
        if (active) {
          setResearchProjectChain(null);
          setResearchProjectChainError(err.message);
        }
      })
      .finally(() => {
        if (active) setResearchProjectChainLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchExplanation(null);
      setResearchExplanationError(null);
      return;
    }
    setResearchExplanationLoading(true);
    setResearchExplanationError(null);
    fetchResearchEventExplanation(selectedResearchEvent)
      .then((result) => setResearchExplanation(result.data))
      .catch((err: Error) => setResearchExplanationError(err.message))
      .finally(() => setResearchExplanationLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchReviewSummary(null);
      setResearchReviewSummaryError(null);
      return;
    }
    setResearchReviewSummaryLoading(true);
    setResearchReviewSummaryError(null);
    fetchResearchReviewSummary(selectedResearchEvent)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取统一复盘结论失败');
        setResearchReviewSummary(result.data);
      })
      .catch((err: Error) => setResearchReviewSummaryError(err.message))
      .finally(() => setResearchReviewSummaryLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchSimilarCases(null);
      setResearchSimilarCasesError(null);
      return;
    }
    setResearchSimilarCasesLoading(true);
    setResearchSimilarCasesError(null);
    fetchResearchSimilarCases(selectedResearchEvent, 5)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取历史相似案例失败');
        setResearchSimilarCases(result.data);
      })
      .catch((err: Error) => setResearchSimilarCasesError(err.message))
      .finally(() => setResearchSimilarCasesLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchObservationPoints(null);
      setResearchObservationPointsError(null);
      return;
    }
    setResearchObservationPointsLoading(true);
    setResearchObservationPointsError(null);
    fetchResearchObservationPoints(selectedResearchEvent, 5)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取规则化观察点失败');
        setResearchObservationPoints(result.data);
      })
      .catch((err: Error) => setResearchObservationPointsError(err.message))
      .finally(() => setResearchObservationPointsLoading(false));
  }, [selectedResearchEvent]);

  useEffect(() => {
    if (!selectedResearchEvent) {
      setResearchAiReport(null);
      setResearchAiReportError(null);
      return;
    }
    let active = true;
    setResearchAiReportLoading(true);
    setResearchAiReportError(null);
    setResearchAiReportFeedbackError(null);
    fetchResearchEventAiReport(selectedResearchEvent)
      .then((result) => {
        if (!active) return;
        if (!result.ok) throw new Error(result.error || '研究事件复盘报告加载失败');
        setResearchAiReport(result.data);
      })
      .catch((err: Error) => {
        if (active) setResearchAiReportError(err.message);
      })
      .finally(() => {
        if (active) setResearchAiReportLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedResearchEvent]);

  useEffect(() => {
    setTradeSignalSummary(null);
    setTradeSignalCohorts(null);
    setResearchComparison(null);
    setResearchDomainComparison(null);
    setResearchRecognitionComparison(null);
    setResearchComparisonMatrix(null);
    setResearchEventComparison(null);
    setResearchStability(null);
    const reviewFilters = {
      domainId: view === 'research' ? (researchFilters.domainId || undefined) : (researchFilters.domainId || selectedDomain || undefined),
      themeId: researchFilters.themeId || undefined,
      actionLabel: researchFilters.actionLabel || undefined,
      snapshotDate: researchFilters.snapshotDate || undefined,
    };
    Promise.all([
      fetchTradeSignalReviewSummary(reviewFilters),
      fetchTradeSignalReviewCohorts(reviewFilters),
      fetchResearchComparison({ ...reviewFilters, horizonDays: researchFilters.horizonDays }),
      fetchResearchDomainComparison({
        themeId: reviewFilters.themeId,
        snapshotDate: reviewFilters.snapshotDate,
        horizonDays: researchFilters.horizonDays,
      }),
      fetchResearchRecognitionComparison({
        domainId: reviewFilters.domainId,
        themeId: reviewFilters.themeId,
        snapshotDate: reviewFilters.snapshotDate,
      }),
      fetchResearchComparisonMatrix(reviewFilters),
      fetchResearchEventComparison({
        domainId: reviewFilters.domainId,
        themeId: reviewFilters.themeId,
        actionLabel: reviewFilters.actionLabel,
        chainNodeId: researchFilters.chainNodeId || undefined,
        recognitionMode: researchFilters.recognitionMode || undefined,
        startDate: researchFilters.startDate || undefined,
        endDate: researchFilters.endDate || undefined,
      }),
      fetchResearchStabilitySummary({
        domainId: reviewFilters.domainId,
        themeId: reviewFilters.themeId,
        actionLabel: reviewFilters.actionLabel,
        chainNodeId: researchFilters.chainNodeId || undefined,
        recognitionMode: researchFilters.recognitionMode || undefined,
        decisionChainStatus: researchFilters.decisionChainStatus || undefined,
        startDate: researchFilters.startDate || undefined,
        endDate: researchFilters.endDate || undefined,
        asOfDate: researchFilters.asOfDate || undefined,
      }),
    ])
      .then(([summaryResult, cohortResult, comparisonResult, domainComparisonResult, recognitionComparisonResult, comparisonMatrixResult, eventComparisonResult, stabilityResult]) => {
        setTradeSignalSummary(summaryResult.data);
        setTradeSignalCohorts(cohortResult.data);
        setResearchComparison(comparisonResult.data);
        setResearchDomainComparison(domainComparisonResult.data);
        setResearchRecognitionComparison(recognitionComparisonResult.data);
        setResearchComparisonMatrix(comparisonMatrixResult.data);
        setResearchEventComparison(eventComparisonResult.data);
        setResearchStability(stabilityResult.data);
      })
      .catch(() => {
        setTradeSignalSummary(null);
        setTradeSignalCohorts(null);
        setResearchComparison(null);
        setResearchDomainComparison(null);
        setResearchRecognitionComparison(null);
        setResearchComparisonMatrix(null);
        setResearchEventComparison(null);
        setResearchStability(null);
      });
  }, [view, selectedDomain, researchFilters.domainId, researchFilters.themeId, researchFilters.actionLabel, researchFilters.snapshotDate, researchFilters.chainNodeId, researchFilters.recognitionMode, researchFilters.decisionChainStatus, researchFilters.startDate, researchFilters.endDate, researchFilters.asOfDate, researchFilters.horizonDays]);

  useEffect(() => {
    refreshTradeSignalLinkCohorts();
  }, []);

  useEffect(() => {
    const snapshotDate = String(universeScope?.snapshot?.as_of_date ?? '');
    if (snapshotDate) {
      setBacktestEndDate((previous) => previous && previous >= snapshotDate ? previous : snapshotDate);
    } else {
      setBacktestEndDate('');
    }
    setBacktestRun(null);
    setBacktestAnalytics(null);
    setBacktestAnalyticsError(null);
    setBacktestIndustryAttribution(null);
    setBacktestIndustryAttributionError(null);
    setBacktestIndustryCurve(null);
    setBacktestIndustryCurveError(null);
    setBacktestError(null);
  }, [universeScopeId, universeScope?.snapshot?.as_of_date]);


  function saveDynamicThemeScoreSnapshot() {
    if (!selectedDomain || !selectedTheme) return;
    setThemeDynamicLoading(true);
    setError(null);
    persistThemeScoreSnapshot(selectedDomain, selectedTheme, 5, universeScopeId || null)
      .then((result) => {
        const data = result.data;
        if (data?.theme) {
          setThemeDetail((previous) => previous ? { ...previous, theme: data.theme, dynamic_score_requested: true } : previous);
        }
        setThemeScoreHistory(data?.history ?? null);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setThemeDynamicLoading(false));
  }

  function loadNewsPolicy(domainId = selectedDomain) {
    const requestSeq = ++newsRequestSeq.current;
    setNewsFeed(null);
    setCatalystEvents(null);
    setNewsEvidenceDetail(null);
    setNewsEvidenceSaving(false);
    setNewsLoading(Boolean(domainId));
    setError(null);
    setNewsEvidence(null);
    if (!domainId) return;
    Promise.all([fetchNewsPolicyFeed(domainId, undefined, 12), fetchLatestNewsPolicyEvidence(domainId)])
      .then(([feedResult, evidenceResult]) => {
        if (requestSeq !== newsRequestSeq.current) return;
        setNewsFeed(feedResult.data);
        setNewsEvidenceDetail(evidenceResult.data);
      })
      .catch((err: Error) => {
        if (requestSeq !== newsRequestSeq.current) return;
        setThemeError(err.message);
        setError(err.message);
      })
      .finally(() => {
        if (requestSeq === newsRequestSeq.current) setNewsLoading(false);
      });
    fetchCatalystEvents(domainId, 12)
      .then((result) => {
        if (requestSeq === newsRequestSeq.current) setCatalystEvents(result.data);
      })
      .catch(() => {
        if (requestSeq === newsRequestSeq.current) setCatalystEvents(null);
      });
  }

  function selectStockCandidate(candidate: StockSearchItem) {
    const nextObservationDate = todayDateValue();
    const nextFilters = {
      ...researchFilters,
      themeId: '',
      actionLabel: '',
      snapshotDate: '',
      chainNodeId: '',
      recognitionMode: '',
      decisionChainStatus: '',
      startDate: '',
      endDate: '',
      asOfDate: '',
    };
    setStockSymbol(candidate.stock_code);
    setStockSelectedCode(candidate.stock_code);
    setStockSearchCandidates([]);
    setStockSearchError(null);
    setStockError(null);
    setStockResearchContext(null);
    setStockObservationDate(nextObservationDate);
    setSelectedResearchEvent('');
    setResearchFilters(nextFilters);
    setView('research');
    setSection('profile');
    syncResearchUrl('research', nextFilters, undefined, 'profile');
    loadStock(candidate.stock_code, undefined, nextObservationDate, '');
  }

  function setSelectedDomain(domainId: string) {
    if (domainId === selectedDomain) return;
    domainOverviewRequestSeq.current++;
    themeDetailRequestSeq.current++;
    setOverview(null);
    setThemes([]);
    setSelectedTheme('');
    setChainOpportunities([]);
    setSelectedChainNode('');
    setThemeDetail(null);
    setThemeEvidence(null);
    setThemeEvidenceDetail(null);
    setThemeScoreHistory(null);
    setThemeStageHistory(null);
    updateSelectedDomain(domainId);
  }

  function changeView(nextView: ViewKey) {
    const nextFilters = nextView === 'research' && !researchFilters.domainId && selectedDomain
      ? { ...researchFilters, domainId: selectedDomain }
      : researchFilters;
    setView(nextView);
    const nextSection = defaultSections[nextView];
    setSection(nextSection);
    if (nextFilters !== researchFilters) setResearchFilters(nextFilters);
    syncResearchUrl(nextView, nextFilters, undefined, nextSection);
  }

  function changeSection(nextSection: SectionKey) {
    const normalized = normalizeSection(view, nextSection);
    setSection(normalized);
    const stockContext = view === 'research' && (normalized === 'profile' || normalized === 'signals')
      ? (stockResearchContext ?? undefined)
      : undefined;
    syncResearchUrl(view, researchFilters, stockContext, normalized);
  }

  async function handleDomainConfigSaved(domainId: string) {
    try {
      const response = await fetchDomains();
      if (response.data) setDomains(response.data);
    } catch (error) {
      setDomainError(error instanceof Error ? error.message : '领域列表刷新失败');
    }
    setSelectedDomain(domainId);
    // Keep the user on the domain configuration surface after saving.
  }

  function changeResearchFilters(patch: Partial<ResearchFilterState>) {
    const next = { ...researchFilters, ...patch };
    setResearchFilters(next);
    if (next.domainId && next.domainId !== selectedDomain) {
      setSelectedDomain(next.domainId);
    }
    syncResearchUrl('research', next, undefined, section);
  }

  function openResearch(filters: Partial<ResearchFilterState>, options: { preserveSelectedEvent?: boolean } = {}) {
    const next = { ...researchFilters, ...filters };
    if (!options.preserveSelectedEvent) setSelectedResearchEvent('');
    setResearchFilters(next);
    if (next.domainId && next.domainId !== selectedDomain) {
      setSelectedDomain(next.domainId);
    }
    setView('research');
    setSection('projects');
    syncResearchUrl('research', next, undefined, 'projects');
  }

  function openDomainWorkspace(domainId: string) {
    if (!domainId) return;
    const nextFilters = {
      ...researchFilters,
      domainId,
      themeId: '',
      actionLabel: '',
      snapshotDate: '',
      chainNodeId: '',
      recognitionMode: '',
      startDate: '',
      endDate: '',
    };
    setSelectedDomain(domainId);
    setSelectedTheme('');
    setSelectedChainNode('');
    setResearchFilters(nextFilters);
    setView('workspace');
    setSection('domain');
    syncResearchUrl('workspace', nextFilters, undefined, 'domain');
  }

  function pickStock(symbol: string, context?: StockResearchContext) {
    if (!symbol) return;
    const nextObservationDate = context?.snapshotDate || todayDateValue();
    if (context?.domainId && context.domainId !== selectedDomain) {
      setSelectedDomain(context.domainId);
    }
    setStockResearchContext(context ?? null);
    setStockObservationDate(nextObservationDate);
    if (context) {
      const next = {
        ...researchFilters,
        domainId: context.domainId ?? researchFilters.domainId,
        themeId: context.themeId ?? researchFilters.themeId,
        actionLabel: context.actionLabel ?? researchFilters.actionLabel,
        snapshotDate: context.snapshotDate ?? researchFilters.snapshotDate,
      };
      setResearchFilters(next);
      setSection('signals');
      syncResearchUrl('research', next, context, 'signals');
    } else {
      setSelectedResearchEvent('');
      setSection('profile');
      syncResearchUrl('research', researchFilters, undefined, 'profile');
    }
    setStockSymbol(symbol);
    setStockSelectedCode(symbol);
    setStockSearchCandidates([]);
    setStockSearchError(null);
    setStockError(null);
    setView('research');
    loadStock(symbol, context?.domainId, nextObservationDate, context?.themeId || '');
  }

  function openBriefTheme(target: BriefThemeTarget) {
    const domainId = target.domain_id || selectedDomain;
    if (domainId && domainId !== selectedDomain) {
      setSelectedDomain(domainId);
    }
    const eventDate = target.snapshot_date || dailyBrief?.trade_date || '';
    if (eventDate) {
      setResearchEventDate(eventDate);
    }
    setSelectedTheme(target.theme_id);
    setView('domain');
    setSection('themes');
    syncResearchUrl('domain', researchFilters, undefined, 'themes');
  }

  function openBriefChainNode(target: BriefChainTarget) {
    const domainId = target.domain_id || selectedDomain;
    if (domainId && domainId !== selectedDomain) {
      setSelectedDomain(domainId);
    }
    setSelectedChainNode(target.node_id);
    setView('domain');
    setSection('monitor');
    syncResearchUrl('domain', researchFilters, undefined, 'monitor');
  }

function openBriefCatalyst(target: BriefCatalystTarget) {
    const domainId = target.domain_id || selectedDomain;
    if (domainId && domainId !== selectedDomain) {
      setSelectedDomain(domainId);
    }
    if (target.theme_id) {
      const eventDate = dailyBrief?.trade_date || '';
      if (eventDate) {
        setResearchEventDate(eventDate);
      }
      setSelectedTheme(target.theme_id);
      setView('domain');
      setSection('themes');
      syncResearchUrl('domain', researchFilters, undefined, 'themes');
      return;
    }
    setView('workspace');
    setSection('domain');
    syncResearchUrl('workspace', researchFilters, undefined, 'domain');
    window.setTimeout(() => {
      document.getElementById('workspace-news-policy-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 0);
  }

  function openBriefExplanationAction(action: DailyBriefExplanationAction) {
    const targetId = String(action.target_id || '');
    const domainId = dailyBrief?.domain_id || selectedDomain;
    if (action.target_type === 'theme' && targetId) {
      openBriefTheme({
        domain_id: domainId,
        theme_id: targetId,
        theme_name: targetId,
        snapshot_date: dailyBrief?.trade_date,
        total_score: 0,
        scope_status: 'resolved',
        stage_changed: false,
      });
      return;
    }
    if (action.target_type === 'chain_node' && targetId) {
      openBriefChainNode({
        domain_id: domainId,
        node_id: targetId,
        node_name: targetId,
        snapshot_date: dailyBrief?.trade_date,
        total_score: 0,
        quality_status: 'passed',
        scope_status: 'resolved',
      });
      return;
    }
    if (action.target_type === 'stock' && targetId) {
      const signal = dailyBrief?.priority_signals.find((item) => item.stock_code === targetId);
      pickStock(targetId, {
        domainId: signal?.domain_id || domainId || undefined,
        themeId: signal?.theme_id || undefined,
        snapshotDate: signal?.snapshot_date || dailyBrief?.trade_date,
        actionLabel: signal?.action_label || undefined,
      });
      return;
    }
    if (action.target_type === 'signal_review') {
      const horizonDays = Number(targetId);
      const context = dailyBrief?.review_hint.primary_context;
      openResearch({
        domainId: context?.domain_id || domainId || undefined,
        themeId: context?.theme_id || dailyBrief?.review_hint.scope.theme_ids[0] || undefined,
        actionLabel: context?.action_label || dailyBrief?.review_hint.scope.action_labels[0] || undefined,
        snapshotDate: '',
        horizonDays: Number.isFinite(horizonDays) && horizonDays > 0 ? horizonDays : researchFilters.horizonDays,
      });
      return;
    }
    if (action.target_type === 'data_quality') {
      setView('admin');
      syncResearchUrl('admin', researchFilters);
      window.setTimeout(() => {
        document.getElementById('source-quality')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, 0);
    }
  }

  function createResearchFromDailyBrief() {
    const theme = dailyBrief?.domain.top_themes[0];
    const domainId = theme?.domain_id || dailyBrief?.domain_id || selectedDomain;
    if (!domainId || !theme?.theme_id || researchSaving) return;
    setResearchSaving(true);
    setDailyBriefError(null);
    createThemeResearchEvent(domainId, theme.theme_id, {
      stock_limit: 5,
      weight_mode: 'equal',
      horizons: [1, 5, 10, 20, 60],
      event_time: researchEventTimeFromDate(dailyBrief?.trade_date || researchEventDate),
      benchmark_symbol: '000300.SH',
      benchmark_name: '沪深300',
      universe_snapshot_id: universeScopeId || null,
      user_note: `从每日简报生成，简报日 ${dailyBrief?.trade_date || researchEventDate}`,
      source_context: {
        source_type: 'daily_brief',
        entry_point: 'daily_research_brief',
        brief_date: dailyBrief?.trade_date || researchEventDate,
        verdict: dailyBrief?.explanation?.verdict?.code || null,
        verdict_label: dailyBrief?.explanation?.verdict?.label || null,
        theme_score: theme.total_score,
        theme_stage: theme.stage_label || null,
        signal_count: dailyBrief?.domain.signal_count ?? 0,
      },
    })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '生成研究事件失败');
        }
        const eventId = result.data.event.research_event_id;
        setResearchDetail(result.data);
        setSelectedResearchEvent(eventId);
        return fetchResearchEvents(100).then((eventsResult) => {
          setResearchEvents(eventsResult.data?.events ?? []);
        openResearch({ domainId, themeId: theme.theme_id, snapshotDate: dailyBrief?.trade_date || researchEventDate }, { preserveSelectedEvent: true });
        });
      })
      .catch((err: Error) => setDailyBriefError(err.message))
      .finally(() => setResearchSaving(false));
  }

  function backToResearch() {
    openResearch({
      domainId: stockResearchContext?.domainId ?? researchFilters.domainId,
      themeId: stockResearchContext?.themeId ?? researchFilters.themeId,
      actionLabel: stockResearchContext?.actionLabel ?? researchFilters.actionLabel,
      snapshotDate: stockResearchContext?.snapshotDate ?? researchFilters.snapshotDate,
    }, { preserveSelectedEvent: true });
  }


  function loadResearchEvents(selectLatest = false) {
    setResearchLoading(true);
    setResearchError(null);
    fetchResearchEvents(100)
      .then((result) => {
        const rows = result.data?.events ?? [];
        setResearchEvents(rows);
        if (selectLatest && rows[0]?.research_event_id) {
          setSelectedResearchEvent(rows[0].research_event_id);
        } else if ((!selectedResearchEvent || !rows.some((row) => row.research_event_id === selectedResearchEvent)) && rows[0]?.research_event_id) {
          setSelectedResearchEvent(rows[0].research_event_id);
        }
        refreshResearchSampleReadiness();
      })
      .catch((err: Error) => setResearchError(err.message))
      .finally(() => setResearchLoading(false));
  }

  function refreshResearchSampleReadiness() {
    setResearchSampleReadinessLoading(true);
    setResearchSampleReadinessError(null);
    fetchResearchSampleReadiness()
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取研究样本准入状态失败');
        setResearchSampleReadiness(result.data);
      })
      .catch((err: Error) => setResearchSampleReadinessError(err.message))
      .finally(() => setResearchSampleReadinessLoading(false));
  }

  function selectResearchEvent(researchEventId: string) {
    setSelectedResearchEvent(researchEventId);
    window.requestAnimationFrame(() => {
      document.getElementById('research-detail-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }

  function openResearchEvent(researchEventId: string, context?: { domainId?: string; themeId?: string; snapshotDate?: string }) {
    if (!researchEventId) return;
    const next = {
      ...researchFilters,
      domainId: context?.domainId || researchFilters.domainId || selectedDomain,
      themeId: context?.themeId || researchFilters.themeId,
      snapshotDate: context?.snapshotDate || researchFilters.snapshotDate,
    };
    setResearchFilters(next);
    if (next.domainId && next.domainId !== selectedDomain) setSelectedDomain(next.domainId);
    setSelectedResearchEvent(researchEventId);
    setView('research');
    setSection('projects');
    syncResearchUrl('research', next, undefined, 'projects');
    window.setTimeout(() => {
      document.getElementById('research-detail-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 0);
  }

  function settleResearchEvent(researchEventId: string) {
    if (!researchEventId || researchSettlementLoading) return;
    setResearchSettlementLoading(true);
    setResearchSettlementError(null);
    settleResearchEventReturns(researchEventId, [5, 10, 20])
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '收益结算失败');
        setResearchDetail({
          event: result.data.event,
          basket: result.data.basket,
          returns: result.data.returns,
        });
        return Promise.all([
          fetchResearchEventExplanation(researchEventId),
          fetchResearchReviewSummary(researchEventId),
        ]).then(([explanationResult, summaryResult]) => {
          setResearchExplanation(explanationResult.data);
          setResearchReviewSummary(summaryResult.data);
          setResearchSimilarCasesLoading(true);
          setResearchSimilarCasesError(null);
          fetchResearchSimilarCases(researchEventId, 5)
            .then((similarResult) => {
              if (!similarResult.ok || !similarResult.data) throw new Error(similarResult.error || '读取历史相似案例失败');
              setResearchSimilarCases(similarResult.data);
            })
            .catch((err: Error) => setResearchSimilarCasesError(err.message))
            .finally(() => setResearchSimilarCasesLoading(false));
          setResearchObservationPointsLoading(true);
          setResearchObservationPointsError(null);
          fetchResearchObservationPoints(researchEventId, 5)
            .then((observationResult) => {
              if (!observationResult.ok || !observationResult.data) throw new Error(observationResult.error || '读取规则化观察点失败');
              setResearchObservationPoints(observationResult.data);
            })
            .catch((err: Error) => setResearchObservationPointsError(err.message))
            .finally(() => setResearchObservationPointsLoading(false));
          loadResearchEvents(false);
          refreshResearchSampleReadiness();
        });
      })
      .catch((err: Error) => setResearchSettlementError(err.message))
      .finally(() => setResearchSettlementLoading(false));
  }

  function settleResearchEventsBatch(researchEventIds: string[]) {
    const eventIds = Array.from(new Set(researchEventIds.filter(Boolean)));
    if (!eventIds.length || researchSettlementLoading || researchSettlementBatchProgress?.running) return;
    if (!window.confirm(`将按当前已保存行情依次重新结算 ${eventIds.length} 条研究事件的 T+5、T+10、T+20。仍然不足的周期会保留为数据不足，确认继续吗？`)) return;

    setResearchSettlementLoading(true);
    setResearchSettlementError(null);
    setResearchSettlementBatchProgress({
      total: eventIds.length,
      completed: 0,
      settled: 0,
      stillIncomplete: 0,
      failed: 0,
      activeEventId: null,
      running: true,
    });

    (async () => {
      let firstError = '';
      for (const eventId of eventIds) {
        setResearchSettlementBatchProgress((previous) => previous ? { ...previous, activeEventId: eventId } : previous);
        try {
          const result = await settleResearchEventReturns(eventId, [5, 10, 20]);
          if (!result.ok || !result.data) throw new Error(result.error || '收益结算失败');
          const fullySettled = result.data.returns.length === 3 && result.data.returns.every((row) => row.status === 'settled');
          setResearchSettlementBatchProgress((previous) => previous ? {
            ...previous,
            completed: previous.completed + 1,
            settled: previous.settled + (fullySettled ? 1 : 0),
            stillIncomplete: previous.stillIncomplete + (fullySettled ? 0 : 1),
          } : previous);
        } catch (error) {
          if (!firstError) firstError = error instanceof Error ? error.message : '收益结算失败';
          setResearchSettlementBatchProgress((previous) => previous ? {
            ...previous,
            completed: previous.completed + 1,
            failed: previous.failed + 1,
          } : previous);
        }
      }
      return firstError;
    })()
      .then((firstError) => {
        if (firstError) setResearchSettlementError(`批量结算完成，但至少有一条请求失败：${firstError}`);
        loadResearchEvents(false);
        if (selectedResearchEvent && eventIds.includes(selectedResearchEvent)) {
          Promise.all([
            fetchResearchEvent(selectedResearchEvent),
            fetchResearchEventExplanation(selectedResearchEvent),
            fetchResearchReviewSummary(selectedResearchEvent),
          ]).then(([detailResult, explanationResult, summaryResult]) => {
            setResearchDetail(detailResult.data);
            setResearchExplanation(explanationResult.data);
            if (summaryResult.ok && summaryResult.data) setResearchReviewSummary(summaryResult.data);
          });
        }
      })
      .catch((error: Error) => setResearchSettlementError(`批量结算完成，但至少有一条请求失败：${error.message}`))
      .finally(() => {
        setResearchSettlementLoading(false);
        setResearchSettlementBatchProgress((previous) => previous ? { ...previous, activeEventId: null, running: false } : previous);
      });
  }

  function generateResearchEventReport() {
    if (!selectedResearchEvent || researchAiReportGenerating) return;
    setResearchAiReportGenerating(true);
    setResearchAiReportError(null);
    generateResearchEventAiReport(selectedResearchEvent)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '研究事件复盘报告生成失败');
        setResearchAiReport(result.data);
      })
      .catch((err: Error) => setResearchAiReportError(err.message))
      .finally(() => setResearchAiReportGenerating(false));
  }

  function submitResearchEventReportFeedback(rating: 'helpful' | 'needs_revision', comment: string) {
    if (!selectedResearchEvent || !researchAiReport || researchAiReportFeedbackSaving) return;
    setResearchAiReportFeedbackSaving(true);
    setResearchAiReportFeedbackError(null);
    submitResearchEventAiReportFeedback(selectedResearchEvent, {
      reportId: researchAiReport.report_id,
      rating,
      comment,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '报告反馈提交失败');
        setResearchAiReport((previous) => previous ? { ...previous, feedback: result.data } : previous);
      })
      .catch((err: Error) => setResearchAiReportFeedbackError(err.message))
      .finally(() => setResearchAiReportFeedbackSaving(false));
  }

  function pushThemeToResearch() {
    if (!selectedDomain || !selectedTheme) return;
    setResearchSaving(true);
    setError(null);
    createThemeResearchEvent(selectedDomain, selectedTheme, {
      stock_limit: 5,
      weight_mode: 'equal',
      horizons: [1, 5, 10, 20, 60],
      event_time: researchEventTimeFromDate(researchEventDate),
      benchmark_symbol: '000300.SH',
      benchmark_name: '沪深300',
      universe_snapshot_id: universeScopeId || null,
      user_note: `从题材详情推送，事件日期 ${researchEventDate || '当前日期'}`,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '创建研究项目失败');
        const eventId = result.data?.event.research_event_id;
        if (result.data) {
          setResearchDetail(result.data);
        }
        if (eventId) {
          setSelectedResearchEvent(eventId);
        }
        return fetchResearchEvents(100);
      })
      .then((result) => {
        setResearchEvents(result.data?.events ?? []);
        openResearch({ domainId: selectedDomain, themeId: selectedTheme, snapshotDate: researchEventDate }, { preserveSelectedEvent: true });
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setResearchSaving(false));
  }


  function saveNewsEvidence() {
    if (!selectedDomain) return;
    const requestSeq = newsRequestSeq.current;
    setNewsEvidenceSaving(true);
    setError(null);
    persistNewsPolicyEvidence(selectedDomain, undefined, 12)
      .then((result) => {
        if (requestSeq !== newsRequestSeq.current) return;
        setNewsFeed(result.data?.feed ?? newsFeed);
        setNewsEvidence(result.data?.evidence ?? null);
        return fetchLatestNewsPolicyEvidence(selectedDomain);
      })
      .then((result) => {
        if (requestSeq === newsRequestSeq.current && result) setNewsEvidenceDetail(result.data);
      })
      .catch((err: Error) => {
        if (requestSeq === newsRequestSeq.current) setError(err.message);
      })
      .finally(() => {
        if (requestSeq === newsRequestSeq.current) setNewsEvidenceSaving(false);
      });
  }

  function saveMarketEvidence() {
    const symbols = snapshot?.watch_quotes?.map((quote) => textValue(quote.stock_code, '')).filter(Boolean) ?? ['000001', '600519', '300750'];
    setMarketEvidenceSaving(true);
    setError(null);
    persistMarketSnapshotEvidence(symbols, 'choice/sector')
      .then((result) => {
        setSnapshot(result.data?.snapshot ?? snapshot);
        setMarketEvidence(result.data?.evidence ?? null);
        return fetchLatestMarketSnapshotEvidence();
      })
      .then((result) => setMarketEvidenceDetail(result.data))
      .catch((err: Error) => setError(err.message))
      .finally(() => setMarketEvidenceSaving(false));
  }

  function saveThemeEvidence() {
    if (!selectedDomain || !selectedTheme) return;
    setThemeEvidenceSaving(true);
    setError(null);
    persistThemeBottleneckEvidence(selectedDomain, selectedTheme)
      .then((result) => {
        setThemeEvidence(result.data?.evidence ?? null);
        return fetchLatestThemeBottleneckEvidence(selectedDomain, selectedTheme);
      })
      .then((result) => setThemeEvidenceDetail(result.data))
      .catch((err: Error) => setError(err.message))
      .finally(() => setThemeEvidenceSaving(false));
  }

  const pipelineRetryLock = useRef(false);
  async function retryPipelineRun() {
    const previous = pipelineRun;
    if (!previous || pipelineLoading || pipelineRetryLock.current || !['partial', 'failed'].includes(previous.status)) return;
    const config = previous.config;
    const scope = [config.start_date, config.end_date].map(value => value ? String(value) : '按原配置').join(' 至 ');
    if (!window.confirm(`将按原任务范围创建新批次，而非仅恢复失败新闻。\n原批次：${previous.run_id}\n日期：${scope}\n模式：${String(config.profile || previous.run_type)}\n任务：${previous.task_names.join('、')}\n可能重新请求数据或模型并产生费用；成功结果按已有规则复用。确认继续？`)) return;
    pipelineRetryLock.current = true;
    setPipelineLoading(true);
    setError(null);
    try {
      const result = await retrySchedulerRun(previous.run_id);
      if (!result.ok || !result.data?.run_id) throw new Error(result.error || '重试未返回新批次');
      setPipelineRun(result.data);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      pipelineRetryLock.current = false;
      setPipelineLoading(false);
    }
  }

  function startPipelineRun(
    tradeDate?: string,
    requestedProfile?: 'core_daily' | 'daily_closeout' | 'legacy',
    requestedTasks?: string[],
    requestedEndDate?: string,
  ) {
    setPipelineRun(null);
    setPipelineLoading(true);
    setError(null);
    const profile = requestedProfile ?? (tradeDate ? 'core_daily' : 'daily_closeout');
    const isAcceptanceRun = profile === 'core_daily';
    const isCustomTaskRun = Boolean(requestedTasks?.length);
    createSchedulerRun({
      fullMarket: isCustomTaskRun ? false : !isAcceptanceRun,
      profile,
      startDate: tradeDate,
      endDate: requestedEndDate ?? tradeDate,
      tasks: requestedTasks ?? (isAcceptanceRun ? ['market_universe_daily_update'] : undefined),
      themeDomainIds: isAcceptanceRun || !selectedDomain ? [] : [selectedDomain],
      themeLimit: isAcceptanceRun ? undefined : 3,
      themeWorkers: isAcceptanceRun ? undefined : 1,
      analysisStockLimit: isAcceptanceRun ? undefined : 5,
      // A normal core_daily full-market run uses the backend's controlled
      // formal-market-breadth default. The acceptance run keeps the explicit
      // switches so its audit intent remains visible in the saved config.
      enforceSourceBaseline: isAcceptanceRun ? true : undefined,
      formalMarketBreadthWrite: isAcceptanceRun ? true : undefined,
      financialMode: isAcceptanceRun ? undefined : 'daily_incremental',
      universeAsOfDate: tradeDate,
      universeDailyDryRun: !isAcceptanceRun,
      universeScanStartDate: tradeDate,
      universeScanEndDate: tradeDate,
      universeScanMaxDates: isAcceptanceRun ? 1 : 31,
    })
      .then((result) => {
        if (result.data) setPipelineRun(result.data);
        if (!result.ok && result.error) setError(result.error);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setPipelineLoading(false));
  }

  function startThemePreview() {
    if (!selectedDomain) {
      setError('\u8bf7\u5148\u9009\u62e9\u4e00\u4e2a\u9886\u57df');
      return;
    }
    setPipelineLoading(true);
    setError(null);
    createSchedulerRun({
      fullMarket: false,
      tasks: ['theme_score_snapshot_update', 'quality_summary'],
      themeDomainIds: [selectedDomain],
      themeLimit: 3,
      themeWorkers: 1,
    })
      .then((result) => {
        if (result.data) setPipelineRun(result.data);
        if (!result.ok && result.error) setError(result.error);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setPipelineLoading(false));
  }


  function startAnalysisSnapshot(replayStartDate?: string, replayEndDate?: string) {
    if (!selectedDomain) {
      setError('\u8bf7\u5148\u9009\u62e9\u4e00\u4e2a\u9886\u57df');
      return;
    }
    setPipelineRun(null);
    setPipelineRun(null);
    setPipelineLoading(true);
    setError(null);
    if (replayStartDate || replayEndDate) {
      if (!replayStartDate || !replayEndDate) {
        setPipelineLoading(false);
        setError('历史回放需要同时填写起始交易日和结束交易日');
        return;
      }
      createSchedulerRun({
        fullMarket: false,
        profile: 'historical_replay',
        startDate: replayStartDate,
        endDate: replayEndDate,
        themeDomainIds: [selectedDomain],
        replayMode: 'strict',
        replayHorizons: [5, 10, 20],
        analysisUniverseSnapshotId: universeScopeId || undefined,
      })
        .then((result) => {
          if (result.data) setPipelineRun(result.data);
          if (!result.ok && result.error) setError(result.error);
        })
        .catch((err: Error) => setError(err.message))
        .finally(() => setPipelineLoading(false));
      return;
    }
    createSchedulerRun({
      fullMarket: false,
      profile: 'analysis_snapshot',
      themeDomainIds: [selectedDomain],
      themeLimit: 3,
      themeWorkers: 1,
      chainNodeLimit: 200,
      analysisStockLimit: 5,
      analysisUniverseSnapshotId: universeScopeId || undefined,
    })
      .then((result) => {
        if (result.data) setPipelineRun(result.data);
        if (!result.ok && result.error) setError(result.error);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setPipelineLoading(false));
  }

  function startHistoricalThemeV2Batch(startDate: string, endDate: string) {
    if (!selectedDomain || !startDate || !endDate) {
      setError('历史批量回填需要先选择领域和完整日期区间');
      return;
    }
    if (startDate > endDate) {
      setError('V2 批量回填起始日不能晚于结束日');
      return;
    }
    setPipelineRun(null);
    setPipelineLoading(true);
    setError(null);
    createHistoricalThemeV2BatchRun({
      startDate,
      endDate,
      domainId: selectedDomain,
      lookbackSessions: 20,
      resume: true,
    })
      .then((result) => {
        if (result.data) setPipelineRun(result.data);
        if (!result.ok && result.error) setError(result.error);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setPipelineLoading(false));
  }

  function startHistoricalAnalysisMaterializationBatch(startDate: string, endDate: string) {
    if (!selectedDomain || !startDate || !endDate) {
      setError('历史四层收口需要先选择领域和完整日期区间');
      return;
    }
    if (startDate > endDate) {
      setError('V2 四层正式物化起始日不能晚于结束日');
      return;
    }
    setPipelineRun(null);
    setPipelineLoading(true);
    setError(null);
    createHistoricalAnalysisMaterializationBatchRun({
      startDate,
      endDate,
      domainId: selectedDomain,
      lookbackSessions: 20,
      resume: true,
    })
      .then((result) => {
        if (result.data) setPipelineRun(result.data);
        if (!result.ok && result.error) setError(result.error);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setPipelineLoading(false));
  }

  function toggleSchedulerRuntime(enabled: boolean) {
    setError(null);
    updateSchedulerRuntime(enabled, 30)
      .then((result) => {
        setSchedulerRuntime(result.data);
        if (!result.ok && result.error) setError(result.error);
      })
      .catch((err: Error) => setError(err.message));
  }

  function createGapRefillJob(row: HistoricalTableQuality) {
    if (!row.table_key || !row.start_date || !row.end_date) {
      setHistoryQualityError('当前覆盖结果没有可用的明确日期范围，无法创建补齐任务');
      return;
    }
    if (!window.confirm('将按当前缺口范围创建一个待执行任务，创建本身不会立即发起外部数据请求。是否继续？')) {
      return;
    }
    setCoverageGapLoading(true);
    setHistoryQualityError(null);
    createCoverageGapJob({
      tableKey: row.table_key,
      startDate: row.start_date,
      endDate: row.end_date,
      market: 'CN_A_SHARE',
    })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '创建补齐任务失败');
        }
        setCoverageGapJobs((previous) => [
          result.data as CoverageGapJob,
          ...previous.filter((job) => job.job_id !== result.data?.job_id),
        ]);
        setHistoryCalendarFeedback('已创建补齐任务：' + result.data.job_id.slice(0, 8) + '。请确认后再执行。');
      })
      .catch((err: Error) => setHistoryQualityError(err.message))
      .finally(() => setCoverageGapLoading(false));
  }

  async function repairDataGap(action: DataGapRepairAction): Promise<DataGapRepairResult> {
    const result = await repairHistoryQualityGap(action.objectKey);
    if (!result.ok || !result.data) {
      const message = result.error || `${action.objectLabel}修复任务启动失败`;
      setHistoryQualityError(message);
      throw new Error(message);
    }
    const repair = result.data;
    if (repair.job_type === 'coverage' && repair.job) {
      setCoverageGapJobs((previous) => [
        repair.job as CoverageGapJob,
        ...previous.filter((job) => job.job_id !== repair.job?.job_id),
      ]);
      setCoverageGapLoading(false);
    }
    if (repair.job_type === 'scheduler' && repair.pipeline_run) {
      setPipelineRun(repair.pipeline_run);
      setPipelineLoading(false);
    }
    setHistoryQualityError(null);
    setHistoryCalendarFeedback(repair.message);
    return {
      message: repair.message,
      jobId: repair.job_id,
      jobType: repair.job_type,
    };
  }

  function repairCloseoutAction(actionId: string) {
    const runId = pipelineRun?.run_id;
    if (!runId || pipelineLoading || !actionId) return;
    setPipelineLoading(true);
    setHistoryQualityError(null);
    repairSchedulerRun(runId, actionId)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '闭环修复任务启动失败');
        setPipelineRun(result.data);
        setHistoryCalendarFeedback(
          result.data.repair_reused
            ? `该修复动作已有任务：${result.data.run_id.slice(0, 8)}，已回读现有任务。`
            : `已启动修复动作：${actionId}。新任务 ${result.data.run_id.slice(0, 8)}。`,
        );
      })
      .catch((err: Error) => setHistoryQualityError(err.message))
      .finally(() => setPipelineLoading(false));
  }

  function createFinancialGapRefillJob(stockCodes: string[] = []) {
    const financial = historyQuality?.financial_coverage;
    const targetedSymbols = Array.from(new Set(stockCodes.map((symbol) => symbol.trim()).filter(Boolean)));
    if (!financial?.universe_ready || (!targetedSymbols.length && !financial.detail_count)) {
      setHistoryQualityError('当前没有可创建的财务报告期缺口');
      return;
    }
    const periods = financial.report_periods
      .map((row) => textValue(row.report_period, ''))
      .filter(Boolean)
      .sort();
    if (!periods.length) {
      setHistoryQualityError('当前没有已到期报告期，无法创建财务补齐任务');
      return;
    }
    const latestFinancialJob = coverageGapJobs.find((job) => job.table_key === 'stock_financial_v2');
    const latestFinancialScope = recordValue(latestFinancialJob?.scope);
    const startPeriod = targetedSymbols.length
      ? textValue(latestFinancialScope?.start_period, periods[0])
      : periods[0];
    const endPeriod = targetedSymbols.length
      ? textValue(latestFinancialScope?.end_period, periods[periods.length - 1])
      : periods[periods.length - 1];
    const confirmMessage = targetedSymbols.length
      ? `将只重试 ${targetedSymbols.length} 只失败股票：${targetedSymbols.join('、')}，并立即进入执行队列。是否继续？`
      : '将按股票和报告期创建财务补齐任务，创建本身不会立即发起外部请求。是否继续？';
    if (!window.confirm(confirmMessage)) {
      return;
    }
    setCoverageGapLoading(true);
    setHistoryQualityError(null);
    const requests = targetedSymbols.length ? targetedSymbols : [''];
    Promise.all(requests.map((stockCode) => createFinancialCoverageGapJob({
      asOf: financial.as_of,
      startPeriod,
      endPeriod,
      stockCode: stockCode || undefined,
      maxSymbols: stockCode ? 1 : 5000,
      maxRetries: targetedSymbols.length ? 2 : 1,
    })))
      .then((results) => {
        const failed = results.filter((result) => !result.ok || !result.data);
        if (failed.length) {
          throw new Error(failed.map((result) => result.error || '创建财务补齐任务失败').join('; '));
        }
        const createdJobs = results.map((result) => result.data as CoverageGapJob);
        setCoverageGapJobs((previous) => [
          ...createdJobs,
          ...previous.filter((job) => !createdJobs.some((created) => created.job_id === job.job_id)),
        ]);
        if (!targetedSymbols.length) {
          const job = createdJobs[0];
          setHistoryCalendarFeedback('已创建财务补齐任务：' + job.job_id.slice(0, 8) + '。请确认后再执行。');
          return null;
        }
        return Promise.all(createdJobs.map((job) => runCoverageGapJob(job.job_id)))
          .then((runResults) => {
            const failedRuns = runResults.filter((result) => !result.ok || !result.data);
            if (failedRuns.length) {
              throw new Error(failedRuns.map((result) => result.error || '启动定向财务重试失败').join('; '));
            }
            setCoverageGapJobs((previous) => [
              ...runResults.map((result) => result.data as CoverageGapJob),
              ...previous.filter((job) => !createdJobs.some((created) => created.job_id === job.job_id)),
            ]);
            setHistoryCalendarFeedback('已将 ' + targetedSymbols.length + ' 只失败股票加入定向财务重试队列。');
            return null;
          });
      })
      .catch((err: Error) => setHistoryQualityError(err.message))
      .finally(() => setCoverageGapLoading(false));
  }

  function runGapRefillJob(jobId: string) {
    const job = coverageGapJobs.find((item) => item.job_id === jobId);
    const isFinancial = job?.table_key === 'stock_financial_v2';
    const label = isFinancial ? '财务报告期数据' : '行情数据';
    if (!window.confirm('执行后将按任务范围请求' + label + '并写入数据库，可能产生较多外部请求。是否继续？')) {
      return;
    }
    setCoverageGapLoading(true);
    setHistoryQualityError(null);
    runCoverageGapJob(jobId)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '启动补齐任务失败');
        }
        setCoverageGapJobs((previous) => [
          result.data as CoverageGapJob,
          ...previous.filter((job) => job.job_id !== result.data?.job_id),
        ]);
        setHistoryCalendarFeedback('补齐任务已进入队列：' + jobId.slice(0, 8));
      })
      .catch((err: Error) => setHistoryQualityError(err.message))
      .finally(() => setCoverageGapLoading(false));
  }

  function refreshUniverseCoverage() {
    setUniverseLoading(true);
    setUniverseError(null);
    Promise.all([fetchUniverseCoverage(), fetchUniverseBackfillJobs(10)])
      .then(([coverageResult, jobsResult]) => {
        setUniverseCoverage(coverageResult.data);
        setUniverseJobs(jobsResult.data?.jobs ?? []);
        const errors = [coverageResult, jobsResult]
          .filter((result) => !result.ok && result.error)
          .map((result) => result.error);
        if (errors.length) setUniverseError(errors.join('; '));
      })
      .catch((err: Error) => setUniverseError(err.message))
      .finally(() => setUniverseLoading(false));
  }

  function refreshHistoryStateJobs() {
    setHistoryStateLoading(true);
    setHistoryStateError(null);
    fetchHistoryStateBackfillJobs(10)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取历史状态回填任务失败');
        }
        setHistoryStateJobs(result.data.jobs ?? []);
      })
      .catch((err: Error) => setHistoryStateError(err.message))
      .finally(() => setHistoryStateLoading(false));
  }

  function refreshDailyUpdates() {
    setDailyUpdateLoading(true);
    setDailyUpdateError(null);
    Promise.all([fetchDailyUniverseUpdateJobs(10), fetchDailyUniverseUpdateQuality()])
      .then(([jobsResult, qualityResult]) => {
        if (!jobsResult.ok || !jobsResult.data) {
          throw new Error(jobsResult.error || '读取每日更新任务失败');
        }
        if (!qualityResult.ok || !qualityResult.data) {
          throw new Error(qualityResult.error || '读取每日更新质量失败');
        }
        setDailyUpdateJobs(jobsResult.data.jobs ?? []);
        setDailyUpdateQuality(qualityResult.data);
      })
      .catch((err: Error) => setDailyUpdateError(err.message))
      .finally(() => setDailyUpdateLoading(false));
  }

  function refreshDailyQualityScans() {
    setDailyUpdateScanLoading(true);
    setDailyUpdateScanError(null);
    fetchDailyUniverseQualityScanJobs(10)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取每日质量扫描失败');
        }
        setDailyUpdateScanJobs(result.data.jobs ?? []);
      })
      .catch((err: Error) => setDailyUpdateScanError(err.message))
      .finally(() => setDailyUpdateScanLoading(false));
  }

  function startDailyQualityScan() {
    setDailyUpdateScanLoading(true);
    setDailyUpdateScanError(null);
    createDailyUniverseQualityScanJob({ maxDates: 31 })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '创建每日质量扫描失败');
        }
        setDailyUpdateScanJobs((previous) => [result.data as DailyUniverseQualityScanJob, ...previous.filter((job) => job.job_id !== result.data?.job_id)]);
      })
      .catch((err: Error) => setDailyUpdateScanError(err.message))
      .finally(() => setDailyUpdateScanLoading(false));
  }

  function retryDailyQualityScan(dryRun: boolean) {
    const latestScan = dailyUpdateScanJobs[0];
    if (!latestScan) {
      setDailyUpdateScanError('请先完成一次每日质量扫描');
      return;
    }
    if (!dryRun && !window.confirm('正式重试会为可恢复缺口发起外部数据请求并写入事实表。确认继续吗？')) {
      return;
    }
    setDailyUpdateScanLoading(true);
    setDailyUpdateScanError(null);
    retryDailyUniverseQualityScanJob(latestScan.job_id, { dryRun, maxDates: 50 })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '创建缺口重试任务失败');
        }
        setDailyUpdateScanJobs((previous) => [result.data as DailyUniverseQualityScanJob, ...previous.filter((job) => job.job_id !== result.data?.job_id)]);
        refreshDailyUpdates();
        refreshDailyQualityScans();
      })
      .catch((err: Error) => setDailyUpdateScanError(err.message))
      .finally(() => setDailyUpdateScanLoading(false));
  }

  function startDailyUpdate(dryRun: boolean) {
    if (!dryRun && !window.confirm('正式写入会刷新股票状态、宇宙快照和当日行情，并产生外部数据请求。确认继续吗？')) {
      return;
    }
    setDailyUpdateLoading(true);
    setDailyUpdateError(null);
    createDailyUniverseUpdateJob({ dryRun })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '创建每日更新任务失败');
        }
        setDailyUpdateJobs((previous) => [result.data as DailyUniverseUpdateJob, ...previous.filter((job) => job.job_id !== result.data?.job_id)]);
      })
      .catch((err: Error) => setDailyUpdateError(err.message))
      .finally(() => setDailyUpdateLoading(false));
  }

  function resumeDailyUpdate(jobId: string) {
    if (!window.confirm('将重试该日期的每日更新任务，已写入的事实会按幂等规则更新。确认继续吗？')) return;
    setDailyUpdateLoading(true);
    setDailyUpdateError(null);
    resumeDailyUniverseUpdateJob(jobId)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '重试每日更新任务失败');
        }
        setDailyUpdateJobs((previous) => [result.data as DailyUniverseUpdateJob, ...previous.filter((job) => job.job_id !== result.data?.job_id)]);
      })
      .catch((err: Error) => setDailyUpdateError(err.message))
      .finally(() => setDailyUpdateLoading(false));
  }

  function refreshUniverseScope(snapshotId = universeScopeId, endDateOverride?: string) {
    const resolvedEndDate = endDateOverride || backtestEndDate;
    setUniverseScopeLoading(true);
    if (!snapshotId) {
      setUniverseMarketMetric(null);
      setUniverseMarketMetricLoading(false);
      setBacktestReadiness(null);
      setBacktestReadinessLoading(false);
      setBacktestBenchmarkCoverage(null);
      setBacktestBenchmarkCoverageError(null);
      fetchUniverseScope()
        .then((result) => {
          if (!result.ok || !result.data) {
            throw new Error(result.error || '\u89e3\u6790\u5b87\u5b99\u4f5c\u7528\u57df\u5931\u8d25');
        }
        setUniverseScope(result.data);
        setBacktestBenchmarkCoverage(null);
        setBacktestBenchmarkCoverageError(null);
        })
        .catch((err: Error) => setUniverseError(err.message))
        .finally(() => setUniverseScopeLoading(false));
      return;
    }
    setUniverseMarketMetricLoading(true);
    setBacktestReadinessLoading(true);
    Promise.all([
      fetchUniverseScope(snapshotId),
      fetchUniverseMarketMetric(snapshotId),
      fetchBacktestReadiness(snapshotId, resolvedEndDate || undefined, 'carry_forward_last_close'),
    ])
      .then(([scopeResult, metricResult, readinessResult]) => {
        if (!scopeResult.ok || !scopeResult.data) {
          throw new Error(scopeResult.error || '\u89e3\u6790\u5b87\u5b99\u4f5c\u7528\u57df\u5931\u8d25');
        }
        setUniverseScope(scopeResult.data);
        if (!metricResult.ok) {
          throw new Error(metricResult.error || '\u8bfb\u53d6\u5b87\u5b99\u5e02\u573a\u6307\u6807\u5931\u8d25');
        }
        if (!readinessResult.ok || !readinessResult.data) {
          throw new Error(readinessResult.error || '\u8bfb\u53d6\u56de\u6d4b\u51c6\u5165\u5931\u8d25');
        }
        setUniverseMarketMetric(metricResult.data ?? null);
        setBacktestReadiness(readinessResult.data);
        refreshBenchmarkCoverage(
          String(scopeResult.data.snapshot?.as_of_date ?? ''),
          resolvedEndDate || String(scopeResult.data.snapshot?.as_of_date ?? ''),
        );
      })
      .catch((err: Error) => setUniverseError(err.message))
      .finally(() => {
        setUniverseScopeLoading(false);
        setUniverseMarketMetricLoading(false);
        setBacktestReadinessLoading(false);
      });
  }

  function parsedBacktestSymbols(): string[] | undefined {
    const items = backtestSymbolsText
      .split(/[\s,，;；]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    return items.length > 0 ? items : undefined;
  }

  function refreshBenchmarkCoverage(
    startDate = String(universeScope?.snapshot?.as_of_date ?? backtestEntryDate ?? ''),
    endDate?: string,
    benchmarkOverride?: string,
  ) {
    const resolvedEndDate = endDate || backtestEndDate || startDate;
    if (!startDate || !resolvedEndDate) {
      setBacktestBenchmarkCoverage(null);
      return;
    }
    setBacktestBenchmarkCoverageLoading(true);
    setBacktestBenchmarkCoverageError(null);
    fetchBacktestBenchmarkCoverage({
      benchmarkCode: benchmarkOverride || backtestBenchmarkCode,
      startDate,
      endDate: resolvedEndDate,
    })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || 'Benchmark coverage check failed');
        }
        setBacktestBenchmarkCoverage(result.data);
      })
      .catch((err: Error) => setBacktestBenchmarkCoverageError(err.message))
      .finally(() => setBacktestBenchmarkCoverageLoading(false));
  }

  function refreshSelectedBacktestLimitFacts() {
    const startDate = String(universeScope?.snapshot?.as_of_date ?? '');
    const resolvedEndDate = backtestEndDate || startDate;
    if (!startDate || !resolvedEndDate) return;
    setBacktestLimitFactLoading(true);
    setBacktestLimitFactError(null);
    refreshBacktestLimitFactsApi({ startDate, endDate: resolvedEndDate })
      .then((refreshResult) => {
        if (!refreshResult.ok) {
          throw new Error(refreshResult.error || '抓取涨跌停事实失败');
        }
        return fetchBacktestLimitFactCoverage({ startDate, endDate: resolvedEndDate });
      })
      .then((coverageResult) => {
        if (!coverageResult.ok || !coverageResult.data) {
          throw new Error(coverageResult.error || '读取涨跌停事实覆盖失败');
        }
        setBacktestLimitFactCoverage(coverageResult.data);
      })
      .catch((err: Error) => setBacktestLimitFactError(err.message))
      .finally(() => setBacktestLimitFactLoading(false));
  }

  function refreshSelectedBacktestOrderFacts() {
    if (!backtestRun?.run_id) return;
    setBacktestOrderFactLoading(true);
    setBacktestOrderFactError(null);
    fetchBacktestOrderFacts(backtestRun.run_id)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取订单事实失败');
        }
        setBacktestOrderFacts(result.data);
      })
      .catch((err: Error) => setBacktestOrderFactError(err.message))
      .finally(() => setBacktestOrderFactLoading(false));
  }

  function evaluateSelectedBacktestOrderFacts() {
    if (!backtestRun?.run_id) return;
    setBacktestOrderFactLoading(true);
    setBacktestOrderFactError(null);
    evaluateBacktestOrderFacts(backtestRun.run_id)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '评估订单事实失败');
        }
        setBacktestRun(result.data);
      })
      .catch((err: Error) => setBacktestOrderFactError(err.message))
      .finally(() => setBacktestOrderFactLoading(false));
  }

  function refreshBacktestOrderSourceProbe() {
    setBacktestOrderSourceProbeLoading(true);
    setBacktestOrderSourceProbeError(null);
    fetchBacktestOrderSourceProbe()
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '检查订单数据源能力失败');
        }
        setBacktestOrderSourceProbe(result.data);
      })
      .catch((err: Error) => setBacktestOrderSourceProbeError(err.message))
      .finally(() => setBacktestOrderSourceProbeLoading(false));
  }

  function refreshSelectedBacktestReadiness() {
    const effectiveEntry = String(universeScope?.snapshot?.as_of_date ?? backtestEntryDate ?? '');
    const effectiveSnap = universeScopeId || (effectiveEntry ? `qdc_universe:${effectiveEntry}` : '');
    if (!effectiveSnap && !effectiveEntry) return;
    setBacktestReadinessLoading(true);
    setBacktestError(null);
    fetchBacktestReadiness(
      effectiveSnap || undefined,
      backtestEndDate || undefined,
      'carry_forward_last_close',
      effectiveEntry || undefined,
      parsedBacktestSymbols(),
    )
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取回测准入失败');
        }
        setBacktestReadiness(result.data);
      })
      .catch((err: Error) => setBacktestError(err.message))
      .finally(() => setBacktestReadinessLoading(false));
    refreshBenchmarkCoverage(effectiveEntry, backtestEndDate || undefined);
  }

  function pollBacktestBulkBackfill(jobId: string, attempt = 0) {
    fetchBacktestBulkDailyBackfill(jobId)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取日行情回填状态失败');
        }
        const job = result.data;
        setBacktestBulkBackfillJob(job);
        if (['queued', 'running'].includes(job.status) && attempt < 180) {
          window.setTimeout(() => pollBacktestBulkBackfill(jobId, attempt + 1), 2000);
          return;
        }
        setBacktestBulkBackfillLoading(false);
        if (job.status === 'succeeded' || job.status === 'partial') {
          refreshSelectedBacktestReadiness();
        }
      })
      .catch((err: Error) => {
        setBacktestBulkBackfillError(err.message);
        setBacktestBulkBackfillLoading(false);
      });
  }

  function startBacktestBulkBackfill() {
    if (!universeScopeId) return;
    setBacktestBulkBackfillLoading(true);
    setBacktestBulkBackfillError(null);
    startBacktestBulkDailyBackfill({
      universe_snapshot_id: universeScopeId,
      start_date: String(universeScope?.snapshot?.as_of_date ?? ''),
      end_date: backtestEndDate || undefined,
      max_retries: 2,
    })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '启动日行情批量回填失败');
        }
        setBacktestBulkBackfillJob(result.data);
        pollBacktestBulkBackfill(result.data.job_id);
      })
      .catch((err: Error) => {
        setBacktestBulkBackfillError(err.message);
        setBacktestBulkBackfillLoading(false);
      });
  }

  function clearSelectedBacktestResult() {
    setBacktestRun(null);
    setBacktestOrderFacts(null);
    setBacktestOrderFactError(null);
    setBacktestAnalytics(null);
    setBacktestAnalyticsError(null);
    setBacktestIndustryAttribution(null);
    setBacktestIndustryAttributionError(null);
    setBacktestIndustryCurve(null);
    setBacktestIndustryCurveError(null);
  }

  function changeBacktestEndDate(value: string) {
    setBacktestEndDate(value);
    setBacktestReadiness(null);
    setBacktestBenchmarkCoverage(null);
    setBacktestBenchmarkCoverageError(null);
    setBacktestLimitFactCoverage(null);
    setBacktestLimitFactError(null);
    setSelectedBacktestRunId('');
    clearSelectedBacktestResult();
    setBacktestError(null);
    refreshBenchmarkCoverage(undefined, value);
  }

  function clearBacktestCostResult() {
    setSelectedBacktestRunId('');
    clearSelectedBacktestResult();
    setBacktestError(null);
  }

  function changeBacktestCostModel(value: 'zero' | 'simple_bps_v1') {
    setBacktestCostModel(value);
    if (value === 'zero') {
      setBacktestBuyCostBps(0);
      setBacktestSellCostBps(0);
      setBacktestSlippageBps(0);
    }
    clearBacktestCostResult();
  }

  function changeBacktestExecutionConstraintModel(value: 'valuation_only' | 'a_share_fact_check_v1' | 'a_share_fact_check_v2') {
    setBacktestExecutionConstraintModel(value);
    clearBacktestCostResult();
  }

  function refreshBacktestIndustryAttribution(level = 'l3') {
    if (!backtestRun?.run_id) return;
    setBacktestIndustryAttributionLoading(true);
    setBacktestIndustryAttributionError(null);
    fetchBacktestIndustryAttribution(backtestRun.run_id, level)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '行业归因读取失败');
        }
        setBacktestIndustryAttribution(result.data);
      })
      .catch((err: Error) => setBacktestIndustryAttributionError(err.message))
      .finally(() => setBacktestIndustryAttributionLoading(false));
  }

  function refreshBacktestIndustryCurve(level = 'l3', mode = 'strict') {
    if (!backtestRun?.run_id) return;
    setBacktestIndustryCurveLoading(true);
    setBacktestIndustryCurveError(null);
    fetchBacktestIndustryCurve(backtestRun.run_id, level, mode)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '行业曲线读取失败');
        }
        setBacktestIndustryCurve(result.data);
      })
      .catch((err: Error) => setBacktestIndustryCurveError(err.message))
      .finally(() => setBacktestIndustryCurveLoading(false));
  }

  function selectHistoricalBacktest(runId: string) {
    setSelectedBacktestRunId(runId);
    if (!runId) {
      clearSelectedBacktestResult();
      return;
    }
    setBacktestLoading(true);
    setBacktestError(null);
    setBacktestAnalyticsError(null);
    setBacktestIndustryAttribution(null);
    setBacktestIndustryAttributionError(null);
    setBacktestIndustryCurve(null);
    setBacktestIndustryCurveError(null);
    setBacktestOrderFacts(null);
    setBacktestOrderFactError(null);
    fetchStaticBacktest(runId)
      .then((runResult) => {
        if (!runResult.ok || !runResult.data) {
          throw new Error(runResult.error || '读取历史回测失败');
        }
        const loadedRun = runResult.data;
        const requestedEnd = loadedRun.requested_end_date || loadedRun.exit_date;
        setBacktestRun(loadedRun);
        setUniverseScopeId(loadedRun.universe_snapshot_id);
        setBacktestEntryDate(loadedRun.entry_date);
        setBacktestEndDate(requestedEnd);
        setBacktestPricingMode(loadedRun.pricing_mode === 'raw' ? 'raw' : 'hfq');
        setBacktestExecutionConstraintModel(
          loadedRun.execution_constraint_model === 'a_share_fact_check_v2'
            ? 'a_share_fact_check_v2'
            : loadedRun.execution_constraint_model === 'a_share_fact_check_v1'
              ? 'a_share_fact_check_v1'
              : 'valuation_only',
        );
        if (!String(loadedRun.universe_snapshot_id || '').startsWith('qdc_universe:')) {
          refreshUniverseScope(loadedRun.universe_snapshot_id, requestedEnd);
        }
        return Promise.all([
          fetchBacktestAnalytics(runId),
          fetchBacktestBenchmarkCoverage({
            startDate: loadedRun.entry_date,
            endDate: loadedRun.exit_date,
          }),
        ]);
      })
      .then(([analyticsResult, benchmarkResult]) => {
        if (analyticsResult.ok && analyticsResult.data) {
          setBacktestAnalytics(analyticsResult.data);
        } else {
          setBacktestAnalyticsError(analyticsResult.error || '读取历史回测分析失败');
        }
        if (benchmarkResult.ok && benchmarkResult.data) {
          setBacktestBenchmarkCoverage(benchmarkResult.data);
        } else {
          setBacktestBenchmarkCoverageError(benchmarkResult.error || '读取基准覆盖失败');
        }
      })
      .catch((err: Error) => setBacktestError(err.message))
      .finally(() => setBacktestLoading(false));
  }

  function runStaticBacktest() {
    const entryDate = String(universeScope?.snapshot?.as_of_date ?? backtestEntryDate ?? '');
    const effectiveSnap = universeScopeId || (entryDate ? `qdc_universe:${entryDate}` : '');
    if ((!effectiveSnap && !entryDate) || !entryDate || !backtestReadiness?.strict_ready) return;
    setBacktestLoading(true);
    setBacktestError(null);
    setBacktestAnalytics(null);
    setBacktestAnalyticsError(null);
    setBacktestIndustryAttribution(null);
    setBacktestIndustryAttributionError(null);
    setBacktestIndustryCurve(null);
    setBacktestIndustryCurveError(null);
    setBacktestOrderFacts(null);
    setBacktestOrderFactError(null);
    setBacktestAnalyticsLoading(false);
    executeStaticBacktest({
      universe_snapshot_id: effectiveSnap || undefined,
      entry_date: entryDate,
      end_date: backtestEndDate || entryDate,
      valuation_policy: 'carry_forward_last_close',
      pricing_mode: backtestPricingMode,
      benchmark_code: backtestBenchmarkCode,
      symbols: parsedBacktestSymbols(),
      cost_model: backtestCostModel,
      buy_cost_bps: backtestCostModel === 'simple_bps_v1' ? backtestBuyCostBps : 0,
      sell_cost_bps: backtestCostModel === 'simple_bps_v1' ? backtestSellCostBps : 0,
      slippage_bps: backtestCostModel === 'simple_bps_v1' ? backtestSlippageBps : 0,
      execution_constraint_model: backtestExecutionConstraintModel,
    })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '回测执行失败');
        }
        setBacktestRun(result.data);
        setSelectedBacktestRunId(result.data.run_id);
        setBacktestHistoricalRuns((previous) => [
          result.data as BacktestRunSummary,
          ...previous.filter((item) => item.run_id !== result.data?.run_id),
        ]);
        setBacktestAnalyticsLoading(true);
        fetchBacktestAnalytics(result.data.run_id)
          .then((analyticsResult) => {
            if (!analyticsResult.ok || !analyticsResult.data) {
              throw new Error(analyticsResult.error || '读取回测分析失败');
            }
            setBacktestAnalytics(analyticsResult.data);
          })
          .catch((analyticsError: Error) => setBacktestAnalyticsError(analyticsError.message))
          .finally(() => setBacktestAnalyticsLoading(false));
        fetchBacktestIndustryAttribution(result.data.run_id, 'l1')
          .then((attrResult) => {
            if (attrResult.ok && attrResult.data) setBacktestIndustryAttribution(attrResult.data);
          })
          .catch(() => undefined);
      })
      .catch((err: Error) => setBacktestError(err.message))
      .finally(() => setBacktestLoading(false));
  }

  function selectUniverseScope(snapshotId: string) {
    setSelectedBacktestRunId('');
    clearSelectedBacktestResult();
    setBacktestLimitFactCoverage(null);
    setBacktestLimitFactError(null);
    setUniverseScopeId(snapshotId);
    refreshUniverseScope(snapshotId);
  }

  function buildSelectedUniverseMarketMetric() {
    if (!universeScopeId) return;
    setUniverseMarketMetricSaving(true);
    setUniverseError(null);
    buildUniverseMarketMetric(universeScopeId)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '\u8ba1\u7b97\u5b87\u5b99\u5e02\u573a\u6307\u6807\u5931\u8d25');
        }
        setUniverseMarketMetric(result.data);
      })
      .catch((err: Error) => setUniverseError(err.message))
      .finally(() => setUniverseMarketMetricSaving(false));
  }

  function resumeUniverseJob(jobId: string) {
    const job = universeJobs.find((item) => item.job_id === jobId);
    if (!job) return;
    if (!window.confirm('将从该宇宙回填任务的最后完成日继续，可能需要一段时间。确定继续吗？')) {
      return;
    }
    setUniverseLoading(true);
    setUniverseError(null);
    resumeUniverseBackfillJob(jobId)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '启动宇宙回填失败');
        }
        const queuedJob = { ...result.data, status: result.data.status === 'succeeded' ? 'succeeded' : 'queued' };
        setUniverseJobs((previous) => [
          queuedJob,
          ...previous.filter((item) => item.job_id !== jobId),
        ]);
      })
      .catch((err: Error) => setUniverseError(err.message))
      .finally(() => setUniverseLoading(false));
  }

  function createUniverseBackfill(startDate: string, endDate: string) {
    if (!startDate || !endDate) return;
    if (!window.confirm(`按缺失范围 ${startDate} ~ ${endDate} 创建 BACKTEST_A 宇宙回填任务？任务按最多 20 个交易日分批执行。`)) {
      return;
    }
    setUniverseLoading(true);
    setUniverseError(null);
    createUniverseBackfillJob({
      startDate,
      endDate,
      ruleIds: ['BACKTEST_A'],
      market: 'A_SHARE',
      maxDates: 20,
    })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '创建宇宙回填失败');
        }
        setUniverseJobs((previous) => [
          result.data!,
          ...previous.filter((item) => item.job_id !== result.data!.job_id),
        ]);
      })
      .catch((err: Error) => setUniverseError(err.message))
      .finally(() => setUniverseLoading(false));
  }

  function resumeHistoryStateJob(jobId: string) {
    const job = historyStateJobs.find((item) => item.job_id === jobId);
    if (!job) return;
    if (!window.confirm('将从该历史状态任务的最后完成交易日继续，确认继续吗？')) return;
    setHistoryStateLoading(true);
    setHistoryStateError(null);
    resumeHistoryStateBackfillJob(jobId)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '启动历史状态回填失败');
        }
        setHistoryStateJobs((previous) => [
          { ...result.data!, status: result.data!.status === 'succeeded' ? 'succeeded' : 'queued' },
          ...previous.filter((item) => item.job_id !== jobId),
        ]);
      })
      .catch((err: Error) => setHistoryStateError(err.message))
      .finally(() => setHistoryStateLoading(false));
  }

  function refreshHistoryCalendar() {
    setHistoryQualityLoading(true);
    setHistoryQualityError(null);
    refreshHistoryTradeCalendar()
      .then((result) => {
        if (!result.ok && result.error) {
          throw new Error(result.error);
        }
        const write = (result.data?.write ?? {}) as Record<string, unknown>;
        const rowCount = Number(write.row_count ?? write.written_count ?? 0);
        const openCount = Number(write.open_count ?? 0);
        setHistoryCalendarFeedback(
          '\u4ea4\u6613\u65e5\u5386\u5df2\u66f4\u65b0\uff1a' + rowCount.toLocaleString() + '\u6761\uff0c\u5f00\u653e\u65e5 ' + openCount.toLocaleString() + '\u5929',
        );
        invalidateHistoryQuality();
      })
      .catch((err: Error) => {
        setHistoryCalendarFeedback(null);
        setHistoryQualityError(err.message);
      })
      .finally(() => setHistoryQualityLoading(false));
  }

  function refreshHistoryQuality() {
    if (historyQualityRequest.current.running) return;
    historyQualityRequest.current.running = true;
    const revision = ++historyQualityRequest.current.revision;
    setHistoryQualityLoading(true);
    setHistoryQualityError(null);
    Promise.all([fetchHistoryQualityOverview(), fetchMarketContextQuality(), fetchCoverageGapJobs(20)])
      .then(([overviewResult, marketContextResult, gapJobsResult]) => {
        if (revision !== historyQualityRequest.current.revision) return;
        setHistoryQuality(overviewResult.data);
        setHistoryCoverage(overviewResult.data?.coverage_matrix ?? null);
        setMarketContextQuality(marketContextResult.data);
        setCoverageGapJobs(gapJobsResult.data?.jobs ?? []);
        const errors = [overviewResult, marketContextResult, gapJobsResult].filter((result) => !result.ok && result.error).map((result) => result.error);
        if (errors.length) setHistoryQualityError(errors.join('; '));
      })
      .catch((err: Error) => { if (revision === historyQualityRequest.current.revision) setHistoryQualityError(err.message); })
      .finally(() => { historyQualityRequest.current.running = false; setHistoryQualityLoading(false); });
  }

  function invalidateHistoryQuality() {
    ++historyQualityRequest.current.revision;
    setHistoryQuality(null);
    setHistoryCoverage(null);
    setMarketContextQuality(null);
    setHistoryQualityError(null);
  }

  function checkHistoricalReplayReadiness(startDate: string, endDate: string) {
    if (!selectedDomain) {
      setReplayReadinessError('请先选择一个领域');
      return;
    }
    setReplayReadinessLoading(true);
    setReplayReadinessError(null);
    fetchHistoricalReplayReadiness({
      startDate,
      endDate,
      domainIds: [selectedDomain],
      universeSnapshotId: universeScopeId || null,
    })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '历史回放输入检查失败');
        setReplayReadiness(result.data);
      })
      .catch((err: Error) => {
        setReplayReadiness(null);
        setReplayReadinessError(err.message);
      })
      .finally(() => setReplayReadinessLoading(false));
  }

  function refreshMarketContextAuditJobs() {
    setMarketContextJobError(null);
    fetchMarketContextAuditJobs(10)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取市场上下文审计任务失败');
        }
        setMarketContextJobs(result.data.jobs ?? []);
      })
      .catch((err: Error) => setMarketContextJobError(err.message));
  }

  function createMarketContextAudit() {
    if (!marketContextQuality?.start_date || !marketContextQuality?.end_date) {
      setMarketContextJobError('当前没有可用的质量检查范围，请先刷新历史数据质量。');
      return;
    }
    if (!window.confirm('按当前质量检查范围创建只读审计任务，不会写入行情或快照事实表。是否继续？')) return;
    setMarketContextJobLoading(true);
    setMarketContextJobError(null);
    createMarketContextAuditJob({
      startDate: marketContextQuality.start_date,
      endDate: marketContextQuality.end_date,
    })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '创建市场上下文审计任务失败');
        }
        setMarketContextJobs((previous) => [
          result.data!,
          ...previous.filter((item) => item.job_id !== result.data!.job_id),
        ]);
      })
      .catch((err: Error) => setMarketContextJobError(err.message))
      .finally(() => setMarketContextJobLoading(false));
  }

  function rerunMarketContextAudit(jobId: string) {
    if (!window.confirm('重新执行这个只读审计任务？不会写入行情或快照事实表。')) return;
    setMarketContextJobLoading(true);
    setMarketContextJobError(null);
    rerunMarketContextAuditJob(jobId)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '重新执行市场上下文审计失败');
        }
        setMarketContextJobs((previous) => [
          result.data!,
          ...previous.filter((item) => item.job_id !== jobId),
        ]);
      })
      .catch((err: Error) => setMarketContextJobError(err.message))
      .finally(() => setMarketContextJobLoading(false));
  }

  function refreshMarketContextRepairJobs() {
    setMarketContextRepairError(null);
    fetchMarketContextRepairJobs(10)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '读取市场上下文正式修复任务失败');
        }
        setMarketContextRepairJobs(result.data.jobs ?? []);
      })
      .catch((err: Error) => setMarketContextRepairError(err.message));
  }

  function refreshSourceProbeCandidates() {
    fetchMarketContextSourceProbeCandidates()
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取历史第二数据源候选失败');
        setSourceProbeCandidates(result.data.candidates ?? []);
      })
      .catch((err: Error) => setSourceProbeError(err.message));
  }

  function refreshSourceProbeJobs() {
    fetchMarketContextSourceProbeJobs(10)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取历史第二数据源校验任务失败');
        setSourceProbeJobs(result.data.jobs ?? []);
      })
      .catch((err: Error) => setSourceProbeError(err.message));
  }

  function refreshSourceBaselines() {
    fetchMarketContextSourceBaselines(20)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '读取 V2 主源基线失败');
        setSourceBaselines(result.data.baselines ?? []);
      })
      .catch((err: Error) => setSourceBaselineError(err.message));
  }

  function createSourceProbe(startDate: string, endDate: string, candidateIds: string[], symbols: string[]) {
    setSourceProbeLoading(true);
    setSourceProbeError(null);
    createMarketContextSourceProbeJob({ startDate, endDate, candidateIds, symbols })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '创建历史第二数据源校验任务失败');
        setSourceProbeJobs((previous) => [result.data!, ...previous.filter((item) => item.job_id !== result.data!.job_id)]);
      })
      .catch((err: Error) => setSourceProbeError(err.message))
      .finally(() => setSourceProbeLoading(false));
  }

  function rerunSourceProbe(jobId: string) {
    setSourceProbeLoading(true);
    setSourceProbeError(null);
    rerunMarketContextSourceProbeJob(jobId)
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '重新执行历史第二数据源校验失败');
        setSourceProbeJobs((previous) => [result.data!, ...previous.filter((item) => item.job_id !== jobId)]);
      })
      .catch((err: Error) => setSourceProbeError(err.message))
      .finally(() => setSourceProbeLoading(false));
  }

  function approveSourceBaselines(jobId: string, selections: Array<{ category: string; primarySourceId: string }>) {
    setSourceBaselineLoading(true);
    setSourceBaselineError(null);
    approveMarketContextSourceBaselines({ jobId, selections })
      .then((result) => {
        if (!result.ok || !result.data) throw new Error(result.error || '保存 V2 主源基线失败');
        setSourceBaselines(result.data.baselines ?? []);
      })
      .catch((err: Error) => setSourceBaselineError(err.message))
      .finally(() => setSourceBaselineLoading(false));
  }

  function createMarketContextRepair(startDate?: string, endDate?: string) {
    const selectedStartDate = startDate || marketContextQuality?.start_date || '';
    const selectedEndDate = endDate || marketContextQuality?.end_date || '';
    if (!selectedStartDate || !selectedEndDate) {
      setMarketContextRepairError('当前没有可用的质量检查范围，请先刷新历史数据质量。');
      return;
    }
    if (!window.confirm('正式修复会按当前范围写入历史市场宽度和市场快照。无法证明的炸板数不会猜测补齐，是否继续？')) return;
    setMarketContextRepairLoading(true);
    setMarketContextRepairError(null);
    createMarketContextRepairJob({
      startDate: selectedStartDate,
      endDate: selectedEndDate,
    })
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '创建市场上下文正式修复任务失败');
        }
        setMarketContextRepairJobs((previous) => [
          result.data!,
          ...previous.filter((item) => item.job_id !== result.data!.job_id),
        ]);
        invalidateHistoryQuality();
      })
      .catch((err: Error) => setMarketContextRepairError(err.message))
      .finally(() => setMarketContextRepairLoading(false));
  }

  function rerunMarketContextRepair(jobId: string) {
    if (!window.confirm('重新执行正式修复会再次幂等写入该范围，是否继续？')) return;
    setMarketContextRepairLoading(true);
    setMarketContextRepairError(null);
    rerunMarketContextRepairJob(jobId)
      .then((result) => {
        if (!result.ok || !result.data) {
          throw new Error(result.error || '重新执行市场上下文正式修复失败');
        }
        setMarketContextRepairJobs((previous) => [
          result.data!,
          ...previous.filter((item) => item.job_id !== jobId),
        ]);
      })
      .catch((err: Error) => setMarketContextRepairError(err.message))
      .finally(() => setMarketContextRepairLoading(false));
  }

  function runAudit(mode: AuditMode) {
    createAuditJob(mode)
      .then((jobResult) => setJob(jobResult.data))
      .catch((err: Error) => setError(err.message));
  }

  const isObjectResearch = view === 'research' && Boolean(new URLSearchParams(window.location.search).get('object_id'));

  return (
    <main className="app-shell">
      <aside className="side-nav">
        <div className="brand-mark">
          <span>SE</span>
          <strong>Serendipity V2</strong>
        </div>
        <nav>
          {(Object.keys(viewLabels) as ViewKey[]).map((key) => (
            <button className={view === key ? 'active' : ''} key={key} type="button" onClick={() => changeView(key)}>
              {key === 'workspace' && <BarChart3 size={18} />}
              {key === 'domain' && <Network size={18} />}
              {key === 'research' && <CalendarClock size={18} />}
              {key === 'discovery' && <Activity size={18} />}
              {key === 'backtest' && <LineChart size={18} />}
              {key === 'admin' && <Database size={18} />}
              {viewLabels[key]}
            </button>
          ))}
        </nav>
        <div className="api-state">
          <span className={health?.ok ? 'status-dot' : 'status-dot muted-dot'} />
          <strong>{health?.ok ? 'API 已连接' : 'API 未连接'}</strong>
          <small>{health?.version ?? '-'}</small>
        </div>
      </aside>

      <section className="content-shell">
        <header className="topbar">
          <a href="/?tool=visual-workbench" title="图谱工作台"><Network size={18}/> 图谱工作台</a>
          <a href="/?tool=research-lab" title="量化研究实验室"><BarChart3 size={18}/> 量化研究实验室</a>
          <div>
            <h1>{isObjectResearch ? '标准对象研究' : viewLabels[view]}</h1>
          </div>
          {error && (
            <div className="error-banner">
              <AlertTriangle size={16} />
              {error}
            </div>
          )}
        </header>

        {!isObjectResearch && <PageContextBar
          view={view}
          section={section}
          domainName={domains.find((domain) => domain.domain_id === selectedDomain)?.name || ''}
          contextDate={view === 'backtest'
            ? backtestEndDate
            : view === 'research'
              ? ((section === 'profile' || section === 'signals')
                ? (stockResearchContext?.snapshotDate || stockObservationDate)
                : (stockResearchContext?.snapshotDate || researchFilters.snapshotDate || researchEventDate || dailyBriefDate))
              : dailyBriefDate}
          controls={view === 'domain' || (view === 'workspace' && section !== 'market')
            ? <DomainSelector domains={domains} selectedDomain={selectedDomain} onSelect={setSelectedDomain} />
            : undefined}
        />}

        {view === 'research' && !isObjectResearch && section !== 'profile' && section !== 'signals' && (
          <ResearchScopeBar filters={researchFilters} domains={domains} />
        )}

        {!isObjectResearch && <SectionNav view={view} section={section} onChange={changeSection} />}

        <DataState loading={loading.boot} error={error && !health ? error : null}>
          {view === 'workspace' && <WorkspacePage
            components={{
              MarketEnvironmentPanel,
              MarketSnapshotPanel,
              FactEvidencePanel,
                  DailyResearchBriefPanel,
                  NewsPolicyPanel,
                  ChainOpportunityPanel,
                  DomainOverviewPanel,
                  StandardTargetImpacts,
                  SharedMarketImpacts,
                  ThemeList,
            }}
            context={{
              section,
              marketEnvironment,
              snapshot,
              marketEvidence,
              marketEvidenceDetail,
              marketEvidenceSaving,
              pickStock,
              saveMarketEvidence,
              dailyBrief,
              domains,
              selectedDomain,
              dailyBriefDate,
              dailyBriefLoading,
              dailyBriefError,
              dailyBriefComment,
              dailyBriefCommentLoading,
              dailyBriefCommentError,
              researchSaving,
              dailyBriefResearchPreview,
              dailyBriefResearchPreviewLoading,
              dailyBriefResearchPreviewError,
              refreshDailyBrief,
              selectDailyBriefDate,
              generateDailyBriefComment,
              openBriefTheme,
              openBriefChainNode,
              openBriefCatalyst,
              openResearch,
              openBriefExplanationAction,
              previewResearchFromDailyBrief,
              createResearchFromDailyBrief,
              openResearchEvent,
              newsFeed,
              catalystEvents,
              newsEvidence,
              newsEvidenceDetail,
              newsLoading,
              newsEvidenceSaving,
              loadNewsPolicy,
              saveNewsEvidence,
              chainOpportunities,
              chainOpportunityLoading,
              chainOpportunityError,
              selectedChainNode,
              setSelectedChainNode,
              overview,
              selectedTheme,
              setSelectedTheme,
              setView,
              setSection,
              syncResearchUrl,
              researchFilters,
            }}
          />}

          {view === 'domain' && <DomainPage
            components={{
              DomainConfigPanel,
              FactEvidencePanel,
              DataState,
              DomainOverviewPanel,
              StandardTargetImpacts,
              SharedMarketImpacts,
              ChainOpportunityPanel,
              ThemeList,
              ThemeDetailPanel,
            }}
            context={{
              section,
              selectedDomain,
              handleDomainConfigSaved,
              dailyBrief,
              loading,
              domainError,
              overview,
              chainOpportunities,
              chainOpportunityLoading,
              chainOpportunityError,
              selectedChainNode,
              setSelectedChainNode,
              themes,
              selectedTheme,
              setSelectedTheme,
              themeError,
              themeDetail,
              themeEvidence,
              themeEvidenceDetail,
              themeEvidenceSaving,
              themeDynamicLoading,
              themeScoreHistory,
              themeStageHistory,
              researchSaving,
              researchEventDate,
              setResearchEventDate,
              pickStock,
              saveThemeEvidence,
              saveDynamicThemeScoreSnapshot,
              pushThemeToResearch,
              openResearch,
              openResearchEvent,
            }}
          />}

          {isObjectResearch && objectResearch.id && <StandardObjectResearch
            objectId={objectResearch.id} asOf={objectResearch.asOf}/>}
          {view === 'research' && !isObjectResearch && <ResearchPage
            components={{
              ResearchSampleReadinessPanel,
              TradeSignalSummaryPanel,
              ResearchComparisonPanel,
              ResearchPanel,
              StockPanel,
            }}
            context={{
              section,
              researchSampleReadiness,
              domains,
              researchEvents,
              researchSampleReadinessLoading,
              researchSampleReadinessError,
              refreshResearchSampleReadiness,
              selectResearchEvent,
              openDomainWorkspace,
              settleResearchEventsBatch,
              researchSettlementBatchProgress,
              researchSettlementLoading,
              tradeSignalSummary,
              tradeSignalCohorts,
              themes,
              researchFilters,
              changeResearchFilters,
              pickStock,
              researchComparison,
              researchDomainComparison,
              researchRecognitionComparison,
              researchComparisonMatrix,
              researchEventComparison,
              researchStability,
              chainOpportunities,
              selectedResearchEvent,
              researchDetail,
              researchExplanation,
              researchReviewSummary,
              researchReviewSummaryLoading,
              researchReviewSummaryError,
              researchSimilarCases,
              researchSimilarCasesLoading,
              researchSimilarCasesError,
              researchObservationPoints,
              researchObservationPointsLoading,
              researchObservationPointsError,
              researchProjectChain,
              researchProjectChainLoading,
              researchProjectChainError,
              researchExplanationLoading,
              researchExplanationError,
              researchAiReport,
              researchAiReportLoading,
              researchAiReportError,
              researchAiReportGenerating,
              generateResearchEventReport,
              researchAiReportFeedbackSaving,
              researchAiReportFeedbackError,
              submitResearchEventReportFeedback,
              tradeSignalLinkCohorts,
              researchLoading,
              researchError,
              loadResearchEvents,
              settleResearchEvent,
              researchSettlementError,
              stockSymbol,
              stockProfile,
              stockScore,
              stockFactScore,
              stockAlphaScore,
              stockTradeSignal,
              stockTradeReview,
              stockResearchContext,
              stockObservationDate,
              stockChainNodeId,
              stockNodeOptions,
              changeStockChainNode,
              changeStockObservationDate,
              stockEvidence,
              stockEvidenceDetail,
              evidenceSaving,
              loading,
              stockError,
              stockSearchCandidates,
              stockSearchLoading,
              stockSearchError,
              stockSelectedCode,
              changeStockInput,
              selectStockCandidate,
              loadStock,
              saveStockEvidence,
              backToResearch,
            }}
          />}

          {view === 'discovery' && <DiscoveryPage
            components={{ MarketDiscoveryPanel }}
            context={{ section }}
          />}

          {view === 'backtest' && <BacktestPage
            components={{ BacktestPanel }}
            context={{
              section,
              panelProps: {
                coverage: universeCoverage,
                scope: universeScope,
                readiness: backtestReadiness,
                benchmarkCoverage: backtestBenchmarkCoverage,
                benchmarkCoverageLoading: backtestBenchmarkCoverageLoading,
                benchmarkCoverageError: backtestBenchmarkCoverageError,
                limitFactCoverage: backtestLimitFactCoverage,
                limitFactLoading: backtestLimitFactLoading,
                limitFactError: backtestLimitFactError,
                orderFacts: backtestOrderFacts,
                orderFactLoading: backtestOrderFactLoading,
                orderFactError: backtestOrderFactError,
                orderSourceProbe: backtestOrderSourceProbe,
                orderSourceProbeLoading: backtestOrderSourceProbeLoading,
                orderSourceProbeError: backtestOrderSourceProbeError,
                run: backtestRun,
                historicalSignalReplayRun: pipelineRun,
                historicalScoringLinkageReplay,
                historicalResearchEventLinkage,
                analytics: backtestAnalytics,
                analyticsLoading: backtestAnalyticsLoading,
                analyticsError: backtestAnalyticsError,
                industryAttribution: backtestIndustryAttribution,
                industryAttributionLoading: backtestIndustryAttributionLoading,
                industryAttributionError: backtestIndustryAttributionError,
                industryCurve: backtestIndustryCurve,
                industryCurveLoading: backtestIndustryCurveLoading,
                industryCurveError: backtestIndustryCurveError,
                historicalRuns: backtestHistoricalRuns,
                selectedRunId: selectedBacktestRunId,
                historicalRunsLoading: backtestHistoricalRunsLoading,
                historicalRunsError: backtestHistoricalRunsError,
                onRefreshHistoricalRuns: refreshBacktestHistory,
                bulkBackfillJob: backtestBulkBackfillJob,
                bulkBackfillLoading: backtestBulkBackfillLoading,
                bulkBackfillError: backtestBulkBackfillError,
                onStartBulkBackfill: startBacktestBulkBackfill,
                entryDate: backtestEntryDate,
                onEntryDateChange: (value: string) => { setBacktestEntryDate(value); setBacktestReadiness(null); clearBacktestCostResult(); },
                pricingMode: backtestPricingMode,
                onPricingModeChange: (value: 'hfq' | 'raw') => { setBacktestPricingMode(value); clearBacktestCostResult(); },
                benchmarkCode: backtestBenchmarkCode,
                onBenchmarkCodeChange: (value: string) => { setBacktestBenchmarkCode(value); clearBacktestCostResult(); refreshBenchmarkCoverage(undefined, undefined, value); },
                symbolsText: backtestSymbolsText,
                onSymbolsTextChange: (value: string) => { setBacktestSymbolsText(value); setBacktestReadiness(null); clearBacktestCostResult(); },
                endDate: backtestEndDate,
                costModel: backtestCostModel,
                buyCostBps: backtestBuyCostBps,
                sellCostBps: backtestSellCostBps,
                slippageBps: backtestSlippageBps,
                executionConstraintModel: backtestExecutionConstraintModel,
                loading: backtestLoading,
                readinessLoading: backtestReadinessLoading,
                error: backtestError,
                onEndDateChange: changeBacktestEndDate,
                onSelectSnapshot: selectUniverseScope,
                onRefreshReadiness: refreshSelectedBacktestReadiness,
                onRefreshBenchmarkCoverage: () => refreshBenchmarkCoverage(),
                onRefreshLimitFacts: refreshSelectedBacktestLimitFacts,
                onRefreshOrderFacts: refreshSelectedBacktestOrderFacts,
                onEvaluateOrderFacts: evaluateSelectedBacktestOrderFacts,
                onRefreshOrderSourceProbe: refreshBacktestOrderSourceProbe,
                onRefreshIndustryAttribution: refreshBacktestIndustryAttribution,
                onRefreshIndustryCurve: refreshBacktestIndustryCurve,
                onSelectHistoricalRun: selectHistoricalBacktest,
                onCostModelChange: changeBacktestCostModel,
                onBuyCostBpsChange: (value: number) => { setBacktestBuyCostBps(value); clearBacktestCostResult(); },
                onSellCostBpsChange: (value: number) => { setBacktestSellCostBps(value); clearBacktestCostResult(); },
                onSlippageBpsChange: (value: number) => { setBacktestSlippageBps(value); clearBacktestCostResult(); },
                onExecutionConstraintModelChange: changeBacktestExecutionConstraintModel,
                onRun: runStaticBacktest,
              },
            }}
          />}

          {view === 'admin' && <AdminPage><DataSourcesPanel historyQualityPanel={HistoryQualityPanel} audit={audit} job={job} quality={historyQuality} coverage={historyCoverage} marketContextQuality={marketContextQuality} marketContextJobs={marketContextJobs} marketContextJobLoading={marketContextJobLoading} marketContextJobError={marketContextJobError} onCreateMarketContextAudit={createMarketContextAudit} onRerunMarketContextAudit={rerunMarketContextAudit} marketContextRepairJobs={marketContextRepairJobs} marketContextRepairLoading={marketContextRepairLoading} marketContextRepairError={marketContextRepairError} onCreateMarketContextRepair={createMarketContextRepair} onRerunMarketContextRepair={rerunMarketContextRepair} sourceProbeCandidates={sourceProbeCandidates} sourceProbeJobs={sourceProbeJobs} sourceProbeLoading={sourceProbeLoading} sourceProbeError={sourceProbeError} onCreateSourceProbe={createSourceProbe} onRerunSourceProbe={rerunSourceProbe} sourceBaselines={sourceBaselines} sourceBaselineLoading={sourceBaselineLoading} sourceBaselineError={sourceBaselineError} onApproveSourceBaselines={approveSourceBaselines} qualityLoading={historyQualityLoading} qualityError={historyQualityError} calendarFeedback={historyCalendarFeedback} gapJobs={coverageGapJobs} gapJobLoading={coverageGapLoading} onRefreshCalendar={refreshHistoryCalendar} onCreateGapJob={createGapRefillJob} onCreateFinancialGapJob={createFinancialGapRefillJob} onRunGapJob={runGapRefillJob} onRepairDataGap={repairDataGap} onRepairCloseoutAction={repairCloseoutAction} pipelineRun={pipelineRun} pipelineLoading={pipelineLoading} dailyCloseoutRefreshToken={dailyCloseoutRefreshToken} runtime={schedulerRuntime} domains={domains} selectedDomain={selectedDomain} onSelectDomain={setSelectedDomain} onRunAudit={runAudit} onRefreshQuality={refreshHistoryQuality} onStartPipeline={startPipelineRun} onStartQdcSync={startQdcSync} onStartQdcEodUpdate={startQdcEod} onLoadLegacyAdminData={loadLegacyAdminData} onRetryPipelineRun={retryPipelineRun} onStartThemePreview={startThemePreview} onStartAnalysisSnapshot={startAnalysisSnapshot} onStartHistoricalThemeV2Batch={startHistoricalThemeV2Batch} onStartHistoricalAnalysisMaterializationBatch={startHistoricalAnalysisMaterializationBatch} onToggleRuntime={toggleSchedulerRuntime} universeCoverage={universeCoverage} universeJobs={universeJobs} universeLoading={universeLoading} universeError={universeError} onRefreshUniverse={refreshUniverseCoverage} onCreateUniverseBackfill={createUniverseBackfill} onResumeUniverseJob={resumeUniverseJob} universeScope={universeScope} universeScopeId={universeScopeId} universeScopeLoading={universeScopeLoading} onSelectUniverseScope={selectUniverseScope} universeMarketMetric={universeMarketMetric} universeMarketMetricLoading={universeMarketMetricLoading} universeMarketMetricSaving={universeMarketMetricSaving} onBuildUniverseMarketMetric={buildSelectedUniverseMarketMetric} backtestReadiness={backtestReadiness} backtestReadinessLoading={backtestReadinessLoading} onRefreshBacktestReadiness={refreshSelectedBacktestReadiness} replayReadiness={replayReadiness} replayReadinessLoading={replayReadinessLoading} replayReadinessError={replayReadinessError} onCheckReplayReadiness={checkHistoricalReplayReadiness} historyStateJobs={historyStateJobs} historyStateLoading={historyStateLoading} historyStateError={historyStateError} onRefreshHistoryStateJobs={refreshHistoryStateJobs} onResumeHistoryStateJob={resumeHistoryStateJob} dailyUpdateJobs={dailyUpdateJobs} dailyUpdateQuality={dailyUpdateQuality} dailyUpdateScanJobs={dailyUpdateScanJobs} dailyUpdateScanLoading={dailyUpdateScanLoading} dailyUpdateScanError={dailyUpdateScanError} dailyUpdateLoading={dailyUpdateLoading} dailyUpdateError={dailyUpdateError} onRefreshDailyUpdates={refreshDailyUpdates} onStartDailyUpdate={startDailyUpdate} onResumeDailyUpdate={resumeDailyUpdate} onScanDailyQuality={startDailyQualityScan} onRetryDailyQualityScan={retryDailyQualityScan} historicalScoringLinkageReplay={historicalScoringLinkageReplay} onHistoricalScoringLinkageReplayChange={setHistoricalScoringLinkageReplay} historicalResearchEventLinkage={historicalResearchEventLinkage} onHistoricalResearchEventLinkageChange={setHistoricalResearchEventLinkage} /></AdminPage>}
        </DataState>
      </section>
    </main>
  );
}

ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    {new URLSearchParams(window.location.search).get('tool') === 'visual-workbench'
      ? <React.Suspense fallback={<p>加载工作台…</p>}><VisualWorkbench /></React.Suspense>
      : new URLSearchParams(window.location.search).get('tool') === 'research-lab'
      ? <React.Suspense fallback={<p>加载实验室…</p>}><ResearchLab /></React.Suspense>
      : <App />}
  </React.StrictMode>,
);
